"""Publish matched Loop 15 metrics after the caller has validated every pair.

The deficit is a sampled pending-minus-idle proxy, not a measurement of latent
forecast imbalance.  This module is not a replacement for the pair validator.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from collections import Counter
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from tempfile import NamedTemporaryFile


DATES = tuple(f"2025-02-{day:02d}" for day in range(1, 8))
MINUTES = tuple(range(420, 1351, 5))
ZONES = tuple(f"{letter}{number}" for letter in "ABC" for number in range(1, 4))
ARMS = (("baseline", "off"), ("policy", "p3"))
AUDIT_FILES = ("run.csv", "eta_settings.csv", "fleet.csv", "policies.csv",
               "events.csv", "assignment_effects.csv", "reposition.csv",
               "ticks.csv", "predictions.csv")
METRICS = ("requests", "unpicked", "mean_wait", "empty_units", "deficit_points", "starts", "arrivals")
CELL_COLUMNS = ("date", "minute", "zone", "off_pending", "p3_pending", "off_idle", "p3_idle", "off_deficit", "p3_deficit", "delta_deficit")
DAILY_COLUMNS = ("date",) + tuple(f"{arm}_{metric}" for arm in ("off", "p3") for metric in METRICS) + tuple(f"delta_{metric}" for metric in METRICS) + ("daily_nonworse",)
PAIR_COLUMNS = ("date", "off_samples", "p3_samples", "off_tick_minutes", "p3_tick_minutes", "off_requests", "p3_requests", "audit_passed", "session_id", "selection_sha256")


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"invalid CSV header: {path}")
        rows = list(reader)
        if any(None in row or any(value is None for value in row.values()) for row in rows):
            raise ValueError(f"malformed CSV row: {path}")
        return rows


def _decimal(value: str, context: str) -> Decimal:
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"invalid number for {context}: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"non-finite number for {context}: {value!r}")
    return result


def _integer(value: str, context: str) -> int:
    number = _decimal(value, context)
    if number != number.to_integral_value():
        raise ValueError(f"non-integer for {context}: {value!r}")
    return int(number)


def _events(path: Path) -> list[tuple[Decimal, Decimal | None, str]]:
    requests: dict[str, tuple[Decimal, str]] = {}
    pickups: dict[str, Decimal] = {}
    for row in _rows(path):
        kind = row["event"].strip()
        if kind not in ("requested", "picked_up"):
            continue
        call = row["call_id"]
        if not call:
            raise ValueError(f"empty call_id in {path}")
        observed = _decimal(row["event_minute"], f"{path}:event_minute")
        if kind == "requested":
            if call in requests:
                raise ValueError(f"duplicate requested event for {call} in {path}")
            zone = row["origin"].strip()
            if zone not in ZONES:
                raise ValueError(f"unknown request origin {zone!r} in {path}")
            requests[call] = (observed, zone)
        else:
            if call in pickups:
                raise ValueError(f"duplicate picked_up event for {call} in {path}")
            pickups[call] = observed
    if pickups.keys() - requests.keys():
        raise ValueError(f"pickup without requested event in {path}")
    result = []
    for call, (requested, zone) in requests.items():
        pickup = pickups.get(call)
        if pickup is not None and pickup < requested:
            raise ValueError(f"pickup precedes request for {call} in {path}")
        result.append((requested, pickup, zone))
    return result


def _arm(path: Path) -> dict:
    events = _events(path / "events.csv")
    grid: dict[tuple[int, str], dict[str, str]] = {}
    for row in _rows(path / "assignment_effects.csv"):
        minute = _integer(row["minute"], f"{path}:minute")
        zone = row["point_id"].strip()
        key = (minute, zone)
        if minute not in MINUTES or zone not in ZONES or key in grid:
            raise ValueError(f"unexpected or duplicate grid cell {key} in {path}")
        grid[key] = row
    if len(grid) != len(MINUTES) * len(ZONES):
        raise ValueError(f"incomplete assignment grid in {path}")

    cells = {}
    deficit_total = 0
    final = None
    for minute in MINUTES:
        pending = Counter(zone for requested, pickup, zone in events
                          if requested <= minute and (pickup is None or minute < pickup))
        sample = [grid[(minute, zone)] for zone in ZONES]
        globals_seen = set()
        for row in sample:
            globals_seen.add((
                _integer(row["requests"], f"{path}:requests"),
                _integer(row["unpicked"], f"{path}:unpicked"),
                _decimal(row["mean_wait_minutes"], f"{path}:mean_wait_minutes"),
            ))
        if len(globals_seen) != 1:
            raise ValueError(f"inconsistent global snapshot in {path} at {minute}")
        snapshot = globals_seen.pop()
        derived = sum(pending.values())
        if derived != snapshot[1]:
            by_zone = ", ".join(f"{zone}={pending[zone]}" for zone in ZONES)
            raise ValueError(f"pending mismatch in {path} at {minute}: derived={derived}, exported={snapshot[1]}, difference={derived - snapshot[1]}; {by_zone}")
        for zone, row in zip(ZONES, sample):
            idle = _integer(row["idle"], f"{path}:{minute}:{zone}:idle")
            if idle < 0:
                raise ValueError(f"negative idle in {path} at {minute}/{zone}")
            deficit = max(0, pending[zone] - idle)
            cells[(minute, zone)] = (pending[zone], idle, deficit)
            deficit_total += deficit
        final = snapshot
    assert final is not None
    if final[0] != len(events):
        raise ValueError(f"final requests do not match requested events in {path}: {final[0]} != {len(events)}")

    empty = Decimal(0)
    for row in _rows(path / "fleet.csv"):
        pickup_units = _decimal(row["pickup_units"], f"{path}:pickup_units")
        reposition_units = _decimal(row["reposition_units"], f"{path}:reposition_units")
        if pickup_units < 0 or reposition_units < 0:
            raise ValueError(f"negative fleet distance in {path}")
        empty += pickup_units + reposition_units
    starts = sum(_integer(grid[(1350, z)]["started"], f"{path}:started") for z in ZONES)
    arrivals = sum(_integer(grid[(1350, z)]["arrived"], f"{path}:arrived") for z in ZONES)
    tick_path = path / "ticks.csv"
    tick_minutes = None
    if tick_path.is_file():
        tick_minutes = len({_decimal(row["decision_minute"], f"{tick_path}:decision_minute") for row in _rows(tick_path)})
    return {
        "cells": cells,
        "samples": len(MINUTES),
        "tick_minutes": tick_minutes,
        "metrics": {"requests": final[0], "unpicked": final[1], "mean_wait": final[2],
                    "empty_units": empty, "deficit_points": deficit_total,
                    "starts": starts, "arrivals": arrivals},
    }


def _csv_bytes(columns: tuple[str, ...], rows: list[dict]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _json(value) -> str:
    # json.dumps cannot emit Decimal as a JSON number without conversion to float.
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("non-finite JSON number")
        return str(value)
    if isinstance(value, dict):
        return "{" + ", ".join(json.dumps(key, ensure_ascii=False) + ": " + _json(item) for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(_json(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _replace(path: Path, data: bytes) -> None:
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix="." + path.name + ".", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def publish(runs_root: Path, dates: list[str], results_dir: Path, manifest: dict,
            audit_hashes: dict[Path, str]) -> None:
    """Calculate and publish results for pairs already passed by the validator.

    ``dates`` must be the ordered frozen seven dates or the first-day pilot.
    The caller is responsible for validating the complete manifest, both arms,
    and all pairs, and for capturing audit hashes before validation.  The tick
    counts in the audit table are observed distinct decision minutes.
    """
    runs_root, results_dir = Path(runs_root), Path(results_dir)
    if not isinstance(dates, list) or (dates != list(DATES) and dates != [DATES[0]]):
        raise ValueError("dates must be the full ordered frozen dates or the 2025-02-01 pilot")
    if not isinstance(audit_hashes, dict) or not audit_hashes:
        raise ValueError("audit_hashes must be a nonempty Path-to-digest mapping")
    expected_paths = set()
    for date in dates:
        root = runs_root / date
        expected_paths.update(root / name for name in
                              ("selection.json", "loop10-unity.complete", "loop10-scale.sha256"))
        expected_paths.update(root / directory / name for directory, _ in ARMS for name in AUDIT_FILES)
    if set(audit_hashes) != expected_paths:
        raise ValueError("audit_hashes must cover exactly the selected run files and markers")
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a validated dictionary")
    if "dates" in manifest and (not isinstance(manifest["dates"], list) or
                                set(manifest["dates"]) != set(DATES) or len(manifest["dates"]) != len(DATES)):
        raise ValueError("manifest dates do not match the frozen seven dates")

    # Keep substantially more precision than the exported F3 snapshots, including
    # weighted sums.  Compare pooled means by cross multiplication, not division.
    with localcontext() as context:
        context.prec = 100
        cell_rows, daily_rows, pair_rows = [], [], []
        totals = {arm: {metric: (Decimal(0) if metric in ("mean_wait", "empty_units") else 0)
                        for metric in METRICS} for _, arm in ARMS}
        wait_sums = {"off": Decimal(0), "p3": Decimal(0)}
        nonworse_count = 0
        for date in dates:
            root = runs_root / date
            selection_bytes = (root / "selection.json").read_bytes()
            selection = json.loads(selection_bytes.decode("utf-8-sig"))
            arms = {label: _arm(root / directory) for directory, label in ARMS}
            off, p3 = arms["off"]["metrics"], arms["p3"]["metrics"]
            if off["requests"] != p3["requests"]:
                raise ValueError(f"request counts differ for {date}")
            for minute in MINUTES:
                for zone in ZONES:
                    op, oi, od = arms["off"]["cells"][(minute, zone)]
                    pp, pi, pd = arms["p3"]["cells"][(minute, zone)]
                    cell_rows.append(dict(zip(CELL_COLUMNS, (date, minute, zone, op, pp, oi, pi, od, pd, pd - od))))
            nonworse = (p3["unpicked"], p3["mean_wait"]) <= (off["unpicked"], off["mean_wait"])
            nonworse_count += int(nonworse)
            daily = {"date": date, "daily_nonworse": str(nonworse).lower()}
            for label, metrics in (("off", off), ("p3", p3)):
                for metric in METRICS:
                    daily[f"{label}_{metric}"] = metrics[metric]
                    if metric != "mean_wait":
                        totals[label][metric] += metrics[metric]
                wait_sums[label] += metrics["mean_wait"] * metrics["requests"]
            for metric in METRICS:
                daily[f"delta_{metric}"] = p3[metric] - off[metric]
            daily_rows.append(daily)
            pair_rows.append({"date": date, "off_samples": arms["off"]["samples"],
                              "p3_samples": arms["p3"]["samples"],
                              "off_tick_minutes": arms["off"]["tick_minutes"],
                              "p3_tick_minutes": arms["p3"]["tick_minutes"],
                              "off_requests": off["requests"], "p3_requests": p3["requests"],
                              "audit_passed": "true", "session_id": selection.get("session_id", ""),
                              "selection_sha256": hashlib.sha256(selection_bytes).hexdigest()})

        if not totals["off"]["requests"] or not totals["p3"]["requests"]:
            raise ValueError("pooled mean wait is undefined with zero requests")
        for label in ("off", "p3"):
            totals[label]["mean_wait"] = wait_sums[label] / totals[label]["requests"]
        better = (totals["p3"]["unpicked"] < totals["off"]["unpicked"] or
                  (totals["p3"]["unpicked"] == totals["off"]["unpicked"] and
                   wait_sums["p3"] * totals["off"]["requests"] < wait_sums["off"] * totals["p3"]["requests"]))
        if set(dates) != set(DATES):
            verdict = "pilot_only"
        elif nonworse_count == len(dates) and better:
            verdict = "service_improvement_supported"
        else:
            verdict = "service_improvement_not_supported"
        cells_data = _csv_bytes(CELL_COLUMNS, cell_rows)
        pooled = {"dates": dates[:], "verdict": verdict,
                  "cells_sha256": hashlib.sha256(cells_data).hexdigest(),
                  "off": totals["off"], "p3": totals["p3"],
                  "delta": {metric: totals["p3"][metric] - totals["off"][metric] for metric in METRICS},
                  "daily_nonworse_count": nonworse_count}
        outputs = {
            "cells.csv": cells_data,
            "daily.csv": _csv_bytes(DAILY_COLUMNS, daily_rows),
            "pair-validation.csv": _csv_bytes(PAIR_COLUMNS, pair_rows),
            "worsened-cells.csv": _csv_bytes(CELL_COLUMNS, [row for row in cell_rows if row["delta_deficit"] > 0]),
            "pooled.json": (_json(pooled) + "\n").encode("utf-8"),
        }

    # Verify the pre-validation snapshot before creating any output directory.
    for path, expected in audit_hashes.items():
        h = hashlib.sha256()
        try:
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(block)
        except OSError as exc:
            raise ValueError(f"audited file unavailable after metrics compute: {path}: {exc}") from exc
        actual = h.hexdigest()
        if actual != expected:
            raise ValueError(f"audited file changed after snapshot: {path}: expected {expected}, got {actual}")

    # Write pooled.json last as the commit marker.
    results_dir.mkdir(parents=True, exist_ok=False)
    for name, data in outputs.items():
        _replace(results_dir / name, data)
