"""Freeze and evaluate the Loop 16 postprocessor on chronological replay exports.

The export values are sampled expectations, not labels. Counts are full-population
5-minute counts in NYC wall time. No model inference or training is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd

PROTOCOL = 'loop16-v1'
FRACTION = 0.002
POINTS = [f'{a}{b}' for a in 'ABC' for b in range(1, 4)]
FIT = [f'2025-02-{d:02d}' for d in range(1, 5)]
VALIDATION = [f'2025-02-{d:02d}' for d in range(5, 8)]
TEST = [f'2025-02-{d:02d}' for d in range(8, 15)]
JAN27 = '2025-01-27'
PRE = [JAN27] + FIT + VALIDATION
COLUMNS = ['point_id', 'forecast_at', 'target_time', 'horizon_minutes', 'predicted_calls']
WEIGHTS = (0.0, 0.1, 0.2, 0.3)
REPO_ROOT = Path(__file__).resolve().parent.parent
DEPENDENCIES = ('module3_prediction/export_replay_forecasts.py',
                'scripts/prepare_loop16_counts.py',
                'module3_prediction/train_transformer_loop7.py',
                'module3_prediction/loop7_features.py')


def fail(message):
    raise ValueError(message)


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def is_hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def read_json(path):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                fail(f'duplicate JSON key: {k}')
            result[k] = v
        return result
    def bad_constant(value):
        fail(f'invalid JSON number: {value}')
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique,
                      parse_constant=bad_constant)


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8')


def write_new(path, data):
    with Path(path).open('xb') as f:
        f.write(data)


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def timestamps(values, name):
    result = pd.to_datetime(values, errors='raise')
    if getattr(result.dt, 'tz', None) is not None or result.isna().any():
        fail(f'{name}: timestamps must be non-null naive NYC wall times')
    return result


def load_counts(path, last_day):
    """Load a keyed long count table, or a timestamp plus nine-point wide table."""
    df = pd.read_csv(path, keep_default_na=False)
    if df.columns.duplicated().any():
        fail('duplicate counts columns')
    time_names = [c for c in ('timestamp_nyc', 'timestamp', 'time', 'datetime', 'time_bucket', 'bucket_start', 'pickup_datetime', 'tpep_pickup_datetime') if c in df.columns]
    if len(time_names) != 1:
        fail('counts require one unambiguous timestamp column')
    time_col = time_names[0]
    if all(p in df.columns for p in POINTS):
        if 'point_id' in df.columns:
            fail('ambiguous counts layout')
        df = df.melt(id_vars=[time_col], value_vars=POINTS, var_name='point_id', value_name='_count')
    else:
        point_names = [c for c in ('point_id', 'zone', 'zone_id') if c in df.columns]
        value_names = [c for c in ('network_request_count', 'count', 'counts', 'pickup_count', 'pickup_counts', 'calls', 'n') if c in df.columns]
        if len(point_names) != 1 or len(value_names) != 1:
            fail('counts require point_id and count columns')
        df = df.rename(columns={point_names[0]: 'point_id', value_names[0]: '_count'})
    df[time_col] = timestamps(df[time_col], 'counts')
    df['_count'] = pd.to_numeric(df['_count'], errors='raise')
    vals = df['_count'].to_numpy(dtype=np.float64)
    if (not np.isfinite(vals).all() or (vals < 0).any() or
            not np.equal(vals, np.floor(vals)).all()):
        fail('counts must be finite nonnegative integers')
    if not df['point_id'].isin(POINTS).all():
        fail('counts contain unknown point')
    if ((df[time_col].dt.minute % 5 != 0) | (df[time_col].dt.second != 0) |
            (df[time_col].dt.microsecond != 0) | (df[time_col].dt.nanosecond != 0)).any():
        fail('counts timestamps must be on the 5-minute grid')
    if df.duplicated([time_col, 'point_id']).any():
        fail('duplicate count key')
    end = pd.Timestamp(last_day) + pd.Timedelta(hours=23, minutes=55)
    if df.empty or df[time_col].max() != end:
        fail(f'counts must end exactly at {end}')
    series = df.set_index([time_col, 'point_id'])['_count'].sort_index()
    required_times = pd.date_range(FIT[0], end, freq='5min')
    required = pd.MultiIndex.from_product([required_times, POINTS], names=series.index.names)
    if series.reindex(required).isna().any():
        fail('counts incomplete in required February interval')
    return series


def expected_keys(day):
    ticks = pd.date_range(pd.Timestamp(day) + pd.Timedelta(hours=7, minutes=5),
                          pd.Timestamp(day) + pd.Timedelta(hours=22), freq='5min')
    rows = [(p, t, t + pd.Timedelta(minutes=h - 5), h)
            for t in ticks for p in POINTS for h in range(5, 31, 5)]
    return pd.DataFrame(rows, columns=COLUMNS[:-1])


def forecast_frame(path, day, *, reference=False):
    df = pd.read_csv(path, dtype={'point_id': str}, keep_default_na=False)
    if df.columns.tolist() != COLUMNS:
        fail(f'{path}: unexpected forecast columns')
    for c in ('forecast_at', 'target_time'):
        df[c] = timestamps(df[c], c)
    horizons = pd.to_numeric(df['horizon_minutes'], errors='raise')
    if horizons.isna().any() or not horizons.isin(range(5, 31, 5)).all():
        fail(f'{path}: invalid horizons')
    df['horizon_minutes'] = horizons.astype(int)
    df['predicted_calls'] = pd.to_numeric(df['predicted_calls'], errors='raise')
    v = df['predicted_calls'].to_numpy(dtype=float)
    if not np.isfinite(v).all() or (v < 0).any():
        fail(f'{path}: invalid forecast values')
    keys = COLUMNS[:-1]
    if df.duplicated(keys).any() or len(df) != 180 * 9 * 6:
        fail(f'{path}: duplicate or missing forecast keys')
    expected = expected_keys(day)
    if reference:
        # The approved baseline predates the replay exporter and may be reordered.
        ordered = expected.merge(df, on=keys, how='left', validate='one_to_one', sort=False)
        if ordered['predicted_calls'].isna().any():
            fail(f'{path}: forecast key signature mismatch')
        return ordered
    if not df[keys].reset_index(drop=True).equals(expected):
        fail(f'{path}: forecast key sequence mismatch')
    return df.reset_index(drop=True)


def safe_forecast_path(root, day, entry):
    if not isinstance(entry, dict) or entry.get('path') != f'{day}/predictions.csv':
        fail(f'{day}: invalid provenance forecast path')
    if entry.get('rows') != 180 * 9 * 6 or not is_hash(entry.get('sha256')):
        fail(f'{day}: invalid provenance forecast record')
    root = Path(root).resolve()
    path = (root / entry['path']).resolve()
    if not path.is_relative_to(root):
        fail('forecast path escapes root')
    if digest(path) != entry['sha256']:
        fail(f'{day}: forecast digest mismatch')
    return path


def checkpoint_records(selection, checkpoint_dir):
    if not isinstance(selection, dict) or selection.get('winner') != 'E1':
        fail('selection is not E1')
    means, order = selection.get('validation_mean_30min_total_mae'), selection.get('tie_break')
    if (not isinstance(means, dict) or not isinstance(order, list) or not order or
            len(set(order)) != len(order) or set(means) != set(order) or
            any(not number(v) or v < 0 for v in means.values()) or
            min(order, key=means.__getitem__) != 'E1'):
        fail('invalid E1 selection or tie break')
    manifest = selection.get('checkpoint_manifest')
    if not isinstance(manifest, list) or any(not isinstance(e, dict) for e in manifest):
        fail('invalid checkpoint manifest')
    entries = [e for e in manifest if e.get('candidate') == 'E1']
    if len(entries) != 3:
        fail('expected three E1 checkpoints')
    seeds, hashes = set(), set()
    for e in entries:
        seed, sha, name = e.get('seed'), e.get('sha256'), e.get('checkpoint')
        if isinstance(seed, bool) or not isinstance(seed, int) or not is_hash(sha):
            fail('invalid checkpoint identity')
        if name != f'E1_seed{seed}.pt' or digest(Path(checkpoint_dir) / name) != sha:
            fail('checkpoint digest or name mismatch')
        seeds.add(seed)
        hashes.add(sha)
    if len(seeds) != 3 or len(hashes) != 3:
        fail('E1 checkpoints must have distinct seeds and digests')
    return entries


def verify_regression(prov, root, reference_sha):
    regression = prov.get('jan27_regression')
    if not isinstance(regression, dict) or not is_hash(regression.get('sha256')):
        fail('Jan27 regression evidence required')
    if regression.get('atol') != 1e-8 or regression.get('rtol') != 1e-5:
        fail('unexpected Jan27 regression tolerances')
    diff = regression.get('max_absolute_difference')
    if not number(diff) or diff < 0:
        fail('invalid Jan27 regression difference')
    if regression['sha256'] != reference_sha:
        fail('Jan27 reference is not the approved reference')
    reference = Path(regression.get('path', ''))
    if not reference.is_file() or digest(reference) != regression['sha256']:
        fail('Jan27 reference digest mismatch')
    actual = forecast_frame(safe_forecast_path(root, JAN27, prov['forecasts'][JAN27]), JAN27)
    old = forecast_frame(reference, JAN27, reference=True)
    if digest(reference) != reference_sha:
        fail('Jan27 reference changed while loading')
    a, b = actual['predicted_calls'].to_numpy(), old['predicted_calls'].to_numpy()
    if not np.allclose(a, b, atol=1e-8, rtol=1e-5):
        fail('Jan27 reference regression failed')
    if not math.isclose(float(np.max(np.abs(a - b))), float(diff), rel_tol=1e-5, abs_tol=1e-12):
        fail('Jan27 regression evidence inconsistent')


def load_provenance(root, input_sha, selection_sha, entries, days, reference_sha):
    root = Path(root)
    prov = read_json(root / 'provenance.json')
    if (not isinstance(prov, dict) or prov.get('input_sha256') != input_sha or
            prov.get('selection_sha256') != selection_sha or prov.get('winner') != 'E1' or
            prov.get('selected_checkpoints') != entries or prov.get('point_ids') != POINTS or
            prov.get('device') != 'cuda' or
            prov.get('sample_fraction') != FRACTION or isinstance(prov.get('sample_fraction'), bool)):
        fail('forecast provenance input, selection, points, checkpoints or sample fraction mismatch')
    if not isinstance(prov.get('forecasts'), dict):
        fail('forecast provenance missing forecasts')
    frames = {}
    for day in days:
        if day not in prov['forecasts']:
            fail(f'missing {day} forecast provenance')
        frames[day] = forecast_frame(safe_forecast_path(root, day, prov['forecasts'][day]), day)
    verify_regression(prov, root, reference_sha)
    return prov, frames


def joined(frame, counts):
    result = frame.copy()
    result['e1'] = result['predicted_calls'].to_numpy(dtype=float) / FRACTION
    index = pd.MultiIndex.from_arrays([result['target_time'], result['point_id']], names=counts.index.names)
    result['actual'] = counts.reindex(index).to_numpy(dtype=float)
    if result['actual'].isna().any():
        fail('missing target label')
    seasonal_time = result['target_time'] - pd.Timedelta(days=7)
    if (seasonal_time > result['forecast_at'] - pd.Timedelta(minutes=5)).any():
        fail('seasonal observation is not available by t-5')
    sindex = pd.MultiIndex.from_arrays([seasonal_time, result['point_id']], names=counts.index.names)
    result['seasonal'] = counts.reindex(sindex).to_numpy(dtype=float)
    return result


def predict(data, candidate):
    base = data['e1'].to_numpy(dtype=float) * np.asarray(candidate['rates'])[data['point_id'].map({p: i for i, p in enumerate(POINTS)}).to_numpy()]
    seasonal = data['seasonal'].to_numpy(dtype=float)
    # Missing seasonal slots use the calibrated E1, not an uncalibrated baseline.
    return np.where(np.isnan(seasonal), base, (1 - candidate['w']) * base + candidate['w'] * seasonal)


def errors(data, prediction):
    err = np.asarray(prediction) - data['actual'].to_numpy(dtype=float)
    # Canonical frame order is tick, point, horizon.
    if len(err) % 6:
        fail('incomplete forecast horizon')
    total = err.reshape(-1, 6).sum(axis=1)
    h5 = err.reshape(-1, 6)[:, 0]
    return {'mae_30min': float(np.mean(np.abs(total))),
            'rmse_30min': float(np.sqrt(np.mean(total ** 2))),
            'mae_5min_h5': float(np.mean(np.abs(h5))),
            'rmse_5min_h5': float(np.sqrt(np.mean(h5 ** 2)))}


def ratio(y, e):
    denominator = float(np.sum(e))
    if not math.isfinite(denominator) or denominator <= 0:
        fail('cannot fit a ratio with zero or invalid E1 total')
    return float(np.sum(y) / denominator)


def candidates(data):
    y, e = data['actual'].to_numpy(), data['e1'].to_numpy()
    g = float(np.clip(ratio(y, e), 0.8, 1.25))
    regional = []
    for p in POINTS:
        mask = data['point_id'].to_numpy() == p
        regional.append(float(np.clip(0.5 * ratio(y[mask], e[mask]) + 0.5 * g, 0.8, 1.25)))
    result = [{'id': 'C0', 'w': 0.0, 'rates': [1.0] * 9}]
    for name, rates in (('global', [g] * 9), ('regional', regional)):
        for w in WEIGHTS:
            result.append({'id': f'{name}-w{w:.1f}', 'w': w, 'rates': list(rates)})
    return result


def choose(rows):
    baseline = rows[0]['mae_30min']
    # Rows are in the pre-registered tie-break order.
    best = min(rows[1:], key=lambda r: r['mae_30min'])
    return best['candidate'] if best['mae_30min'] < baseline else rows[0]['candidate']


def validate_candidate(c, position):
    if not isinstance(c, dict) or set(c) != {'id', 'w', 'rates'}:
        fail('invalid candidate signature')
    expected_id = 'C0' if position == 0 else f"{'global' if position <= 4 else 'regional'}-w{WEIGHTS[(position - 1) % 4]:.1f}"
    expected_w = 0.0 if position == 0 else WEIGHTS[(position - 1) % 4]
    rates = c['rates']
    if (c['id'] != expected_id or not number(c['w']) or c['w'] != expected_w or
            not isinstance(rates, list) or len(rates) != 9 or
            any(not number(x) or not 0.8 <= x <= 1.25 for x in rates)):
        fail('candidate id, weight or rate out of contract')
    if position == 0 and rates != [1.0] * 9:
        fail('C0 must be unmodified E1')
    if 1 <= position <= 4 and len(set(rates)) != 1:
        fail('global rates differ by zone')


def validate_lock(lock):
    if not isinstance(lock, dict) or lock.get('protocol') != PROTOCOL:
        fail('invalid lock protocol')
    if (lock.get('fit_dates') != FIT or lock.get('validation_dates') != VALIDATION or
            lock.get('test_dates') != TEST):
        fail('lock date signature mismatch')
    for k in ('fit_counts_sha256', 'fit_forecasts_provenance_sha256', 'selection_sha256', 'code_sha256', 'plan_sha256', 'reference_sha256'):
        if not is_hash(lock.get(k)):
            fail(f'invalid lock {k}')
    if lock['code_sha256'] != digest(Path(__file__)):
        fail('calibration code differs from lock')
    dependencies = lock.get('dependency_sha256')
    if (not isinstance(dependencies, dict) or set(dependencies) != set(DEPENDENCIES) or
            any(not is_hash(dependencies[k]) or digest(REPO_ROOT / k) != dependencies[k]
                for k in DEPENDENCIES)):
        fail('dependency digest mismatch')
    for path_key, hash_key in (('plan_path', 'plan_sha256'),
                               ('reference_path', 'reference_sha256')):
        path = lock.get(path_key)
        if not isinstance(path, str) or not path or not Path(path).is_absolute():
            fail(f'invalid lock {path_key}')
        if digest(path) != lock[hash_key]:
            fail(f'{path_key} digest mismatch')
    if lock.get('device') != 'cuda':
        fail('lock must specify cuda')
    n = lock.get('fit_counts_bytes')
    if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
        fail('invalid fit counts byte length')
    rows = lock.get('validation')
    if not isinstance(rows, list) or len(rows) != 9:
        fail('invalid validation table')
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {'candidate', 'mae_30min', 'seasonal_missing'}:
            fail('invalid validation row')
        validate_candidate(row['candidate'], i)
        if not number(row['mae_30min']) or row['mae_30min'] < 0:
            fail('invalid validation score')
        if isinstance(row['seasonal_missing'], bool) or not isinstance(row['seasonal_missing'], int) or row['seasonal_missing'] < 0:
            fail('invalid seasonal missing count')
    if any(rows[i]['candidate']['rates'] != rows[1]['candidate']['rates'] for i in range(1, 5)) or any(rows[i]['candidate']['rates'] != rows[5]['candidate']['rates'] for i in range(5, 9)):
        fail('rates must be fixed across weights')
    if lock.get('candidate') != choose(rows):
        fail('locked candidate does not follow validation selection')
    hashes = lock.get('fit_forecast_sha256')
    if not isinstance(hashes, dict) or set(hashes) != set(PRE) or any(not is_hash(v) for v in hashes.values()):
        fail('invalid fit forecast digest map')
    if not isinstance(lock.get('selected_checkpoints'), list) or len(lock['selected_checkpoints']) != 3:
        fail('invalid locked checkpoints')
    if not isinstance(lock.get('selection_path'), str) or not lock['selection_path']:
        fail('missing selection path')


def fit(args):
    if args.lock.exists():
        fail('lock already exists')
    if not is_hash(args.reference_sha256):
        fail('explicit lowercase SHA-256 reference digest required')
    counts_hash = digest(args.counts)
    count_bytes = args.counts.stat().st_size
    counts = load_counts(args.counts, VALIDATION[-1])
    if digest(args.counts) != counts_hash or args.counts.stat().st_size != count_bytes:
        fail('counts changed while loading')
    selection_path = (args.checkpoints / 'selection.json').resolve()
    selection_sha = digest(selection_path)
    entries = checkpoint_records(read_json(selection_path), args.checkpoints)
    prov_sha = digest(args.forecasts_dir / 'provenance.json')
    prov, frames = load_provenance(args.forecasts_dir, counts_hash, selection_sha, entries, PRE,
                                   args.reference_sha256)
    if digest(args.forecasts_dir / 'provenance.json') != prov_sha:
        fail('forecast provenance changed while loading')
    train = pd.concat([joined(frames[d], counts) for d in FIT], ignore_index=True)
    val = pd.concat([joined(frames[d], counts) for d in VALIDATION], ignore_index=True)
    table = []
    for c in candidates(train):
        table.append({'candidate': c, 'mae_30min': errors(val, predict(val, c))['mae_30min'],
                      'seasonal_missing': int(val['seasonal'].isna().sum())})
    lock = {'protocol': PROTOCOL, 'fit_counts_sha256': counts_hash, 'fit_counts_bytes': count_bytes,
            'fit_dates': FIT, 'validation_dates': VALIDATION, 'test_dates': TEST,
            'candidate': choose(table), 'validation': table,
            'fit_forecasts_provenance_sha256': prov_sha,
            'fit_forecast_sha256': {d: prov['forecasts'][d]['sha256'] for d in PRE},
            'selected_checkpoints': entries, 'selection_path': str(selection_path),
            'selection_sha256': selection_sha, 'code_sha256': digest(Path(__file__)),
            'plan_path': str(args.plan.resolve()), 'plan_sha256': digest(args.plan),
            'reference_path': str(Path(prov['jan27_regression']['path']).resolve()),
            'reference_sha256': args.reference_sha256, 'device': prov['device'],
            'dependency_sha256': {p: digest(REPO_ROOT / p) for p in DEPENDENCIES}}
    validate_lock(lock)
    data = json_bytes(lock)
    write_new(args.lock, data)
    print(digest_bytes(data))


def metrics_rows(day, data, predictions):
    rows = []
    for model, pred in predictions.items():
        temp = data[['point_id', 'forecast_at', 'horizon_minutes', 'actual']].copy()
        temp['error'] = np.asarray(pred) - temp['actual'].to_numpy()
        for zone in ['ALL'] + POINTS:
            subset = temp if zone == 'ALL' else temp[temp['point_id'] == zone]
            for horizon in (5, 10, 15, 20, 25, 30):
                err = subset.loc[subset['horizon_minutes'] == horizon, 'error'].to_numpy()
                rows.append({'date': day, 'zone': zone, 'horizon': horizon, 'model': model,
                             'n': len(err), 'mae': float(np.mean(np.abs(err))),
                             'rmse': float(np.sqrt(np.mean(err ** 2)))})
            total = subset.groupby(['forecast_at', 'point_id'], sort=False)['error'].sum().to_numpy()
            rows.append({'date': day, 'zone': zone, 'horizon': '30min_total', 'model': model,
                         'n': len(total), 'mae': float(np.mean(np.abs(total))),
                         'rmse': float(np.sqrt(np.mean(total ** 2)))})
    return rows


def reserve_receipt(path, data):
    """Burn the evaluation attempt durably, even if subsequent processing fails."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, 'O_NOFOLLOW'):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(json_bytes(data))
        stream.flush()
        os.fsync(stream.fileno())
    directory = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def counts_manifest(path, expected_sha, lock, lock_sha):
    if not is_hash(expected_sha) or digest(path) != expected_sha:
        fail('counts manifest digest mismatch')
    manifest = read_json(path)
    if digest(path) != expected_sha or not isinstance(manifest, dict):
        fail('counts manifest changed or invalid')
    hashes = manifest.get('sha256')
    if (manifest.get('protocol') != PROTOCOL or
            manifest.get('candidate_id') != lock['candidate']['id'] or
            manifest.get('timezone') != 'America/New_York (naive wall time)' or
            manifest.get('start_inclusive') != '2025-02-08T00:00:00' or
            manifest.get('end_exclusive') != '2025-02-15T00:00:00' or
            type(manifest.get('bucket_minutes')) is not int or manifest['bucket_minutes'] != 5 or
            type(manifest.get('history_prefix_bytes')) is not int or
            manifest['history_prefix_bytes'] != lock['fit_counts_bytes'] or
            not isinstance(hashes, dict) or
            any(not is_hash(hashes.get(k)) for k in ('raw', 'history', 'city_points', 'candidate_lock', 'output')) or
            hashes['history'] != lock['fit_counts_sha256'] or hashes['candidate_lock'] != lock_sha):
        fail('counts manifest does not match lock or protocol')
    for key in ('history_rows', 'appended_rows', 'output_rows'):
        if type(manifest.get(key)) is not int or manifest[key] < 0:
            fail('invalid counts manifest row count')
    if (manifest['appended_rows'] != len(TEST) * 288 * len(POINTS) or
            manifest['output_rows'] != manifest['history_rows'] + manifest['appended_rows']):
        fail('counts manifest row count mismatch')
    return manifest


def evaluate(args):
    # The explicit digest gate precedes every held-out counts/forecast read.
    if not is_hash(args.lock_sha256):
        fail('explicit lowercase SHA-256 lock digest required')
    lock_bytes = args.lock.read_bytes()
    if digest_bytes(lock_bytes) != args.lock_sha256:
        fail('lock digest mismatch')
    lock = read_json(args.lock)
    if digest(args.lock) != args.lock_sha256:
        fail('lock changed while reading')
    validate_lock(lock)
    selection_path = Path(lock['selection_path'])
    if digest(selection_path) != lock['selection_sha256']:
        fail('selection digest mismatch')
    entries = checkpoint_records(read_json(selection_path), selection_path.parent)
    if entries != lock['selected_checkpoints']:
        fail('selected checkpoints changed')
    fit_prov_path = args.fit_forecasts_dir / 'provenance.json'
    if digest(fit_prov_path) != lock['fit_forecasts_provenance_sha256']:
        fail('fit forecast provenance digest mismatch')
    old_prov, old_frames = load_provenance(args.fit_forecasts_dir, lock['fit_counts_sha256'],
                                           lock['selection_sha256'], entries, PRE,
                                           lock['reference_sha256'])
    for day in PRE:
        if old_prov['forecasts'][day]['sha256'] != lock['fit_forecast_sha256'][day]:
            fail(f'{day}: fit forecast differs from lock')
    # Authenticate the independently supplied manifest and complete safety preflight
    # before consuming the one-shot receipt or reading held-out data content.
    manifest_path = args.counts.with_suffix('.json')
    receipt_path = args.lock.with_suffix('.evaluation-receipt.json')
    if (manifest_path.resolve() == args.counts.resolve() or
            receipt_path.resolve() in {args.lock.resolve(), args.counts.resolve(), manifest_path.resolve()}):
        fail('receipt, manifest, lock and counts must be distinct')
    if args.output_dir.exists() or args.output_dir.is_symlink():
        fail('output directory already exists')
    if receipt_path.exists() or receipt_path.is_symlink():
        fail('evaluation receipt already exists')
    manifest = counts_manifest(manifest_path, args.counts_manifest_sha256, lock, args.lock_sha256)
    reserve_receipt(receipt_path, {'protocol': PROTOCOL, 'lock_sha256': args.lock_sha256,
                                   'counts_manifest_sha256': args.counts_manifest_sha256,
                                   'input_sha256': manifest['sha256']['output'],
                                   'candidate': lock['candidate']})
    # Only after lock, code, checkpoints, pre-test export and receipt are verified.
    with args.counts.open('rb') as f:
        h = hashlib.sha256()
        remaining = lock['fit_counts_bytes']
        while remaining:
            block = f.read(min(1024 * 1024, remaining))
            if not block:
                fail('extended counts shorter than frozen prefix')
            h.update(block)
            remaining -= len(block)
    if h.hexdigest() != lock['fit_counts_sha256']:
        fail('extended counts prefix differs from fit counts')
    counts_sha = digest(args.counts)
    if counts_sha != manifest['sha256']['output']:
        fail('counts output digest differs from manifest')
    counts = load_counts(args.counts, TEST[-1])
    if len(counts) != manifest['output_rows']:
        fail('counts row count differs from manifest')
    if digest(args.counts) != counts_sha or digest(manifest_path) != args.counts_manifest_sha256:
        fail('extended counts or manifest changed while loading')
    new_prov_sha = digest(args.forecasts_dir / 'provenance.json')
    new_prov, new_frames = load_provenance(args.forecasts_dir, counts_sha,
                                           lock['selection_sha256'], entries, PRE + TEST,
                                           lock['reference_sha256'])
    if digest(args.forecasts_dir / 'provenance.json') != new_prov_sha:
        fail('evaluation provenance changed while loading')
    for day in PRE:
        if new_prov['forecasts'][day]['sha256'] != lock['fit_forecast_sha256'][day]:
            fail(f'{day}: pre-test re-export digest differs')
        if not old_frames[day].equals(new_frames[day]):
            fail(f'{day}: pre-test re-export values differ')
    # Reserve a new directory only after all input gates pass. Never overwrite.
    args.output_dir.mkdir(parents=True, exist_ok=False)
    candidate = lock['candidate']
    all_data, all_e1, all_cal, rows = [], [], [], []
    export_hashes, daily = {}, []
    missing = 0
    for day in TEST:
        data = joined(new_frames[day], counts)
        e1 = data['e1'].to_numpy(dtype=float)
        cal = predict(data, candidate)
        if not np.isfinite(cal).all() or (cal < 0).any():
            fail('invalid calibrated predictions')
        missing += int(data['seasonal'].isna().sum())
        m1, mc = errors(data, e1), errors(data, cal)
        daily.append({'date': day, 'E1': m1, 'calibrated': mc,
                      'paired_mae_30min_difference_calibrated_minus_E1': mc['mae_30min'] - m1['mae_30min'],
                      'seasonal_missing': int(data['seasonal'].isna().sum())})
        rows.extend(metrics_rows(day, data, {'E1': e1, 'calibrated': cal}))
        out = new_frames[day].copy()
        out['predicted_calls'] = cal * FRACTION
        relative = Path('candidate') / day / 'predictions.csv'
        target = args.output_dir / relative
        target.parent.mkdir(parents=True, exist_ok=False)
        out.to_csv(target, index=False, date_format='%Y-%m-%d %H:%M:%S')
        export_hashes[day] = {'path': relative.as_posix(), 'sha256': digest(target), 'rows': len(out)}
        all_data.append(data)
        all_e1.append(e1)
        all_cal.append(cal)
    pooled = pd.concat(all_data, ignore_index=True)
    e1_metrics = errors(pooled, np.concatenate(all_e1))
    cal_metrics = errors(pooled, np.concatenate(all_cal))
    supported = candidate['id'] != 'C0' and cal_metrics['mae_30min'] < e1_metrics['mae_30min']
    summary = {'protocol': PROTOCOL, 'lock_sha256': args.lock_sha256, 'candidate': candidate,
               'input_sha256': counts_sha, 'counts_manifest_sha256': args.counts_manifest_sha256,
               'test_dates': TEST, 'E1': e1_metrics, 'calibrated': cal_metrics,
               'forecast_improvement_supported': bool(supported), 'daily': daily,
               'seasonal_missing': missing}
    pd.DataFrame(rows).to_csv(args.output_dir / 'metrics.csv', index=False)
    provenance = {'protocol': PROTOCOL, 'lock_sha256': args.lock_sha256,
                  'candidate': candidate, 'input_sha256': counts_sha,
                  'counts_manifest_sha256': args.counts_manifest_sha256,
                  'baseline_provenance_sha256': new_prov_sha,
                  'fit_forecasts_provenance_sha256': lock['fit_forecasts_provenance_sha256'],
                  'selection_sha256': lock['selection_sha256'], 'selected_checkpoints': entries,
                  'code_sha256': lock['code_sha256'], 'sample_fraction': FRACTION,
                  'point_ids': POINTS, 'seasonal_missing': missing, 'forecasts': export_hashes,
                  'as_of': 'NYC wall time; E1 through forecast_at minus 5 minutes; seasonal target minus 7 days'}
    write_new(args.output_dir / 'provenance.json', json_bytes(provenance))
    write_new(args.output_dir / 'summary.json', json_bytes(summary))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    p = subs.add_parser('fit')
    for option in ('counts', 'forecasts-dir', 'checkpoints', 'plan', 'lock'):
        p.add_argument('--' + option, type=Path, required=True)
    p.add_argument('--reference-sha256', required=True)
    p.set_defaults(run=fit)
    p = subs.add_parser('evaluate')
    for option in ('counts', 'forecasts-dir', 'fit-forecasts-dir', 'lock', 'output-dir'):
        p.add_argument('--' + option, type=Path, required=True)
    p.add_argument('--lock-sha256', required=True)
    p.add_argument('--counts-manifest-sha256', required=True)
    p.set_defaults(run=evaluate)
    args = parser.parse_args(argv)
    try:
        args.run(args)
    except (ValueError, OSError, KeyError, TypeError, OverflowError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
