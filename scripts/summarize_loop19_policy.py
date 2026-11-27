#!/usr/bin/env python3
"""Summarize the two registered Loop19 holdout pairs, without modifying them.

The independent SHA-256 arguments are the approved values supplied to the
holdout runner, not hashes calculated for the purpose of approving these files.
Comparison is performed in temporary copies because compare() writes reports.
A completion marker is evidence that the runner finished, not a cryptographic
attestation of the Unity executable or of the runner itself.
"""

import argparse
import contextlib
import csv
import hashlib
import json
import math
import re
import shutil
import sys
import tempfile
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

import compare_taxi_policy as comparator
import select_loop19_policy as selector

DATES = ('2025-02-15', '2025-02-16')
PROTOCOL_SHA = '1eb984eceb9e5863c30fc63af033a6a39011dcc49e046ac09736757ac21ad2e7'
CANDIDATES = {'P3/30': (30, False), 'Loop11/30': (30, True), 'P3/15': (15, False)}
METRICS = ('requested_calls', 'unpicked_calls', 'all_calls_wait_total_minutes', 'nonrevenue_units')


class Error(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Error(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def check_hash(path, expected):
    require(isinstance(expected, str) and re.fullmatch(r'[0-9a-fA-F]{64}', expected) is not None,
            f'{path}: invalid expected SHA-256')
    actual = digest(path)
    require(actual == expected.lower(), f'{path}: SHA-256 mismatch')
    return actual


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'duplicate JSON key: {key}')
        result[key] = value
    return result


def reject_constant(value):
    raise Error(f'invalid JSON constant: {value}')


def read_json(path):
    with Path(path).open(encoding='utf-8-sig') as stream:
        obj = json.load(stream, object_pairs_hook=unique_object, parse_constant=reject_constant)
    require(isinstance(obj, dict), f'{path}: expected JSON object')
    return obj


def read_table(path, header=None):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames
        require(fields is not None and len(fields) == len(set(fields)), f'{path}: invalid header')
        if header is not None:
            require(fields == header, f'{path}: unexpected header')
        rows = []
        for row in reader:
            require(None not in row and all(v is not None for v in row.values()),
                    f'{path}:{reader.line_num}: invalid column count')
            rows.append(row)
    return fields, rows


def number(text, where):
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError, TypeError):
        raise Error(f'{where}: invalid number') from None
    require(value.is_finite() and value >= 0, f'{where}: negative or non-finite number')
    return value


def load_metrics(path):
    _, rows = read_table(path, ['metric', 'baseline', 'policy', 'delta_policy_minus_baseline'])
    by_name = {}
    for row in rows:
        name = row['metric']
        require(name not in by_name, f'{path}: duplicate metric {name}')
        by_name[name] = row
    require(all(k in by_name for k in METRICS), f'{path}: missing required metric')
    result = {}
    for label, column in (('baseline', 'baseline'), ('active', 'policy')):
        values = {key: number(by_name[key][column], f'{path}: {key}/{column}') for key in METRICS}
        for key in ('requested_calls', 'unpicked_calls'):
            require(values[key] == values[key].to_integral_value(), f'{path}: noninteger {key}')
            values[key] = int(values[key])
        require(values['unpicked_calls'] <= values['requested_calls'], f'{path}: too many unpicked')
        result[label] = values
    require(result['baseline']['requested_calls'] == result['active']['requested_calls'],
            f'{path}: unpaired requested counts')
    return result


def check_settings(path, cap, active):
    fields, rows = read_table(path)
    needed = {'sim_minutes_per_second', 'vehicle_speed', 'step_seconds', 'max_eta_minutes'}
    require(needed.issubset(fields) and len(rows) == 1, f'{path}: missing settings or invalid row count')
    row = rows[0]
    require(number(row['sim_minutes_per_second'], path) == Decimal('0.23251647577353432'),
            f'{path}: incorrect scale')
    require(number(row['vehicle_speed'], path) == Decimal(16), f'{path}: incorrect speed')
    # Match the runner's binary-double comparison of 1/30.
    try:
        step = float(row['step_seconds'])
    except ValueError:
        raise Error(f'{path}: invalid step') from None
    require(math.isfinite(step) and step == 1.0 / 30.0, f'{path}: incorrect step')
    if active:
        require(number(row['max_eta_minutes'], path) == cap, f'{path}: incorrect ETA cap')
    else:
        require(row['max_eta_minutes'] == '', f'{path}: baseline ETA must be blank')


def check_unity_command(path, date, mode, cap, remaining):
    with path.open(encoding='utf-8-sig') as stream:
        argv = json.load(stream, object_pairs_hook=unique_object, parse_constant=reject_constant)
    require(isinstance(argv, list) and all(isinstance(v, str) for v in argv), f'{path}: invalid argv')
    def flag(name, expected):
        require(argv.count(name) == 1 and argv.index(name) + 1 < len(argv) and
                argv[argv.index(name) + 1] == expected, f'{path}: invalid {name}')
    flag('-executeMethod', 'TaxiPolicySmoke.Run')
    flag('-taxiLoopMode', mode)
    flag('-taxiLoopSimDate', date)
    flag('-taxiLoopMinutesPerSecond', '0.23251647577353432')
    flag('-taxiLoopEtaDiagnostics', 'true')
    if mode == 'policy':
        flag('-taxiLoopPreset', '3')
        flag('-taxiLoopMaxRepositionMinutes', str(cap))
        if remaining:
            flag('-taxiLoopRemainingDemandFilter', 'true')
        else:
            require('-taxiLoopRemainingDemandFilter' not in argv, f'{path}: unexpected filter')
    else:
        require(all(k not in argv for k in ('-taxiLoopPreset', '-taxiLoopMaxRepositionMinutes',
                                            '-taxiLoopRemainingDemandFilter')),
                f'{path}: unexpected baseline policy flags')


def copied_pair(day, destination):
    destination.mkdir()
    shutil.copyfile(day / 'selection.json', destination / 'selection.json')
    for mode in ('baseline', 'policy'):
        (destination / mode).mkdir()
        for name in ('policies.csv', 'run.csv', 'fleet.csv', 'events.csv', 'ticks.csv',
                     'predictions.csv', 'reposition.csv'):
            shutil.copyfile(day / mode / name, destination / mode / name)


def validate_inputs(args):
    lock_hash = check_hash(args.policy_lock, args.lock_sha256)
    check_hash(args.protocol, PROTOCOL_SHA)
    check_hash(args.counts_manifest, args.counts_manifest_sha256)
    check_hash(args.e1_provenance, args.e1_provenance_sha256)
    lock = read_json(args.policy_lock)
    embedded = lock.get('sha256')
    unsigned = dict(lock)
    unsigned.pop('sha256', None)
    require(isinstance(embedded, str) and embedded == hashlib.sha256(selector.canonical(unsigned)).hexdigest(),
            'lock canonical self hash mismatch')
    require(lock.get('schema') == 'loop19-policy-lock-v1', 'unexpected lock schema')
    selected = lock.get('selected_active_challenger')
    require(selected in CANDIDATES, 'lock has no recognized active finalist')
    holdout = lock.get('holdout')
    require(isinstance(holdout, dict) and holdout.get('outcomes_used') is False and
            holdout.get('date_ids') == list(DATES) and
            holdout.get('actual_arm_ids') == ['OFF', selected] and
            holdout.get('comparator_roles') == {'baseline': 'OFF', 'selected_active_challenger': selected},
            'unexpected lock holdout roles')
    require(lock.get('protocol_sha256') == PROTOCOL_SHA, 'lock does not bind registered protocol')
    protocol = read_json(args.protocol)
    require(protocol.get('protocol') == 'loop19-v1' and
            protocol.get('registration') == 'registered_before_scoring' and
            protocol.get('contains_outcomes') is False, 'invalid registered protocol')
    manifest = read_json(args.counts_manifest)
    require(manifest.get('protocol') == 'loop19-v1' and
            manifest.get('selected_active_challenger') == selected and
            manifest.get('cost_guard_feasible_attested_by_lock') is True,
            'counts manifest does not attest the eligible locked finalist')
    hashes = manifest.get('sha256')
    require(isinstance(hashes, dict) and hashes.get('candidate_lock', '').lower() == lock_hash and
            hashes.get('protocol', '').lower() == PROTOCOL_SHA, 'manifest lock/protocol binding mismatch')
    counts_hash = check_hash(args.counts, hashes.get('output'))
    e1 = read_json(args.e1_provenance)
    require(e1.get('input_sha256', '').lower() == counts_hash, 'E1 does not bind counts')
    forecasts = e1.get('forecasts')
    require(isinstance(forecasts, dict), 'missing E1 forecasts')
    calls_hashes = dict(zip(DATES, (args.feb15_calls_sha256, args.feb16_calls_sha256)))
    inputs = {}
    for date in DATES:
        calls = args.holdout_root / 'inputs' / date / 'calls.csv'
        forecast = args.holdout_root / 'e1' / date / 'predictions.csv'
        ch = check_hash(calls, calls_hashes[date])
        entry = forecasts.get(date)
        require(isinstance(entry, dict), f'{date}: missing E1 provenance')
        fh = check_hash(forecast, entry.get('sha256'))
        inputs[date] = (calls, forecast, ch, fh)
    # Snapshot all externally approved and derived input artifacts for rechecking.
    snapshot = {str(p): digest(p) for p in (args.policy_lock, args.protocol, args.counts,
                 args.counts_manifest, args.e1_provenance)}
    for calls, forecast, ch, fh in inputs.values():
        snapshot[str(calls)] = ch
        snapshot[str(forecast)] = fh
    return selected, lock_hash, counts_hash, inputs, snapshot


def run(args):
    selected, lock_hash, counts_hash, inputs, snapshot = validate_inputs(args)
    cap, remaining = CANDIDATES[selected]
    results = {}
    with tempfile.TemporaryDirectory(prefix='loop19-compare-') as temp:
        for date in DATES:
            day = args.holdout_root / 'unity' / date
            marker = (day / 'loop19-unity.complete').read_text(encoding='utf-8-sig').strip()
            require(marker == date, f'{day}: missing or invalid completion marker')
            lineage = read_json(day / 'lineage.json')
            require(lineage.get('date') == date and lineage.get('lock_sha256', '').lower() == lock_hash and
                    lineage.get('selected_active_challenger') == selected and lineage.get('seed') == 1907 and
                    str(lineage.get('sample_fraction')) == '0.002' and
                    str(lineage.get('minutes_per_second')) == '0.23251647577353432',
                    f'{day}: invalid runner lineage')
            sources = lineage.get('source_sha256')
            require(isinstance(sources, dict) and all(isinstance(v, str) for v in sources.values()),
                    f'{day}: missing source snapshot')
            source_hashes = {v.lower() for v in sources.values()}
            require(set(snapshot.values()).issubset(source_hashes), f'{day}: source snapshot mismatch')
            for mode in ('baseline', 'policy'):
                arm = day / mode
                check_settings(arm / 'eta_settings.csv', cap, mode == 'policy')
                check_unity_command(arm / 'unity.argv.json', date, mode, cap, remaining)
                require((arm / 'unity.stdout.log').is_file() and (arm / 'unity.stderr.log').is_file(),
                        f'{arm}: missing Unity runner logs')
            if remaining:
                audit = day / 'policy' / 'remaining_demand_candidates.csv'
                require(audit.is_file() and audit.stat().st_size > 0, f'{audit}: missing audit')
            copy = Path(temp) / date
            copied_pair(day, copy)
            calls, forecast, _, _ = inputs[date]
            expected_calls = comparator.read_expected_calls(calls)
            # compare() validates both modes, frozen E1, expected calls and observations.
            with contextlib.redirect_stdout(sys.stderr):
                compared = comparator.compare(copy, expected_calls=expected_calls, sim_date=date,
                                              expected_forecasts=forecast, expected_observations=args.counts)
            for mode, expected in (('baseline', 0), ('policy', 3)):
                description = comparator.policy_description(compared[mode])
                require(description['source'] == 'sidecar' and description['kind'] == 'fixed' and
                        description['presets'] == [expected], f'{day}: incorrect {mode} preset')
            results[date] = load_metrics(copy / 'comparison.csv')
            require(results[date]['baseline']['requested_calls'] > 0, f'{date}: no calls')
        for path, expected in snapshot.items():
            check_hash(path, expected)
    return selected, lock_hash, counts_hash, inputs, results


def decision(selected, lock_hash, counts_hash, inputs, results):
    pooled = {}
    for arm in ('baseline', 'active'):
        pooled[arm] = {k: sum((results[d][arm][k] for d in DATES),
                              0 if k in ('requested_calls', 'unpicked_calls') else Decimal(0))
                       for k in METRICS}
    def pair(values, arm):
        return values[arm]['unpicked_calls'], values[arm]['all_calls_wait_total_minutes']
    daily = {date: pair(results[date], 'active') <= pair(results[date], 'baseline') for date in DATES}
    strict = pair(pooled, 'active') < pair(pooled, 'baseline')
    guard = pooled['active']['nonrevenue_units'] <= Decimal('1.40') * pooled['baseline']['nonrevenue_units']
    accepted = all(daily.values()) and strict and guard
    rows = []
    for scope, values in [(date, results[date]) for date in DATES] + [('pooled', pooled)]:
        for arm in ('baseline', 'active'):
            v = values[arm]
            rows.append({'scope': scope, 'arm': arm, 'policy': 'OFF' if arm == 'baseline' else selected,
                         **{key: str(v[key]) for key in METRICS}})
    report = {
        'protocol': 'loop19-v1', 'protocol_sha256': PROTOCOL_SHA,
        'lock_sha256': lock_hash, 'selected_active_challenger': selected,
        'counts_sha256': counts_hash,
        'inputs': {d: {'calls_sha256': inputs[d][2], 'frozen_e1_sha256': inputs[d][3]} for d in DATES},
        'numerical_policy': ('Decimal arithmetic on the decimal strings written by compare() to comparison.csv; '
                             'these values already contain comparator binary-float and input logging precision. '
                             'No additional tolerance or rounding; waits are total scheduled-request-to-pickup '
                             'or cutoff minutes; distance is simulation units.'),
        'daily_nonworse': daily, 'pooled_strictly_better': strict, 'pooled_cost_guard_passed': guard,
        'cost_guard_multiplier': '1.40', 'accepted': accepted,
        'recommendation': selected if accepted else 'OFF',
        'criterion': 'met' if accepted else 'not met', 'metrics': rows,
    }
    return report, rows


def write_results(output, report, rows):
    output.mkdir(parents=True, exist_ok=True)
    json_path, csv_path = output / 'loop19_policy_summary.json', output / 'loop19_policy_summary.csv'
    require(not json_path.exists() and not csv_path.exists(), 'refusing existing summary output')
    fields = ['scope', 'arm', 'policy', *METRICS]
    # Create exclusively and publish JSON last. Roll back our files on failure.
    created = []
    try:
        with csv_path.open('x', encoding='utf-8', newline='') as stream:
            created.append(csv_path)
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        with json_path.open('x', encoding='utf-8', newline='\n') as stream:
            created.append(json_path)
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--holdout-root', type=Path, default=Path('output/sdlc/loop19/holdout'))
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--counts', type=Path, default=Path('output/sdlc/loop19/holdout/counts.csv'))
    parser.add_argument('--counts-manifest', type=Path, help='default: counts path with .json extension')
    parser.add_argument('--e1-provenance', type=Path, default=Path('output/sdlc/loop19/holdout/e1/provenance.json'))
    parser.add_argument('--policy-lock', type=Path, default=Path('output/sdlc/loop19/policy-lock.json'))
    parser.add_argument('--protocol', type=Path, default=Path('docs/results/loop19/protocol.json'))
    for name in ('lock-sha256', 'counts-manifest-sha256', 'e1-provenance-sha256',
                 'feb15-calls-sha256', 'feb16-calls-sha256'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args()
    if args.counts_manifest is None:
        args.counts_manifest = args.counts.with_suffix('.json')
    try:
        with localcontext() as ctx:
            ctx.prec = 80
            values = run(args)
            report, rows = decision(*values)
            write_results(args.output_dir, report, rows)
    except (Error, comparator.CheckError, OSError, UnicodeError, csv.Error, ValueError, TypeError, KeyError) as exc:
        print(f'Loop19 summary failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
