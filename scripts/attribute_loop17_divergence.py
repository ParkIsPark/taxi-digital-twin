#!/usr/bin/env python3
"""Describe the first Loop 17 start divergence and matched subsequent calls.

This is a consumer of the independent parity/trace validation, not a substitute
for it.  In particular, parity.json must have the literal JSON boolean
"passed": true.  Results describe temporal association, not causal effects.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from loop15_matched_metrics import _arm, _json, _rows  # noqa: E402
from summarize_loop15_matched import validate_arm_evidence, validate_grid  # noqa: E402

REPO = SCRIPTS.parent
DATES = ("2025-02-08", "2025-02-12")
ARMS = ("E1", "candidate")
POINTS = tuple(f"{a}{b}" for a in "ABC" for b in "123")
TICKS = tuple(range(425, 1321, 5))
CUTOFF = Decimal(1350)
EVENT_KINDS = ("requested", "assigned", "picked_up", "dropped_off")
# Accept the spellings used by different exports, but never infer an absent
# scheduled time from the observed request time.
ALIASES = {
    "call_id": ("call_id",),
    "schedule": ("scheduled_minute", "scheduled_request_minute", "request_minute", "scheduled_time"),
    "origin": ("origin",),
    "destination": ("destination",),
    "passengers": ("passengers", "passenger_count"),
    "taxi": ("taxi", "taxi_id"),
    "event_minute": ("event_minute",),
}
TRACE_FIELDS = ("minute", "preset", "waiting", "minimum_shortage", "outcome",
                "points", "fleet", "attempts", "started_taxi", "started_origin",
                "started_destination")
POINT_FIELDS = ("point_id", "request_count", "idle_taxis", "inbound_taxis",
                "demand", "multiplier", "gap", "net_shortage", "rank")
FLEET_FIELDS = ("taxi", "location", "active_call", "reposition_destination", "x", "y", "z")
ATTEMPT_FIELDS = ("rank", "taxi", "origin", "destination", "outcome", "eta", "limit", "route_units")
CSV_COLUMNS = ("date", "call_id", "scheduled_minute", "origin", "destination", "passengers",
               "status", "E1_requested_minute", "candidate_requested_minute",
               "E1_assigned_minute", "candidate_assigned_minute", "E1_assigned_taxi", "candidate_assigned_taxi",
               "E1_picked_up_minute", "candidate_picked_up_minute", "E1_pickup_taxi", "candidate_pickup_taxi",
               "E1_dropped_off_minute", "candidate_dropped_off_minute", "E1_dropoff_taxi", "candidate_dropoff_taxi",
               "E1_wait_minutes", "candidate_wait_minutes", "delta_wait_minutes", "delta_sign",
               "E1_terminal_status", "candidate_terminal_status", "changed", "running_delta_minutes")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, where):
    require(not isinstance(value, bool) and value is not None, f"{where}: invalid number {value!r}")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{where}: invalid number {value!r}") from exc
    require(result.is_finite(), f"{where}: non-finite number")
    return result


def integer(value, where):
    result = number(value, where)
    require(result == result.to_integral_value(), f"{where}: non-integer")
    return int(result)


def field(row, name, where, *, blank=False):
    found = [(key, row[key]) for key in ALIASES[name] if key in row and row[key] not in (None, "")]
    if not found:
        require(blank, f"{where}: missing {name}")
        return ""
    require(all(str(value) == str(found[0][1]) for _, value in found),
            f"{where}: conflicting aliases for {name}")
    return str(found[0][1])


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream, parse_float=Decimal, parse_int=int,
                         parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f"invalid JSON constant {x}")),
                         object_pairs_hook=unique_object)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trace(path):
    result = []
    with path.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            where = f"{path}:{line_number}"
            require(bool(line.strip()), f"{where}: blank trace line")
            row = json.loads(line, parse_float=Decimal, parse_int=int,
                             parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f"invalid JSON constant {x}")),
                             object_pairs_hook=unique_object)
            require(isinstance(row, dict) and all(k in row for k in TRACE_FIELDS), f"{where}: missing trace fields")
            require(integer(row["minute"], where) in TICKS, f"{where}: unexpected tick")
            require(row["outcome"] in ("off", "waiting_queue", "no_start", "started"), f"{where}: invalid outcome")
            require(isinstance(row["points"], list) and len(row["points"]) == 9, f"{where}: expected nine points")
            for point in row["points"]:
                require(isinstance(point, dict) and all(k in point for k in POINT_FIELDS), f"{where}: incomplete point")
                for key in POINT_FIELDS[1:]:
                    number(point[key], f"{where} point {key}")
                require(integer(point["rank"], where) >= 0, f"{where}: negative rank")
            require({p["point_id"] for p in row["points"]} == set(POINTS), f"{where}: invalid point IDs")
            require(isinstance(row["fleet"], list) and isinstance(row["attempts"], list), f"{where}: invalid lists")
            for taxi in row["fleet"]:
                require(isinstance(taxi, dict) and all(k in taxi for k in FLEET_FIELDS), f"{where}: incomplete fleet")
                for key in ("x", "y", "z"):
                    number(taxi[key], f"{where} {key}")
            require(len({str(t["taxi"]) for t in row["fleet"]}) == len(row["fleet"]), f"{where}: duplicate taxi")
            ranks = []
            for attempt in row["attempts"]:
                require(isinstance(attempt, dict) and all(k in attempt for k in ATTEMPT_FIELDS), f"{where}: incomplete attempt")
                ranks.append(integer(attempt["rank"], where))
                for key in ("eta", "limit", "route_units"):
                    if attempt[key] not in ("", None):
                        number(attempt[key], f"{where} {key}")
            require(ranks == sorted(ranks), f"{where}: attempts not rank ordered")
            start = start_tuple(row)
            require((row["outcome"] == "started") == (start is not None), f"{where}: inconsistent start")
            number(row["waiting"], where)
            number(row["minimum_shortage"], where)
            result.append(row)
    require([integer(r["minute"], str(path)) for r in result] == list(TICKS), f"{path}: incomplete or unordered trace")
    return result


def start_tuple(row):
    values = tuple(row[k] for k in ("started_taxi", "started_origin", "started_destination"))
    present = [v not in (None, "") for v in values]
    require(all(present) or not any(present), "partially populated start tuple")
    return values if all(present) else None


def canonical_event(row):
    # Session IDs are the only ignored event field, matching the parity rule.
    return {k: v for k, v in row.items() if k != "session_id"}


def event_time(row, where):
    return number(field(row, "event_minute", where), where)


def calls_from_events(rows, where):
    calls = {}
    # Collect all rows first, so event CSV order does not affect the join.
    for row in rows:
        kind = row.get("event", "").strip()
        if kind not in EVENT_KINDS:
            continue
        call_id = field(row, "call_id", where)
        calls.setdefault(call_id, {}).setdefault(kind, []).append(row)
    for call_id, events in calls.items():
        require(len(events.get("requested", [])) == 1, f"{where}: expected one request for {call_id}")
        for kind in ("picked_up", "dropped_off"):
            require(len(events.get(kind, [])) <= 1, f"{where}: duplicate {kind} for {call_id}")
        request = events["requested"][0]
        schedule = number(field(request, "schedule", where), where)
        origin = field(request, "origin", where)
        destination = field(request, "destination", where)
        passengers = integer(field(request, "passengers", where), where)
        require(origin in POINTS and destination in POINTS and passengers > 0, f"{where}: invalid call identity")
        requested = event_time(request, where)
        require(schedule <= requested <= CUTOFF and schedule <= CUTOFF, f"{where}: invalid request time for {call_id}")
        ordered = {}
        for kind in EVENT_KINDS:
            entries = sorted(events.get(kind, []), key=lambda r: event_time(r, where))
            for entry in entries:
                t = event_time(entry, where)
                require(requested <= t <= CUTOFF, f"{where}: invalid {kind} time for {call_id}")
            ordered[kind] = entries
        require(not ordered["dropped_off"] or ordered["picked_up"], f"{where}: dropoff without pickup")
        if ordered["picked_up"] and ordered["dropped_off"]:
            require(event_time(ordered["picked_up"][0], where) <= event_time(ordered["dropped_off"][0], where),
                    f"{where}: dropoff before pickup")
        pickup = event_time(ordered["picked_up"][0], where) if ordered["picked_up"] else None
        calls[call_id] = {"identity": (call_id, schedule, origin, destination, passengers),
                          "events": ordered, "wait": (pickup if pickup is not None else CUTOFF) - schedule,
                          "pickup": pickup}
    return calls


def event_value(call, kind, name):
    events = call["events"][kind]
    if not events:
        return ""
    # Retain every assignment as evidence. The last assignment is the one in
    # the flat comparison; full assignment histories are in summary.json.
    row = events[-1]
    if name == "minute":
        return str(event_time(row, kind))
    return field(row, "taxi", kind, blank=True)


def event_signature(call):
    return tuple((kind, tuple((str(event_time(r, kind)), field(r, "taxi", kind, blank=True))
                              for r in call["events"][kind])) for kind in EVENT_KINDS)


def sign(value):
    return "positive" if value > 0 else "negative" if value < 0 else "zero"


def f3(value):
    # Arithmetic uses the exported three-decimal event times; no binary float.
    return format(value, ".3f")


def fleet_map(row):
    return {str(t["taxi"]): {k: (number(t[k], k) if k in ("x", "y", "z") else t[k])
                             for k in FLEET_FIELDS if k != "taxi"} for t in row["fleet"]}


def points_map(row):
    return {p["point_id"]: p for p in row["points"]}


def comparisons(a, b):
    ap, bp = points_map(a), points_map(b)
    supply_keys = ("request_count", "idle_taxis", "inbound_taxis")
    supply = {p: {k: {"E1": ap[p][k], "candidate": bp[p][k], "equal": ap[p][k] == bp[p][k]}
                  for k in supply_keys} for p in POINTS}
    equal_supply = all(item["equal"] for fields in supply.values() for item in fields.values())
    return {"fleet_equal": fleet_map(a) == fleet_map(b),
            "waiting_equal": a["waiting"] == b["waiting"],
            "input_supply_equal": equal_supply, "supply_by_point": supply,
            "minimum_shortage_equal": a["minimum_shortage"] == b["minimum_shortage"],
            "preset_equal": a["preset"] == b["preset"]}


def classify(a, b, comparison, same_tick_events_equal):
    """Conservative observations, not an assertion of a unique mechanism."""
    ap, bp = points_map(a), points_map(b)
    threshold = []
    changed = {key: [] for key in ("demand", "multiplier", "gap", "net_shortage", "rank")}
    for point in POINTS:
        x, y = ap[point], bp[point]
        for key in changed:
            if x[key] != y[key]:
                changed[key].append(point)
        for label, row, p, other in (("E1", a, x, y), ("candidate", b, y, x)):
            # The parity audit reconstructs ranks using the service's doubles.
            # Trace decimals can round across the cutoff; at a non-waiting tick,
            # rank zero is the audited evidence of threshold screening.
            if (number(row["waiting"], point) == 0 and integer(p["rank"], point) == 0 and
                    integer(other["rank"], point) > 0):
                threshold.append({"point_id": point, "screened_arm": label,
                                  "net_shortage": p["net_shortage"], "minimum_shortage": row["minimum_shortage"]})
    same_state = (same_tick_events_equal and
                  all(comparison[k] for k in ("fleet_equal", "waiting_equal", "input_supply_equal",
                                              "minimum_shortage_equal", "preset_equal")))
    starts = [start_tuple(a), start_tuple(b)]
    destinations = sorted({start[2] for start in starts if start is not None})
    chosen = {point: {label: {key: points[point][key] for key in ("rank", "demand", "multiplier")}
                      for label, points in (("E1", ap), ("candidate", bp))}
              for point in destinations}

    def accepted(row, start):
        return any(attempt["outcome"] == "started" and
                   (attempt["taxi"], attempt["origin"], attempt["destination"]) == start
                   for attempt in row["attempts"])

    threshold_crossing = False
    if same_state and sum(start is not None for start in starts) == 1:
        started_index = 0 if starts[0] is not None else 1
        screened_index = 1 - started_index
        started_row, screened_row = (a, b)[started_index], (a, b)[screened_index]
        start = starts[started_index]
        screened_label = ARMS[screened_index]
        threshold_crossing = (screened_row["outcome"] == "no_start" and
                              all(integer(p["rank"], p["point_id"]) == 0 for p in screened_row["points"]) and
                              any(t["point_id"] == start[2] and t["screened_arm"] == screened_label
                                  for t in threshold) and accepted(started_row, start))

    ranking_changed = False
    if same_state and all(start is not None for start in starts):
        left, right = starts
        if left[:2] == right[:2] and left[2] != right[2]:
            left_dest, right_dest = left[2], right[2]
            arl, arr = (integer(ap[p]["rank"], p) for p in (left_dest, right_dest))
            brl, brr = (integer(bp[p]["rank"], p) for p in (left_dest, right_dest))
            ranking_changed = (arl == 1 and brr == 1 and arr > arl and brl > brr and
                               accepted(a, left) and accepted(b, right))
    if threshold_crossing:
        label = "destination_threshold_crossing"
    elif ranking_changed:
        label = "destination_ranking_changed"
    else:
        label = "multiple_or_unresolved_gates"
    return {"classification": label, "common_pretransition_inputs": same_state,
            "threshold_screening": threshold, "changed_points_by_field": changed,
            "chosen_destinations_by_arm": chosen,
            "attempts_equal": a["attempts"] == b["attempts"],
            "note": "Common pretransition inputs require comparable measured prestate and equal same-tick event boundaries; differing boundary rows leave ordering and common state uncertain. Audited ranks reflect double-precision screening and ordering; displayed trace decimals may round across a cutoff or tie. Observed screening, rank, demand, multiplier and attempts are not a counterfactual causal test."}


def checked_arm(path):
    # The existing validators check the event/grid invariants, including the
    # full terminal dwell and reconciliation of sampled pending counts.
    validate_grid(path / "assignment_effects.csv", 3)
    validate_arm_evidence(path, 3)
    metrics = _arm(path)
    events = _rows(path / "events.csv")
    return {"trace": trace(path / "decision_trace.jsonl"), "events": events,
            "calls": calls_from_events(events, str(path / "events.csv")),
            "repositions": _rows(path / "reposition.csv"),
            "eta_trips": _rows(path / "eta_trips.csv"),
            "terminal": metrics["metrics"]}


def common_prior_events(left, right, minute, date):
    def prior(rows):
        result = [canonical_event(r) for r in rows if event_time(r, date) < minute]
        return sorted(result, key=lambda r: (event_time(r, date), json.dumps(r, sort_keys=True)))
    a, b = prior(left), prior(right)
    require(a == b, f"{date}: prior external events differ before first start divergence")
    return a


def same_tick_events(left, right, minute, date):
    def boundary(rows):
        result = []
        for row in rows:
            if event_time(row, date) == minute:
                compact = canonical_event(row)
                compact["event_minute"] = f3(event_time(row, date))
                result.append(compact)
        return sorted(result, key=lambda r: json.dumps(r, sort_keys=True))
    a, b = boundary(left), boundary(right)
    return {"equal": a == b, "E1": a, "candidate": b}


def selected_taxi_followup(arm, taxi, minute):
    if taxi in (None, ""):
        return []
    rows = []
    for row in arm["events"]:
        if row.get("event", "").strip() in EVENT_KINDS and field(row, "taxi", "event", blank=True) == str(taxi):
            t = event_time(row, "event")
            if t >= minute:
                rows.append(canonical_event(row))
    return sorted(rows, key=lambda r: (event_time(r, "event"), json.dumps(r, sort_keys=True)))


def analyze_day(date, arms):
    a, b = (arms[label] for label in ARMS)
    at, bt = a["trace"], b["trace"]
    require([r["minute"] for r in at] == [r["minute"] for r in bt], f"{date}: trace tick mismatch")
    prefix = []
    index = None
    for i, (x, y) in enumerate(zip(at, bt)):
        sx, sy = start_tuple(x), start_tuple(y)
        if sx != sy:
            index = i
            break
        if sx is not None:
            prefix.append({"minute": x["minute"], "start": list(sx)})
    require(index is not None, f"{date}: no actual start divergence in trace")
    x, y = at[index], bt[index]
    minute = number(x["minute"], date)
    prior_events = common_prior_events(a["events"], b["events"], minute, date)
    boundary_events = same_tick_events(a["events"], b["events"], minute, date)
    comparison = comparisons(x, y)
    require(a["calls"].keys() == b["calls"].keys(), f"{date}: call IDs differ")
    rows = []
    histories = {}
    first_changed = None
    first_changed_key = None
    for call_id in sorted(a["calls"]):
        ca, cb = a["calls"][call_id], b["calls"][call_id]
        require(ca["identity"] == cb["identity"], f"{date}: call identity differs for {call_id}")
        _, scheduled, origin, destination, passengers = ca["identity"]
        status = ("after_first" if scheduled >= minute or ca["pickup"] is None or cb["pickup"] is None
                  or ca["pickup"] >= minute or cb["pickup"] >= minute else "before_first")
        delta = cb["wait"] - ca["wait"]
        changed = event_signature(ca) != event_signature(cb) or delta != 0
        row = {"date": date, "call_id": call_id, "scheduled_minute": f3(scheduled),
               "origin": origin, "destination": destination, "passengers": passengers, "status": status,
               "E1_wait_minutes": f3(ca["wait"]), "candidate_wait_minutes": f3(cb["wait"]),
               "delta_wait_minutes": f3(delta), "delta_sign": sign(delta), "changed": str(changed).lower()}
        for label, call in (("E1", ca), ("candidate", cb)):
            for kind, col in (("requested", "requested"), ("assigned", "assigned"),
                              ("picked_up", "picked_up"), ("dropped_off", "dropped_off")):
                row[f"{label}_{col}_minute"] = event_value(call, kind, "minute")
            for kind, col in (("assigned", "assigned"), ("picked_up", "pickup"), ("dropped_off", "dropoff")):
                row[f"{label}_{col}_taxi"] = event_value(call, kind, "taxi")
            row[f"{label}_terminal_status"] = ("dropped_off" if call["events"]["dropped_off"] else
                                                "picked_up" if call["pickup"] is not None else "unpicked")
        rows.append(row)
        if (event_signature(ca)[1:3] != event_signature(cb)[1:3] and
                (first_changed_key is None or (scheduled, call_id) < first_changed_key)):
            first_changed_key = (scheduled, call_id)
            first_changed = row
        if changed:
            histories[call_id] = {label: {kind: [canonical_event(r) for r in call["events"][kind]]
                                          for kind in EVENT_KINDS}
                                  for label, call in (("E1", ca), ("candidate", cb))}
    rows.sort(key=lambda r: (-abs(Decimal(r["delta_wait_minutes"])), r["call_id"]))
    running = Decimal(0)
    for row in rows:
        running += Decimal(row["delta_wait_minutes"])
        row["running_delta_minutes"] = f3(running)
    totals = {label: sum((c["wait"] for c in arms[label]["calls"].values()), Decimal(0)) for label in ARMS}
    require(running == totals["candidate"] - totals["E1"], f"{date}: delta reconciliation failed")
    n = len(rows)
    require(n > 0, f"{date}: empty calls")
    involved_taxis = sorted({str(start[0]) for start in (start_tuple(x), start_tuple(y)) if start is not None})
    evidence = {}
    for label, arm, tick in (("E1", a, x), ("candidate", b, y)):
        selected = start_tuple(tick)
        evidence[label] = {"tick": tick, "selected_taxi_followup_through_1350":
                           selected_taxi_followup(arm, selected[0] if selected else None, minute),
                           "involved_taxis_followup_through_1350":
                           {taxi: selected_taxi_followup(arm, taxi, minute) for taxi in involved_taxis},
                           "reposition_rows_all_starts_and_arrivals": arm["repositions"],
                           "eta_trips_rows": arm["eta_trips"],
                           "terminal_assignment_effects_metrics": arm["terminal"]}
    previous = None if index == 0 else {label: arms[label]["trace"][index - 1] for label in ARMS}
    summary = {"date": date, "first_divergence_minute": minute,
               "common_start_prefix": prefix, "common_prior_external_events": prior_events,
               "same_tick_external_events": boundary_events,
               "previous_tick_context": previous, "pretransition_comparison": comparison,
               "classification": classify(x, y, comparison, boundary_events["equal"]), "arms": evidence,
               "first_changed_assignment_or_pickup_call": first_changed,
               "changed_call_event_histories": histories,
               "calls": n, "changed_calls": sum(r["changed"] == "true" for r in rows),
               "changed_wait_sign_counts": dict(Counter(r["delta_sign"] for r in rows if r["changed"] == "true")),
               "event_wait_totals": totals, "event_wait_delta": running,
               "event_wait_delta_sign": sign(running),
               "event_wait_means": {label: totals[label] / n for label in ARMS},
               "changed_rows_sorted_by_absolute_delta": [r for r in rows if r["changed"] == "true"]}
    return summary, rows


def publish(root, output):
    require(not output.exists(), f"output already exists: {output}")
    parity_path = root / "parity.json"
    require(parity_path.is_file(), f"missing independent parity gate: {parity_path}")
    parity = load_json(parity_path)
    require(isinstance(parity, dict) and parity.get("passed") is True,
            f"{parity_path}: independent parity gate must contain literal passed:true")
    cases = parity.get("cases")
    require(isinstance(cases, list) and len(cases) == len(ARMS) * len(DATES),
            f"{parity_path}: expected four parity cases")
    case_map = {}
    for case in cases:
        require(isinstance(case, dict) and case.get("arm") in ARMS and case.get("date") in DATES and
                case.get("passed") is True and isinstance(case.get("evidence"), dict),
                f"{parity_path}: invalid or failed parity case")
        key = (case["arm"], case["date"])
        require(key not in case_map, f"{parity_path}: duplicate parity case {key}")
        case_map[key] = case
    require(set(case_map) == {(arm, date) for arm in ARMS for date in DATES},
            f"{parity_path}: incomplete parity cases")
    proof_path = root / "build-proof.json"
    proof = load_json(proof_path)
    build = parity.get("build")
    require(isinstance(proof, dict) and isinstance(build, dict) and
            proof.get("source_hashes_verified") is True and build.get("source_hashes_verified") is True,
            f"{parity_path}: missing verified build proof")
    off_sha, on_sha = proof.get("off_assembly_sha256"), proof.get("on_assembly_sha256")
    require(isinstance(off_sha, str) and isinstance(on_sha, str) and len(off_sha) == 64 and
            all(c in "0123456789abcdefABCDEF" for c in off_sha) and off_sha.lower() == on_sha.lower() and
            build.get("assembly_sha256") == off_sha.lower(), f"{parity_path}: build assembly mismatch")
    paths = [parity_path, proof_path]
    for date in DATES:
        for arm in ARMS:
            folder = root / "on" / arm / date / "policy"
            # Include every CSV consulted by the reused validators, not just the
            # files directly used for attribution.
            require(folder.is_dir(), f"missing ON policy directory: {folder}")
            paths.extend(sorted(folder.glob("*.csv")))
            paths.append(folder / "decision_trace.jsonl")
    hashes = {path: digest(path) for path in paths}
    require(build.get("proof_sha256") == hashes[proof_path], f"{parity_path}: stale build proof")
    for (arm, date), case in case_map.items():
        folder = root / "on" / arm / date / "policy"
        evidence = case["evidence"]
        require(evidence.get("trace_sha256") == hashes[folder / "decision_trace.jsonl"] and
                evidence.get("events_sha256") == hashes[folder / "events.csv"],
                f"{parity_path}: stale trace or events for {arm} {date}")
        csv_hashes = {path.name: value for path, value in hashes.items()
                      if path.parent == folder and path.suffix == ".csv"}
        require(isinstance(evidence.get("on_csv_sha256"), dict) and
                evidence["on_csv_sha256"] == csv_hashes,
                f"{parity_path}: stale or incomplete ON CSV evidence for {arm} {date}")
    days, all_rows = [], []
    with localcontext() as context:
        context.prec = 100
        for date in DATES:
            arms = {label: checked_arm(root / "on" / label / date / "policy") for label in ARMS}
            day, rows = analyze_day(date, arms)
            days.append(day)
            all_rows.extend(rows)
        # One global running total in the output order (absolute change first).
        all_rows.sort(key=lambda r: (-abs(Decimal(r["delta_wait_minutes"])), r["date"], r["call_id"]))
        running = Decimal(0)
        for row in all_rows:
            running += Decimal(row["delta_wait_minutes"])
            row["running_delta_minutes"] = f3(running)
        pooled = {label: sum((day["event_wait_totals"][label] for day in days), Decimal(0)) for label in ARMS}
        count = sum(day["calls"] for day in days)
        require(running == pooled["candidate"] - pooled["E1"], "pooled wait reconciliation failed")
        # Preserve the exported terminal means, not a mean reconstructed from
        # rounded event timestamps. Weighted sums avoid early rounding.
        terminal_weighted = {label: sum((day["arms"][label]["terminal_assignment_effects_metrics"]["mean_wait"] * day["calls"]
                                         for day in days), Decimal(0)) for label in ARMS}
        summary = {"dates": list(DATES), "cutoff_minute": CUTOFF,
                   "parity_gate": {"path": str(parity_path), "sha256": hashes[parity_path], "passed": True},
                   "evidence_sha256": {str(path): value for path, value in hashes.items()},
                   "interpretation": "Temporal associations only. No unique causal effect or sum is attributed to the first relocation.",
                   "wait_definition": "Pickup minus scheduled request; unpicked uses terminal cutoff 1350. Decimal arithmetic on exported F3 times, candidate minus E1. Terminal assignment-effects means are retained separately at their exported precision.",
                   "status_definition": "after_first includes scheduled at/after divergence or still waiting at that tick in either arm, including pickup at the tick and terminal unpicked calls.",
                   "days": days,
                   "pooled": {"calls": count, "event_wait_totals": pooled,
                              "event_wait_means": {label: pooled[label] / count for label in ARMS},
                              "event_wait_delta": running, "event_wait_delta_sign": sign(running),
                              "terminal_mean_times_calls": terminal_weighted,
                              "terminal_weighted_means": {label: terminal_weighted[label] / count for label in ARMS}}}
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n", extrasaction="raise")
        writer.writeheader()
        writer.writerows(all_rows)
        csv_data = buffer.getvalue().encode("utf-8")
        summary_data = (_json(summary) + "\n").encode("utf-8")
    for path, expected in hashes.items():
        require(digest(path) == expected, f"evidence changed during analysis: {path}")
    output.mkdir(parents=True, exist_ok=False)
    # summary.json is the completion marker and is written last.
    with (output / "calls.csv").open("xb") as stream:
        stream.write(csv_data)
    with (output / "summary.json").open("xb") as stream:
        stream.write(summary_data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO / "output/sdlc/loop17")
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    output = args.output_dir.resolve() if args.output_dir else root / "attribution"
    try:
        publish(root, output)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, csv.Error) as exc:
        print(f"loop17 attribution: {exc}", file=sys.stderr)
        return 1
    print(f"loop17 attribution: wrote {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
