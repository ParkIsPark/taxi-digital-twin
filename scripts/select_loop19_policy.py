#!/usr/bin/env python3
"""Freeze a validation-only Loop 19 policy choice; never evaluate the holdout.

The protocol is an input, not something this program creates.  Its operational
section must declare the frozen dates, candidates, objective, guard, and
baseline-versus-finalist evaluation.  Unsupported declarations fail closed.
The lock is installed without overwriting an existing file.
"""

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path


VALIDATION_DATES = tuple(f"2025-02-{day:02d}" for day in range(1, 8))
HOLDOUT_DATES = ("2025-02-15", "2025-02-16")
ARMS = ("OFF", "P3/30", "Loop11/30", "P3/15")
ACTIVE = ARMS[1:]
HEADER = (
    "date,day_type,arm,requested_calls,picked_up_calls,pickup_share,"
    "unpicked_calls,completed_trips,wait_median_minutes,wait_p90_minutes,"
    "reposition_departures,reposition_arrivals,pickup_approach_units,"
    "reposition_units,nonrevenue_units,all_calls_wait_total_minutes,"
    "all_calls_wait_mean_minutes,reposition_cutoff,service_ok,distance_ok,"
    "daily_gate,unpicked_calls_vs_off,all_calls_wait_mean_minutes_vs_off,"
    "nonrevenue_units_vs_off,unpicked_calls_vs_p3_30,"
    "all_calls_wait_mean_minutes_vs_p3_30,nonrevenue_units_vs_p3_30,"
    "unpicked_calls_vs_loop11_30,all_calls_wait_mean_minutes_vs_loop11_30,"
    "nonrevenue_units_vs_loop11_30"
).split(",")
COUNTS = {
    "requested_calls", "picked_up_calls", "unpicked_calls", "completed_trips",
    "reposition_departures", "reposition_arrivals", "reposition_cutoff",
}
NONNEGATIVE = COUNTS | {
    "pickup_share", "wait_median_minutes", "wait_p90_minutes",
    "pickup_approach_units", "reposition_units", "nonrevenue_units",
    "all_calls_wait_total_minutes", "all_calls_wait_mean_minutes",
}
DELTAS = set(HEADER[21:])
GATES = {"service_ok", "distance_ok", "daily_gate"}


class ValidationError(ValueError):
    pass


def fail(message):
    raise ValidationError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    fail(f"non-finite JSON number: {value}")


def validate_protocol(raw):
    try:
        protocol = json.loads(raw.decode("utf-8"), parse_float=Decimal,
                              parse_constant=reject_constant, object_pairs_hook=unique_object)
    except (UnicodeError, json.JSONDecodeError) as exc:
        fail(f"invalid protocol JSON: {exc}")

    def object_at(parent, key):
        if not isinstance(parent, dict) or not isinstance(parent.get(key), dict):
            fail(f"protocol {key} must be an object")
        return parent[key]

    def require(obj, key, expected):
        value = obj.get(key)
        if type(value) is not type(expected) or value != expected:
            fail(f"unsupported protocol {key}")

    def require_number(obj, key, expected):
        value = obj.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or value != expected:
            fail(f"unsupported protocol {key}")

    if not isinstance(protocol, dict):
        fail("protocol must be an object")
    require(protocol, "protocol", "loop19-v1")
    require(protocol, "registration", "registered_before_scoring")
    require(protocol, "contains_outcomes", False)
    operational = object_at(protocol, "operational")
    calibration = object_at(operational, "calibration")
    evaluation = object_at(operational, "evaluation")

    require(calibration, "source", "docs/results/loop12_daily.csv")
    require(calibration, "dates", list(VALIDATION_DATES))
    require(calibration, "active_candidates", list(ACTIVE))
    require(calibration, "comparison", "OFF")
    guard = object_at(calibration, "cost_guard")
    require(guard, "metric", "pooled_nonrevenue_units")
    require(guard, "rule", "candidate <= 1.40 * OFF")
    require_number(guard, "multiplier", Decimal("1.40"))
    ranking = object_at(calibration, "ranking")
    require(ranking, "scope", "feasible active candidates only")
    require(ranking, "order", "lexicographic ascending")
    require(ranking, "keys", ["unpicked", "wait_total_over_calls", "distance", "name"])
    require(calibration, "zero_feasible_rule", "if zero active candidates are feasible, stop the operational trial; no finalist, no evaluation")
    require(calibration, "finalist_rule", "otherwise lock the top-ranked feasible active candidate as the single finalist before any evaluation run")

    require(evaluation, "dates", list(HOLDOUT_DATES))
    require(evaluation, "untouched", True)
    require(evaluation, "seed", 1907)
    require_number(evaluation, "fraction", Decimal("0.002"))
    require(evaluation, "fleet", 3)
    require_number(evaluation, "scale", Decimal("0.23251647577353432"))
    require(evaluation, "cutoff", 1350)
    require(evaluation, "predictions", "frozen E1")
    require(evaluation, "pairing", "same frozen E1 predictions and same calls for baseline (OFF) and active finalist on each date")
    require(evaluation, "arms", ["baseline", "active"])
    acceptance = object_at(evaluation, "acceptance")
    require(acceptance, "per_day", "on both days active is non-worse than baseline, lexicographically by unpicked then elapsed wait")
    require(acceptance, "pooled", "pooled over both days active is strictly better than baseline by unpicked then elapsed wait")
    require(acceptance, "cost_guard", "pooled nonrevenue units of active <= 1.40 * baseline")
    require(acceptance, "decision", "accept active only if all three conditions hold; otherwise report as criterion not met")
    require(evaluation, "no_retuning", True)
    return protocol


def number(text, label, nonnegative=False, integer=False):
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        fail(f"invalid number in {label}")
    if not value.is_finite() or (nonnegative and value < 0):
        fail(f"non-finite or negative number in {label}")
    if integer and value != value.to_integral_value():
        fail(f"non-integer count in {label}")
    return Fraction(value)


def load_validation(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        fail(f"invalid input encoding: {exc}")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader)
        if header != HEADER:
            fail("input CSV header does not match the exact Loop 12 schema")
        rows = {}
        for values in reader:
            # Do not parse or use outcomes on any non-validation date, including holdout.
            if not values or values[0] not in VALIDATION_DATES:
                continue
            if len(values) != len(HEADER):
                fail(f"incorrect column count on validation CSV line {reader.line_num}")
            row = dict(zip(HEADER, values))
            date, arm = row["date"], row["arm"]
            if arm not in ARMS:
                fail(f"unexpected validation arm {arm!r} on {date}")
            key = (date, arm)
            if key in rows:
                fail(f"duplicate validation cohort {date} {arm}")
            if row["day_type"] not in ("weekday", "weekend"):
                fail(f"invalid day type on {date}")
            parsed = {}
            for col in NONNEGATIVE:
                parsed[col] = number(row[col], f"{date} {arm} {col}", True, col in COUNTS)
            for col in DELTAS:
                number(row[col], f"{date} {arm} {col}")
            for col in GATES:
                if row[col] not in ("True", "False", "NA"):
                    fail(f"invalid {col} on {date} {arm}")
            if parsed["picked_up_calls"] + parsed["unpicked_calls"] != parsed["requested_calls"]:
                fail(f"call counts do not sum on {date} {arm}")
            if parsed["completed_trips"] > parsed["picked_up_calls"]:
                fail(f"completed trips exceed pickups on {date} {arm}")
            if parsed["pickup_share"] > 1:
                fail(f"pickup share exceeds one on {date} {arm}")
            parsed["day_type"] = row["day_type"]
            rows[key] = parsed
    except (csv.Error, StopIteration) as exc:
        fail(f"invalid input CSV: {exc}")
    for date in VALIDATION_DATES:
        if any((date, arm) not in rows for arm in ARMS):
            fail(f"missing validation cohort on {date}")
        expected_calls = rows[(date, "OFF")]["requested_calls"]
        expected_day_type = rows[(date, "OFF")]["day_type"]
        for arm in ARMS:
            row = rows[(date, arm)]
            if row["requested_calls"] != expected_calls or row["day_type"] != expected_day_type:
                fail(f"unmatched cohorts on {date}")
    return rows


def exact(value):
    """Represent exact quantities in JSON without floating-point rounding."""
    value = Fraction(value)
    return {"numerator": str(value.numerator), "denominator": str(value.denominator)}


def make_lock(protocol_raw, input_raw, rows):
    totals = {}
    for arm in ARMS:
        totals[arm] = {col: sum((rows[(date, arm)][col] for date in VALIDATION_DATES), Fraction(0))
                       for col in ("requested_calls", "picked_up_calls", "unpicked_calls", "completed_trips", "all_calls_wait_total_minutes", "nonrevenue_units")}
        if totals[arm]["requested_calls"] <= 0:
            fail("pooled requested calls must be positive")
    off = totals["OFF"]
    ceiling = off["nonrevenue_units"] * Fraction(14, 10)
    feasible = {arm: totals[arm]["nonrevenue_units"] <= ceiling for arm in ARMS}
    def objective(arm):
        t = totals[arm]
        return (t["unpicked_calls"], t["all_calls_wait_total_minutes"] / t["requested_calls"], t["nonrevenue_units"], arm)
    eligible = [arm for arm in ACTIVE if feasible[arm]]
    if not eligible:
        fail("no feasible active challenger; cannot freeze the declared holdout")
    selected = min(eligible, key=objective)
    # The final arm-name term breaks ties between active arms, but does not
    # constitute a substantive improvement over OFF for production.
    improved = objective(selected)[:3] < objective("OFF")[:3]
    recommendation = selected if improved else "OFF"
    metrics = {}
    for arm in ARMS:
        t = totals[arm]
        metrics[arm] = {
            "requested_calls": int(t["requested_calls"]),
            "picked_up_calls": int(t["picked_up_calls"]),
            "unpicked_calls": int(t["unpicked_calls"]),
            "completed_trips": int(t["completed_trips"]),
            "all_calls_wait_total_minutes": exact(t["all_calls_wait_total_minutes"]),
            "weighted_all_calls_wait_mean_minutes": exact(t["all_calls_wait_total_minutes"] / t["requested_calls"]),
            "nonrevenue_units": exact(t["nonrevenue_units"]),
            "cost_guard_limit_units": exact(ceiling),
            "cost_guard_feasible": feasible[arm],
        }
    lock = {
        "schema": "loop19-policy-lock-v1",
        "protocol_sha256": hashlib.sha256(protocol_raw).hexdigest(),
        "input_sha256": hashlib.sha256(input_raw).hexdigest(),
        "validation_dates": list(VALIDATION_DATES),
        "candidate_arms": list(ARMS),
        "objective": ["pooled_unpicked_calls", "pooled_all_calls_wait_total_minutes_per_requested_call", "pooled_nonrevenue_units", "arm_name"],
        "cost_guard": {"metric": "pooled_nonrevenue_units", "operator": "<=", "multiplier": "1.40", "reference_arm": "OFF", "limit_units": exact(ceiling)},
        "candidate_metrics": metrics,
        "selected_active_challenger": selected,
        "production_recommendation": recommendation,
        "challenger_improves_over_off": improved,
        "holdout": {
            "date_ids": list(HOLDOUT_DATES),
            "comparator_roles": {"baseline": "OFF", "selected_active_challenger": selected},
            "actual_arm_ids": ["OFF", selected],
            "outcomes_used": False,
        },
    }
    lock["sha256"] = hashlib.sha256(canonical(lock)).hexdigest()
    return lock


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def install_lock(path, data):
    """Create an immutable-by-convention lock, never replacing one."""
    path = Path(path)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    path.chmod(0o444)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", required=True, help="frozen preregistration JSON")
    parser.add_argument("--input", required=True, help="Loop 12 daily CSV")
    parser.add_argument("--lock", required=True, help="new lock JSON path (never overwritten)")
    args = parser.parse_args(argv)
    try:
        protocol_raw = Path(args.protocol).read_bytes()
        # Validate the protocol before reading, selecting, or reporting outcomes.
        validate_protocol(protocol_raw)
        input_raw = Path(args.input).read_bytes()
        rows = load_validation(input_raw)
        lock = make_lock(protocol_raw, input_raw, rows)
        install_lock(args.lock, canonical(lock) + b"\n")
    except (OSError, ValidationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
