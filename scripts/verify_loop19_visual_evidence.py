#!/usr/bin/env python3
"""Verify the registered Loop 19 graphical pair; write a sanitized JSON report.

The pair's source hashes are provenance assertions, not proof of the contents of
unavailable source files. Frame telemetry is evidence about captured state, not
proof that the PNG pixels depict it. This comparison is not an acceptance test.
"""

import argparse
import csv
import hashlib
import json
import math
import ntpath
import os
import re
import struct
import sys
import zlib
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

DATE = "2025-02-12"
TICKS = (425, 450, 480)
CALLS = "d19060d70f48d21989dd7e3b2a521436f09349bc234b096d856c5a9f4cd9ac8b"
SCALE = Decimal("0.23251647577353432")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SHA = re.compile(r"[0-9a-f]{64}\Z")
MAX_BYTES = 64 * 1024 * 1024
PROTOCOL_HASHES = {"1eb984eceb9e5863c30fc63af033a6a39011dcc49e046ac09736757ac21ad2e7"}
RUN_COLUMNS = "mode seed sample_fraction start_minute end_minute scheduled_calls spawned_calls completed_trips sim_date session_id observations_sha256".split()
FRAME_COLUMNS = "requested_minute actual_minute taxi x y z state location".split()
EFFECT_COLUMNS = "minute point_id idle started arrived busy relocating fleet requests unpicked picked mean_wait_minutes preset".split()
COMPARISON_COLUMNS = "metric baseline policy delta_policy_minus_baseline".split()


class InvalidEvidence(Exception):
    pass


def require(condition, code):
    if not condition:
        raise InvalidEvidence(code)


def read_bytes(path, code):
    try:
        require(not path.is_symlink() and path.is_file(), code)
        require(path.stat().st_size <= MAX_BYTES, code)
        data = path.read_bytes()
        require(len(data) <= MAX_BYTES, code)
        return data
    except OSError:
        raise InvalidEvidence(code) from None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_json(path, code):
    try:
        def pairs(items):
            result = {}
            for key, value in items:
                require(key not in result, code)
                result[key] = value
            return result
        obj = json.loads(read_bytes(path, code).decode("utf-8-sig"), object_pairs_hook=pairs,
                         parse_constant=lambda _: require(False, code))
        require(isinstance(obj, dict), code)
        return obj
    except (UnicodeError, ValueError, RecursionError):
        raise InvalidEvidence(code) from None


def rows(path, columns, code):
    try:
        text = read_bytes(path, code).decode("utf-8-sig")
        reader = csv.DictReader(text.splitlines(), strict=True)
        require(reader.fieldnames == columns, code)
        result = list(reader)
        require(all(None not in row and all(v is not None for v in row.values()) for row in result), code)
        return result
    except (UnicodeError, csv.Error):
        raise InvalidEvidence(code) from None


def number(value, code):
    try:
        n = Decimal(str(value))
        require(n.is_finite(), code)
        return n
    except (InvalidOperation, ValueError):
        raise InvalidEvidence(code) from None


def integer(value, code):
    n = number(value, code)
    require(n == n.to_integral_value(), code)
    return int(n)


def png(path):
    data = read_bytes(path, "png_invalid")
    require(data.startswith(PNG_SIGNATURE), "png_invalid")
    offset = 8
    chunks = []
    dimensions = None
    while offset < len(data):
        require(offset + 12 <= len(data), "png_invalid")
        length = struct.unpack_from(">I", data, offset)[0]
        end = offset + 12 + length
        require(end <= len(data), "png_invalid")
        kind = data[offset + 4:offset + 8]
        payload = data[offset + 8:offset + 8 + length]
        crc = struct.unpack_from(">I", data, offset + 8 + length)[0]
        require(zlib.crc32(kind + payload) & 0xffffffff == crc, "png_invalid")
        chunks.append(kind)
        if len(chunks) == 1:
            require(kind == b"IHDR" and length == 13, "png_invalid")
            dimensions = struct.unpack_from(">II", payload)
            require(all(dimensions), "png_invalid")
        offset = end
        if kind == b"IEND":
            require(length == 0 and offset == len(data), "png_invalid")
            break
    require(chunks and chunks[-1] == b"IEND" and b"IDAT" in chunks, "png_invalid")
    return {"sha256": digest(data), "width": dimensions[0], "height": dimensions[1]}


def lineage_check(lineage):
    require(lineage.get("date") == DATE and lineage.get("frame_minutes") == list(TICKS), "lineage_parameters")
    require(lineage.get("policy_preset") == 3 and lineage.get("policy_max_reposition_minutes") == 30, "lineage_parameters")
    require(number(lineage.get("minutes_per_second"), "lineage_parameters") == SCALE, "lineage_parameters")
    require(lineage.get("approved_calls_sha256") == CALLS, "calls_digest")
    sources = lineage.get("source_sha256")
    require(isinstance(sources, dict) and sources, "lineage_sources")
    normalized = {}
    for path, value in sources.items():
        require(isinstance(path, str) and (ntpath.isabs(path) or os.path.isabs(path)), "lineage_sources")
        require(isinstance(value, str) and SHA.fullmatch(value), "lineage_sources")
        normalized[path.replace("\\", "/").lower()] = value
    for suffix in ("/inputs/e1/2025-02-12/calls.csv", "/inputs/candidate/2025-02-12/calls.csv"):
        matches = [v for k, v in normalized.items() if k.endswith(suffix)]
        require(matches == [CALLS], "calls_digest")
    return normalized


def selection_check(selection, sources, runs):
    require(selection.get("sim_date") == DATE, "selection_date")
    require(selection.get("selected_model") == "frozen_forecast", "selection_binding")
    require(integer(selection.get("seed"), "selection_binding") == 1907 and
            number(selection.get("sample_fraction"), "selection_binding") == Decimal("0.002"),
            "selection_binding")
    session = selection.get("session_id")
    require(isinstance(session, str) and
            any(session == row["session_id"] for row in runs.values()), "selection_binding")
    observations = "fa7631faa4b7f1a0182eb5b0e498fdfe180dfd8a17187ddb8edb158b1bb9a7be"
    forecasts = "61e7a699813344ccdcf84e80cb99af63e34739429e7f28f7534e9832de311488"
    require(selection.get("observations_sha256") == observations and
            all(row["observations_sha256"] == observations for row in runs.values()),
            "selection_binding")
    require(selection.get("forecasts_sha256") == forecasts, "selection_binding")
    matches = [v for k, v in sources.items() if k.endswith("/counts-through-feb14.csv")]
    require(matches == [observations], "selection_binding")
    matches = [v for k, v in sources.items() if k.endswith("/inputs/e1/2025-02-12/predictions.csv")]
    require(matches == [forecasts], "selection_binding")


def run_check(pair, sources):
    runs = {}
    for arm in ("baseline", "policy"):
        data = rows(pair / arm / "run.csv", RUN_COLUMNS, "run_schema")
        require(len(data) == 1, "run_row_count")
        row = data[0]
        require(row["mode"] == arm and row["sim_date"] == DATE, "run_identity")
        require(integer(row["seed"], "run_parameters") == 1907 and
                number(row["sample_fraction"], "run_parameters") == Decimal("0.002") and
                integer(row["start_minute"], "run_parameters") == 420 and
                integer(row["end_minute"], "run_parameters") == 1350, "run_parameters")
        require(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", row["session_id"]) is not None, "run_identity")
        require(SHA.fullmatch(row["observations_sha256"]) is not None, "run_observations")
        matches = [v for k, v in sources.items() if k.endswith("/counts-through-feb14.csv")]
        require(matches == [row["observations_sha256"]], "run_observations")
        for key in ("scheduled_calls", "spawned_calls", "completed_trips"):
            require(integer(row[key], "run_counts") >= 0, "run_counts")
        runs[arm] = row
    for key in ("seed", "sample_fraction", "start_minute", "end_minute", "scheduled_calls", "spawned_calls", "sim_date", "observations_sha256"):
        require(runs["baseline"][key] == runs["policy"][key], "run_pairing")
    return runs


def frame_check(pair):
    frames = {}
    images = {}
    for arm in ("baseline", "policy"):
        by_tick = defaultdict(dict)
        for row in rows(pair / arm / "frame-telemetry.csv", FRAME_COLUMNS, "frame_schema"):
            tick = integer(row["requested_minute"], "frame_minute")
            require(tick in TICKS, "frame_minute")
            actual = number(row["actual_minute"], "frame_minute")
            require(Decimal(tick) <= actual < Decimal(tick + 1), "frame_minute")
            taxi = row["taxi"]
            require(taxi and taxi not in by_tick[tick] and row["state"] and row["location"], "frame_identity")
            coords = tuple(number(row[key], "frame_position") for key in ("x", "y", "z"))
            by_tick[tick][taxi] = (actual, coords, row["state"], row["location"])
        require(set(by_tick) == set(TICKS), "frame_ticks")
        ids = set(by_tick[TICKS[0]])
        require(ids and all(set(by_tick[tick]) == ids for tick in TICKS), "frame_fleet")
        frames[arm] = by_tick
        images[arm] = {tick: png(pair / arm / ("frame-%d.png" % tick)) for tick in TICKS}
    for tick in TICKS:
        require(set(frames["baseline"][tick]) == set(frames["policy"][tick]), "frame_fleet")
        for arm in frames:
            actuals = {v[0] for v in frames[arm][tick].values()}
            require(len(actuals) == 1, "frame_minute")
        require(abs(next(iter(frames["baseline"][tick].values()))[0] -
                    next(iter(frames["policy"][tick].values()))[0]) < 1, "frame_minute")
        require((images["baseline"][tick]["width"], images["baseline"][tick]["height"]) ==
                (images["policy"][tick]["width"], images["policy"][tick]["height"]), "png_dimensions")
    return frames, images


def effects_check(pair, fleet_size):
    effects = {}
    for arm in ("baseline", "policy"):
        by_tick = defaultdict(dict)
        all_ticks = defaultdict(set)
        for row in rows(pair / arm / "assignment_effects.csv", EFFECT_COLUMNS, "effects_schema"):
            minute = integer(row["minute"], "effects_minute")
            point = row["point_id"]
            require(point and point not in all_ticks[minute], "effects_zones")
            all_ticks[minute].add(point)
            for key in ("idle", "started", "arrived", "busy", "relocating", "fleet", "requests", "unpicked", "picked"):
                require(integer(row[key], "effects_values") >= 0, "effects_values")
            require(number(row["mean_wait_minutes"], "effects_values") >= 0, "effects_values")
            integer(row["preset"], "effects_values")
            if minute in TICKS:
                by_tick[minute][point] = row
        require(all_ticks and set(TICKS).issubset(all_ticks), "effects_ticks")
        zone_set = all_ticks[TICKS[0]]
        require(len(zone_set) == 9 and all(zones == zone_set for zones in all_ticks.values()), "effects_zones")
        effects[arm] = by_tick
    require(set(effects["baseline"][TICKS[0]]) == set(effects["policy"][TICKS[0]]), "effects_zones")
    return effects


def comparison_check(pair, runs):
    data = rows(pair / "comparison.csv", COMPARISON_COLUMNS, "comparison_schema")
    metrics = {}
    for row in data:
        name = row["metric"]
        require(name and name not in metrics, "comparison_metrics")
        b = number(row["baseline"], "comparison_values")
        p = number(row["policy"], "comparison_values")
        delta = number(row["delta_policy_minus_baseline"], "comparison_values")
        require(abs((p - b) - delta) <= Decimal("0.000001") * max(Decimal(1), abs(b), abs(p)), "comparison_delta")
        metrics[name] = (b, p, delta)
    require("nonrevenue_units" in metrics, "comparison_nonrevenue")
    require(all(x >= 0 for x in metrics["nonrevenue_units"][:2]), "comparison_nonrevenue")
    for metric, run_key in (("requested_calls", "scheduled_calls"), ("completed_trips", "completed_trips")):
        if metric in metrics:
            for i, arm in enumerate(("baseline", "policy")):
                require(metrics[metric][i] == number(runs[arm][run_key], "run_counts"), "comparison_run_mismatch")
    return metrics


def report(pair, protocol):
    protocol_bytes = read_bytes(protocol, "protocol_unreadable")
    protocol_sha = digest(protocol_bytes)
    require(protocol_sha in PROTOCOL_HASHES, "protocol_sha256")
    read_bytes(pair / "loop19-unity.complete", "completion_missing")
    lineage = load_json(pair / "lineage.json", "lineage_invalid")
    selection = load_json(pair / "selection.json", "selection_invalid")
    sources = lineage_check(lineage)
    runs = run_check(pair, sources)
    selection_check(selection, sources, runs)
    frames, images = frame_check(pair)
    fleet_size = len(frames["baseline"][TICKS[0]])
    effects = effects_check(pair, fleet_size)
    metrics = comparison_check(pair, runs)
    captures = []
    first_telemetry = None
    first_position = None
    first_png = None
    for tick in TICKS:
        left, right = frames["baseline"][tick], frames["policy"][tick]
        changed = sum(left[taxi][1:] != right[taxi][1:] for taxi in left)
        positions_changed = sum(left[taxi][1] != right[taxi][1] for taxi in left)
        image_changed = images["baseline"][tick]["sha256"] != images["policy"][tick]["sha256"]
        if changed and first_telemetry is None:
            first_telemetry = tick
        if positions_changed and first_position is None:
            first_position = tick
        if image_changed and first_png is None:
            first_png = tick
        arms = {}
        for arm in ("baseline", "policy"):
            positions = frames[arm][tick]
            # Location labels and point IDs need not be the same vocabulary.
            # Do not silently assign unknown labels to a zone.
            zones = effects[arm][tick]
            counts = Counter(v[3] for v in positions.values())
            matched = sum(counts.get(zone, 0) for zone in zones)
            zone_rows = []
            for zone in sorted(zones):
                row = zones[zone]
                zone_rows.append({"zone": zone if re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", zone) else "<redacted>",
                                  "vehicles_by_position_location": counts.get(zone, 0),
                                  "idle": integer(row["idle"], "effects_values"),
                                  "requests": integer(row["requests"], "effects_values"),
                                  "mean_wait_minutes": float(number(row["mean_wait_minutes"], "effects_values"))})
            arms[arm] = {"actual_minute": float(next(iter(positions.values()))[0]),
                         "png": images[arm][tick], "unmatched_location_vehicles": fleet_size - matched,
                         "zones": zone_rows}
        captures.append({"requested_minute": tick, "changed_taxis": changed,
                         "positions_changed": positions_changed,
                         "png_bytes_differ": image_changed, "arms": arms})
    cost = metrics["nonrevenue_units"]
    provenance = {"source_session_id": selection["session_id"],
                  "arms": {arm: {"session_id": runs[arm]["session_id"],
                                 "frame_telemetry_sha256": digest(read_bytes(pair / arm / "frame-telemetry.csv", "frame_schema")),
                                 "run_csv_sha256": digest(read_bytes(pair / arm / "run.csv", "run_schema"))}
                           for arm in ("baseline", "policy")},
                  "binding": "Post-hoc report association; hashes do not independently bind telemetry or PNGs to run sessions."}
    return {"status": "verified_with_limitations", "protocol_sha256": protocol_sha,
            "date": DATE, "approved_calls_sha256": CALLS,
            "fleet_size": fleet_size, "captures": captures, "provenance": provenance,
            "first_telemetry_divergence_minute": first_telemetry,
            "first_position_divergence_minute": first_position,
            "first_png_byte_difference_minute": first_png,
            "nonrevenue_units_whole_replay": {"baseline": str(cost[0]), "policy": str(cost[1]),
                                               "delta_policy_minus_baseline": str(cost[2])},
            "limitations": ["Source digests are lineage assertions; source bytes were not independently read.",
                            "PNG bytes and telemetry are not independently bound to each other or to run session IDs.",
                            "Byte differences are not necessarily visual differences; no pixel decoding was performed.",
                            "Zone vehicle counts use telemetry location labels; idle and mean wait come from assignment effects, not necessarily the same instant or population.",
                            "Whole-replay nonrevenue units are not frame-level distance and this graphical comparison is separate from operational acceptance."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="new JSON file outside the pair")
    parser.add_argument("--protocol", type=Path, default=Path(__file__).resolve().parent.parent / "docs/results/loop19/protocol.json")
    args = parser.parse_args()
    try:
        require(not args.pair.is_symlink(), "pair_invalid")
        pair = args.pair.resolve(strict=True)
        require(pair.is_dir(), "pair_invalid")
        for arm in ("baseline", "policy"):
            require(not (pair / arm).is_symlink() and (pair / arm).is_dir(), "arm_invalid")
        output = args.output.resolve(strict=False)
        require(output != pair and pair not in output.parents, "output_inside_pair")
        try:
            result = report(pair, args.protocol)
        except InvalidEvidence as exc:
            result = {"status": "verification_failed", "reason": str(exc)}
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(result, stream, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
            stream.write("\n")
        return 0 if result["status"] == "verified_with_limitations" else 1
    except (InvalidEvidence, OSError, ValueError, OverflowError):
        print("Verification failed: invalid input or output.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
