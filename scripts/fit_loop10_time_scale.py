"""Fit and freeze the preregistered Loop 10 time scale from aggregate inputs."""

import argparse
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median, quantiles

PROBE = 'origin destination berth frames unity_seconds route_units'.split()
OD = 'split origin destination n q50_minutes'.split()
OLD = 5.0
MIN_N = 30


def records(path, header):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream)
        if next(reader, None) != header:
            raise ValueError(f'{path}: expected header {header}')
        for row in reader:
            if len(row) != len(header) or any(not value or value.strip() != value for value in row):
                raise ValueError(f'{path}:{reader.line_num}: malformed row')
            yield row


def positive(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError('Expected finite positive measurement')
    return result


def load_probe(path):
    groups = {}
    for a, b, berth, frames, seconds, units in records(path, PROBE):
        if int(frames) <= 0:
            raise ValueError('Expected positive frame count')
        positive(units)
        group = groups.setdefault((a, b), {})
        if berth in group:
            raise ValueError(f'Duplicate probe berth for {(a, b)}')
        group[berth] = positive(seconds)
    points = {point for pair in groups for point in pair}
    if (len(points) != 9 or set(groups) != {(a, b) for a in points for b in points if a != b}
            or any(len(group) != 3 for group in groups.values())):
        raise ValueError('Expected all 72 directed pairs with three distinct berths each')
    return {pair: median(group.values()) for pair, group in groups.items()}


def load_od(path, probe):
    splits = {'fit': {}, 'check': {}}
    for split, a, b, n, minutes in records(path, OD):
        pair = a, b
        count = int(n)
        if split not in splits or pair not in probe or pair in splits[split] or count <= 0:
            raise ValueError(f'Invalid or duplicate OD aggregate: {split}, {pair}')
        splits[split][pair] = count, positive(minutes)
    return splits


def write_csv(path, header, rows):
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(header)
        writer.writerows(rows)


def errors(observed, predicted):
    return predicted, predicted - observed, math.log(predicted) - math.log(observed)


def describe(values):
    q1, _, q3 = quantiles(values, n=4, method='inclusive') if len(values) > 1 else [values[0]] * 3
    return {'pair_count': len(values), 'median': median(values), 'q1': q1, 'q3': q3,
            'iqr': q3 - q1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('probe', 'od', 'output-dir'):
        parser.add_argument('--' + flag, type=Path, required=True)
    parser.add_argument('--code-commit', help='Optional code revision supplied by the caller')
    args = parser.parse_args()
    fit_path, validation_path, scale_path = [args.output_dir / name for name in
                                           ('loop10_scale_fit.csv', 'loop10_scale_validation.csv', 'scale.json')]
    if any(p.exists() or p.is_symlink() for p in (fit_path, validation_path, scale_path)):
        raise FileExistsError('Frozen output already exists')
    probe = load_probe(args.probe)
    od = load_od(args.od, probe)
    pairs = sorted(probe)
    held = set(pairs[::4])
    eligible = {split: {pair for pair, (n, _) in groups.items() if n >= MIN_N}
                for split, groups in od.items()}
    ratios = {pair: positive(od['fit'][pair][1] / probe[pair])
              for pair in pairs if pair in eligible['fit']}
    alternate = [ratio for pair, ratio in ratios.items() if pair not in held]
    if not alternate:
        raise ValueError('No eligible fit pairs in the OD training complement')
    full_stats, alt_stats = describe(list(ratios.values())), describe(alternate)
    k, alt_k = full_stats['median'], alt_stats['median']
    fit_rows = []
    for pair in pairs:
        n, observed = od['fit'].get(pair, (0, ''))
        fit_rows.append((*pair, n, observed, probe[pair], ratios.get(pair, ''),
                         int(pair in ratios), int(pair in held)))
    validation, metrics = [], {}
    for label, split, selected, scale in [
            ('fit', 'fit', eligible['fit'], k),
            ('date_holdout', 'check', eligible['fit'] & eligible['check'], k),
            ('od_holdout', 'fit', held & eligible['fit'], alt_k)]:
        rows = []
        for pair in sorted(selected):
            n, observed = od[split][pair]
            old = errors(observed, positive(OLD * probe[pair]))
            new = errors(observed, positive(scale * probe[pair]))
            rows.append((label, *pair, n, observed, probe[pair], scale, *old, *new))
        validation.extend(rows)
        summary = {'pair_count': len(rows), 'minutes_per_second': scale}
        for prefix, error_col, log_col in [('old', -5, -4), ('new', -2, -1)]:
            summary[prefix] = {
                'median_absolute_log_ratio': median(abs(row[log_col]) for row in rows) if rows else None,
                'median_absolute_error_minutes': median(abs(row[error_col]) for row in rows) if rows else None,
            }
        summary['new_minus_old'] = {key: summary['new'][key] - value if rows else None
                                    for key, value in summary['old'].items()}
        metrics[label] = summary
    manifest = {
        'minutes_per_second': k,
        'old_minutes_per_second': OLD,
        'od_holdout_minutes_per_second': alt_k,
        'minimum_n': MIN_N,
        'fit_ratio_statistics': full_stats,
        'od_training_ratio_statistics': alt_stats,
        'od_holdout_rule': 'Sort all 72 directed pairs lexically; hold out zero-based indices divisible by four before count filtering.',
        'od_holdout_pairs': sorted(held),
        'date_holdout_rule': 'Require n >= 30 in both fit and check.',
        'below_minimum_or_missing': {split: [{'origin': a, 'destination': b,
                                              'n': od[split].get((a, b), (0, None))[0]}
                                             for a, b in pairs if (a, b) not in eligible[split]]
                                     for split in od},
        'validation': metrics,
        'inputs': {name: {'path': str(path), 'sha256': sha256(path.read_bytes()).hexdigest()}
                   for name, path in [('probe', args.probe), ('od', args.od)]},
        'code_commit': args.code_commit,
        'code_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
        'limitations': 'TLC includes real traffic; Unity probes are traffic-free. The proxy can double-count delay with Unity traffic enabled and cannot correct geographic mismatch.',
    }
    payload = json.dumps(manifest, indent=2, allow_nan=False) + '\n'
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(fit_path, 'origin destination n q50_minutes unity_seconds ratio included od_holdout'.split(), fit_rows)
    write_csv(validation_path, ('evaluation origin destination n q50_minutes unity_seconds new_scale '
                                'old_predicted_minutes old_error_minutes old_log_ratio '
                                'new_predicted_minutes new_error_minutes new_log_ratio').split(), validation)
    with scale_path.open('x', encoding='utf-8') as stream:
        stream.write(payload)


if __name__ == '__main__':
    main()
