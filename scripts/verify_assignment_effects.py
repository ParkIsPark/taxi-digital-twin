#!/usr/bin/env python3
"""Check Module4 assignment-effect snapshots against a Unity experiment arm.

Usage: python scripts/verify_assignment_effects.py ARM [--fleet N]

Times in the raw logs are printed to three decimal places. At a sample
boundary, an event whose printed time could be the boundary may appear on
either side of the snapshot; events definitely before it must be included.
"""

import argparse
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys


POINTS = tuple(a + str(b) for a in "ABC" for b in range(1, 4))
SNAPSHOT_FIELDS = (
    "minute", "point_id", "idle", "started", "arrived", "busy",
    "relocating", "fleet", "requests", "unpicked", "picked",
    "mean_wait_minutes", "preset",
)
GLOBAL_FIELDS = ("busy", "relocating", "fleet", "requests", "unpicked", "picked", "mean_wait_minutes")
COUNT_FIELDS = ("idle", "started", "arrived", "busy", "relocating", "fleet", "requests", "unpicked", "picked")
HALF_F3 = Decimal("0.0005")
WAIT_TOLERANCE = Decimal("0.0025")


class VerificationError(Exception):
    pass


def fail(message):
    raise VerificationError(message)


def read_csv(path, required=()):
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames:
                fail(f"{path}: missing CSV header")
            fields = [field.strip() for field in reader.fieldnames]
            if any(not field for field in fields) or len(fields) != len(set(fields)):
                fail(f"{path}: empty or duplicate CSV header")
            reader.fieldnames = fields
            missing = set(required) - set(fields)
            if missing:
                fail(f"{path}: missing columns: {', '.join(sorted(missing))}")
            rows = []
            for line, row in enumerate(reader, 2):
                if None in row or any(value is None for value in row.values()):
                    fail(f"{path}:{line}: wrong number of columns")
                rows.append({key: value.strip() for key, value in row.items()})
            return fields, rows
    except (OSError, UnicodeError, csv.Error) as exc:
        fail(f"{path}: {exc}")


def column(fields, label, *names):
    for name in names:
        if name in fields:
            return name
    fail(f"missing {label} column (expected one of: {', '.join(names)})")


def number(value, where):
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError):
        fail(f"{where}: invalid number {value!r}")
    if not result.is_finite():
        fail(f"{where}: non-finite number {value!r}")
    return result


def integer(value, where):
    # Counts and snapshot minutes must actually be written as integers.
    if not value or not value.isascii() or not value.isdigit():
        fail(f"{where}: expected a non-negative integer, got {value!r}")
    return int(value)


def point(value, where):
    if value not in POINTS:
        fail(f"{where}: invalid point {value!r}")
    return value


def nonempty(value, where):
    if not value:
        fail(f"{where}: empty value")
    return value


def kind(value):
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def load_snapshots(path, expected_fleet):
    _, rows = read_csv(path, SNAPSHOT_FIELDS)
    groups = {}
    for line, row in enumerate(rows, 2):
        where = f"{path}:{line}"
        minute = integer(row["minute"], f"{where} minute")
        zone = point(row["point_id"], f"{where} point_id")
        if zone in groups.setdefault(minute, {}):
            fail(f"{where}: duplicate {zone} at minute {minute}")
        parsed = dict(row)
        for name in COUNT_FIELDS:
            parsed[name] = integer(row[name], f"{where} {name}")
        parsed["mean_wait_minutes"] = number(row["mean_wait_minutes"], f"{where} mean_wait_minutes")
        if parsed["mean_wait_minutes"] < 0:
            fail(f"{where}: negative mean wait")
        if row["preset"] not in {"0", "1", "2", "3"}:
            fail(f"{where}: unrecognized preset {row['preset']!r}")
        groups[minute][zone] = parsed
    ticks = sorted(groups)
    if len(ticks) < 2:
        fail(f"{path}: fewer than two sample groups")
    # A live audit may end at any complete sample in this contiguous prefix.
    if ticks != list(range(420, 420 + 5 * len(ticks), 5)):
        fail(f"{path}: samples must start at 420 and occur every five minutes without gaps")
    previous = None
    for minute in ticks:
        group = groups[minute]
        if set(group) != set(POINTS):
            fail(f"{path}: minute {minute} must contain each of A1..C3 exactly once")
        first = group[POINTS[0]]
        for zone in POINTS:
            row = group[zone]
            for field in GLOBAL_FIELDS + ("preset",):
                if row[field] != first[field]:
                    fail(f"minute {minute}: {field} differs between points")
            if row["arrived"] > row["started"]:
                fail(f"minute {minute}, {zone}: arrived exceeds started")
            if previous is not None:
                for field in ("started", "arrived"):
                    if row[field] < previous[zone][field]:
                        fail(f"minute {minute}, {zone}: {field} decreased")
        if first["fleet"] != expected_fleet:
            fail(f"minute {minute}: fleet {first['fleet']} != {expected_fleet}")
        if sum(group[zone]["idle"] for zone in POINTS) + first["busy"] + first["relocating"] != first["fleet"]:
            fail(f"minute {minute}: sum of idle + busy + relocating != fleet")
        if first["unpicked"] + first["picked"] != first["requests"]:
            fail(f"minute {minute}: unpicked + picked != requests")
        previous = group
    return ticks, groups


def load_policies(path):
    fields, rows = read_csv(path)
    minute_col = column(fields, "policy minute", "minute", "decision_minute", "time_minute", "time")
    point_col = next((name for name in ("point_id", "point", "zone", "zone_id", "origin") if name in fields), None)
    preset_col = column(fields, "policy preset", "policy_preset", "preset", "policy")
    policies = {}
    for line, row in enumerate(rows, 2):
        where = f"{path}:{line}"
        minute = number(row[minute_col], f"{where} minute")
        zone = point(row[point_col], f"{where} point") if point_col else None
        preset = row[preset_col]
        if preset not in {"0", "1", "2", "3"}:
            fail(f"{where}: policy preset must be an integer 0..3, got {preset!r}")
        preset = int(preset)
        key = (minute, zone)
        if key in policies:
            fail(f"{where}: duplicate policy for minute {minute}, {zone}")
        policies[key] = preset
    if not policies:
        fail(f"{path}: no policies")
    return policies


def load_reposition(path, policies):
    fields, rows = read_csv(path)
    event_col = column(fields, "reposition event", "event", "event_type", "type", "action")
    time_col = column(fields, "reposition event minute", "event_minute", "minute", "time_minute", "time_minutes", "time")
    decision_col = column(fields, "decision minute", "decision_minute", "decision_time", "decision_time_minute")
    taxi_col = column(fields, "taxi", "taxi", "taxi_id", "vehicle_id")
    origin_col = column(fields, "origin", "origin", "origin_point", "origin_id", "from_point", "from_zone")
    dest_col = column(fields, "destination", "destination", "destination_point", "destination_id", "to_point", "to_zone")
    starts, arrivals = {}, {}
    start_names = {"start", "started", "reposition_start", "reposition_started", "relocation_start", "relocation_started"}
    arrival_names = {"arrival", "arrive", "arrived", "reposition_arrival", "reposition_arrived", "relocation_arrival", "relocation_arrived"}
    for line, row in enumerate(rows, 2):
        where = f"{path}:{line}"
        event = kind(row[event_col])
        if event not in start_names | arrival_names:
            fail(f"{where}: unknown reposition event {row[event_col]!r}")
        time = number(row[time_col], f"{where} event minute")
        decision = number(row[decision_col], f"{where} decision minute")
        taxi = nonempty(row[taxi_col], f"{where} taxi")
        origin = point(row[origin_col], f"{where} origin")
        dest = point(row[dest_col], f"{where} destination")
        if time + HALF_F3 < decision:
            fail(f"{where}: event precedes its decision")
        key = (taxi, decision, origin, dest)
        target = starts if event in start_names else arrivals
        if key in target:
            fail(f"{where}: duplicate reposition {event} for {key}")
        target[key] = time
        if target is starts:
            policy = policies.get((decision, origin), policies.get((decision, None)))
            if policy is None:
                fail(f"{where}: no policy at decision minute {decision} for {origin}")
            if policy == 0 or (isinstance(policy, str) and (kind(policy) == "off" or policy == "0")):
                fail(f"{where}: reposition started under OFF policy")
    for key, time in arrivals.items():
        if key not in starts:
            fail(f"{path}: arrival without matching start: {key}")
        if time + Decimal("0.001") < starts[key]:
            fail(f"{path}: arrival precedes matching start: {key}")
    return starts, arrivals


def verify_presets(ticks, groups, policies):
    # There is no decision at the initial 420 snapshot. After closing time,
    # the last command remains applied rather than requiring new commands.
    for minute in ticks[1:]:
        decision = min(minute, 1320)
        for zone in POINTS:
            policy = policies.get((decision, zone), policies.get((decision, None)))
            if policy is None:
                fail(f"minute {minute}: missing policy command at {decision} for {zone}")
            actual = groups[minute][zone]["preset"]
            if actual != str(policy):
                fail(f"minute {minute}, {zone}: preset {actual} != policy {policy} at {decision}")


def verify_regions(path, ticks, groups, starts, arrivals):
    """Replay the known three-taxi scene independently of snapshot idle counts."""
    _, rows = read_csv(path, ("event", "event_minute", "taxi", "destination"))
    transitions = []
    # Separate kinds retain their original CSV order when timestamps coincide.
    for line, row in enumerate(rows, 2):
        event = kind(row["event"])
        if event not in {"assigned", "dropped_off"}:
            continue
        where = f"{path}:{line}"
        time = number(row["event_minute"], f"{where} event minute")
        taxi = nonempty(row["taxi"], f"{where} taxi")
        dest = point(row["destination"], f"{where} destination") if event == "dropped_off" else None
        transitions.append((time, 0 if event == "dropped_off" else 1, line, event, taxi, dest))
    for event, records, priority in (("arrived", arrivals, 0), ("started", starts, 1)):
        for order, ((taxi, decision, origin, dest), time) in enumerate(records.items()):
            transitions.append((time, priority, order, event, taxi, dest))
    # Unity processes arrivals/drop-offs before assignments/starts in a frame.
    # The event name is only a deterministic tie-break across distinct kinds;
    # order within each kind remains the original log order.
    transitions.sort(key=lambda item: (item[0], item[1], item[3], item[2]))
    taxis = {"Taxi 01": ("idle", "A1"), "Taxi 02": ("idle", "B2"), "Taxi 03": ("idle", "C3")}
    boundary_times = {time for time, _, _, event, _, _ in transitions if event != "started"}
    checked = skipped = index = 0
    for minute in ticks:
        tick = Decimal(minute)
        while index < len(transitions) and transitions[index][0] <= tick:
            time, _, _, event, taxi, dest = transitions[index]
            if taxi not in taxis:
                fail(f"{path}: unknown taxi {taxi!r} in {event} at {time}")
            if event == "assigned":
                taxis[taxi] = ("busy", None)
            elif event == "started":
                taxis[taxi] = ("moving", None)
            else:
                taxis[taxi] = ("idle", dest)
            index += 1
        # F3 can put a non-start transition on either side of a snapshot.
        # Still apply it for subsequent ticks, and run all other checks above.
        if tick in boundary_times:
            skipped += 1
            continue
        group = groups[minute]
        for zone in POINTS:
            expected = sum(state == ("idle", zone) for state in taxis.values())
            if group[zone]["idle"] != expected:
                fail(f"minute {minute}, {zone}: idle {group[zone]['idle']} != replay {expected}")
        for field, state in (("busy", "busy"), ("relocating", "moving")):
            expected = sum(value[0] == state for value in taxis.values())
            actual = group[POINTS[0]][field]
            if actual != expected:
                fail(f"minute {minute}: {field} {actual} != replay {expected}")
        checked += 1
    if checked < 2:
        fail(f"regional replay checked only {checked} unambiguous ticks; need at least 2")
    return checked, skipped


def bounds(times, minute):
    """Definite/possible cumulative counts for F3 event timestamps."""
    tick = Decimal(minute)
    return (sum(t < tick - HALF_F3 for t in times),
            sum(t <= tick + HALF_F3 for t in times))


def check_count(actual, times, minute, label):
    low, high = bounds(times, minute)
    if not low <= actual <= high:
        fail(f"minute {minute}: {label} is {actual}, raw log permits {low}..{high}")


def load_events(path):
    fields = ("event", "call_id", "request_minute", "event_minute", "origin", "destination", "passengers", "taxi", "day_type", "seed")
    _, rows = read_csv(path, fields)
    requested, picked = {}, {}
    request_names = {"request", "requested", "call", "call_requested", "request_created"}
    pickup_names = {"pickup", "pick_up", "picked", "picked_up", "call_picked", "call_picked_up"}
    for line, row in enumerate(rows, 2):
        where = f"{path}:{line}"
        event = kind(row["event"])
        if event not in request_names | pickup_names:
            # Other lifecycle events (e.g. drop-off) do not change waiting.
            continue
        call = nonempty(row["call_id"], f"{where} call_id")
        request_time = number(row["request_minute"], f"{where} request_minute")
        event_time = number(row["event_minute"], f"{where} event_minute")
        if event in request_names:
            if call in requested:
                fail(f"{where}: duplicate request for call {call}")
            if event_time + Decimal("0.001") < request_time:
                fail(f"{where}: request event precedes scheduled request")
            requested[call] = (request_time, event_time)
        else:
            if call in picked:
                fail(f"{where}: duplicate pickup for call {call}")
            if event_time + Decimal("0.001") < request_time:
                fail(f"{where}: pickup precedes request")
            picked[call] = (request_time, event_time)
    for call, (request_time, pickup_time) in picked.items():
        if call not in requested:
            fail(f"{path}: pickup without request for call {call}")
        scheduled_time, observed_time = requested[call]
        if abs(request_time - scheduled_time) > Decimal("0.001"):
            fail(f"{path}: inconsistent request minute for call {call}")
        if pickup_time + Decimal("0.001") < observed_time:
            fail(f"{path}: pickup precedes request event for call {call}")
    return requested, picked


def verify(ticks, groups, starts, arrivals, requested, picked):
    starts_by_zone = {zone: [] for zone in POINTS}
    arrivals_by_zone = {zone: [] for zone in POINTS}
    for (_, _, _, dest), time in starts.items():
        starts_by_zone[dest].append(time)
    for (_, _, _, dest), time in arrivals.items():
        arrivals_by_zone[dest].append(time)
    request_times = [event_time for _, event_time in requested.values()]
    pickup_times = [time for _, time in picked.values()]
    changes = 0
    previous = None
    for minute in ticks:
        group = groups[minute]
        for zone in POINTS:
            row = group[zone]
            check_count(row["started"], starts_by_zone[zone], minute, f"{zone} started")
            check_count(row["arrived"], arrivals_by_zone[zone], minute, f"{zone} arrived")
        row = group[POINTS[0]]
        if previous is not None and row["preset"] != previous[POINTS[0]]["preset"]:
            changes += 1
        check_count(row["requests"], request_times, minute, "requests")
        check_count(row["picked"], pickup_times, minute, "picked")
        tick = Decimal(minute)
        definite_waits, boundary_waits = [], []
        for call, (request_time, event_time) in requested.items():
            if event_time > tick + HALF_F3:
                continue
            end = min(tick, picked[call][1]) if call in picked else tick
            wait = max(Decimal(0), end - request_time)
            if event_time < tick - HALF_F3:
                definite_waits.append(wait)
            else:
                boundary_waits.append(wait)
        # The count determines how many boundary requests were in the snapshot,
        # but not which ones. A late-observed request may already have waited.
        boundary_count = row["requests"] - len(definite_waits)
        boundary_waits.sort()
        base_wait = sum(definite_waits, Decimal(0))
        low_wait = base_wait + sum(boundary_waits[:boundary_count], Decimal(0))
        high_wait = base_wait + sum(boundary_waits[len(boundary_waits) - boundary_count:], Decimal(0)) if boundary_count else base_wait
        if row["requests"]:
            low_wait /= row["requests"]
            high_wait /= row["requests"]
        if not low_wait - WAIT_TOLERANCE <= row["mean_wait_minutes"] <= high_wait + WAIT_TOLERANCE:
            fail(f"minute {minute}: mean wait {row['mean_wait_minutes']} disagrees with events ({low_wait:.6f}..{high_wait:.6f})")
        previous = group
    last = groups[ticks[-1]]
    return sum(last[z]["started"] for z in POINTS), sum(last[z]["arrived"] for z in POINTS), changes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", type=Path, help="experiment arm directory")
    parser.add_argument("--fleet", type=int, default=3, help="expected fleet size (default: 3)")
    args = parser.parse_args(argv)
    if args.fleet < 0:
        parser.error("--fleet must be non-negative")
    try:
        ticks, groups = load_snapshots(args.arm / "assignment_effects.csv", args.fleet)
        policies = load_policies(args.arm / "policies.csv")
        starts, arrivals = load_reposition(args.arm / "reposition.csv", policies)
        requested, picked = load_events(args.arm / "events.csv")
        start_count, arrival_count, changes = verify(ticks, groups, starts, arrivals, requested, picked)
        verify_presets(ticks, groups, policies)
        if args.fleet == 3:
            checked, skipped = verify_regions(args.arm / "events.csv", ticks, groups, starts, arrivals)
            regional_evidence = f"regional_replay_ticks={checked} regional_boundary_skips={skipped}"
        else:
            regional_evidence = "regional_replay=not_checked (non-default fleet: conservation only)"
    except VerificationError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"PASS: ticks={len(ticks)} end_minute={ticks[-1]} starts={start_count} arrivals={arrival_count} changed_presets={changes} applied_presets=checked {regional_evidence}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
