#!/usr/bin/env python3
"""Calculate illustrative incentives from Module 3 forecasts and supply snapshots."""

import argparse
import csv
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from pathlib import Path
import re


POINTS = {f"{letter}{number}" for letter in "ABC" for number in range(1, 4)}
HORIZONS = frozenset(range(5, 31, 5))
PREDICTION_COLUMNS = {
    "point_id", "forecast_at", "target_time", "horizon_minutes", "predicted_calls"
}
SUPPLY_COLUMNS = {"point_id", "decision_at", "idle_taxis"}
OUTPUT_COLUMNS = (
    "point_id", "decision_at", "predicted_demand_30m", "idle_taxis", "gap", "multiplier"
)
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
INTEGER = re.compile(r"[0-9]+\Z")
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:[.,]([0-9]+))?)?\Z"
)


def decimal_number(text, label):
    text = text.strip()
    if not NUMBER.fullmatch(text):
        raise ValueError(f"{label} must be a finite number: {text!r}")
    value = Decimal(text)
    if not value.is_finite():
        raise ValueError(f"{label} must be a finite number: {text!r}")
    return value


def nonnegative_integer(text, label):
    text = text.strip()
    if not INTEGER.fullmatch(text):
        raise ValueError(f"{label} must be a nonnegative integer: {text!r}")
    return int(text)


def point_id(text, label):
    if text not in POINTS:
        raise ValueError(f"{label} must be a point from A1 through C3: {text!r}")
    return text


def timestamp(text, label):
    match = TIMESTAMP.fullmatch(text)
    if not match or (match.group(1) and any(c != "0" for c in match.group(1))):
        raise ValueError(f"{label} must be a naive ISO timestamp on a 5-minute boundary: {text!r}")
    try:
        value = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"invalid {label}: {text!r}") from exc
    if value.tzinfo is not None or value.minute % 5 or value.second or value.microsecond:
        raise ValueError(f"{label} must be a naive ISO timestamp on a 5-minute boundary: {text!r}")
    return value


def rows(path, required):
    """Yield well-formed CSV rows, including their physical line numbers."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        try:
            header = next(reader)
        except StopIteration:
            raise ValueError(f"{path}: empty input") from None
        if len(set(header)) != len(header):
            raise ValueError(f"{path}: duplicate columns")
        missing = required - set(header)
        if missing:
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        count = 0
        for fields in reader:
            if len(fields) != len(header):
                raise ValueError(f"{path}:{reader.line_num}: incorrect number of fields")
            count += 1
            yield reader.line_num, dict(zip(header, fields))
        if not count:
            raise ValueError(f"{path}: empty input (no data rows)")


def load_supply(path):
    supply = {}
    for line, row in rows(path, SUPPLY_COLUMNS):
        label = f"{path}:{line}"
        point = point_id(row["point_id"], f"{label} point_id")
        decision = timestamp(row["decision_at"], f"{label} decision_at")
        idle = nonnegative_integer(row["idle_taxis"], f"{label} idle_taxis")
        key = (point, decision)
        if key in supply:
            raise ValueError(f"{label}: duplicate supply key {point} {decision.isoformat()}")
        supply[key] = idle
    return supply


def load_predictions(path, supply):
    groups = {key: {} for key in supply}
    for line, row in rows(path, PREDICTION_COLUMNS):
        label = f"{path}:{line}"
        point = point_id(row["point_id"], f"{label} point_id")
        decision = timestamp(row["forecast_at"], f"{label} forecast_at")
        key = (point, decision)
        if key not in groups:
            continue
        horizon = nonnegative_integer(row["horizon_minutes"], f"{label} horizon_minutes")
        if horizon not in HORIZONS:
            raise ValueError(f"{label}: invalid horizon_minutes {horizon}")
        if horizon in groups[key]:
            raise ValueError(f"{label}: duplicate horizon {horizon} for {point} {decision.isoformat()}")
        target = timestamp(row["target_time"], f"{label} target_time")
        try:
            expected = decision + timedelta(minutes=horizon - 5)
        except OverflowError as exc:
            raise ValueError(f"{label}: target window exceeds the supported datetime range") from exc
        if target != expected:
            raise ValueError(f"{label}: target_time does not match forecast_at and horizon {horizon}")
        demand = decimal_number(row["predicted_calls"], f"{label} predicted_calls")
        if demand < 0:
            raise ValueError(f"{label}: predicted_calls must be nonnegative")
        groups[key][horizon] = demand
    for (point, decision), group in groups.items():
        missing = HORIZONS - group.keys()
        if missing:
            horizons = ", ".join(map(str, sorted(missing)))
            raise ValueError(f"missing prediction horizons {horizons} for {point} {decision.isoformat()}")
    return groups


def decimal_text(value):
    if value.is_zero():
        return "0"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def calculate(supply, predictions, step, cap):
    result = []
    with localcontext() as context:
        context.prec = 40
        for point, decision in sorted(supply, key=lambda key: (key[1], key[0])):
            key = (point, decision)
            total = sum((predictions[key][horizon] for horizon in sorted(HORIZONS)), Decimal(0))
            gap = max(Decimal(0), total - Decimal(supply[key]))
            multiplier = min(cap, Decimal(1) + step * gap)
            result.append((point, decision.isoformat(timespec="seconds"), decimal_text(total),
                           str(supply[key]), decimal_text(gap), decimal_text(multiplier)))
    return result


def check_output_path(output, inputs):
    for input_path in inputs:
        if output.resolve() == input_path.resolve():
            raise ValueError(f"output aliases input {input_path}")
        if output.exists() and input_path.exists() and output.samefile(input_path):
            raise ValueError(f"output aliases input {input_path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--supply", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--step", default="0.1")
    parser.add_argument("--cap", default="1.5")
    args = parser.parse_args(argv)
    try:
        step = decimal_number(args.step, "step")
        cap = decimal_number(args.cap, "cap")
        if step < 0:
            raise ValueError("step must be nonnegative")
        if cap < 1:
            raise ValueError("cap must be at least 1")
        check_output_path(args.output, (args.predictions, args.supply))
        supply = load_supply(args.supply)
        predictions = load_predictions(args.predictions, supply)
        result = calculate(supply, predictions, step, cap)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(OUTPUT_COLUMNS)
            writer.writerows(result)
    except (OSError, UnicodeError, csv.Error, ValueError, ArithmeticError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
