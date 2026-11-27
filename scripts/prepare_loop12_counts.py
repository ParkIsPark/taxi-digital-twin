"""Append the frozen Loop12 week of aggregate TLC request counts to Loop7."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
import sys

import pyarrow as pa
import pyarrow.dataset as ds


POINTS = (Path(__file__).resolve().parents[1]
          / 'module1_simulation/Assets/DemandData/city_points.csv')
POINT_ORDER = tuple(f'{letter}{number}' for letter in 'ABC' for number in range(1, 4))
HEADER = ['timestamp_nyc', 'point_id', 'network_request_count']
START = datetime(2025, 2, 1)
END = datetime(2025, 2, 8)
STEP = timedelta(minutes=5)
COLUMNS = ['request_datetime', 'PULocationID', 'DOLocationID']


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def load_mapping(data):
    rows = list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline='')))
    if tuple(row['point_id'] for row in rows) != POINT_ORDER:
        raise ValueError('city_points.csv must contain A1 through C3 in ordinal order')
    zones = [int(row['tlc_zone_id']) for row in rows]
    if len(set(zones)) != 9 or any(zone <= 0 for zone in zones):
        raise ValueError('city_points.csv must contain nine distinct positive TLC zone IDs')
    return dict(zip(zones, POINT_ORDER))


def validate_history(data):
    reader = csv.reader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True)
    if next(reader, None) != HEADER:
        raise ValueError('Unexpected history CSV header')
    last = None
    points = set()
    rows = total = 0
    for row in reader:
        if len(row) != 3:
            raise ValueError(f'Invalid history row at line {reader.line_num}')
        timestamp, point, count = row
        bucket = datetime.fromisoformat(timestamp)
        if (bucket.tzinfo is not None or bucket.minute % 5 or bucket.second
                or bucket.microsecond):
            raise ValueError('History timestamps must be naive NYC five-minute boundaries')
        if last is not None and bucket < last:
            raise ValueError('History buckets must be chronological')
        if bucket != last:
            points.clear()
        if point not in POINT_ORDER or point in points or int(count) < 0:
            raise ValueError(f'Invalid history count or point at line {reader.line_num}')
        points.add(point)
        last = bucket
        rows += 1
        total += int(count)
    if last != START - STEP or points != set(POINT_ORDER):
        raise ValueError('History must end at 2025-01-31 23:55 with all nine points')
    return rows, total


def aggregate(raw, mapping):
    dataset = ds.dataset(str(raw), format='parquet')
    missing = set(COLUMNS) - set(dataset.schema.names)
    if missing:
        raise ValueError(f'Missing parquet columns: {sorted(missing)}')
    time_type = dataset.schema.field(COLUMNS[0]).type
    if not pa.types.is_timestamp(time_type) or time_type.tz is not None:
        raise ValueError(f'Expected naive NYC request_datetime timestamp, got {time_type}')
    for name in COLUMNS[1:]:
        if not pa.types.is_integer(dataset.schema.field(name).type):
            raise ValueError(f'Expected integer zone IDs in {name}')
    time = ds.field(COLUMNS[0])
    zones = list(mapping)
    selection = (
        (time >= pa.scalar(START, type=time_type))
        & (time < pa.scalar(END, type=time_type))
        & ds.field(COLUMNS[1]).isin(zones)
        & ds.field(COLUMNS[2]).isin(zones)
    )
    scanner = dataset.scanner(columns=COLUMNS[:2], filter=selection, batch_size=65536)
    counts = Counter()
    eligible = 0
    for batch in scanner.to_batches():
        eligible += batch.num_rows
        # Integer timestamp ticks avoid precision loss for nanosecond inputs.
        ticks_per_second = {'s': 1, 'ms': 1000, 'us': 1000000, 'ns': 1000000000}
        start_tick = pa.scalar(START, type=time_type).cast(pa.int64()).as_py()
        bucket_ticks = 300 * ticks_per_second[time_type.unit]
        ticks = batch.column(0).cast(pa.int64()).to_pylist()
        for tick, zone in zip(ticks, batch.column(1).to_pylist()):
            counts[( (tick - start_tick) // bucket_ticks, mapping[zone])] += 1
    return counts, eligible


def prepare(raw, history, output):
    manifest = output.with_suffix('.json')
    if output.resolve() == manifest.resolve():
        raise ValueError('Output CSV and companion JSON must be distinct')
    for target in (output, manifest):
        if target.exists() or target.is_symlink():
            raise FileExistsError(f'Refusing to overwrite {target}')
        if any(target.resolve() == source.resolve() for source in (raw, history, POINTS)):
            raise ValueError(f'Output aliases an input: {target}')
    if not raw.is_file():
        raise ValueError('Raw input must be a monthly parquet file')

    history_bytes = history.read_bytes()
    points_bytes = POINTS.read_bytes()
    history_rows, history_count = validate_history(history_bytes)
    mapping = load_mapping(points_bytes)
    raw_hash = sha256_file(raw)
    counts, eligible = aggregate(raw, mapping)
    if sha256_file(raw) != raw_hash:
        raise ValueError('Raw input changed while preparing counts')

    buckets = (END - START) // STEP
    suffix = io.StringIO(newline='')
    writer = csv.writer(suffix, lineterminator='\n')
    appended_rows = appended_count = zero_rows = 0
    for index in range(buckets):
        timestamp = (START + index * STEP).isoformat(sep=' ')
        for point in POINT_ORDER:
            count = counts.get((index, point), 0)
            writer.writerow([timestamp, point, count])
            appended_rows += 1
            appended_count += count
            zero_rows += count == 0
    if appended_rows != 7 * 288 * 9 or appended_count != eligible:
        raise ValueError('Grid size or request tally does not match filtered input')

    separator = b'' if history_bytes.endswith((b'\n', b'\r')) else b'\n'
    appended_bytes = separator + suffix.getvalue().encode('utf-8')
    proof = {
        'timezone': 'America/New_York (naive wall time)',
        'start_inclusive': START.isoformat(),
        'end_exclusive': END.isoformat(),
        'bucket_minutes': 5,
        'history_rows': history_rows,
        'history_requests': history_count,
        'history_prefix_bytes': len(history_bytes),
        'appended_rows': appended_rows,
        'zero_rows': zero_rows,
        'eligible_requests': eligible,
        'appended_requests': appended_count,
        'output_rows': history_rows + appended_rows,
        'output_requests': history_count + appended_count,
        'sha256': {
            'raw': raw_hash,
            'history': hashlib.sha256(history_bytes).hexdigest(),
            'city_points': hashlib.sha256(points_bytes).hexdigest(),
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        with output.open('xb') as stream:
            created.append(output)
            stream.write(history_bytes)
            stream.write(appended_bytes)
        with output.open('rb') as stream:
            if stream.read(len(history_bytes)) != history_bytes or stream.read() != appended_bytes:
                raise ValueError('Output failed exact prefix or appended grid verification')
        proof['sha256']['output'] = sha256_file(output)
        with manifest.open('x', encoding='utf-8', newline='\n') as stream:
            created.append(manifest)
            json.dump(proof, stream, indent=2)
            stream.write('\n')
    except Exception:
        for path in reversed(created):
            path.unlink()
        raise
    print(f'2025-02-01 through 2025-02-07 NYC: {appended_rows:,} rows, '
          f'{eligible:,} requests, {zero_rows:,} zero rows; history prefix verified; '
          f'SHA-256 {proof["sha256"]["output"]}; manifest: {manifest}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', type=Path, required=True)
    parser.add_argument('--history', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(args.raw, args.history, args.output)
    except (OSError, ValueError, KeyError, csv.Error, pa.ArrowException) as exc:
        print(f'prepare_loop12_counts: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
