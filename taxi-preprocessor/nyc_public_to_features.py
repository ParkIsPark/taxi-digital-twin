import csv
import datetime as dt
import json
import sys
from pathlib import Path


def load(path):
    with open(path, encoding='utf-8-sig') as stream:
        return json.load(stream)


def write(path, fields, rows):
    with open(path, 'w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    traffic, events = load(sys.argv[1]), load(sys.argv[2])
    if len(traffic) >= 1000 or len(events) >= 10000:
        raise ValueError('query limit reached; data may be incomplete')
    speeds = []
    for row in traffic:
        timestamp = dt.datetime.fromisoformat(row['hour'] + ':00') + dt.timedelta(hours=1)
        speeds.append({'timestamp': timestamp.isoformat(timespec='minutes'),
                       'mean_speed_mph': row['mean_speed'], 'observations': row['observations']})
    start = dt.datetime.fromisoformat(sys.argv[4])
    finish = dt.datetime.fromisoformat(sys.argv[5])
    periods = [(row['event_id'], dt.datetime.fromisoformat(row['start_date_time']),
                dt.datetime.fromisoformat(row['end_date_time'])) for row in events]
    event_rows = []
    while start < finish:
        permits = {event for event, begin, end in periods if begin <= start < end}
        event_rows.append({'timestamp': start.isoformat(timespec='minutes'), 'active_permits': len(permits)})
        start += dt.timedelta(hours=1)
    out = Path(sys.argv[3])
    write(out / 'nyc_traffic_example.csv', ['timestamp', 'mean_speed_mph', 'observations'], speeds)
    write(out / 'nyc_events_example.csv', ['timestamp', 'active_permits'], event_rows)
    print(f'traffic hours={len(speeds)} permits={len(events)} event hours={len(event_rows)}')


if __name__ == '__main__':
    main()
