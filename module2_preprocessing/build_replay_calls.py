"""Build a sampled replay of actual internal NYC TLC HVFHV requests.

The three projected TLC fields contain no passenger identifiers. TLC request
 timestamps are interpreted as naive New York wall times, not UTC. The same
raw file, date, mapping, seed, and sampling fraction produce the same replay.
"""

import argparse
import csv
from datetime import date
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

if __package__:
    from .build_transformer_demand import DEFAULT_POINTS, load_points
else:
    from build_transformer_demand import DEFAULT_POINTS, load_points


COLUMNS = ["request_datetime", "PULocationID", "DOLocationID"]
OUTPUT_COLUMNS = ["call_id", "request_minute", "origin", "destination", "passengers"]


def parse_date(value):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() != value:
            raise ValueError
        return result
    except ValueError as exc:
        raise argparse.ArgumentTypeError("date must be in YYYY-MM-DD format") from exc


def parse_fraction(value):
    try:
        result = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("sample fraction must be a number in [0, 1]") from exc
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise argparse.ArgumentTypeError("sample fraction must be a number in [0, 1]")
    return result


def parse_seed(value):
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("seed must be a nonnegative integer") from exc
    if result < 0:
        raise argparse.ArgumentTypeError("seed must be a nonnegative integer")
    return result


def collect_eligible(raw, sim_date, zones):
    """Read only matching request time and zone columns from the parquet file."""
    dataset = ds.dataset(str(raw), format="parquet")
    missing = set(COLUMNS) - set(dataset.schema.names)
    if missing:
        raise ValueError(f"{raw}: missing columns {sorted(missing)}")
    timestamp_type = dataset.schema.field("request_datetime").type
    if not pa.types.is_timestamp(timestamp_type) or timestamp_type.tz is not None:
        raise ValueError(f"{raw}: expected a naive NYC timestamp, got {timestamp_type}")

    midnight = pd.Timestamp(sim_date)
    start = midnight + pd.Timedelta(hours=7)
    end = midnight + pd.Timedelta(hours=22)
    time = ds.field("request_datetime")
    eligible = (
        (time >= pa.scalar(start.to_pydatetime(), type=timestamp_type))
        & (time < pa.scalar(end.to_pydatetime(), type=timestamp_type))
        & ds.field("PULocationID").isin(zones)
        & ds.field("DOLocationID").isin(zones)
    )
    scanner = dataset.scanner(columns=COLUMNS, filter=eligible, batch_size=131072)
    batches = [batch.to_pandas() for batch in scanner.to_batches() if batch.num_rows]
    if not batches:
        return pd.DataFrame(columns=COLUMNS), start, end
    trips = pd.concat(batches, ignore_index=True)
    # Equal keys represent indistinguishable output calls; stable ordering also
    # makes the random draws independent of the input order for distinct keys.
    trips = trips.sort_values(COLUMNS, kind="stable", ignore_index=True)
    return trips, start, end


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def same_path(left, right):
    if left.resolve() == right.resolve():
        return True
    return left.exists() and right.exists() and left.samefile(right)


def utc_iso(local_time):
    return local_time.tz_localize("America/New_York").tz_convert("UTC").isoformat()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True, help="Monthly TLC parquet file")
    parser.add_argument("--output", type=Path, required=True, help="Replay calls CSV")
    parser.add_argument("--sim-date", type=parse_date, default=date(2025, 1, 27))
    parser.add_argument("--seed", type=parse_seed, default=1907)
    parser.add_argument("--sample-fraction", type=parse_fraction, default=0.002)
    args = parser.parse_args()

    manifest_path = args.output.with_suffix(".json")
    if not args.raw.is_file():
        raise FileNotFoundError(args.raw)
    for destination in (args.output, manifest_path):
        if any(same_path(destination, source) for source in (args.raw, DEFAULT_POINTS)):
            raise ValueError("Output and manifest must not overwrite inputs")
    if same_path(args.output, manifest_path):
        raise ValueError("Output and manifest must be distinct")

    points = load_points(DEFAULT_POINTS)
    zone_to_point = dict(zip(points.tlc_zone_id.tolist(), points.point_id.tolist()))
    trips, start, end = collect_eligible(args.raw, args.sim_date, list(zone_to_point))
    before_count = len(trips)
    rng = np.random.default_rng(args.seed)
    trips = trips.loc[rng.random(before_count) < args.sample_fraction].reset_index(drop=True)
    after_count = len(trips)

    # Integer rounding to thousandths of a minute avoids float formatting drift.
    # At most 1319.999 is representable in the supported [07:00, 22:00) window.
    if after_count:
        midnight = pd.Timestamp(args.sim_date)
        elapsed_ns = (trips.request_datetime - midnight).to_numpy(dtype="timedelta64[ns]").astype(np.int64)
        thousandths = np.minimum((elapsed_ns + 30_000_000) // 60_000_000, 1_319_999)
        origins = trips.PULocationID.map(zone_to_point)
        destinations = trips.DOLocationID.map(zone_to_point)
    else:
        thousandths = []
        origins = []
        destinations = []

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(OUTPUT_COLUMNS)
        for call_id, (minute, origin, destination) in enumerate(
                zip(thousandths, origins, destinations), start=1):
            minute = int(minute)
            writer.writerow([call_id, f"{minute // 1000}.{minute % 1000:03d}",
                             origin, destination, 1])

    manifest = {
        "description": "Bernoulli sample of actual TLC trips within mapped NYC zones",
        "seed": args.seed,
        "sample_fraction": args.sample_fraction,
        "sim_date": args.sim_date.isoformat(),
        "source": {"file": args.raw.name, "format": "parquet", "columns": COLUMNS},
        "timestamp_provenance": {
            "source_convention": "naive America/New_York local wall time, not UTC",
            "local_start_inclusive": start.isoformat(),
            "local_end_exclusive": end.isoformat(),
            "utc_start_inclusive": utc_iso(start),
            "utc_end_exclusive": utc_iso(end),
        },
        "selection": {
            "zones": "pickup and dropoff must both map to city_points.csv",
            "sort": COLUMNS,
            "sampling": "numpy default_rng Bernoulli draw per sorted eligible row",
            "passengers": "fixed at 1; not supplied per trip",
            "request_minute": "minutes after local midnight, rounded to 3 decimals and capped at 1319.999",
        },
        "points": [{"point_id": row.point_id, "tlc_zone_id": int(row.tlc_zone_id)}
                   for row in points.itertuples(index=False)],
        "eligible_before_sampling": before_count,
        "calls_after_sampling": after_count,
        "csv_sha256": sha256_file(args.output),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {after_count:,} calls from {before_count:,} eligible trips; manifest: {manifest_path}")


if __name__ == "__main__":
    main()
