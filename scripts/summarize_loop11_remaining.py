#!/usr/bin/env python3
"""Validate Loop 11 against frozen Loop 10 evidence before reporting a verdict."""
import argparse
import csv
import json
import math
from pathlib import Path

from compare_taxi_policy import (
    CheckError, POINTS, TIMES, call_inputs, check_expected_calls, file_sha256,
    integer, load_mode, metrics, number, read_csv, read_expected_calls,
    read_predictions, read_selection, require,
)
from summarize_loop10_scale import DATES, option, read_json, settings

HEADER = ('decision_minute taxi origin destination eta_minutes included_buckets '
          'remaining_demand dest_idle dest_inbound residual threshold decision').split()
REJECT = 'insufficient_remaining_demand'
FLAG = '-taxiLoopRemainingDemandFilter'
REPLAY = ('events.csv', 'reposition.csv', 'fleet.csv', 'predictions.csv')
RATE = 0.23251647577353432


def command(path):
    argv = read_json(path)
    require(isinstance(argv, list) and argv and all(isinstance(s, str) for s in argv),
            f'{path}: expected command JSON array')
    return argv


def text(path):
    return path.read_text(encoding='utf-8-sig').strip()


def validate_group(day, date, files, hashes, scale_hash, compare):
    require(text(day / 'loop10-unity.complete') == date and
            text(day / 'loop10-scale.sha256').lower() == scale_hash,
            f'{day}: incomplete or wrong scale')
    selection = read_selection(day / 'selection.json', hashes['forecasts'], date)
    require(selection[4].lower() == hashes['observations'], f'{day}: wrong observations SHA')
    service = command(day / 'loop10-service-command.txt')
    require('scripts/taxi_policy_service.py' in service and option(service, '--sim-date') == date
            and Path(option(service, '--output-dir')).resolve() == day.resolve(),
            f'{day}: wrong service invocation')
    for flag, source in (('--forecasts', 'forecasts'), ('--observations', 'observations')):
        require(Path(option(service, flag)).resolve() == files[source].resolve(),
                f'{day}: wrong service {flag}')
    if compare:
        argv = command(day / 'loop10-compare-command.txt')
        require('scripts/compare_taxi_policy.py' in argv and option(argv, '--sim-date') == date
                and Path(option(argv, '--run-dir')).resolve() == day.resolve(),
                f'{day}: wrong comparator invocation')
        for source in files:
            require(Path(option(argv, '--expected-' + source)).resolve() == files[source].resolve(),
                    f'{day}: wrong comparator {source}')
    return selection


def load_arm(day, mode, selection, files, calls, predictions, remaining):
    folder = day / mode
    argv = command(folder / 'unity-command.txt')
    require(option(argv, '-taxiLoopMode') == mode and
            option(argv, '-taxiLoopSimDate') == selection[0] and
            Path(option(argv, '-taxiLoopOut')).resolve() == folder.resolve() and
            Path(option(argv, '-taxiLoopCalls')).resolve() == files['calls'].resolve(),
            f'{folder}: wrong Unity lineage')
    require(option(argv, FLAG) == 'true' if remaining else FLAG not in argv,
            f'{folder}: wrong remaining-demand/forecast-buckets flag')
    preset = 3 if mode == 'policy' else 0
    require(option(argv, '-taxiLoopPreset') == '3' if preset else '-taxiLoopPreset' not in argv,
            f'{folder}: wrong preset argument')
    settings(folder, RATE, bool(preset))
    data = load_mode(day, mode, selection)
    require(data['policy_source'] == 'sidecar' and set(data['policies'].values()) == {preset},
            f'{folder}: wrong policy sidecar')
    check_expected_calls(data['calls'], calls, folder)
    logged = data['predictions']
    require(logged.keys() == predictions.keys() and
            all(abs(logged[k] - v) <= 1e-12 for k, v in predictions.items()),
            f'{folder}: predictions differ from frozen source')
    return data


def candidate_evidence(folder, data, predictions):
    def key(row):
        t = integer(row['decision_minute'], folder)
        taxi, origin, dest = (row[f] for f in ('taxi', 'origin', 'destination'))
        require(t in TIMES and taxi in data['fleet'] and origin in POINTS and
                dest in POINTS and origin != dest, f'{folder}: invalid candidate key {row}')
        return t, taxi, origin, dest

    admitted, seen, started_ticks = {}, set(), set()
    _, eta_rows = read_csv(folder / 'eta_candidates.csv')
    previous = -1
    for row in eta_rows:
        k = key(row)
        t = k[0]
        require(k not in seen and t not in started_ticks and t >= previous,
                f'{folder}: duplicate or out-of-order ETA candidate {k}')
        seen.add(k)
        previous = t
        eta = float(row['unimpeded_eta_minutes'] or 'nan')
        limit = min(30, 1350 - t)
        require(number(row['max_eta_minutes'], folder) == limit, f'{folder}: wrong cap at {k}')
        decision = row['decision']
        allowed = (('invalid_eta',) if not math.isfinite(eta) or eta <= 0 else
                   ('over_limit',) if eta > limit else ('started', REJECT))
        require(decision in allowed, f'{folder}: inconsistent ETA admission at {k}')
        if len(allowed) == 2:
            admitted[k] = row
        if decision == 'started':
            started_ticks.add(t)

    _, remaining = read_csv(folder / 'remaining_demand_candidates.csv', HEADER)
    require(len(remaining) == len(admitted), f'{folder}: missing or extra remaining candidates')
    starts, rejects = {}, set()
    fallback = 0
    for row, expected_key in zip(remaining, admitted):
        k = key(row)
        require(k == expected_key, f'{folder}: remaining candidates disagree with ETA order at {k}')
        t, _, _, dest = k
        eta_row = admitted[k]
        eta = number(row['eta_minutes'], folder)
        require(eta == float(eta_row['unimpeded_eta_minutes']), f'{folder}: ETA mismatch at {k}')
        tick = data['ticks'][t, dest]
        idle, inbound = tick['idle_taxis'], tick['inbound_taxis']
        total, count = 0.0, 0
        for i in range(6):
            if eta <= 5 * i:
                total += predictions[t, dest, 5 * (i + 1)]
                count += 1
        residual = total - idle - inbound
        decision = 'started' if residual >= .08 else REJECT
        require(row['decision'] == eta_row['decision'] == decision,
                f'{folder}: incorrect remaining decision at {k}')
        for field, expected in (('dest_idle', idle), ('dest_inbound', inbound),
                                ('included_buckets', count), ('threshold', .08)):
            require(number(row[field], folder) == expected, f'{folder}: wrong {field} at {k}')
        for field, expected in (('remaining_demand', total), ('residual', residual)):
            require(abs(number(row[field], folder) - expected) <= 1e-12,
                    f'{folder}: wrong {field} at {k}')
        if decision == 'started':
            starts[k] = eta_row
            fallback += t in rejects
        else:
            rejects.add(t)

    _, events = read_csv(folder / 'reposition.csv')
    departures = {key(row) for row in events if row['event'] == 'started'}
    arrivals = {key(row): number(row['event_minute'], folder)
                for row in events if row['event'] == 'arrived'}
    require(departures == starts.keys(), f'{folder}: candidate starts differ from reposition events')
    _, trips = read_csv(folder / 'eta_trips.csv')
    seen.clear()
    for row in trips:
        k = key(row)
        require(k in starts and k not in seen, f'{folder}: unexpected ETA trip {k}')
        seen.add(k)
        require(row['outcome'] == ('arrived' if k in arrivals else 'cutoff') and
                number(row['event_minute'], folder) == arrivals.get(k, 1350) and
                all(row[f] == starts[k][f] for f in ('route_units', 'unimpeded_eta_minutes')),
                f'{folder}: inconsistent ETA trip {k}')
    require(seen == departures, f'{folder}: missing ETA trips')
    return dict(started=len(starts), rejected=len(remaining) - len(starts),
                fallback_observed=fallback, cutoff=len(starts) - len(arrivals),
                arrivals_at_cutoff=sum(t == 1350 for t in arrivals.values()))


def summarize(args):
    roots = [p.resolve() for p in (args.reference, args.control, args.variant)]
    require(len(set(roots)) == 3, 'reference, control and variant must be distinct')
    require(args.inputs.resolve() == (args.reference / 'inputs').resolve() and
            text(args.inputs / 'loop10-inputs.complete').split() == list(DATES),
            'expected completed reference frozen inputs')
    rate = read_json(args.scale_file)['minutes_per_second']
    require(type(rate) in (float, int) and rate == RATE, 'wrong frozen rate')
    scale_hash = file_sha256(args.scale_file)
    evidence, report, sessions = {}, [], set()
    for date, expected_starts in zip(DATES, (57, 48)):
        files = dict(calls=args.inputs / date / 'calls.csv', forecasts=args.inputs / date / 'predictions.csv',
                     observations=args.observations)
        hashes = {k: file_sha256(p) for k, p in files.items()}
        calls = read_expected_calls(files['calls'])
        predictions = read_predictions(files['forecasts'], date)
        arms, artifacts, day_sessions = {}, {}, {}
        for label, root in zip(('reference', 'control', 'variant'), roots):
            day = root / date
            variant = label == 'variant'
            selection = validate_group(day, date, files, hashes, scale_hash, not variant)
            session = selection[3].lower()
            require(session not in sessions, f'{day}: reused service session')
            sessions.add(session)
            day_sessions[label] = session
            if variant:
                require(not (day / 'baseline' / 'run.csv').exists(), f'{day}: not policy-only')
            for mode in (('policy',) if variant else ('baseline', 'policy')):
                data = load_arm(day, mode, selection, files, calls, predictions, variant)
                arm = label, mode
                arms[arm] = data
                artifacts[arm] = {name: file_sha256(day / mode / name) for name in REPLAY}
                if label == 'control':
                    require(artifacts[arm] == artifacts['reference', mode],
                            f'{day / mode}: nondeterministic replay; verdict withheld')
                if not variant and mode == 'policy':
                    require(data['starts'] == expected_starts, f'{day}: expected {expected_starts} P3 starts')
        off, p3, variant_data = (arms[k] for k in (('control', 'baseline'), ('control', 'policy'),
                                                    ('variant', 'policy')))
        require(call_inputs(off['calls']) == call_inputs(p3['calls']) == call_inputs(variant_data['calls']),
                f'{date}: arms differ in requested calls')
        for k in off['ticks']:
            require(off['ticks'][k]['request_count'] == p3['ticks'][k]['request_count'] ==
                    variant_data['ticks'][k]['request_count'], f'{date}: request count differs at {k}')
        folder = roots[2] / date / 'policy'
        counts = candidate_evidence(folder, variant_data, predictions)
        variant_hashes = artifacts['variant', 'policy']
        for name in ('ticks.csv', 'run.csv', 'eta_settings.csv', 'unity-command.txt',
                     'policies.csv', 'remaining_demand_candidates.csv', 'eta_candidates.csv', 'eta_trips.csv'):
            variant_hashes[name] = file_sha256(folder / name)
        keys = ('requested_calls', 'unpicked_calls', 'all_calls_wait_mean_minutes',
                'nonrevenue_units', 'reposition_departures', 'reposition_arrivals')
        values = []
        for arm in (off, p3, variant_data):
            result = metrics(arm)
            values.append(tuple(result[k] for k in keys))
        a, b, v = values
        require(all(row[2] is not None for row in values), f'{date}: undefined mean wait')
        service_ok = v[1:3] <= a[1:3]
        deadhead_ok = v[3] < b[3]
        verdict = 'pass' if service_ok and deadhead_ok else 'fail'
        report.extend((date, label, *row, verdict) for label, row in zip(('OFF', 'P3', 'remaining'), values))
        evidence[date] = dict(inputs_sha256=hashes, sessions=day_sessions, counts=counts,
                              artifacts_sha256={'/'.join(k): h for k, h in artifacts.items()},
                              service_ok=service_ok, deadhead_ok=deadhead_ok, verdict=verdict)
    adopt = all(day['verdict'] == 'pass' for day in evidence.values())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / 'loop11_comparison.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow('date arm n_requests unpicked mean_wait deadhead starts arrivals day_verdict'.split())
        writer.writerows(report)
    (args.output_dir / 'loop11_evidence.json').write_text(
        json.dumps(dict(scale_sha256=scale_hash, days=evidence, recommend_adoption=adopt),
                   indent=2, allow_nan=False) + '\n', encoding='utf-8')
    for date, day in evidence.items():
        print(f'{date}: {day["verdict"]}; ' + ', '.join(f'{k}={v}' for k, v in day['counts'].items()))
    print('Loop 11: ' + ('recommend adoption' if adopt else 'do not recommend adoption'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('control', 'variant', 'reference', 'inputs', 'observations', 'scale-file', 'output-dir'):
        parser.add_argument('--' + name, required=True, type=Path)
    try:
        summarize(parser.parse_args())
    except (CheckError, OSError, ValueError, KeyError, TypeError, ArithmeticError, csv.Error) as exc:
        parser.exit(1, f'Loop 11 check failed; verdict withheld: {exc}\n')


if __name__ == '__main__':
    main()
