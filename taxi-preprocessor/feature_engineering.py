import argparse
import csv
import datetime as dt
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from pathlib import Path


def hour(value):
    timestamp = dt.datetime.fromisoformat(value)
    if timestamp.tzinfo:
        raise ValueError('timestamps must be local naive times')
    return timestamp.replace(minute=0, second=0, microsecond=0)


def read_csv(path):
    with open(path, newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        if not fields or len(fields) != len(set(fields)) or any(not x for x in fields):
            raise ValueError(f'{path}: missing or duplicate column names')
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f'{path}: malformed CSV row')
        return fields, rows


def load_source(path, zones):
    if not path:
        return [], {}
    fields, rows = read_csv(path)
    if 'timestamp' not in fields:
        raise ValueError(f'{path}: missing timestamp column')
    values = [field for field in fields if field not in ('timestamp', 'zone')]
    result = {}
    for line, row in enumerate(rows, start=2):
        try:
            timestamp = hour(row['timestamp'])
            if dt.datetime.fromisoformat(row['timestamp']) != timestamp:
                raise ValueError('timestamp must be an hour boundary')
            zone = int(row['zone']) if row.get('zone', '').strip() else None
            if zone is not None and not 0 <= zone < zones:
                raise ValueError('zone outside grid')
        except (ValueError, TypeError) as exc:
            raise ValueError(f'{path}:{line}: invalid join key: {exc}') from exc
        key = timestamp, zone
        if key in result:
            raise ValueError(f'{path}:{line}: duplicate join key {key}')
        result[key] = row
    return values, result


def grid_cell(lat, lon, bounds, rows, cols):
    south, west, north, east = bounds
    lat, lon = float(lat), float(lon)
    if not (south <= lat < north and west <= lon < east):
        return None
    return int((lat - south) / (north - south) * rows) * cols + int((lon - west) / (east - west) * cols)


def season(month):
    if month in (12, 1, 2):
        return 'winter'
    if month in (3, 4, 5):
        return 'spring'
    if month in (6, 7, 8):
        return 'summer'
    return 'autumn'


@contextmanager
def call_records(path):
    required = {'timestamp', 'origin_lat', 'origin_lon', 'destination_lat', 'destination_lon'}
    with open(path, newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not required.issubset(fields):
            raise ValueError(f'{path}: expected unique columns including {sorted(required)}')
        yield reader


@contextmanager
def mapped_writer(path):
    if path is None:
        yield None
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(('timestamp', 'origin_zone', 'destination_zone'))
        yield writer


def main():
    parser = argparse.ArgumentParser()
    for name in ('calls', 'start', 'end', 'bounds', 'output'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--rows', type=int, default=3)
    parser.add_argument('--cols', type=int, default=3)
    parser.add_argument('--mapped-calls')
    for name in ('weather', 'traffic', 'events'):
        parser.add_argument('--' + name)
    args = parser.parse_args()
    start, end = hour(args.start), hour(args.end)
    if start.isoformat(timespec='minutes') != args.start or end.isoformat(timespec='minutes') != args.end or end <= start:
        parser.error('start/end must be ISO hour boundaries, end exclusive')
    bounds = tuple(map(float, args.bounds.split(',')))
    if len(bounds) != 4 or not (bounds[0] < bounds[2] and bounds[1] < bounds[3] and args.rows > 0 and args.cols > 0):
        parser.error('invalid bounds/grid')
    input_paths = {Path(path).resolve() for path in (args.calls, args.weather, args.traffic, args.events) if path}
    outputs = [Path(path).resolve() for path in (args.output, args.mapped_calls) if path]
    if len(outputs) != len(set(outputs)) or input_paths.intersection(outputs):
        parser.error('output CSV paths must be separate from each other and all inputs')

    counts, destinations = Counter(), Counter()
    accepted = rejected = 0
    with call_records(args.calls) as calls, mapped_writer(args.mapped_calls) as mapped:
        for line, row in enumerate(calls, start=2):
            try:
                timestamp = hour(row['timestamp'])
                origin = grid_cell(row['origin_lat'], row['origin_lon'], bounds, args.rows, args.cols)
                dest = grid_cell(row['destination_lat'], row['destination_lon'], bounds, args.rows, args.cols)
            except (ValueError, TypeError) as exc:
                raise ValueError(f'{args.calls}:{line}: invalid time or coordinates: {exc}') from exc
            if not start <= timestamp < end or (origin is None and dest is None):
                rejected += 1
                continue
            if origin is not None:
                counts[timestamp, origin] += 1
            if dest is not None:
                destinations[timestamp, dest] += 1
            accepted += 1
            if mapped is not None:
                mapped.writerow((row['timestamp'], origin, dest))
    zones = args.rows * args.cols
    sources = {name: load_source(getattr(args, name), zones) for name in ('weather', 'traffic', 'events')}
    history = defaultdict(lambda: deque(maxlen=24))
    output = []
    timestamp = start
    while timestamp < end:
        for zone in range(zones):
            previous = history[zone]
            row = {'timestamp': timestamp.isoformat(timespec='minutes'), 'zone': zone,
                   'hour': timestamp.hour, 'day_of_week': timestamp.weekday(), 'month': timestamp.month,
                   'season': season(timestamp.month), 'calls': counts[timestamp, zone],
                   'destination_requests': destinations[timestamp, zone], 'lag_1h': previous[-1] if previous else '',
                   'lag_24h': previous[-24] if len(previous) >= 24 else '',
                   'rolling_mean_24h': sum(previous) / 24 if len(previous) == 24 else ''}
            for name, (columns, source) in sources.items():
                values = source.get((timestamp, zone), source.get((timestamp, None), {}))
                for column in columns:
                    row[name + '_' + column] = values.get(column, '')
            output.append(row)
            previous.append(counts[timestamp, zone])
        timestamp += dt.timedelta(hours=1)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, 'w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=output[0].keys())
        writer.writeheader()
        writer.writerows(output)
    print(f'accepted={accepted} rejected={rejected} rows={len(output)}')


if __name__ == '__main__':
    main()
