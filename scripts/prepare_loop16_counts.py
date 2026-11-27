"""Extend locked Loop16 counts through 2025-02-14, preserving the history bytes."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
import re
import sys

from prepare_loop12_counts import POINTS, POINT_ORDER, load_mapping, sha256_file


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


HEADER = ['timestamp_nyc', 'point_id', 'network_request_count']
START = datetime(2025, 2, 8)
END = datetime(2025, 2, 15)
STEP = timedelta(minutes=5)
COLUMNS = ['request_datetime', 'PULocationID', 'DOLocationID']
HEX_SHA256 = re.compile(r'[0-9a-fA-F]{64}\Z')


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key in lock: {key}')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f'Invalid JSON constant in lock: {value}')


def read_lock(path, expected_hash):
    """Authenticate and validate the lock before accessing history or raw data."""
    if not HEX_SHA256.fullmatch(expected_hash):
        raise ValueError('--lock-sha256 must be exactly 64 hexadecimal characters')
    if not path.is_file():
        raise ValueError(f'Candidate lock file does not exist: {path}')
    data = path.read_bytes()
    actual_hash = hashlib.sha256(data).hexdigest()
    if actual_hash != expected_hash.lower():
        raise ValueError('Candidate lock SHA-256 does not match --lock-sha256')
    try:
        lock = json.loads(data.decode('utf-8'), object_pairs_hook=_unique_object,
                          parse_constant=_invalid_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'Invalid candidate lock JSON: {exc}') from exc
    # Validate the authenticated bytes with the calibrator's canonical contract.
    from module3_prediction.calibrate_loop16 import validate_lock

    validate_lock(lock)
    return lock, actual_hash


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
        timestamp, point, count_text = row
        bucket = datetime.fromisoformat(timestamp)
        if (bucket.tzinfo is not None or bucket.minute % 5 or bucket.second
                or bucket.microsecond):
            raise ValueError('History timestamps must be naive NYC five-minute boundaries')
        if last is not None and bucket < last:
            raise ValueError('History buckets must be chronological')
        if bucket != last:
            points.clear()
        try:
            count = int(count_text)
        except ValueError as exc:
            raise ValueError(f'Invalid history count at line {reader.line_num}') from exc
        if point not in POINT_ORDER or point in points or count < 0:
            raise ValueError(f'Invalid history count or point at line {reader.line_num}')
        points.add(point)
        last = bucket
        rows += 1
        total += count
    if last != START - STEP or points != set(POINT_ORDER):
        raise ValueError('History must end at 2025-02-07 23:55 with all nine points')
    return rows, total


def aggregate(raw, mapping):
    # PyArrow is needed only after the lock and history proofs have passed.
    import pyarrow as pa
    import pyarrow.dataset as ds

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
    selection = ((time >= pa.scalar(START, type=time_type))
                 & (time < pa.scalar(END, type=time_type))
                 & ds.field(COLUMNS[1]).isin(zones)
                 & ds.field(COLUMNS[2]).isin(zones))
    scanner = dataset.scanner(columns=COLUMNS[:2], filter=selection, batch_size=65536)
    counts = Counter()
    eligible = 0
    ticks_per_second = {'s': 1, 'ms': 1000, 'us': 1000000, 'ns': 1000000000}
    start_tick = pa.scalar(START, type=time_type).cast(pa.int64()).as_py()
    bucket_ticks = 300 * ticks_per_second[time_type.unit]
    for batch in scanner.to_batches():
        eligible += batch.num_rows
        ticks = batch.column(0).cast(pa.int64()).to_pylist()
        for tick, zone in zip(ticks, batch.column(1).to_pylist()):
            index = (tick - start_tick) // bucket_ticks
            counts[(index, mapping[zone])] += 1
    return counts, eligible


def prepare(raw, history, lock_path, expected_lock_hash, output):
    lock, lock_hash = read_lock(lock_path, expected_lock_hash)
    manifest = output.with_suffix('.json')
    if output.resolve() == manifest.resolve():
        raise ValueError('Output CSV and companion JSON must be distinct')
    for target in (output, manifest):
        if target.exists() or target.is_symlink():
            raise FileExistsError(f'Refusing to overwrite {target}')
        if any(target.resolve() == source.resolve()
               for source in (raw, history, lock_path, POINTS)):
            raise ValueError(f'Output aliases an input: {target}')

    history_bytes = history.read_bytes()
    if len(history_bytes) != lock['fit_counts_bytes']:
        raise ValueError('History byte length does not match lock fit_counts_bytes')
    history_hash = hashlib.sha256(history_bytes).hexdigest()
    if history_hash != lock['fit_counts_sha256'].lower():
        raise ValueError('History SHA-256 does not match lock fit_counts_sha256')
    history_rows, history_count = validate_history(history_bytes)
    points_bytes = POINTS.read_bytes()
    mapping = load_mapping(points_bytes)
    if not raw.is_file():
        raise ValueError('Raw input must be a monthly parquet file')
    raw_hash = sha256_file(raw)
    counts, eligible = aggregate(raw, mapping)
    if sha256_file(raw) != raw_hash:
        raise ValueError('Raw input changed while preparing counts')
    if sha256_file(history) != history_hash:
        raise ValueError('History input changed while preparing counts')
    if sha256_file(POINTS) != hashlib.sha256(points_bytes).hexdigest():
        raise ValueError('City point mapping changed while preparing counts')
    if sha256_file(lock_path) != lock_hash:
        raise ValueError('Candidate lock changed while preparing counts')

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
        'protocol': 'loop16-v1',
        'candidate_id': lock['candidate']['id'],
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
            'history': history_hash,
            'city_points': hashlib.sha256(points_bytes).hexdigest(),
            'candidate_lock': lock_hash,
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
        if sha256_file(lock_path) != lock_hash:
            raise ValueError('Candidate lock changed while writing output')
        proof['sha256']['output'] = sha256_file(output)
        with manifest.open('x', encoding='utf-8', newline='\n') as stream:
            created.append(manifest)
            json.dump(proof, stream, indent=2)
            stream.write('\n')
    except Exception:
        for path in reversed(created):
            path.unlink()
        raise
    print(f'2025-02-08 through 2025-02-14 NYC: {appended_rows:,} rows, '
          f'{eligible:,} requests, {zero_rows:,} zero rows; history prefix verified; '
          f'SHA-256 {proof["sha256"]["output"]}; manifest: {manifest}')


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f'{self.prog}: error: {message}\n')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--raw', type=Path, required=True)
    parser.add_argument('--history', type=Path, required=True)
    parser.add_argument('--lock', type=Path, required=True)
    parser.add_argument('--lock-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(args.raw, args.history, args.lock, args.lock_sha256, args.output)
    except Exception as exc:
        print(f'prepare_loop16_counts: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
