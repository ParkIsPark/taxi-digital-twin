"""Export frozen Loop 7 E1 forecasts for forward historical replay.

Counts are assumed available one bucket later; operational availability is not
established by this offline export. No fitting or label-based selection occurs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from module3_prediction import train_transformer_loop7 as loop7

base = loop7.base
SAMPLE_FRACTION = 0.002
COLUMNS = ['point_id', 'forecast_at', 'target_time', 'horizon_minutes', 'predicted_calls']
ATOL, RTOL = 1e-8, 1e-5


def frozen_entries(selection):
    means = selection['validation_mean_30min_total_mae']
    order = selection['tie_break']
    if (order != list(loop7.NAMES) or set(means) != set(order)
            or not all(np.isfinite(v) and v >= 0 for v in means.values())
            or selection['winner'] != 'E1' or min(order, key=means.__getitem__) != 'E1'):
        raise ValueError('expected frozen E1 validation winner')
    entries = [e for e in selection['checkpoint_manifest'] if e['candidate'] == 'E1']
    if (len(entries) != 3 or len({e['seed'] for e in entries}) != 3
            or len({e['sha256'] for e in entries}) != 3
            or any(e['checkpoint'] != f"E1_seed{e['seed']}.pt" for e in entries)):
        raise ValueError('expected three distinct E1 checkpoints')
    return entries


def replay_window(day, grid, counts):
    ticks = pd.date_range(day + pd.Timedelta(hours=7, minutes=5),
                          day + pd.Timedelta(hours=22), freq=base.FREQ)
    last_target = ticks[-1] + (base.HORIZONS - 1) * base.FREQ
    # Calendar extends past the observation cutoff. Counts at or after the
    # final origin are not needed; make_batch indexes history only per origin.
    replay_grid = pd.date_range(ticks[0] - base.HISTORY * base.FREQ,
                                last_target, freq=base.FREQ)
    data = np.full((len(replay_grid), base.POINTS), np.nan, dtype=np.float32)
    origins = replay_grid.get_indexer(ticks)
    cutoff = origins[-1]
    source = grid.get_indexer(replay_grid[:cutoff])
    present = source >= 0
    data[np.flatnonzero(present)] = counts[source[present]]
    if (len(ticks) != 180 or (origins < 0).any()
            or not np.array_equal(base.valid_origins(origins, data, with_targets=False), origins)):
        raise ValueError(f'{day.date()}: all 180 ticks require complete observations through t-5')
    return ticks, origins, data, base.calendar_features(replay_grid)


def forecast_frame(ticks, points, predictions):
    sampled = np.mean(np.stack(predictions).astype(np.float64), axis=0) * SAMPLE_FRACTION
    if sampled.shape != (180, 9, 6) or not np.isfinite(sampled).all() or (sampled < 0).any():
        raise ValueError('invalid replay forecast tensor')
    rows = [(point, tick, tick + h * base.FREQ, (h + 1) * 5, sampled[i, p, h])
            for i, tick in enumerate(ticks) for p, point in enumerate(points)
            for h in range(base.HORIZONS)]
    return pd.DataFrame(rows, columns=COLUMNS)


def check_reference(frame, path):
    old = pd.read_csv(path, dtype={'point_id': str}, keep_default_na=False)
    if old.columns.tolist() != COLUMNS:
        raise ValueError('unexpected Jan27 reference headers')
    keys = COLUMNS[:-1]
    for name in ('forecast_at', 'target_time'):
        old[name] = pd.to_datetime(old[name], errors='raise')
    old = old.sort_values(keys).reset_index(drop=True)
    new = frame.sort_values(keys).reset_index(drop=True)
    if not old[keys].equals(new[keys]):
        raise ValueError('Jan27 reference forecast attribution differs')
    expected = old['predicted_calls'].to_numpy(dtype=np.float64)
    actual = new['predicted_calls'].to_numpy(dtype=np.float64)
    if not np.isfinite(expected).all() or not np.allclose(actual, expected, atol=ATOL, rtol=RTOL):
        raise ValueError('Jan27 forecast differs from frozen reference beyond tolerance')
    return {'path': str(path), 'sha256': loop7.digest(path), 'atol': ATOL, 'rtol': RTOL,
            'max_absolute_difference': float(np.max(np.abs(actual - expected)))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--checkpoints', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--sim-date', required=True, nargs='+', type=base.parse_day)
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cuda')
    parser.add_argument('--reference', type=Path,
                        help='Jan27 reference CSV (default: predictions.csv in checkpoint directory)')
    args = parser.parse_args(argv)
    if min(args.sim_date) < loop7.SIM or len(set(args.sim_date)) != len(args.sim_date):
        parser.error('provide distinct replay dates on or after 2025-01-27')
    if args.device == 'cuda' and not torch.cuda.is_available():
        raise RuntimeError('CUDA requested but unavailable')
    device = torch.device(args.device)
    selection_path = args.checkpoints / 'selection.json'
    selection_bytes = selection_path.read_bytes()
    selection = json.loads(selection_bytes.decode('utf-8'))
    entries = frozen_entries(selection)
    input_hash = loop7.digest(args.input)
    grid, points, counts, dropped = base.load_data(args.input)
    if loop7.digest(args.input) != input_hash:
        raise ValueError('input changed while loading')

    windows = {day: replay_window(day, grid, counts) for day in args.sim_date}
    calendar_dim = next(iter(windows.values()))[3].shape[1]
    # E1 uses the base calendar only. load_model verifies SHA-256 and the
    # frozen checkpoint's architecture, seed and point order before inference.
    cache = loop7.SeasonalCache(grid, counts)
    models = [loop7.load_model(entry, calendar_dim, cache, points, device, args.checkpoints)
              for entry in entries]
    frames = {}
    regression = None
    reference = args.reference or args.checkpoints / 'predictions.csv'
    for day, (ticks, origins, data, calendar) in windows.items():
        predictions = [loop7.predict(model, 'E1', origins, data, calendar, device, cache, 128)
                       for model in models]
        frame = forecast_frame(ticks, points, predictions)
        if day == loop7.SIM:
            regression = check_reference(frame, reference)
        frames[str(day.date())] = frame

    provenance = {
        'input': str(args.input), 'input_sha256': input_hash,
        'selection_path': str(selection_path),
        'selection_sha256': hashlib.sha256(selection_bytes).hexdigest(),
        'winner': selection['winner'], 'selected_checkpoints': entries,
        'training_before': str(loop7.VAL.date()),
        'validation_start': str(loop7.VAL.date()), 'validation_end_exclusive': str(loop7.TEST.date()),
        'minimum_replay_date': str(loop7.SIM.date()), 'point_ids': points,
        'discarded_timestamp_rows': dropped, 'device': str(device),
        'sample_fraction': SAMPLE_FRACTION,
        'as_of': 'NYC wall time; observed counts through forecast_at minus 5 minutes, assumed available; calendar only beyond history',
        'jan27_regression': regression, 'forecasts': {},
    }
    for day, frame in frames.items():
        relative = Path(day) / 'predictions.csv'
        path = args.output_dir / relative
        if path.resolve() == reference.resolve():
            raise ValueError('output must not overwrite the Jan27 reference')
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False, date_format='%Y-%m-%d %H:%M:%S')
        provenance['forecasts'][day] = {
            'path': relative.as_posix(), 'sha256': loop7.digest(path), 'rows': len(frame),
        }
    loop7.write_json(args.output_dir / 'provenance.json', provenance)


if __name__ == '__main__':
    main()
