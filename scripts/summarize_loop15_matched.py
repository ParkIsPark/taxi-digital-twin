#!/usr/bin/env python3
"""Validate frozen Loop 15 matched runs and publish their paired metrics."""

import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
from datetime import datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath

from compare_taxi_policy import CheckError, check_buckets, read_predictions


REPO = Path(__file__).resolve().parent.parent
DATES = [f"2025-02-{day:02d}" for day in range(1, 8)]
ZONES = [f"{row}{column}" for row in "ABC" for column in range(1, 4)]
MINUTES = range(420, 1351, 5)
FILES = ("run.csv", "eta_settings.csv", "fleet.csv", "policies.csv",
         "events.csv", "assignment_effects.csv", "reposition.csv",
         "ticks.csv", "predictions.csv")


class InvalidEvidence(Exception):
    pass


def require(condition, message):
    if not condition:
        raise InvalidEvidence(message)


def number(value, context):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise InvalidEvidence(f"{context}: invalid number {value!r}") from exc
    require(result.is_finite(), f"{context}: non-finite number")
    return result


def integer(value, context):
    result = number(value, context)
    require(result == result.to_integral_value(), f"{context}: expected integer")
    return int(result)


def load_json(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream, parse_float=Decimal)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames is not None, f"{path}: missing header")
        require(len(reader.fieldnames) == len(set(reader.fieldnames)),
                f"{path}: duplicate header")
        rows = list(reader)
        require(all(None not in row and None not in row.values() for row in rows),
                f"{path}: malformed row")
        return rows


def one_csv(path):
    rows = read_csv(path)
    require(len(rows) == 1, f"{path}: expected exactly one row")
    return rows[0]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def validate_manifest(path):
    manifest = load_json(path)
    require(isinstance(manifest, dict), "manifest must be an object")
    require(manifest.get("dates") == DATES, "manifest dates must be 2025-02-01 through 2025-02-07 in order")
    for key, expected in (("seed", "1907"), ("sample_fraction", "0.002"),
                          ("rate", "0.23251647577353432"), ("policy_cap", "30")):
        require(number(manifest[key], f"manifest {key}") == Decimal(expected),
                f"manifest {key}: unexpected value")
    hashes = manifest.get("hashes")
    require(isinstance(hashes, dict) and hashes, "manifest hashes must be a nonempty object")
    for name, expected in hashes.items():
        require(isinstance(name, str) and name and "\\" not in name,
                f"manifest path is not POSIX: {name!r}")
        relative = PurePosixPath(name)
        require(not relative.is_absolute() and relative.as_posix() == name and
                all(part not in (".", "..") for part in relative.parts),
                f"unsafe manifest path: {name!r}")
        require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected),
                f"invalid SHA-256 for {name}")
        target = (REPO / name).resolve()
        require(target.is_relative_to(REPO.resolve()) and target.is_file(),
                f"missing or unsafe manifest input: {name}")
        actual = digest(target)
        require(actual == expected, f"input SHA mismatch: {name}: expected {expected}, got {actual}")
    return manifest


def validate_grid(path, preset):
    rows = read_csv(path)
    cells = {}
    for row in rows:
        minute = integer(row["minute"], f"{path} minute")
        zone = row["point_id"]
        key = (minute, zone)
        require(key not in cells, f"{path}: duplicate cell {key}")
        require(minute in MINUTES and zone in ZONES, f"{path}: unexpected cell {key}")
        require(integer(row["preset"], f"{path} {key} preset") == preset,
                f"{path}: incorrect preset at {key}")
        for field in ("idle", "started", "arrived", "busy", "relocating", "fleet",
                      "requests", "unpicked", "picked"):
            require(integer(row[field], f"{path} {key} {field}") >= 0,
                    f"{path}: negative {field} at {key}")
        cells[key] = row
    require(len(cells) == len(MINUTES) * len(ZONES),
            f"{path}: incomplete 187 x 9 grid: got {len(cells)} cells")
    previous = {zone: (0, 0) for zone in ZONES}
    for minute in MINUTES:
        current = [cells[(minute, zone)] for zone in ZONES]
        for field in ("busy", "relocating", "fleet", "requests", "unpicked", "picked", "mean_wait_minutes"):
            require(len({row[field] for row in current}) == 1,
                    f"{path}: inconsistent global {field} at {minute}")
        first = current[0]
        require(number(first["mean_wait_minutes"], f"{path} mean_wait_minutes") >= 0,
                f"{path}: negative mean wait at {minute}")
        require(integer(first["fleet"], str(path)) == 3, f"{path}: fleet is not 3 at {minute}")
        idle = sum(integer(row["idle"], str(path)) for row in current)
        require(idle + integer(first["busy"], str(path)) + integer(first["relocating"], str(path)) == 3,
                f"{path}: vehicle conservation failed at {minute}")
        require(integer(first["requests"], str(path)) ==
                integer(first["unpicked"], str(path)) + integer(first["picked"], str(path)),
                f"{path}: request conservation failed at {minute}")
        for zone, row in zip(ZONES, current):
            started = integer(row["started"], str(path))
            arrived = integer(row["arrived"], str(path))
            old_started, old_arrived = previous[zone]
            require(started >= old_started and arrived >= old_arrived and arrived <= started,
                    f"{path}: invalid relocation counters at {minute} {zone}")
            if preset == 0:
                require(started == 0 and integer(row["relocating"], str(path)) == 0,
                        f"{path}: OFF relocation at {minute} {zone}")
            previous[zone] = started, arrived


def validate_arm_evidence(folder, preset):
    # The verifier independently checks the terminal mean against raw event F3 times.
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts/verify_assignment_effects.py"), str(folder)],
        capture_output=True, text=True, check=False)
    require(result.returncode == 0,
            f"{folder}: assignment verifier failed: {result.stdout} {result.stderr}")
    policies = read_csv(folder / "policies.csv")
    require(bool(policies), f"{folder}: no policy commands")
    decisions = set()
    for row in policies:
        minute = number(row["decision_minute"], f"{folder} policy minute")
        require(minute not in decisions, f"{folder}: duplicate policy decision {minute}")
        decisions.add(minute)
        require(row["policy_preset"] == str(preset),
                f"{folder}: policy preset must be integer {preset}")
    expected_decisions = {Decimal(minute) for minute in range(425, 1321, 5)}
    require(decisions == expected_decisions, f"{folder}: policy decision ticks differ from 425..1320")
    if preset == 0:
        require(not read_csv(folder / "reposition.csv"), f"{folder}: OFF reposition events")

    requested, picked = {}, {}
    for row in read_csv(folder / "events.csv"):
        event = row["event"]
        if event not in ("requested", "picked_up"):
            continue
        call = row["call_id"]
        require(bool(call), f"{folder}: empty call ID")
        origin, destination = row["origin"], row["destination"]
        require(origin in ZONES and destination in ZONES, f"{folder}: invalid call OD for {call}")
        scheduled = number(row["request_minute"], f"{folder} scheduled minute")
        observed = number(row["event_minute"], f"{folder} event minute")
        passengers = integer(row["passengers"], f"{folder} passengers")
        require(passengers > 0, f"{folder}: nonpositive passengers for {call}")
        target = requested if event == "requested" else picked
        require(call not in target, f"{folder}: duplicate {event} for {call}")
        target[call] = ((scheduled, origin, destination, passengers), observed)
    for call, (identity, observed) in picked.items():
        require(call in requested and requested[call][0] == identity,
                f"{folder}: pickup identity mismatch for {call}")
        require(observed >= requested[call][1], f"{folder}: pickup before request for {call}")
    snapshots = {(integer(row["minute"], str(folder)), row["point_id"]): row
                 for row in read_csv(folder / "assignment_effects.csv")}
    request_counts = {}
    for minute in MINUTES:
        pending = {zone: 0 for zone in ZONES}
        count = 0
        for call, (identity, observed) in requested.items():
            if observed <= minute:
                count += 1
                if call not in picked or picked[call][1] > minute:
                    pending[identity[1]] += 1
        reported = integer(snapshots[(minute, ZONES[0])]["unpicked"], str(folder))
        require(sum(pending.values()) == reported,
                f"{folder}: F3 boundary total mismatch at {minute}: "
                f"zones={pending}, derived={sum(pending.values())}, reported={reported}, "
                f"difference={sum(pending.values()) - reported}")
        request_counts[minute] = count
    return {call: identity for call, (identity, _) in requested.items()}, request_counts


def frozen_calls(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == ["call_id", "request_minute", "origin", "destination", "passengers"],
                f"{path}: unexpected calls header")
        calls = {}
        for row in reader:
            require(None not in row and None not in row.values(), f"{path}: malformed row")
            call = row["call_id"]
            require(bool(call) and call not in calls, f"{path}: empty or duplicate call ID")
            calls[call] = (number(row["request_minute"], str(path)), row["origin"],
                           row["destination"], integer(row["passengers"], str(path)))
        return calls


def validate_ticks(path):
    cells = {}
    decisions = range(425, 1321, 5)
    for row in read_csv(path):
        key = (integer(row["decision_minute"], str(path)), row["point_id"])
        require(key[0] in decisions and key[1] in ZONES and key not in cells,
                f"{path}: unexpected or duplicate tick {key}")
        cells[key] = integer(row["request_count"], str(path))
    require(len(cells) == len(decisions) * len(ZONES), f"{path}: incomplete tick grid")
    return cells


def forecast_minute(value, path):
    try:
        try:
            clock = time.fromisoformat(value)
        except ValueError:
            clock = datetime.fromisoformat(value).time()
    except ValueError as exc:
        raise InvalidEvidence(f"{path}: invalid forecast_at {value!r}") from exc
    require(clock.second == 0 and clock.microsecond == 0,
            f"{path}: forecast_at is not on a minute boundary")
    return clock.hour * 60 + clock.minute


def validate_predictions(path):
    cells = {}
    levels = {}
    decisions = range(425, 1321, 5)
    for row in read_csv(path):
        minute = forecast_minute(row["forecast_at"], path)
        point = row["point_id"]
        horizon = number(row["horizon_minutes"], str(path))
        number(row["predicted_calls"], str(path))
        require(bool(row["target_time"]), f"{path}: empty target_time")
        key = (minute, point, horizon)
        require(minute in decisions and point in ZONES and key not in cells,
                f"{path}: unexpected or duplicate prediction {key}")
        cells[key] = row
        levels.setdefault((minute, point), set()).add(horizon)
    require(len(cells) == len(decisions) * len(ZONES) * 6 and
            len(levels) == len(decisions) * len(ZONES) and
            all(len(horizons) == 6 for horizons in levels.values()),
            f"{path}: incomplete prediction grid")
    return cells


def preflight_day(root, date, manifest):
    group = root / date
    for name in ("selection.json", "loop10-unity.complete", "loop10-scale.sha256"):
        require((group / name).is_file(), f"{date}: missing {name}")
    selection = load_json(group / "selection.json")
    require(selection["selected_model"] == "frozen_forecast" and selection["sim_date"] == date,
            f"{date}: selection model/date mismatch")
    require(number(selection["seed"], date) == number(manifest["seed"], date) and
            number(selection["sample_fraction"], date) == number(manifest["sample_fraction"], date),
            f"{date}: selection seed/fraction mismatch")
    require(bool(selection["session_id"]), f"{date}: empty session ID")
    hashes = manifest["hashes"]
    observations_key = "output/sdlc/loop12/counts.csv"
    scale_key = "output/sdlc/loop10/scale.json"
    calls_key = f"output/sdlc/loop12/input-build/inputs/{date}/calls.csv"
    forecasts_key = f"output/sdlc/loop12/input-build/inputs/{date}/predictions.csv"
    for key in (observations_key, scale_key, calls_key, forecasts_key):
        require(key in hashes, f"{date}: missing frozen hash for {key}")
    require(selection["observations_sha256"] == hashes[observations_key] and
            selection["forecasts_sha256"] == hashes[forecasts_key],
            f"{date}: selection hashes do not match frozen inputs")
    require((group / "loop10-unity.complete").read_text(encoding="utf-8").strip() == date,
            f"{date}: unity completion marker mismatch")
    require((group / "loop10-scale.sha256").read_text(encoding="utf-8").strip().lower() == hashes[scale_key],
            f"{date}: scale marker mismatch")
    calls = frozen_calls(REPO / calls_key)
    source_predictions = read_predictions(REPO / forecasts_key, date)
    settings = []
    evidence = []
    ticks = []
    for arm, preset in (("baseline", 0), ("policy", 3)):
        folder = group / arm
        for name in FILES:
            require((folder / name).is_file(), f"{date}/{arm}: missing {name}")
        run = one_csv(folder / "run.csv")
        require(run["mode"] == arm and run["sim_date"] == date and
                run["session_id"] == selection["session_id"] and
                run["observations_sha256"] == selection["observations_sha256"],
                f"{date}/{arm}: run metadata mismatch")
        for field, expected in (("seed", manifest["seed"]),
                                ("sample_fraction", manifest["sample_fraction"]),
                                ("start_minute", 420), ("end_minute", 1350)):
            require(number(run[field], f"{date}/{arm} {field}") == number(expected, field),
                    f"{date}/{arm}: {field} mismatch")
        for field in ("scheduled_calls", "spawned_calls"):
            require(integer(run[field], f"{date}/{arm} {field}") == len(calls),
                    f"{date}/{arm}: {field} differs from frozen calls")
        eta = one_csv(folder / "eta_settings.csv")
        require(number(eta["sim_minutes_per_second"], date) == number(manifest["rate"], date),
                f"{date}/{arm}: rate mismatch")
        require((eta["max_eta_minutes"] == "" if arm == "baseline" else
                 number(eta["max_eta_minutes"], date) == number(manifest["policy_cap"], date)),
                f"{date}/{arm}: ETA cap mismatch")
        settings.append((number(eta["vehicle_speed"], date), number(eta["step_seconds"], date)))
        validate_grid(folder / "assignment_effects.csv", preset)
        arm_evidence = validate_arm_evidence(folder, preset)
        require(arm_evidence[0] == calls, f"{date}/{arm}: frozen call identities mismatch")
        evidence.append(arm_evidence)
        arm_ticks = validate_ticks(folder / "ticks.csv")
        bucket_calls = {}
        for call, identity in arm_evidence[0].items():
            request_minute = float(identity[0])
            require(math.isfinite(request_minute), f"{date}/{arm}: invalid request minute for {call}")
            bucket_calls[call] = {"origin": identity[1], "request_minute": request_minute}
        check_buckets(bucket_calls, {key: {"request_count": count}
                                     for key, count in arm_ticks.items()}, folder / "ticks.csv")
        ticks.append(arm_ticks)
        prediction_path = folder / "predictions.csv"
        validate_predictions(prediction_path)
        arm_predictions = read_predictions(prediction_path, date)
        require(arm_predictions.keys() == source_predictions.keys(),
                f"{prediction_path}: forecast tuples differ from source")
        for key, value in source_predictions.items():
            require(math.isclose(arm_predictions[key], value, rel_tol=0, abs_tol=1e-12),
                    f"{prediction_path}: forecast {key} differs from source")
    require(settings[0] == settings[1] == (Decimal("16"), Decimal("0.033333333333333333")),
            f"{date}: speed/step mismatch")
    require(evidence[0] == evidence[1], f"{date}: paired request identities or tick counts mismatch")
    require(ticks[0] == ticks[1], f"{date}: tick request counts mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", type=Path, required=True)
    parser.add_argument("--frozen-manifest", type=Path, required=True)
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--dates", nargs="+", help="optional subset of frozen dates")
    args = parser.parse_args()
    try:
        require(not args.results_dir.exists(), "results directory must be fresh (not already present)")
        manifest = validate_manifest(args.frozen_manifest)
        selected = args.dates if args.dates is not None else DATES
        require(selected == DATES or selected == ["2025-02-01"],
                "dates must be the full frozen dates or the 2025-02-01 pilot")
        audit_hashes = {}
        for date in selected:
            group = args.runs_root / date
            paths = [group / name for name in
                     ("selection.json", "loop10-unity.complete", "loop10-scale.sha256")]
            paths.extend(group / arm / name for arm in ("baseline", "policy") for name in FILES)
            for path in paths:
                if path.is_file():
                    audit_hashes[path] = digest(path)
        for date in selected:
            preflight_day(args.runs_root, date, manifest)
        from loop15_matched_metrics import publish
        publish(args.runs_root, selected, args.results_dir, manifest, audit_hashes)
        print(f"loop15: accepted {len(selected)} day(s)")
        return 0
    except (InvalidEvidence, CheckError, OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"loop15: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
