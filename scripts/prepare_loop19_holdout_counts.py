"""Append the registered Loop 19 operational holdout to the frozen Loop 16 counts.

Authentication comes before any history or raw-data access.  --lock-sha256
commits to the exact selector lock bytes and its protocol_sha256 binds the
registered protocol.  The selected_active_challenger must be a protocol-listed
active candidate with candidate_metrics cost_guard_feasible true.  The lock
must be committed before accessing evaluation labels; a digest alone does not
prove when or how it was made.

The Loop 16 counts SHA-256 is independently pinned from the known
counts-through-feb14.json manifest.  --history-manifest selects that manifest
(default: adjacent to --history); its sha256.output and end_exclusive must
match the pinned history and its actual bytes and final bucket are checked.
The output companion manifest replaces .csv with .json; neither is overwritten.
"""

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


ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / 'output/sdlc/loop16/counts-through-feb14.csv'
HISTORY_SHA256 = 'fa7631faa4b7f1a0182eb5b0e498fdfe180dfd8a17187ddb8edb158b1bb9a7be'
POINTS = ROOT / 'module1_simulation/Assets/DemandData/city_points.csv'
POINT_ORDER = tuple(f'{letter}{number}' for letter in 'ABC' for number in range(1, 4))
HEADER = ['timestamp_nyc', 'point_id', 'network_request_count']
START = datetime(2025, 2, 15)
END = datetime(2025, 2, 17)
STEP = timedelta(minutes=5)
DATES = ['2025-02-15', '2025-02-16']
COLUMNS = ['request_datetime', 'PULocationID', 'DOLocationID']
HEX_SHA256 = re.compile(r'[0-9a-fA-F]{64}\Z')
COUNT = re.compile(r'[0-9]+\Z')


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError(f'invalid JSON constant: {value}')


def json_object(data, name):
    try:
        value = json.loads(data.decode('utf-8'), object_pairs_hook=unique_object,
                           parse_constant=invalid_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'invalid {name} JSON: {exc}') from exc
    if not isinstance(value, dict):
        raise ValueError(f'{name} must be a JSON object')
    return value


def hash_field(value, name):
    if not isinstance(value, str) or not HEX_SHA256.fullmatch(value):
        raise ValueError(f'{name} must be exactly 64 hexadecimal characters')
    return value.lower()


def authenticate(protocol_path, lock_path, expected_hash):
    """Validate the committed selection and protocol before touching labels."""
    expected_hash = hash_field(expected_hash, '--lock-sha256')
    lock_data = lock_path.read_bytes()
    lock_hash = digest_bytes(lock_data)
    if lock_hash != expected_hash:
        raise ValueError('lock SHA-256 does not match --lock-sha256')
    lock = json_object(lock_data, 'lock')
    if lock.get('schema') != 'loop19-policy-lock-v1':
        raise ValueError('unexpected selector lock schema')
    protocol_hash = hash_field(lock.get('protocol_sha256'), 'lock.protocol_sha256')
    protocol_data = protocol_path.read_bytes()
    if digest_bytes(protocol_data) != protocol_hash:
        raise ValueError('protocol SHA-256 does not match lock')
    protocol = json_object(protocol_data, 'protocol')
    if (protocol.get('protocol') != 'loop19-v1'
            or protocol.get('registration') != 'registered_before_scoring'
            or protocol.get('contains_outcomes') is not False):
        raise ValueError('protocol is not the registered outcome-free loop19-v1')
    operational = protocol.get('operational')
    if not isinstance(operational, dict):
        raise ValueError('missing operational protocol')
    evaluation = operational.get('evaluation')
    calibration = operational.get('calibration')
    if not isinstance(evaluation, dict) or not isinstance(calibration, dict):
        raise ValueError('missing calibration or evaluation protocol')
    if (evaluation.get('dates') != DATES or evaluation.get('untouched') is not True
            or evaluation.get('no_retuning') is not True):
        raise ValueError('evaluation must be the untouched, fixed Feb 15–16 holdout')
    active = calibration.get('active_candidates')
    if (not isinstance(active, list) or not active
            or any(not isinstance(item, str) or not item or item == 'OFF'
                   for item in active)
            or len(set(active)) != len(active)):
        raise ValueError('protocol active candidates must be unique non-OFF strings')
    finalist = lock.get('selected_active_challenger')
    if not isinstance(finalist, str) or finalist not in active:
        raise ValueError('lock must identify exactly one protocol-listed active finalist')
    holdout = lock.get('holdout')
    if (not isinstance(holdout, dict) or holdout.get('date_ids') != DATES
            or holdout.get('outcomes_used') is not False
            or holdout.get('actual_arm_ids') != ['OFF', finalist]
            or holdout.get('comparator_roles') != {
                'baseline': 'OFF', 'selected_active_challenger': finalist}):
        raise ValueError('lock holdout must be outcome-free and match the fixed arms and dates')
    if (lock.get('candidate_arms') != ['OFF'] + active
            or lock.get('validation_dates') != calibration.get('dates')):
        raise ValueError('lock candidates or validation dates do not match protocol')
    guard = lock.get('cost_guard')
    protocol_guard = calibration.get('cost_guard')
    if (not isinstance(guard, dict) or not isinstance(protocol_guard, dict)
            or guard.get('metric') != protocol_guard.get('metric')
            or guard.get('metric') != 'pooled_nonrevenue_units'
            or guard.get('reference_arm') != 'OFF' or guard.get('operator') != '<='
            or guard.get('multiplier') != '1.40'
            or protocol_guard.get('multiplier') != 1.4):
        raise ValueError('lock cost guard does not match the registered protocol')
    metrics = lock.get('candidate_metrics')
    selected_metrics = metrics.get(finalist) if isinstance(metrics, dict) else None
    if (not isinstance(selected_metrics, dict)
            or selected_metrics.get('cost_guard_feasible') is not True):
        raise ValueError('selected finalist must be feasible under the lock cost guard')
    return lock, lock_hash, protocol_hash


def validate_history(data):
    reader = csv.reader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True)
    if next(reader, None) != HEADER:
        raise ValueError('unexpected history CSV header')
    last = None
    feb_start = START - timedelta(days=14)
    points = set()
    rows = total = 0
    for row in reader:
        if len(row) != 3:
            raise ValueError(f'invalid history row at line {reader.line_num}')
        timestamp, point, count_text = row
        bucket = datetime.fromisoformat(timestamp)
        if (bucket.tzinfo is not None or bucket.minute % 5 or bucket.second
                or bucket.microsecond):
            raise ValueError('history timestamps must be naive NYC five-minute boundaries')
        if bucket != last:
            if last is not None and (points != set(POINT_ORDER) or bucket <= last):
                raise ValueError('history has an incomplete, missing or unordered bucket')
            if (bucket >= feb_start
                    and bucket != (max(last + STEP, feb_start) if last is not None
                                   else feb_start)):
                raise ValueError('history has an incomplete, missing or unordered bucket')
            points = set()
            last = bucket
        if point not in POINT_ORDER or point in points or not COUNT.fullmatch(count_text):
            raise ValueError(f'invalid history point or count at line {reader.line_num}')
        points.add(point)
        rows += 1
        total += int(count_text)
    if last != START - STEP or points != set(POINT_ORDER):
        raise ValueError('history must end Feb 14 23:55 with all nine points')
    return rows, total


def aggregate(raw, mapping, start, end):
    """Count internal OD requests by pickup point and naive NYC five-minute bin.

    Arrow pushes the timestamp and both zone predicates into its parquet
    scanner, permitting row-group pruning; only pickup and time are returned.
    """
    import pyarrow as pa
    import pyarrow.dataset as ds

    dataset = ds.dataset(str(raw), format='parquet')
    missing = set(COLUMNS) - set(dataset.schema.names)
    if missing:
        raise ValueError(f'missing parquet columns: {sorted(missing)}')
    time_type = dataset.schema.field(COLUMNS[0]).type
    if not pa.types.is_timestamp(time_type) or time_type.tz is not None:
        raise ValueError(f'expected naive NYC request_datetime timestamp, got {time_type}')
    for name in COLUMNS[1:]:
        if not pa.types.is_integer(dataset.schema.field(name).type):
            raise ValueError(f'expected integer zone IDs in {name}')
    time = ds.field(COLUMNS[0])
    zones = list(mapping)
    selection = ((time >= pa.scalar(start, type=time_type))
                 & (time < pa.scalar(end, type=time_type))
                 & ds.field(COLUMNS[1]).isin(zones)
                 & ds.field(COLUMNS[2]).isin(zones))
    scanner = dataset.scanner(columns=COLUMNS[:2], filter=selection, batch_size=65536)
    counts = Counter()
    eligible = 0
    ticks_per_second = {'s': 1, 'ms': 1000, 'us': 1000000, 'ns': 1000000000}
    start_tick = pa.scalar(start, type=time_type).cast(pa.int64()).as_py()
    bucket_ticks = 300 * ticks_per_second[time_type.unit]
    buckets = (end - start) // STEP
    for batch in scanner.to_batches():
        eligible += batch.num_rows
        ticks = batch.column(0).cast(pa.int64()).to_pylist()
        for tick, zone in zip(ticks, batch.column(1).to_pylist()):
            if tick is None or zone not in mapping:
                raise ValueError('scanner returned an invalid filtered request')
            index = (tick - start_tick) // bucket_ticks
            if not 0 <= index < buckets:
                raise ValueError('scanner returned an out-of-window request')
            counts[(index, mapping[zone])] += 1
    return counts, eligible


def prepare(protocol_path, lock_path, expected_hash, history, history_manifest, raw, output):
    lock, lock_hash, protocol_hash = authenticate(
        protocol_path, lock_path, expected_hash)

    if history.resolve() != HISTORY.resolve():
        raise ValueError(f'history must be the frozen Loop 16 CSV: {HISTORY}')
    if output.suffix.lower() != '.csv':
        raise ValueError('output must have a .csv extension')
    manifest = output.with_suffix('.json')
    sources = (protocol_path, lock_path, history, history_manifest, raw, POINTS)
    if output.resolve() == manifest.resolve():
        raise ValueError('output CSV and companion JSON must be distinct')
    for target in (output, manifest):
        if target.exists() or target.is_symlink():
            raise FileExistsError(f'refusing to overwrite {target}')
        if any(target.resolve() == source.resolve() for source in sources):
            raise ValueError(f'output aliases an input: {target}')

    manifest_data = history_manifest.read_bytes()
    frozen_manifest_hash = digest_bytes(manifest_data)
    frozen = json_object(manifest_data, 'Loop 16 manifest')
    if (frozen.get('protocol') != 'loop16-v1'
            or frozen.get('end_exclusive') != START.isoformat()):
        raise ValueError('Loop 16 manifest must end at the holdout start')
    frozen_hashes = frozen.get('sha256')
    if not isinstance(frozen_hashes, dict):
        raise ValueError('Loop 16 manifest lacks SHA-256 output proof')
    expected_history_hash = hash_field(frozen_hashes.get('output'),
                                       'Loop 16 manifest sha256.output')
    if expected_history_hash != HISTORY_SHA256:
        raise ValueError('Loop 16 manifest output SHA-256 does not match the known history')
    history_data = history.read_bytes()
    history_hash = digest_bytes(history_data)
    if history_hash != expected_history_hash:
        raise ValueError('history SHA-256 does not match frozen Loop 16 manifest')
    history_rows, history_count = validate_history(history_data)

    # Import the historical mapping implementation only after selection and
    # history proofs; it imports PyArrow but does not read the holdout.
    from prepare_loop12_counts import load_mapping
    points_data = POINTS.read_bytes()
    points_hash = digest_bytes(points_data)
    mapping = load_mapping(points_data)
    if not raw.is_file():
        raise ValueError('raw input must be a monthly parquet file')
    raw_hash = sha256_file(raw)
    counts, eligible = aggregate(raw, mapping, START, END)

    suffix = io.StringIO(newline='')
    writer = csv.writer(suffix, lineterminator='\n')
    appended_rows = appended_count = zero_rows = 0
    for index in range((END - START) // STEP):
        timestamp = (START + index * STEP).isoformat(sep=' ')
        for point in POINT_ORDER:
            count = counts.get((index, point), 0)
            writer.writerow([timestamp, point, count])
            appended_rows += 1
            appended_count += count
            zero_rows += count == 0
    if appended_rows != 2 * 288 * 9 or appended_count != eligible:
        raise ValueError('grid size or request tally does not match filtered input')
    separator = b'' if history_data.endswith((b'\n', b'\r')) else b'\n'
    appended_data = separator + suffix.getvalue().encode('utf-8')

    input_hashes = {
        'protocol': (protocol_path, protocol_hash),
        'candidate_lock': (lock_path, lock_hash),
        'history_manifest': (history_manifest, frozen_manifest_hash),
        'history': (history, history_hash),
        'city_points': (POINTS, points_hash),
        'raw': (raw, raw_hash),
    }

    def verify_inputs():
        for name, (path, expected) in input_hashes.items():
            if sha256_file(path) != expected:
                raise ValueError(f'{name} changed while preparing counts')

    verify_inputs()
    proof = {
        'protocol': 'loop19-v1',
        'selected_active_challenger': lock['selected_active_challenger'],
        'cost_guard_feasible_attested_by_lock': True,
        'selection_verification': 'authenticated lock attestation; calibration ranking not reconstructed',
        'timezone': 'America/New_York (naive wall time)',
        'start_inclusive': START.isoformat(),
        'end_exclusive': END.isoformat(),
        'bucket_minutes': 5,
        'filter': 'pickup and dropoff TLC zone IDs both in the nine-point grid',
        'aggregation': 'pickup point and request_datetime five-minute bucket',
        'history_rows': history_rows,
        'history_requests': history_count,
        'history_prefix_bytes': len(history_data),
        'appended_rows': appended_rows,
        'zero_rows': zero_rows,
        'eligible_requests': eligible,
        'appended_requests': appended_count,
        'output_rows': history_rows + appended_rows,
        'output_requests': history_count + appended_count,
        'output_csv': str(output),
        'sha256': {name: value[1] for name, value in input_hashes.items()},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        with output.open('xb') as stream:
            created.append(output)
            stream.write(history_data)
            stream.write(appended_data)
        with output.open('rb') as stream:
            if stream.read(len(history_data)) != history_data or stream.read() != appended_data:
                raise ValueError('output failed exact prefix or appended grid verification')
        verify_inputs()
        proof['sha256']['output'] = sha256_file(output)
        with manifest.open('x', encoding='utf-8', newline='\n') as stream:
            created.append(manifest)
            json.dump(proof, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except Exception:
        for path in reversed(created):
            path.unlink()
        raise
    print(f'2025-02-15 through 2025-02-16 NYC: {appended_rows:,} rows, '
          f'{eligible:,} requests, {zero_rows:,} zero rows; history prefix verified; '
          f'SHA-256 {proof["sha256"]["output"]}; manifest: {manifest}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol', type=Path, required=True)
    parser.add_argument('--lock', type=Path, required=True)
    parser.add_argument('--lock-sha256', required=True)
    parser.add_argument('--history', type=Path, required=True)
    parser.add_argument('--history-manifest', type=Path,
                        help='Loop 16 manifest (default: JSON adjacent to --history)')
    parser.add_argument('--raw', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        prepare(args.protocol, args.lock, args.lock_sha256, args.history,
                args.history_manifest or args.history.with_suffix('.json'),
                args.raw, args.output)
    except Exception as exc:
        print(f'prepare_loop19_holdout_counts: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
