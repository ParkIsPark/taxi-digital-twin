import csv
import datetime as dt
import sys


def main():
    with open(sys.argv[1], encoding='utf-8-sig', newline='') as source:
        rows = list(csv.DictReader(source))
    with open(sys.argv[2], 'w', encoding='utf-8', newline='') as target:
        writer = csv.writer(target)
        writer.writerow(('timestamp', 'prev_day_prcp_mm', 'prev_day_tmin_c', 'prev_day_tmax_c'))
        for row in rows:
            next_day = dt.date.fromisoformat(row['DATE']) + dt.timedelta(days=1)
            for hour in range(24):
                writer.writerow((f'{next_day}T{hour:02}:00', row['PRCP'], row['TMIN'], row['TMAX']))


if __name__ == '__main__':
    main()
