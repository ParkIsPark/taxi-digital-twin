#!/usr/bin/env python3
"""Validate all 28 Loop12 arms before writing any policy results.

Uses the Loop10 runner's evidence layout. Inputs supplied on the command line
are the frozen reference artifacts; this evaluator does not regenerate them.
Distances are simulation units. No result generalizes beyond these seven days.
"""
import argparse
import csv
from datetime import date
from decimal import Decimal
import json
import math
from pathlib import Path

from compare_taxi_policy import (
    CheckError, POINTS, TIMES, call_inputs, check_expected_calls, file_sha256,
    integer, load_mode, metrics, number, read_csv, read_expected_calls,
    read_predictions, read_selection, require, wait_through_cutoff,
)
from summarize_loop10_scale import read_json
from summarize_loop11_remaining import FLAG, RATE, candidate_evidence, command, text

DATES = tuple(f'2025-02-{day:02d}' for day in range(1, 8))
OFF, P3, REMAINING, SHORT = LABELS = ('OFF', 'P3/30', 'Loop11/30', 'P3/15')
VARIANTS = (REMAINING, SHORT)
CAP = '-taxiLoopMaxRepositionMinutes'
WAIT = 'all_calls_wait_mean_minutes'
TOTAL = 'all_calls_wait_total_minutes'
N = 'requested_calls'
UNPICKED = 'unpicked_calls'
DIST = 'nonrevenue_units'
STARTS = 'reposition_departures'
ARRIVALS = 'reposition_arrivals'
COHORTS = ('AM', 'PM', 'other')


def option(argv, flag):
    require(argv.count(flag) == 1, f'expected exactly one {flag}')
    index = argv.index(flag) + 1
    require(index < len(argv) and argv[index], f'missing value for {flag}')
    return argv[index]


def path_option(argv, flag, expected):
    require(Path(option(argv, flag)).resolve() == expected.resolve(),
            f'{flag}: expected {expected}')


def group(day, sim_date, files, hashes, scale_hash):
    require(text(day / 'loop10-unity.complete') == sim_date and
            text(day / 'loop10-scale.sha256').lower() == scale_hash,
            f'{day}: incomplete or wrong frozen scale')
    selection = read_selection(day / 'selection.json', hashes['forecasts'], sim_date)
    require(selection[1:3] == (1907, .002) and selection[4].lower() == hashes['observations'],
            f'{day}: wrong seed, sample fraction or observations hash')
    argv = command(day / 'loop10-service-command.txt')
    require('scripts/taxi_policy_service.py' in argv and option(argv, '--sim-date') == sim_date,
            f'{day}: wrong service invocation')
    path_option(argv, '--output-dir', day)
    for name in ('forecasts', 'observations'):
        path_option(argv, '--' + name, files[name])
    return selection


def eta_settings(folder, argv, cap):
    require(option(argv, '-taxiLoopEtaDiagnostics') == 'true' and
            number(option(argv, '-taxiLoopMinutesPerSecond'), folder) == RATE,
            f'{folder}: wrong ETA command settings')
    _, rows = read_csv(folder / 'eta_settings.csv')
    require(len(rows) == 1, f'{folder}: expected one ETA settings row')
    row = rows[0]
    require(number(row['sim_minutes_per_second'], folder) == RATE and
            number(row['step_seconds'], folder) == 1 / 30 and
            number(row['vehicle_speed'], folder) == 16 and
            (Decimal(row['max_eta_minutes']) == cap if cap else row['max_eta_minutes'] == ''),
            f'{folder}: wrong actual ETA settings')


def capped_evidence(folder, data, cap):
    """Reconcile the non-filtered candidate and terminal logs with load_mode."""
    def key(row):
        t = integer(row['decision_minute'], folder)
        taxi, origin, dest = (row[f] for f in ('taxi', 'origin', 'destination'))
        require(t in TIMES and taxi in data['fleet'] and origin in POINTS and
                dest in POINTS and origin != dest, f'{folder}: invalid candidate key')
        return t, taxi, origin, dest

    seen, started_ticks, accepted = set(), set(), {}
    previous = -1
    _, candidates = read_csv(folder / 'eta_candidates.csv')
    for row in candidates:
        k = key(row)
        t = k[0]
        require(cap and k not in seen and t not in started_ticks and t >= previous,
                f'{folder}: unexpected or out-of-order ETA candidate {k}')
        seen.add(k)
        previous = t
        eta = Decimal(row['unimpeded_eta_minutes'] or 'NaN')
        limit = min(cap, 1350 - t)
        require(Decimal(row['max_eta_minutes']) == limit, f'{folder}: wrong ETA cap at {k}')
        decision = ('invalid_eta' if not eta.is_finite() or eta <= 0 else
                    'over_limit' if eta > limit else 'started')
        require(row['decision'] == decision, f'{folder}: wrong ETA decision at {k}')
        if decision == 'started':
            accepted[k] = row
            started_ticks.add(t)

    _, events = read_csv(folder / 'reposition.csv')
    starts = {key(row) for row in events if row['event'] == 'started'}
    arrivals = {key(row): number(row['event_minute'], folder)
                for row in events if row['event'] == 'arrived'}
    require(starts == accepted.keys() and len(starts) == data['starts'] and
            len(arrivals) == data['arrivals'] and arrivals.keys() <= starts,
            f'{folder}: candidate starts/arrivals disagree with reposition events')
    _, trips = read_csv(folder / 'eta_trips.csv')
    seen.clear()
    for row in trips:
        k = key(row)
        require(k in starts and k not in seen, f'{folder}: unexpected ETA trip {k}')
        seen.add(k)
        require(row['outcome'] == ('arrived' if k in arrivals else 'cutoff') and
                number(row['event_minute'], folder) == arrivals.get(k, 1350) and
                all(row[f] == accepted[k][f] for f in ('route_units', 'unimpeded_eta_minutes')),
                f'{folder}: inconsistent ETA trip {k}')
    require(seen == starts, f'{folder}: missing ETA trips')
    return dict(started=len(starts), cutoff=len(starts) - len(arrivals))


def arm(day, label, selection, files, calls, predictions):
    mode = 'baseline' if label == OFF else 'policy'
    folder = day / mode
    cap = None if label == OFF else 15 if label == SHORT else 30
    preset = 0 if label == OFF else 3
    argv = command(folder / 'unity-command.txt')
    require(argv[0] and not argv[0].startswith('-'), f'{folder}: missing Unity executable')
    argv = argv[1:]
    require(option(argv, '-taxiLoopMode') == mode and
            option(argv, '-taxiLoopSimDate') == selection[0], f'{folder}: wrong mode/date')
    path_option(argv, '-taxiLoopOut', folder)
    path_option(argv, '-taxiLoopCalls', files['calls'])
    for flag, expected in (('-taxiLoopPreset', '3' if preset else None),
                           (FLAG, 'true' if label == REMAINING else None)):
        require(option(argv, flag) == expected if expected else flag not in argv,
                f'{folder}: wrong {flag}')
    require(Decimal(option(argv, CAP)) == cap if cap else CAP not in argv,
            f'{folder}: wrong cap argument')
    eta_settings(folder, argv, cap)
    data = load_mode(day, mode, selection)
    require(data['policy_source'] == 'sidecar' and set(data['policies'].values()) == {preset},
            f'{folder}: wrong actual preset')
    check_expected_calls(data['calls'], calls, folder)
    logged = data['predictions']
    require(logged.keys() == predictions.keys() and
            all(abs(logged[k] - value) <= 1e-12 for k, value in predictions.items()),
            f'{folder}: forecasts differ from frozen input')
    remain_log = folder / 'remaining_demand_candidates.csv'
    if label == REMAINING:
        counts = candidate_evidence(folder, data, predictions)
    else:
        if remain_log.exists():
            require(not read_csv(remain_log)[1], f'{folder}: unexpected remaining decisions')
        counts = capped_evidence(folder, data, cap)
    require(counts['started'] == data['starts'] and
            counts['cutoff'] == data['starts'] - data['arrivals'],
            f'{folder}: ETA outcomes disagree with run')
    names = ('eta_settings.csv', 'eta_candidates.csv', 'eta_trips.csv', 'unity-command.txt',
             'events.csv', 'fleet.csv', 'reposition.csv', 'run.csv', 'ticks.csv',
             'predictions.csv', 'policies.csv')
    if remain_log.exists():
        names += (remain_log.name,)
    return data, dict(eta=counts, artifacts_sha256={name: file_sha256(folder / name) for name in names})


def service(row):
    return row[UNPICKED], row[WAIT]


def difference(row, reference, keys, suffix):
    return {key + suffix: (None if row[key] is None or reference[key] is None
                           else row[key] - reference[key]) for key in keys}


def cohort(minute):
    return 'AM' if 420 <= minute < 600 else 'PM' if 960 <= minute < 1140 else 'other'


def service_totals(rows):
    n = sum(row[N] for row in rows)
    total = math.fsum(row[TOTAL] for row in rows)
    return {N: n, TOTAL: total, WAIT: total / n if n else None,
            UNPICKED: sum(row[UNPICKED] for row in rows) if n else None}


def cohort_stats(calls):
    n = len(calls)
    total = math.fsum(wait_through_cutoff(call, 1350) for call in calls)
    return {N: n, TOTAL: total, WAIT: total / n if n else None,
            UNPICKED: sum('picked_up' not in call for call in calls) if n else None}


def csv_output(path, rows):
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k: 'NA' if v is None else v for k, v in row.items()} for row in rows)


def summarize(args):
    roots = tuple(p.resolve() for p in (args.control, args.remaining, args.short, args.inputs))
    require(len(set(roots)) == len(roots), 'run and input roots must be distinct')
    for root in roots:
        require(root.is_dir(), f'{root}: missing directory')
        dated = {p.name for p in root.iterdir() if len(p.name) == 10 and
                 p.name[:4].isdigit() and p.name[4] == '-' and p.name[7] == '-'}
        require(dated == set(DATES), f'{root}: expected exactly the seven Loop12 dates')
    output = args.output_dir
    require(not output.exists() and not output.is_symlink(), f'{output}: output must be new')
    rate = read_json(args.scale_file)['minutes_per_second']
    require(type(rate) in (int, float) and rate == RATE, 'wrong frozen scale rate')
    scale_hash = file_sha256(args.scale_file)
    observations_hash = file_sha256(args.observations)
    daily, cohorts, evidence, sessions = [], [], {}, {}
    for sim_date in DATES:
        kind = 'weekend' if date.fromisoformat(sim_date).weekday() >= 5 else 'weekday'
        inputs = roots[3] / sim_date
        files = dict(calls=inputs / 'calls.csv', forecasts=inputs / 'predictions.csv',
                     observations=args.observations)
        hashes = {k: file_sha256(p) for k, p in files.items()}
        require(hashes['observations'] == observations_hash, 'observations changed during validation')
        calls = read_expected_calls(files['calls'])
        predictions = read_predictions(files['forecasts'], sim_date)
        loaded, artifacts, day_sessions = {}, {}, {}
        for root, labels in zip(roots, ((OFF, P3), (REMAINING,), (SHORT,))):
            day = root / sim_date
            selection = group(day, sim_date, files, hashes, scale_hash)
            session = selection[3].lower()
            require(session not in sessions or sessions[session] == sim_date,
                    f'{day}: service session reused across dates')
            sessions[session] = sim_date
            if labels == (OFF, P3):
                argv = command(day / 'loop10-compare-command.txt')
                require('scripts/compare_taxi_policy.py' in argv and option(argv, '--sim-date') == sim_date,
                        f'{day}: wrong comparator invocation')
                path_option(argv, '--run-dir', day)
                for name, source in files.items():
                    path_option(argv, '--expected-' + name, source)
            else:
                require(not (day / 'baseline' / 'run.csv').exists(),
                        f'{day}: expected policy-only evidence')
            for label in labels:
                try:
                    loaded[label], artifacts[label] = arm(day, label, selection, files, calls, predictions)
                except (CheckError, OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
                    raise CheckError(f'{day} {label}: {exc}') from exc
                day_sessions[label] = session
        off = loaded[OFF]
        for label, data in loaded.items():
            require(call_inputs(data['calls']) == call_inputs(off['calls']),
                    f'{sim_date} {label}: requested calls differ from OFF')
            require(all(tick['request_count'] == off['ticks'][k]['request_count']
                        for k, tick in data['ticks'].items()), f'{sim_date} {label}: request ticks differ')
            require(all(abs(v - off['predictions'][k]) <= 1e-12 for k, v in data['predictions'].items()),
                    f'{sim_date} {label}: forecasts differ from OFF')
        # A pair on opposite sides of the source tolerance can still differ.
        for i, label in enumerate(LABELS):
            for other in LABELS[:i]:
                require(all(abs(v - loaded[other]['predictions'][k]) <= 1e-12
                            for k, v in loaded[label]['predictions'].items()),
                        f'{sim_date}: forecasts differ between {label} and {other}')
        evidence[sim_date] = dict(inputs_sha256=hashes, sessions=day_sessions, arms=artifacts)
        values = {label: metrics(data) for label, data in loaded.items()}
        require(values[OFF][N] > 0, f'{sim_date}: undefined all-call mean wait')
        for label, row in values.items():
            service_ok = service(row) <= service(values[OFF]) if label in VARIANTS else None
            distance_ok = row[DIST] < values[P3][DIST] if label in VARIANTS else None
            daily.append(dict(date=sim_date, day_type=kind, arm=label, **row,
                              reposition_cutoff=row[STARTS] - row[ARRIVALS],
                              service_ok=service_ok, distance_ok=distance_ok,
                              daily_gate=service_ok and distance_ok,
                              **difference(row, values[OFF], (UNPICKED, WAIT, DIST), '_vs_off'),
                              **difference(row, values[P3], (UNPICKED, WAIT, DIST), '_vs_p3_30'),
                              **difference(row, values[REMAINING], (UNPICKED, WAIT, DIST), '_vs_loop11_30')))
        for name in COHORTS:
            values = {label: cohort_stats([call for cid, call in data['calls'].items()
                                           if cohort(calls[cid][0]) == name])
                      for label, data in loaded.items()}
            for label, row in values.items():
                cohorts.append(dict(date=sim_date, day_type=kind, arm=label, cohort=name, **row,
                                    **difference(row, values[OFF], (UNPICKED, WAIT), '_vs_off')))

    pooled = {label: service_totals([row for row in daily if row['arm'] == label]) for label in LABELS}
    for label, result in pooled.items():
        rows = [row for row in daily if row['arm'] == label]
        for key in (DIST, 'pickup_approach_units', 'reposition_units', STARTS, ARRIVALS, 'reposition_cutoff'):
            result[key] = sum(row[key] for row in rows)
        result['worst_service_date'] = max(
            rows, key=lambda r: (r[UNPICKED + '_vs_off'], r[WAIT + '_vs_off']))['date']
        least = max(rows, key=lambda row: row[DIST + '_vs_p3_30'])
        result['min_savings_date'] = least['date']
        result['min_savings_vs_p3_30'] = -least[DIST + '_vs_p3_30']
        result['daily_gates_passed'] = sum(row['daily_gate'] for row in rows) if label in VARIANTS else None
        result['adoption_gate'] = (result['daily_gates_passed'] == len(DATES) and
                                   service(result) < service(pooled[OFF])) if label in VARIANTS else None
        result['day_types'] = {kind: service_totals([r for r in rows if r['day_type'] == kind])
                               for kind in ('weekday', 'weekend')}
        result['cohorts'] = {name: service_totals([r for r in cohorts if r['arm'] == label and r['cohort'] == name])
                             for name in COHORTS}
    recommendation = next((label for label in (SHORT, REMAINING) if pooled[label]['adoption_gate']), 'none')
    summary = dict(status='validated', recommendation=recommendation, dates=DATES,
                   end_minute=1350, minutes_per_second=RATE, scale_sha256=scale_hash,
                   cohort_time_basis='Frozen scheduled request minute',
                   policies=pooled, evidence=evidence)
    encoded = json.dumps(summary, indent=2, allow_nan=False) + '\n'
    output.mkdir(parents=True, exist_ok=False)
    csv_output(output / 'loop12_daily.csv', daily)
    csv_output(output / 'loop12_cohorts.csv', cohorts)
    with (output / 'loop12_summary.json').open('x', encoding='utf-8') as stream:
        stream.write(encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('control', 'remaining', 'short', 'inputs', 'observations', 'scale-file', 'output-dir'):
        parser.add_argument('--' + name, type=Path, required=True)
    try:
        summarize(parser.parse_args())
    except (CheckError, OSError, ValueError, KeyError, TypeError, ArithmeticError, csv.Error) as exc:
        parser.exit(1, f'Loop12 validation failed; verdict withheld: {exc}\n')


if __name__ == '__main__':
    main()
