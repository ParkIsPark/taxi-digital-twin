#!/usr/bin/env python3
"""Build the Loop 19 TLC/exogenous sample without modifying its inputs.

All timestamps are naive New York local time. The weather and traffic joins
are *conditional historical proxies*, not evidence of point-in-time feed
availability. Permit archive values are written only to a separate descriptive
sidecar, never to the learning table. See the generated manifest before using
any column in a backtest.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import os
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


START = datetime(2025, 1, 1)
END = datetime(2025, 1, 3)  # exclusive; the approved source overlap
STEP = timedelta(minutes=5)
HOUR = timedelta(hours=1)
NYC = ZoneInfo("America/New_York")
WEATHER_FIELDS = ("prev_day_prcp_mm", "prev_day_tmin_c", "prev_day_tmax_c")
TRAFFIC_FIELDS = ("mean_speed_mph", "observations")
EVENT_FIELDS = ("active_permits",)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_csv(path, required):
    data = path.read_bytes()
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    fields = reader.fieldnames
    if not fields or any(not f or f.strip() != f for f in fields):
        raise ValueError(f"{path}: missing or invalid CSV header")
    if len(set(fields)) != len(fields):
        raise ValueError(f"{path}: duplicate CSV column")
    missing = set(required) - set(fields)
    if missing:
        raise ValueError(f"{path}: missing columns: {sorted(missing)}")
    rows = []
    for line, row in enumerate(reader, 2):
        if None in row or any(v is None for v in row.values()):
            raise ValueError(f"{path}:{line}: wrong number of fields")
        rows.append(row)
    return fields, rows, digest(data)


def local_time(value, label, minutes):
    try:
        dt = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{label}: invalid timestamp {value!r}") from exc
    if dt.tzinfo is not None or dt.second or dt.microsecond or dt.minute % minutes:
        raise ValueError(f"{label}: timestamp must be naive NYC and aligned to {minutes} minutes: {value!r}")
    # A naive local clock cannot uniquely describe a DST gap or fold.
    a = dt.replace(tzinfo=NYC, fold=0)
    b = dt.replace(tzinfo=NYC, fold=1)
    if a.utcoffset() != b.utcoffset():
        raise ValueError(f"{label}: ambiguous or nonexistent NYC local time: {value!r}")
    return dt


def number(value, label, *, integer=False, minimum=None, strict_min=False):
    if value == "":
        return None
    if value.strip() != value:
        raise ValueError(f"{label}: whitespace in numeric value")
    try:
        x = float(value)
    except ValueError as exc:
        raise ValueError(f"{label}: invalid number {value!r}") from exc
    if not math.isfinite(x) or (integer and not x.is_integer()):
        raise ValueError(f"{label}: expected a finite {'integer' if integer else 'number'}")
    if minimum is not None and (x < minimum or (strict_min and x == minimum)):
        raise ValueError(f"{label}: value outside domain: {value!r}")
    return x


def hourly(path, fields, kind):
    _, rows, sha = read_csv(path, ("timestamp", *fields))
    index = {}
    for line, row in enumerate(rows, 2):
        label = f"{path}:{line}"
        timestamp = local_time(row["timestamp"], label, 60)
        if timestamp in index:
            raise ValueError(f"{label}: duplicate hourly timestamp")
        if row.get("zone", ""):
            raise ValueError(f"{label}: zoned input is not supported by this global proxy join")
        if kind == "weather":
            p = number(row[fields[0]], label + ":precipitation", minimum=0)
            lo = number(row[fields[1]], label + ":minimum temperature", minimum=-273.15)
            hi = number(row[fields[2]], label + ":maximum temperature", minimum=-273.15)
            if lo is not None and hi is not None and lo > hi:
                raise ValueError(f"{label}: minimum temperature exceeds maximum")
        elif kind == "traffic":
            speed = number(row[fields[0]], label + ":speed", minimum=0, strict_min=True)
            count = number(row[fields[1]], label + ":observations", integer=True, minimum=0)
            if speed is not None and count == 0:
                raise ValueError(f"{label}: speed has zero observations")
        else:
            number(row[fields[0]], label + ":permits", integer=True, minimum=0)
        index[timestamp] = row
    return index, sha


def stamp(dt):
    return dt.isoformat(timespec="minutes")


def csv_bytes(fields, rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def check_paths(inputs, outputs):
    resolved_inputs = [p.resolve() for p in inputs]
    resolved_outputs = [p.resolve() for p in outputs]
    if len(set(resolved_outputs)) != len(outputs):
        raise ValueError("output paths must be distinct")
    for out, resolved in zip(outputs, resolved_outputs):
        if resolved in resolved_inputs:
            raise ValueError(f"output would overwrite an input: {out}")
        if out.exists():
            for src in inputs:
                if os.path.samefile(out, src):
                    raise ValueError(f"output is hard-linked to an input: {out}")
    for i, out in enumerate(outputs):
        for other in outputs[:i]:
            if out.exists() and other.exists() and os.path.samefile(out, other):
                raise ValueError("output files are hard-linked to each other")


def build(args):
    obs_path, weather_path, traffic_path, events_path, output = (
        Path(args.observations), Path(args.weather), Path(args.traffic),
        Path(args.events), Path(args.output)
    )
    manifest_path = Path(str(output) + ".manifest.json")
    event_path = Path(str(output) + ".events-descriptive.csv")
    check_paths([obs_path, weather_path, traffic_path, events_path],
                [output, manifest_path, event_path])

    original_fields, observations, obs_sha = read_csv(
        obs_path, ("timestamp_nyc", "point_id", "request_count", "network_request_count")
    )
    weather, weather_sha = hourly(weather_path, WEATHER_FIELDS, "weather")
    traffic, traffic_sha = hourly(traffic_path, TRAFFIC_FIELDS, "traffic")
    events, events_sha = hourly(events_path, EVENT_FIELDS, "events")

    sample = {}
    points = set()
    for line, row in enumerate(observations, 2):
        label = f"{obs_path}:{line}"
        dt = local_time(row["timestamp_nyc"], label, 5)
        if not START <= dt < END:
            continue
        point = row["point_id"]
        if not point or point.strip() != point:
            raise ValueError(f"{label}: empty or malformed point_id")
        count = number(row["request_count"], label + ":request_count", integer=True, minimum=0)
        network = number(row["network_request_count"], label + ":network_request_count", integer=True, minimum=0)
        if count is None or network is None or network > count:
            raise ValueError(f"{label}: missing counts or network count exceeds requests")
        key = (dt, point)
        if key in sample:
            raise ValueError(f"{label}: duplicate timestamp_nyc/point_id")
        sample[key] = row
        points.add(point)
    times = [START + i * STEP for i in range(int((END - START) / STEP))]
    if len(points) != 9 or len(sample) != len(times) * 9:
        raise ValueError("approved window must contain 9 points and 5184 unique samples")
    if any((dt, point) not in sample for dt in times for point in points):
        raise ValueError("observation grid is incomplete")

    added = ["loop19_weather_source_hour", "loop19_weather_row_present"]
    for field in WEATHER_FIELDS:
        added.extend(("loop19_" + field, "loop19_" + field + "_present"))
    added.extend(("loop19_traffic_source_hour", "loop19_traffic_row_present"))
    for field in TRAFFIC_FIELDS:
        added.extend(("loop19_traffic_" + field, "loop19_traffic_" + field + "_present"))
    if set(original_fields) & set(added):
        raise ValueError("observation columns collide with Loop 19 output columns")

    coverage = Counter()
    output_rows = []
    for dt in times:
        hour = dt.replace(minute=0)
        # Delay the hourly NOAA key by a full day. Traffic keys identify the
        # measured hour; wait until it ends, then wait one additional hour.
        wkey, tkey = hour - timedelta(days=1), hour - 2 * HOUR
        w, t = weather.get(wkey), traffic.get(tkey)
        for point in sorted(points):
            row = dict(sample[(dt, point)])
            row["loop19_weather_source_hour"] = stamp(wkey) if w is not None else ""
            row["loop19_weather_row_present"] = int(w is not None)
            row["loop19_traffic_source_hour"] = stamp(tkey) if t is not None else ""
            row["loop19_traffic_row_present"] = int(t is not None)
            coverage["weather_rows"] += int(w is not None)
            coverage["traffic_rows"] += int(t is not None)
            for source, fields, prefix in ((w, WEATHER_FIELDS, "loop19_"),
                                           (t, TRAFFIC_FIELDS, "loop19_traffic_")):
                for field in fields:
                    name = prefix + field
                    value = source[field] if source is not None else ""
                    row[name] = value
                    row[name + "_present"] = int(value != "")
                    coverage[name] += int(value != "")
            output_rows.append(row)

    event_rows = []
    for i in range(int((END - START) / HOUR)):
        dt = START + i * HOUR
        source = events.get(dt)
        value = source["active_permits"] if source is not None else ""
        event_rows.append({"timestamp_nyc": stamp(dt), "archive_row_present": int(source is not None),
                           "active_permits_descriptive_only": value,
                           "active_permits_present": int(value != "")})
        coverage["event_archive_hours"] += int(source is not None)
        coverage["event_value_hours"] += int(value != "")

    table_data = csv_bytes(original_fields + added, output_rows)
    event_data = csv_bytes(["timestamp_nyc", "archive_row_present",
                            "active_permits_descriptive_only", "active_permits_present"], event_rows)
    manifest = {
        "schema": "loop19-exogenous-v1",
        "window": {"start_inclusive_nyc": stamp(START), "end_exclusive_nyc": stamp(END),
                   "interval_minutes": 5, "points": sorted(points), "rows": len(output_rows)},
        "inputs": {
            "observations": {"path": str(obs_path), "sha256": obs_sha,
                "source": "NYC TLC HVFHV January 2025 aggregated observed_features.csv; raw rows are not retained",
                "url": "https://d37ci6vzurychx.cloudfront.net/trip-data/fhvhv_tripdata_2025-01.parquet",
                "extraction": "See module2_preprocessing/MODULE2.md: calibrate_city_demand.py --fhv ... --yellow ... --weather ... --points ... --features ...; the supplied aggregate's original extraction and raw hash are not independently verified here."},
            "weather": {"path": str(weather_path), "sha256": weather_sha,
                "source": "NOAA Central Park daily summaries, transformed to previous-day hourly keys",
                "url": "https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&stations=USW00094728&startDate=2024-12-31&endDate=2025-01-01&dataTypes=PRCP,TMIN,TMAX&units=metric&format=csv",
                "extraction": "See module2_preprocessing/GPS_FEATURES.md: noaa_daily_to_features.py on noaa_example_raw.csv."},
            "traffic": {"path": str(traffic_path), "sha256": traffic_sha,
                "source": "NYC DOT Manhattan speed proxy, not traffic volume; supported sensors only",
                "url": "https://data.cityofnewyork.us/Transportation/DOT-Traffic-Speeds/i4gi-tjb9",
                "extraction": "See module2_preprocessing/GPS_FEATURES.md: fetch_nyc_example.ps1; positive speed and travel time records aggregated hourly."},
            "events": {"path": str(events_path), "sha256": events_sha,
                "source": "NYC historical permitted event archive, active distinct permits per hour",
                "url": "https://data.cityofnewyork.us/City-Government/NYC-Permitted-Event-Information-Historical/bkfu-528j/data",
                "extraction": "See module2_preprocessing/GPS_FEATURES.md: fetch_nyc_example.ps1. Archive publication and revision timestamps are unavailable."}
        },
        "units": {"prev_day_prcp_mm": "mm", "prev_day_tmin_c": "degrees Celsius",
                  "prev_day_tmax_c": "degrees Celsius", "mean_speed_mph": "miles/hour",
                  "observations": "sensor records", "active_permits": "distinct permits",
                  "request_count": "requests per point per five minutes"},
        "algorithm": {
            "observations": "Select the approved NYC Jan 1-2 window; require the full 5-minute by 9-point grid and preserve every original field verbatim. Counts are observed outcomes, not contemporaneous predictors.",
            "weather": "At issuance t use only the exact source key floor_hour(t)-24h. Its previous-day values therefore refer to the day before that source key. No as-of fill or backfill.",
            "traffic": "At issuance t use only the exact source key floor_hour(t)-2h, treating that key as measurement-hour start and imposing one extra hour after completion. No as-of fill or backfill.",
            "events": "Exact hourly archive lookup in the separate descriptive sidecar only; no permit values or presence indicators are added to the learning table.",
            "missing": "Missing rows and individual values remain blank; row and individual-value flags distinguish missing from observed zero.",
            "timezone": "Naive America/New_York; aligned keys; ambiguous and nonexistent local times rejected."
        },
        "learning_safety": {
            "verified_causal_external_features": [],
            "conditional_proxy_columns": ["loop19_" + f for f in WEATHER_FIELDS] + ["loop19_traffic_" + f for f in TRAFFIC_FIELDS],
            "conditions": "The lag rules are conservative assumptions, not verified publication timestamps. Historical source files may have been revised and are not point-in-time snapshots. Do not assume real-time availability or use these proxies in a causal backtest unless historical publication, latency, and revision evidence independently establishes availability at each issuance.",
            "original_columns": "Preserved for provenance, not automatically approved predictors. Original observed counts are outcomes and original weather or other context may leak; select inputs and lag outcomes explicitly.",
            "events": "The descriptive sidecar is not a model input. No event count or presence feature is usable for causal learning without independently verifiable point-in-time snapshots and publication times.",
            "evaluation": "Split chronologically and fit preprocessing on training data only; no accuracy or feed-availability claim follows from this join."
        },
        "coverage": {"sample_rows": len(output_rows), "event_window_hours": len(event_rows),
                     **{key: coverage[key] for key in ["weather_rows", "traffic_rows", "event_archive_hours", "event_value_hours"]},
                     **{key: coverage[key] for key in (["loop19_" + f for f in WEATHER_FIELDS] + ["loop19_traffic_" + f for f in TRAFFIC_FIELDS])}},
        "outputs": {"table": {"path": str(output), "sha256": digest(table_data)},
                    "descriptive_events": {"path": str(event_path), "sha256": digest(event_data)}},
        "reproduce": "python module2_preprocessing/join_loop19_exogenous.py --observations <observed_features.csv> --weather <noaa_example.csv> --traffic <nyc_traffic_example.csv> --events <nyc_events_example.csv> --output <output.csv>"
    }
    manifest_data = (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    for path, data in ((output, table_data), (event_path, event_data), (manifest_path, manifest_data)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("observations", "weather", "traffic", "events", "output"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        build(args)
    except (OSError, UnicodeError, ValueError, csv.Error) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
