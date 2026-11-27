"""Aggregate complete hourly call logs into chronological supervised datasets."""
import argparse
import csv
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path


def parse_time(value):
    try:
        result = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f'Invalid timestamp: {value!r}') from exc
    if result.tzinfo is not None:
        raise ValueError('Use timestamps in one local time zone without an offset')
    return result


def preprocess(source, output, split, start, end):
    split, start, end = map(parse_time, (split, start, end))
    if any(t.minute or t.second or t.microsecond for t in (start, end, split)):
        raise ValueError('start, end and split must be on an hour boundary')
    if not start + timedelta(hours=1) < split <= end:
        raise ValueError('split must leave at least one training hour and one validation hour')
    counts, regions = Counter(), set()
    with Path(source).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        missing = {'timestamp', 'region'} - set(reader.fieldnames or [])
        if missing:
            raise ValueError('Missing columns: ' + ', '.join(sorted(missing)))
        for line, row in enumerate(reader, 2):
            try:
                timestamp = parse_time(row['timestamp'])
                region = (row['region'] or '').strip()
                if not region:
                    raise ValueError('region is empty')
                if not start <= timestamp < end + timedelta(hours=1):
                    raise ValueError('timestamp outside observation period')
            except (ValueError, TypeError) as exc:
                raise ValueError(f'Row {line}: {exc}') from exc
            hour = timestamp.replace(minute=0, second=0, microsecond=0)
            counts[(hour, region)] += 1
            regions.add(region)
    if not regions:
        raise ValueError('No call records found')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    fields = ['timestamp', 'region', 'hour', 'day_of_week', 'lag_1h', 'target_calls']
    with (output / 'train.csv').open('w', encoding='utf-8', newline='') as train, (output / 'validation.csv').open('w', encoding='utf-8', newline='') as valid:
        writers = [csv.DictWriter(f, fieldnames=fields) for f in (train, valid)]
        for writer in writers:
            writer.writeheader()
        hour = start + timedelta(hours=1)
        while hour <= end:
            for region in sorted(regions):
                writers[hour >= split].writerow({'timestamp': hour.strftime('%Y-%m-%d %H:%M:%S'), 'region': region, 'hour': hour.hour, 'day_of_week': hour.weekday(), 'lag_1h': counts[(hour - timedelta(hours=1), region)], 'target_calls': counts[(hour, region)]})
            hour += timedelta(hours=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--start', required=True, help='First observed hour, inclusive')
    parser.add_argument('--end', required=True, help='Last observed hour, inclusive')
    parser.add_argument('--split', required=True, help='First validation hour')
    args = parser.parse_args()
    try:
        preprocess(args.input, args.output, args.split, args.start, args.end)
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(2, f'Error: {exc}\n')
    print(f'Wrote train.csv and validation.csv to {args.output}')


if __name__ == '__main__':
    main()
