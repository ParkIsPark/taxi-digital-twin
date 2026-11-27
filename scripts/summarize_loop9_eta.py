#!/usr/bin/env python3
"""Recompute Loop 9 results from Unity CSVs; source matching is the runner's job."""
import argparse
from collections import Counter
import csv
from decimal import Decimal
import math
from pathlib import Path


D = Decimal
END = D(1350)
DATES = ('2025-01-27', '2025-01-28', '2025-01-29')
FRAMES = ('merge_frames', 'junction_frames', 'following_frames',
          'route_limited_frames', 'regular_frames')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def rows(path, name):
    with (path / (name + '.csv')).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        check(reader.fieldnames, f'{path}/{name}.csv: missing header')
        return list(reader)


def one(path, name):
    records = rows(path, name)
    check(len(records) == 1, f'{path}/{name}.csv: expected one row')
    return records[0]


def waits(path, date, mode):
    run = one(path, 'run')
    check((run['sim_date'], run['mode'], D(run['start_minute']), D(run['end_minute']))
          == (date, mode, 420, END), f'{path}: unexpected run metadata')
    requests, pickups = {}, {}
    for row in rows(path, 'events'):
        event, call = row['event'], row['call_id']
        if event in ('requested', 'picked_up'):
            target = requests if event == 'requested' else pickups
            check(call not in target, f'{path}: duplicate {event} for {call}')
            # Requested event time is frame-quantized; wait starts at request_minute.
            target[call] = D(row['request_minute' if event == 'requested' else 'event_minute'])
    check(pickups.keys() <= requests.keys() and
          len(requests) == int(run['spawned_calls']) == int(run['scheduled_calls']),
          f'{path}: inconsistent request/pickup counts')
    total = D(0)
    for call, start in requests.items():
        stop = pickups.get(call, END)
        check(420 <= start <= stop <= END, f'{path}: invalid wait for {call}')
        total += stop - start
    return len(requests), len(requests) - len(pickups), total / len(requests) if requests else D(0)


def key(row):
    return (D(row['decision_minute']), row['taxi'], row['origin'], row['destination'])


def diagnostics(path, uncapped):
    settings = one(path, 'eta_settings')
    rate, speed, step = (float(settings[k]) for k in
                         ('sim_minutes_per_second', 'vehicle_speed', 'step_seconds'))
    cap = settings['max_eta_minutes']
    check(step == 1 / 30 and all(math.isfinite(x) and x > 0 for x in (speed, rate))
          and (cap == '' if uncapped else cap != '' and D(cap) == 30),
          f'{path}: invalid capture settings or cap')
    starts, rejected = {}, []
    rejects = 0
    started_ticks = set()
    for row in rows(path, 'eta_candidates'):
        k = key(row)
        tick = k[0]
        check(425 <= tick <= 1320 and tick % 5 == 0 and tick not in started_ticks,
              f'{path}: unexpected candidate decision tick {tick}')
        eta = float(row['unimpeded_eta_minutes'] or 'nan')
        valid = math.isfinite(eta) and eta > 0
        limit = min(D(30), END - tick)
        logged = row['max_eta_minutes']
        check(logged == '' if uncapped else logged != '' and D(logged) == limit,
              f'{path}: candidate cap mismatch at {k}')
        expected = ('started' if uncapped or (valid and eta <= float(limit)) else
                    'over_limit' if valid else 'invalid_eta')
        check(row['decision'] == expected, f'{path}: gate decision mismatch at {k}')
        if expected == 'started':
            starts[k] = row
            started_ticks.add(tick)
        else:
            rejects += 1
            if valid:
                rejected.append(eta)

    begun, arrived = {}, {}
    for row in rows(path, 'reposition'):
        k, event = key(row), row['event']
        check(event in ('started', 'arrived') and k in starts,
              f'{path}: unexpected reposition event {event} at {k}')
        when = D(row['event_minute'])
        target = begun if event == 'started' else arrived
        check(k not in target and (when == k[0] if event == 'started'
                                  else k in begun and k[0] <= when <= END),
              f'{path}: invalid {event} at {k}')
        target[k] = when
    check(begun.keys() == starts.keys(), f'{path}: missing reposition start')

    trips = rows(path, 'eta_trips')
    taxi_trips = Counter(row['taxi'] for row in trips)
    fleet = {row['taxi']: row['reposition_units'] for row in rows(path, 'fleet')}
    counts = dict(started=len(starts), rejected=rejects, arrived=len(arrived),
                  over30=0, cutoff=0, min_finite_rejected_eta_minutes=min(rejected, default=''))
    detail, seen = [], set()
    for row in trips:
        k = key(row)
        check(k in starts and k not in seen and k[1] in fleet,
              f'{path}: unexpected or duplicate trip at {k}')
        seen.add(k)
        arrived_trip = k in arrived
        outcome = 'arrived' if arrived_trip else 'cutoff'
        when = D(row['event_minute'])
        check(row['outcome'] == outcome and when == arrived.get(k, END),
              f'{path}: trip terminal event mismatch at {k}')
        for field in ('unimpeded_eta_minutes', 'route_units'):
            check(row[field] == starts[k][field], f'{path}: trip {field} mismatch at {k}')
        elapsed = when - begun[k]
        counts['over30'] += elapsed > 30  # Includes cutoff lower bounds already over 30.
        counts['cutoff'] += not arrived_trip
        frame_counts = [int(row[field]) for field in FRAMES]
        frames = sum(frame_counts)
        physical, nominal, drive = (float(row[field]) for field in
                                     ('physical_seconds', 'physical_nominal_minutes', 'drive_clock_minutes'))
        # Unity uses a float32 timestep; event minutes are logged to three decimals.
        check(min(frame_counts) >= 0 and math.isclose(physical, frames * step, abs_tol=1e-7, rel_tol=1e-7)
              and math.isclose(nominal, physical * rate, abs_tol=1e-9, rel_tol=1e-7)
              and abs(float(elapsed) - drive) <= 0.000501,
              f'{path}: inconsistent trip clocks or frames at {k}')
        if uncapped:
            eta = float(row['unimpeded_eta_minutes'] or 'nan')
            units = float(row['route_units'])
            detail.append(dict(row, actual_elapsed_minutes=f'{elapsed:.3f}',
                               fleet_reposition_units=fleet[k[1]] if taxi_trips[k[1]] == 1 else '',
                               free_flow_minutes=units / speed * rate if math.isfinite(units) else '',
                               elapsed_excess_minutes=float(elapsed) - eta if math.isfinite(eta) else '',
                               total_frames=frames,
                               event_minus_drive_clock_minutes=elapsed - D(row['drive_clock_minutes']),
                               physical_nominal_minus_drive_clock_minutes=D(row['physical_nominal_minutes']) - D(row['drive_clock_minutes']),
                               source=str(path / 'eta_trips.csv')))
    check(seen == starts.keys(), f'{path}: missing trip terminal rows')
    return counts, detail


def write(path, records, fields=None):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fields or list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_root', type=Path)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    root = args.run_root
    output = args.output_dir or root
    comparison, detail = [], []
    original = (root / DATES[0] / 'baseline' / 'events.csv').read_bytes()
    try:
        for date, uncapped in [(d, False) for d in DATES] + [(DATES[0], True)]:
            name = date + ('-uncapped' if uncapped else '')
            base, policy = root / name / 'baseline', root / name / 'policy'
            n, bu, bw = waits(base, date, 'baseline')
            pn, pu, pw = waits(policy, date, 'policy')
            check(n == pn, f'{name}: request count mismatch')
            check(not rows(base, 'reposition'), f'{name}: baseline repositioned')
            if (base / 'eta_settings.csv').exists():
                settings = one(base, 'eta_settings')
                check(settings['max_eta_minutes'] == '' and float(settings['step_seconds']) == 1 / 30,
                      f'{base}: unexpected baseline ETA settings')
            counts, trip_detail = diagnostics(policy, uncapped)
            detail.extend(trip_detail)
            base_bytes = (base / 'events.csv').read_bytes()
            parity = base_bytes == (policy / 'events.csv').read_bytes()
            repeat = base_bytes == original if uncapped else ''
            check(counts['started'] or parity, f'{name}: zero-start event parity failed')
            check(not uncapped or repeat, f'{name}: uncapped baseline repeat event parity failed')
            outcome = 'policy_win' if (pu, pw) < (bu, bw) else 'baseline_win' if (pu, pw) > (bu, bw) else 'tie'
            comparison.append(dict(date=date, run=name, n_requests=n, baseline_unpicked=bu,
                                   policy_unpicked=pu, baseline_cutoff_mean_wait_minutes=f'{bw:.6f}',
                                   policy_cutoff_mean_wait_minutes=f'{pw:.6f}', outcome=outcome,
                                   events_byte_equal=parity, baseline_repeat_events_byte_equal=repeat,
                                   **counts))
            print(f'{name}: n={n}, unpicked {bu}/{pu}, mean wait {bw:.6f}/{pw:.6f} min, '
                  f'{outcome}; event bytes equal={parity}; {counts}')
        print('PASS: validated trip gates and cutoff checks; '
              'paired event bytes match for every zero-start run, and the Jan 27 baseline repeat matches.')
        output.mkdir(parents=True, exist_ok=True)
        write(output / 'loop9_eta_comparison.csv', comparison)
        with (policy / 'eta_trips.csv').open(encoding='utf-8-sig', newline='') as f:
            detail_fields = next(csv.reader(f)) + [
                'actual_elapsed_minutes', 'fleet_reposition_units', 'free_flow_minutes',
                'elapsed_excess_minutes', 'total_frames', 'event_minus_drive_clock_minutes',
                'physical_nominal_minus_drive_clock_minutes', 'source',
            ]
        write(output / 'loop9_eta_diagnosis.csv', detail, detail_fields)
        print(f'Tables: {output / "loop9_eta_comparison.csv"}, {output / "loop9_eta_diagnosis.csv"}')
        print('Legacy replay approximate parity is not assessed here; use the trusted comparator separately.')
    except (OSError, ValueError, KeyError, ArithmeticError) as exc:
        parser.exit(1, f'Loop 9 check failed: {exc}\n')


if __name__ == '__main__':
    main()
