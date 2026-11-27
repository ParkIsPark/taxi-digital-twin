"""Aggregate January TLC trip durations without exporting individual trips."""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import json
from pathlib import Path
from statistics import median

import pyarrow as pa
import pyarrow.dataset as ds

from .build_replay_calls import DEFAULT_POINTS, load_points, sha256_file

COLUMNS = ['pickup_datetime', 'dropoff_datetime', 'PULocationID', 'DOLocationID']
HEADER = ['split', 'origin', 'destination', 'n', 'q50_minutes']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    if not args.raw.is_file():
        parser.error('--raw must be a local parquet file')
    points = load_points(DEFAULT_POINTS)
    mapping = dict(zip(map(int, points.tlc_zone_id), map(str, points.point_id)))
    if len(points) != 9 or len(mapping) != 9 or len(set(mapping.values())) != 9:
        raise ValueError('Expected nine unique mapped zones and points')
    dataset = ds.dataset(str(args.raw), format='parquet')
    missing = set(COLUMNS) - set(dataset.schema.names)
    if missing:
        raise ValueError(f'Missing parquet columns: {sorted(missing)}')
    timestamp = pa.timestamp('us')
    for name in COLUMNS[:2]:
        if dataset.schema.field(name).type != timestamp:
            raise ValueError(f'{name}: expected naive NYC timestamp[us]')
    for name in COLUMNS[2:]:
        if not pa.types.is_integer(dataset.schema.field(name).type):
            raise ValueError(f'{name}: expected integer zone IDs')

    pooled, daily = defaultdict(list), []
    counts = Counter(diagonal=0, null_dropoff=0, nonpositive_duration=0, retained=0)
    pickup, origin, destination = map(ds.field, (COLUMNS[0], *COLUMNS[2:]))
    zones = origin.isin(list(mapping)) & destination.isin(list(mapping))
    for day in range(1, 27):
        split = 'fit' if day <= 19 else 'check'
        midnight = datetime(2025, 1, day)
        start, end = (pa.scalar(midnight + timedelta(hours=h), type=timestamp)
                      for h in (7, 22))
        window = zones & (pickup >= start) & (pickup < end)
        counts['diagonal'] += dataset.count_rows(filter=window & (origin == destination))
        groups = defaultdict(list)
        scanner = dataset.scanner(columns=COLUMNS, filter=window & (origin != destination))
        for batch in scanner.to_batches():
            for pu, do, a, b in zip(*(column.to_pylist() for column in batch.columns)):
                if do is None:
                    counts['null_dropoff'] += 1
                    continue
                delta = do - pu
                us = (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds
                if us <= 0:
                    counts['nonpositive_duration'] += 1
                    continue
                groups[mapping[a], mapping[b]].append(us)
                counts['retained'] += 1
        for pair, values in sorted(groups.items()):
            daily.append((split, midnight.date().isoformat(), *pair, len(values),
                          median(values) / 60000000))
            pooled[split, *pair].extend(values)

    paths = [args.output_dir / name for name in
             ('od_durations.csv', 'od_durations_daily.csv', 'od_durations.json')]
    if any(path.exists() or path.is_symlink() for path in paths):
        raise FileExistsError('An OD output already exists')
    manifest = {
        'inputs': {key: {'path': str(path), 'sha256': sha256_file(path)}
                   for key, path in [('raw', args.raw), ('city_points', DEFAULT_POINTS)]},
        'columns': COLUMNS,
        'mapping': mapping,
        'pickup_time': 'Naive America/New_York wall time, [07:00,22:00)',
        'dates_inclusive': {'fit': ['2025-01-01', '2025-01-19'],
                            'check': ['2025-01-20', '2025-01-26']},
        'exclusions': 'Outside the pickup windows (including null pickup), unmapped or null zones, diagonals, null dropoff, and nonpositive duration. No upper duration cutoff.',
        'counts_within_mapped_pickup_windows': dict(counts),
        'outside_mapped_pickup_windows': dataset.count_rows() - sum(counts.values()),
        'median_method': 'Exact median of trip durations within each group; pooled medians use all retained trips in the split.',
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    rows = [(*key, len(values), median(values) / 60000000)
            for key, values in sorted(pooled.items(), key=lambda item: (item[0][0] != 'fit', item[0][1:]))]
    for path, header, records in [(paths[0], HEADER, rows),
                                  (paths[1], ['split', 'date', *HEADER[1:]], daily)]:
        with path.open('x', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow(header)
            writer.writerows(records)
    manifest['outputs_sha256'] = {path.name: sha256_file(path) for path in paths[:2]}
    with paths[2].open('x', encoding='utf-8') as stream:
        json.dump(manifest, stream, indent=2, allow_nan=False)
        stream.write('\n')


if __name__ == '__main__':
    main()
