"""Build a five-minute, nine-zone demand grid from monthly NYC TLC HVFHV files.

TLC request timestamps are naive local NYC wall times. The fall-back day is
excluded rather than pretending its ambiguous hour is an ordinary 288-slot day.
The optional existing features file is read only, for a January reconciliation.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_POINTS = ROOT / "module1_simulation/Assets/DemandData/city_points.csv"
MONTHS = ("2024-11", "2024-12", "2025-01")
SUPPORTED_START_MONTHS = tuple(f"2024-{month:02d}" for month in range(7, 12))
START = pd.Timestamp("2024-11-01")
END = pd.Timestamp("2025-02-01")
EXCLUDED_DAY = pd.Timestamp("2024-11-03")
POINT_IDS = tuple(f"{row}{col}" for row in "ABC" for col in range(1, 4))
BASE_URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/"
COLUMNS = ["request_datetime", "PULocationID", "DOLocationID"]


def load_points(path):
    points = pd.read_csv(path)
    if not {"point_id", "tlc_zone_id"}.issubset(points.columns):
        raise ValueError(f"Missing point_id or tlc_zone_id in {path}")
    if (len(points) != 9 or not points.point_id.is_unique
            or not points.tlc_zone_id.is_unique or set(points.point_id) != set(POINT_IDS)):
        raise ValueError("Expected exactly the nine distinct points A1–C3 and TLC zones")
    zone_ids = pd.to_numeric(points.tlc_zone_id, errors="raise")
    if zone_ids.isna().any() or (zone_ids != zone_ids.astype("int64")).any():
        raise ValueError("TLC zone IDs must be integers")
    points = points.assign(tlc_zone_id=zone_ids.astype("int64"))
    if not points.tlc_zone_id.is_unique:
        raise ValueError("TLC zone IDs must be distinct")
    return points.set_index("point_id").loc[list(POINT_IDS)].reset_index()


def month_bounds(month):
    start = pd.Timestamp(month + "-01")
    return start, start + pd.offsets.MonthBegin(1)


def collect_month(path, month, zone_to_index, counts, range_start=START):
    """Count matching records and separately audit internal trips outside the month."""
    dataset = ds.dataset(str(path), format="parquet")
    missing = set(COLUMNS) - set(dataset.schema.names)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)}")
    timestamp_type = dataset.schema.field("request_datetime").type
    if not pa.types.is_timestamp(timestamp_type) or timestamp_type.tz is not None:
        raise ValueError(f"{path}: expected a naive NYC timestamp, got {timestamp_type}")

    start, end = month_bounds(month)
    time = ds.field("request_datetime")
    lower = pa.scalar(start.to_pydatetime(), type=timestamp_type)
    upper = pa.scalar(end.to_pydatetime(), type=timestamp_type)
    zones = list(zone_to_index)
    internal = ds.field("PULocationID").isin(zones) & ds.field("DOLocationID").isin(zones)
    in_month = (time >= lower) & (time < upper)
    scanner = dataset.scanner(columns=COLUMNS, filter=internal & in_month, batch_size=131072)
    in_month_total = 0
    excluded_total = 0
    included_total = 0
    for batch in scanner.to_batches():
        trips = batch.to_pandas()
        in_month_total += len(trips)
        dates = trips.request_datetime.dt.normalize()
        keep = dates.ne(EXCLUDED_DAY)
        excluded_total += int((~keep).sum())
        trips = trips.loc[keep]
        if trips.empty:
            continue
        t = trips.request_datetime
        days = (t.dt.normalize() - range_start).dt.days.to_numpy()
        # Remove the excluded date from the dense day index when it is in range.
        if range_start <= EXCLUDED_DAY:
            days -= (t.dt.normalize() > EXCLUDED_DAY).to_numpy(dtype=np.int64)
        slots = days * 288 + t.dt.hour.to_numpy() * 12 + t.dt.minute.to_numpy() // 5
        origins = trips.PULocationID.map(zone_to_index).to_numpy(dtype=np.int64)
        np.add.at(counts, (slots, origins), 1)
        included_total += len(trips)

    # This second projected/filter-pushed scan makes source-month discrepancies
    # visible without allowing them to leak into the requested monthly grid.
    outside = dataset.scanner(
        columns=["request_datetime"], filter=internal & ((time < lower) | (time >= upper)),
        batch_size=131072,
    )
    outside_months = {}
    for batch in outside.to_batches():
        values = batch.column(0).to_pandas().dt.strftime("%Y-%m").value_counts()
        for key, value in values.items():
            outside_months[key] = outside_months.get(key, 0) + int(value)
    null_times = dataset.count_rows(filter=internal & time.is_null())
    return {
        "month": month,
        "file": path.name,
        "url": BASE_URL + path.name,
        "size_bytes": path.stat().st_size,
        "internal_requests_in_file_month": in_month_total,
        "excluded_dst_day_requests": excluded_total,
        "included_requests": included_total,
        "internal_requests_outside_file_month": dict(sorted(outside_months.items())),
        "internal_requests_with_null_timestamp": int(null_times),
    }


def compare_features(path, january):
    """Compare by key, without changing the existing features CSV."""
    result = {"path": str(path), "status": "compared"}
    try:
        old = pd.read_csv(path, usecols=["timestamp_nyc", "point_id", "network_request_count"])
        old["timestamp_nyc"] = pd.to_datetime(old.timestamp_nyc, errors="raise")
        if old.timestamp_nyc.isna().any() or old.timestamp_nyc.dt.tz is not None:
            raise ValueError("timestamps must be non-null, naive NYC wall times")
        if old.point_id.isna().any():
            raise ValueError("point_id must be non-null")
        numeric = pd.to_numeric(old.network_request_count, errors="raise")
        if (numeric.isna().any() or not np.isfinite(numeric).all()
                or (numeric < 0).any() or (numeric != np.floor(numeric)).any()):
            raise ValueError("network_request_count must contain nonnegative integers")
        old["network_request_count"] = numeric.astype("int64")
        jan_start, jan_end = month_bounds("2025-01")
        in_january = old.timestamp_nyc.ge(jan_start) & old.timestamp_nyc.lt(jan_end)
        result["existing_rows_outside_january"] = int((~in_january).sum())
        old = old.loc[in_january]
        if old.duplicated(["timestamp_nyc", "point_id"]).any():
            raise ValueError("duplicate January timestamp/point keys")
        merged = january.merge(old, on=["timestamp_nyc", "point_id"], how="outer",
                               suffixes=("_new", "_existing"), indicator=True,
                               validate="one_to_one")
        both = merged._merge.eq("both")
        different = both & merged.network_request_count_new.ne(merged.network_request_count_existing)
        result.update({
            "new_january_total": int(january.network_request_count.sum()),
            "existing_january_total": int(old.network_request_count.sum()),
            "total_count_difference_new_minus_existing": int(
                january.network_request_count.sum() - old.network_request_count.sum()),
            "matched_keys_with_different_counts": int(different.sum()),
            "keys_only_in_new": int(merged._merge.eq("left_only").sum()),
            "keys_only_in_existing": int(merged._merge.eq("right_only").sum()),
        })
    except (ValueError, TypeError, OSError, KeyError, OverflowError) as exc:
        result.update(status="error", error=str(exc))
    return result


def find_features(explicit):
    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(explicit)
        return [explicit]
    # The historical features file may be in a project output directory or
    # alongside the simulation data. Compare all candidates, never overwrite them.
    return sorted(p for p in ROOT.rglob("observed_features.csv") if p.is_file())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--points", type=Path, default=DEFAULT_POINTS)
    parser.add_argument("--start-month", choices=SUPPORTED_START_MONTHS, default="2024-11",
                        help="First month of the window (2024-07 through 2024-11)")
    parser.add_argument("--observed-features", type=Path, default=None,
                        help="Existing January features CSV; otherwise discover by name in the project")
    parser.add_argument("--manifest", type=Path, default=None,
                        help="Manifest path (default: output with .json suffix)")
    args = parser.parse_args()
    range_start = pd.Timestamp(args.start_month + "-01")
    months = tuple(pd.date_range(range_start, END, freq="MS", inclusive="left").strftime("%Y-%m"))
    manifest_path = args.manifest if args.manifest is not None else args.output.with_suffix(".json")
    features_paths = find_features(args.observed_features)
    raw_paths = [args.raw_dir / f"fhvhv_tripdata_{month}.parquet" for month in months]
    protected = {p.resolve() for p in [args.points, *raw_paths, *features_paths]}
    if (args.output.resolve() == manifest_path.resolve()
            or args.output.resolve() in protected or manifest_path.resolve() in protected):
        raise ValueError("Output and manifest must be distinct and must not overwrite inputs")
    for path in raw_paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    points = load_points(args.points)
    zone_to_index = dict(zip(points.tlc_zone_id.tolist(), range(len(points))))

    days = pd.date_range(range_start, END, freq="D", inclusive="left")
    days = days[days != EXCLUDED_DAY]
    clock = pd.DatetimeIndex(np.concatenate([
        pd.date_range(day, periods=288, freq="5min").to_numpy() for day in days
    ]))
    counts = np.zeros ( (len(clock), len(points)), dtype=np.int64)
    monthly = [collect_month(path, month, zone_to_index, counts, range_start=range_start)
               for path, month in zip(raw_paths, months)]
    grid = pd.DataFrame({
        "timestamp_nyc": clock.repeat(len(points)),
        "point_id": np.tile(points.point_id.to_numpy(), len(clock)),
        "network_request_count": counts.ravel(),
    })
    january = grid.loc[grid.timestamp_nyc.ge(pd.Timestamp("2025-01-01"))]
    comparisons = [compare_features(path, january) for path in features_paths]
    if not comparisons:
        print("No observed_features.csv found; January comparison was not performed.")
    for item in comparisons:
        print("January comparison: " + json.dumps(item, ensure_ascii=False))
    for item in monthly:
        if item["internal_requests_outside_file_month"] or item["internal_requests_with_null_timestamp"]:
            print(f"{item['month']} source timestamp discrepancies: "
                  f"outside month={item['internal_requests_outside_file_month']}, "
                  f"null={item['internal_requests_with_null_timestamp']}")

    manifest = {
        "description": "NYC TLC HVFHV five-minute internal network requests by origin",
        "timestamp_convention": "naive NYC local wall time; five-minute interval start",
        "range_start_inclusive": range_start.isoformat(),
        "range_end_exclusive": END.isoformat(),
        "excluded_dates": [{"date": "2024-11-03", "reason": "NYC daylight-saving fall-back; ambiguous local hour"}],
        "complete_days": len(days),
        "rows": len(grid),
        "included_requests": int(counts.sum()),
        "filters": {
            "file_timestamp": "request_datetime within that file's named calendar month, start inclusive and end exclusive",
            "origin_and_destination": "both PULocationID and DOLocationID must be among the nine city point TLC zones",
            "excluded_dates": ["2024-11-03"],
            "aggregation": "count by request time floored to five minutes and pickup point",
        },
        "points": [{"point_id": row.point_id, "tlc_zone_id": int(row.tlc_zone_id)}
                   for row in points.itertuples(index=False)],
        "months": monthly,
        "existing_features_comparisons": comparisons,
        "existing_features_comparison_status": "performed" if comparisons else "not_found",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    grid.to_csv(args.output, index=False, date_format="%Y-%m-%d %H:%M:%S")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(grid):,} rows, {int(counts.sum()):,} requests; manifest: {manifest_path}")


if __name__ == "__main__":
    main()
