#!/usr/bin/env python3
"""Summarize the two Loop 10 Compare pairs. ETA is unimpeded (no traffic)."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from summarize_loop9_eta import D, END, check, key, one, rows, waits, write


DATES = ('2025-01-30', '2025-01-31')
TRIP_FIELDS = ('date', 'decision_minute', 'taxi', 'origin', 'destination', 'started',
               'unimpeded_eta_minutes', 'outcome', 'realized_minutes',
               'observed_elapsed_minutes', 'cutoff')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def option(argv, name):
    index = argv.index(name)
    check(argv.count(name) == 1 and index + 1 < len(argv), f'invalid {name}')
    return argv[index + 1]


def comparison_artifacts(root, day, date):
    # The runner executes the trusted comparator with these expected inputs.
    # Consume its outputs rather than re-running its log/input validation.
    argv = read_json(day / 'loop10-compare-command.txt')
    check('scripts/compare_taxi_policy.py' in argv and option(argv, '--sim-date') == date
          and Path(option(argv, '--run-dir')).resolve() == day.resolve(),
          f'{day}: wrong comparator invocation')
    for flag, name in (('--expected-calls', 'calls.csv'),
                       ('--expected-forecasts', 'predictions.csv')):
        expected = root / 'inputs' / date / name
        check(Path(option(argv, flag)).resolve() == expected.resolve() and expected.is_file(),
              f'{day}: wrong comparator input {flag}')
    check(Path(option(argv, '--expected-observations')).is_file(),
          f'{day}: missing expected observations')
    for name in ('comparison.csv', 'comparison_by_zone.csv', 'comparison.png',
                 'paired_calls.csv', 'objective_summary.json'):
        check((day / name).stat().st_size > 0, f'{day}: empty {name}')
    return read_json(day / 'objective_summary.json')


def settings(path, rate, capped):
    command = read_json(path / 'unity-command.txt')
    check(isinstance(command, list) and command
          and all(isinstance(token, str) for token in command) and command[0],
          f'{path}: invalid Unity command record')
    argv = command[1:]
    cap_flag = '-taxiLoopMaxRepositionMinutes'
    check(option(argv, '-taxiLoopEtaDiagnostics') == 'true'
          and float(option(argv, '-taxiLoopMinutesPerSecond')) == rate
          and (D(option(argv, cap_flag)) == 30 if capped else cap_flag not in argv),
          f'{path}: unexpected Unity arguments')
    data = one(path, 'eta_settings')
    actual = float(data['sim_minutes_per_second'])
    speed = D(data['vehicle_speed'])
    cap = data['max_eta_minutes']
    dt = float(data['step_seconds'])
    check(actual == rate and speed == 16
          and dt == 1 / 30
          and (D(cap) == 30 if capped else cap == ''),
          f'{path}: unexpected rate, speed, timestep or cap')
    return actual, dt


def metrics(path, date, mode):
    n, unpicked, wait = waits(path, date, mode)
    completed = len({row['call_id'] for row in rows(path, 'events')
                     if row['event'] == 'dropped_off'})
    check(completed == int(one(path, 'run')['completed_trips']),
          f'{path}: drop-off count differs from run.csv completed_trips')
    deadhead = sum((D(row['pickup_units']) + D(row['reposition_units'])
                    for row in rows(path, 'fleet')), D(0))
    return dict(n_requests=n, unpicked=unpicked, cutoff_mean_wait_minutes=wait,
                completed=completed, deadhead_units=deadhead)


def repositions(path, date, capped):
    candidates, accepted, ticks = set(), {}, set()
    counts = dict(candidates_evaluated=0, over_limit=0, invalid_eta=0, started=0,
                  arrived_within_30=0, observed_late_arrivals=0, cutoff=0)
    for row in rows(path, 'eta_candidates'):
        k = key(row)
        tick = k[0]
        check(capped and k not in candidates and tick not in ticks
              and 425 <= tick <= 1320 and tick % 5 == 0,
              f'{path}: unexpected candidate {k}')
        candidates.add(k)
        eta = D(row['unimpeded_eta_minutes'] or 'NaN')
        limit = min(D(30), END - tick)
        check(D(row['max_eta_minutes']) == limit, f'{path}: wrong candidate cap at {k}')
        decision = ('invalid_eta' if not eta.is_finite() or eta <= 0 else
                    'over_limit' if eta > limit else 'started')
        check(row['decision'] == decision, f'{path}: decision mismatch at {k}')
        counts['candidates_evaluated'] += 1
        counts[decision] += 1
        if decision == 'started':
            accepted[k] = row
            ticks.add(tick)

    # Both arms use the same accepted/rejected-key checks. Rejected keys
    # cannot occur in either event type; every accepted key must start.
    starts, arrivals = {}, {}
    for row in rows(path, 'reposition'):
        k, event = key(row), row['event']
        when = D(row['event_minute'])
        check(k in accepted and event in ('started', 'arrived'),
              f'{path}: unexpected reposition {event} at {k}')
        target = starts if event == 'started' else arrivals
        check(k not in target and (when == k[0] if event == 'started'
                                   else k in starts and starts[k] <= when <= END),
              f'{path}: invalid reposition {event} at {k}')
        target[k] = when
    check(starts.keys() == accepted.keys(), f'{path}: missing reposition starts')

    detail, seen = [], set()
    for row in rows(path, 'eta_trips'):
        k = key(row)
        check(k in starts and k not in seen, f'{path}: unexpected trip at {k}')
        seen.add(k)
        cutoff = k not in arrivals
        terminal = arrivals.get(k, END)
        outcome = 'cutoff' if cutoff else 'arrived'
        check(row['outcome'] == outcome and D(row['event_minute']) == terminal
              and all(row[f] == accepted[k][f] for f in ('route_units', 'unimpeded_eta_minutes')),
              f'{path}: inconsistent trip at {k}')
        elapsed = terminal - starts[k]
        counts['cutoff' if cutoff else 'observed_late_arrivals' if elapsed > 30
               else 'arrived_within_30'] += 1
        detail.append(dict(date=date, decision_minute=k[0], taxi=k[1], origin=k[2],
                           destination=k[3], started=True, outcome=outcome,
                           unimpeded_eta_minutes=row['unimpeded_eta_minutes'],
                           realized_minutes='' if cutoff else elapsed,
                           observed_elapsed_minutes=elapsed, cutoff=cutoff))
    check(seen == starts.keys(), f'{path}: missing trip terminal records')
    return counts, detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_root', type=Path)
    parser.add_argument('--scale-file', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    try:
        scale_bytes = args.scale_file.read_bytes()
        value = json.loads(scale_bytes.decode('utf-8-sig'))['minutes_per_second']
        check(type(value) in (int, float), 'manifest minutes_per_second must be numeric')
        rate = float(value)
        check(math.isfinite(rate) and rate > 0, 'invalid Unity rate')
        digest = hashlib.sha256(scale_bytes).hexdigest()
        comparison, trips = [], []
        for date in DATES:
            day = args.run_root / date
            check((day / 'loop10-unity.complete').read_text(encoding='utf-8-sig').strip() == date
                  and (day / 'loop10-scale.sha256').read_text(encoding='utf-8-sig').strip().lower() == digest,
                  f'{day}: incomplete run or wrong scale manifest')
            objective = comparison_artifacts(args.run_root, day, date)
            base, policy = day / 'baseline', day / 'policy'
            check(settings(base, rate, False) == settings(policy, rate, True),
                  f'{day}: arms differ in rate or timestep')
            off, on = metrics(base, date, 'baseline'), metrics(policy, date, 'policy')
            repositions(base, date, False)
            counts, detail = repositions(policy, date, True)
            trips.extend(detail)
            check(off['n_requests'] == on['n_requests'], f'{day}: request count differs')
            fields = ('unpicked', 'cutoff_mean_wait_minutes', 'completed', 'deadhead_units')
            def rank(arm):
                return arm['unpicked'], arm['cutoff_mean_wait_minutes']
            outcome = ('policy_win' if rank(on) < rank(off) else
                       'baseline_win' if rank(on) > rank(off) else 'tie')
            comparison.append(dict(
                date=date, minutes_per_second=value, n_requests=off['n_requests'], outcome=outcome,
                **{f'{mode}_{f}': arm[f] for mode, arm in (('baseline', off), ('policy', on))
                   for f in fields},
                mean_wait_improvement_minutes=off['cutoff_mean_wait_minutes'] - on['cutoff_mean_wait_minutes'],
                **{f'on_{name}': count for name, count in counts.items()},
                comparator_objective_summary=json.dumps(objective, sort_keys=True, separators=(',', ':')),
            ))
        args.output_dir.mkdir(parents=True, exist_ok=True)
        write(args.output_dir / 'loop10_comparison.csv', comparison)
        write(args.output_dir / 'loop10_repositions.csv', trips, TRIP_FIELDS)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
        parser.exit(1, f'Loop 10 check failed: {exc}\n')


if __name__ == '__main__':
    main()
