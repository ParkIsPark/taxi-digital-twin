#!/usr/bin/env python3
"""Validate and compare paired Unity policy experiments.

Run: py -3 scripts/compare_taxi_policy.py --run-dir <root>
     py -3 scripts/compare_taxi_policy.py --sweep-dir <root>
Distances are simulation units, not physical miles. All-call waits end at
pickup or the observation cutoff; pickup percentiles exclude unpicked calls.
A sweep describes these particular runs, not a general optimum.
"""

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from verify_unity_dispatch_log import InvalidLog, verify

POINTS = {f'{a}{b}' for a in 'ABC' for b in '123'}
TIMES = tuple(range(425, 1321, 5))
SIM_DATE = '2025-01-27'
INCENTIVE_STEP = .1
INCENTIVE_CAP = 1.5
MIN_DESTINATION_GAP = .15
# OFF still reports the legacy shadow incentive; it cannot reposition.
PRESETS = {0: (.1, 1.5, .15), 1: (.05, 1.25, .22),
           2: (.1, 1.5, .15), 3: (.2, 1.8, .08)}
EVENT_HEADER = ['event', 'call_id', 'request_minute', 'event_minute', 'origin', 'destination', 'passengers', 'taxi', 'day_type', 'seed']
REPOSITION_HEADER = ['event', 'decision_minute', 'event_minute', 'taxi', 'origin', 'destination']
FLEET_HEADER = ['taxi', 'pickup_units', 'reposition_units']
RUN_HEADER = ['mode', 'seed', 'sample_fraction', 'start_minute', 'end_minute', 'scheduled_calls', 'spawned_calls', 'completed_trips', 'sim_date', 'session_id', 'observations_sha256']
TICK_HEADER = ['decision_minute', 'point_id', 'request_count', 'idle_taxis', 'inbound_taxis', 'predicted_demand_30m', 'gap', 'multiplier']
PREDICTION_HEADER = ['point_id', 'forecast_at', 'target_time', 'horizon_minutes', 'predicted_calls']
POLICY_HEADER = ['decision_minute', 'policy_preset']
CALL_INPUT_HEADER = ['call_id', 'request_minute', 'origin', 'destination', 'passengers']
TOL = 0.00002
# Unity writes minutes to three decimals. A value rounded to a boundary can
# belong to either neighboring bucket, even though the tick uses [t-5,t).
ROUNDING = 0.000501


class CheckError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise CheckError(message)


def number(value, where):
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise CheckError(f'{where}: invalid number {value!r}') from None
    require(math.isfinite(result), f'{where}: non-finite number')
    return result


def integer(value, where):
    n = number(value, where)
    require(n.is_integer(), f'{where}: expected integer, got {value!r}')
    return int(n)


def close(a, b):
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=TOL)


def read_csv(path, header=None):
    try:
        with path.open(encoding='utf-8-sig', newline='') as stream:
            reader = csv.DictReader(stream, strict=True)
            fields = reader.fieldnames
            require(fields is not None and len(fields) == len(set(fields)), f'{path}: missing or duplicate header')
            if header is not None:
                require(fields == header, f'{path}: expected header {",".join(header)}, got {fields}')
            rows = []
            for row in reader:
                require(None not in row and all(v is not None for v in row.values()), f'{path}:{reader.line_num}: wrong field count')
                rows.append({k: v.strip() for k, v in row.items()})
            return fields, rows
    except (OSError, UnicodeError, csv.Error) as exc:
        raise CheckError(f'{path}: {exc}') from None


def read_selection(path, expected_forecasts_sha256=None, sim_date=SIM_DATE):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f'{path}: duplicate JSON key {key!r}')
            result[key] = value
        return result

    def reject_constant(value):
        raise CheckError(f'{path}: invalid JSON constant {value}')

    try:
        with path.open(encoding='utf-8') as stream:
            selection = json.load(stream, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (OSError, ValueError) as exc:
        raise CheckError(f'{path}: {exc}') from None
    require(isinstance(selection, dict), f'{path}: expected a JSON object')
    date = selection.get('sim_date', selection.get('date'))
    require(date == sim_date and selection.get('date', date) == date, f'{path}: expected simulation date {sim_date}')
    seed, sample = selection.get('seed'), selection.get('sample_fraction')
    require(type(seed) is int, f'{path}: expected integer seed')
    require(type(sample) in (int, float) and math.isfinite(sample), f'{path}: expected finite numeric sample_fraction')
    session_id = selection.get('session_id')
    require(isinstance(session_id, str) and re.fullmatch(r'[0-9a-fA-F]{32}', session_id),
            f'{path}: expected session_id as 32 hexadecimal digits')
    digest = selection.get('observations_sha256')
    require(isinstance(digest, str) and re.fullmatch(r'[0-9a-fA-F]{64}', digest),
            f'{path}: expected observations_sha256 as 64 hexadecimal digits')
    if expected_forecasts_sha256 is not None:
        require(selection.get('selected_model') == 'frozen_forecast',
                f'{path}: expected selected_model frozen_forecast')
        require(selection.get('forecasts_sha256') == expected_forecasts_sha256,
                f'{path}: forecasts_sha256 does not match expected forecast artifact')
    return date, seed, sample, session_id, digest


def read_policies(folder):
    path = folder / 'policies.csv'
    if not path.exists():
        # The old policy implementation has the same arithmetic and filter as 2.
        return {t: 2 for t in TIMES}, 'legacy_assumed_preset_2'
    _, rows = read_csv(path, POLICY_HEADER)
    policies = {}
    for line, row in enumerate(rows, 2):
        where = f'{path}:{line}'
        t = integer(row['decision_minute'], where + ' decision_minute')
        preset = integer(row['policy_preset'], where + ' policy_preset')
        require(t in TIMES, f'{where}: unexpected decision minute {t}')
        require(preset in PRESETS, f'{where}: invalid policy preset {preset}')
        require(t not in policies, f'{where}: duplicate decision minute {t}')
        policies[t] = preset
    require(set(policies) == set(TIMES), f'{path}: expected exactly one preset for every decision minute')
    return policies, 'sidecar'


def policy_description(data):
    values = sorted(set(data['policies'].values()))
    return {'kind': 'fixed' if len(values) == 1 else 'mixed_interactive_exploratory',
            'presets': values, 'source': data['policy_source']}


def timestamp(value, where, sim_date=SIM_DATE):
    """Forecast timestamps are local to the simulation date, not UTC conversions."""
    require(len(value) > 10 and value[10] in ('T', ' '), f'{where}: invalid timestamp {value!r}')
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        raise CheckError(f'{where}: invalid timestamp {value!r}') from None
    require(dt.date().isoformat() == sim_date, f'{where}: forecast date must be {sim_date}')
    require(dt.tzinfo is None, f'{where}: expected local timestamp without offset')
    return dt


def read_predictions(path, sim_date=SIM_DATE):
    _, rows = read_csv(path, PREDICTION_HEADER)
    result = {}
    for line, row in enumerate(rows, 2):
        where = f'{path}:{line}'
        p = row['point_id']
        require(p in POINTS, f'{where}: invalid point {p!r}')
        forecast = timestamp(row['forecast_at'], where + ' forecast_at', sim_date)
        target = timestamp(row['target_time'], where + ' target_time', sim_date)
        at = forecast.hour * 60 + forecast.minute + forecast.second / 60 + forecast.microsecond / 60000000
        require(at in TIMES, f'{where}: unexpected forecast_at {row["forecast_at"]!r}')
        h = integer(row['horizon_minutes'], where + ' horizon')
        require(h in (5, 10, 15, 20, 25, 30), f'{where}: invalid horizon {h}')
        require(target == forecast + timedelta(minutes=h - 5), f'{where}: target_time does not match forecast_at and horizon')
        val = number(row['predicted_calls'], where + ' prediction')
        require(val >= 0, f'{where}: negative prediction')
        key = (int(at), p, h)
        require(key not in result, f'{where}: duplicate prediction {key}')
        result[key] = val
    require(len(result) == len(TIMES) * len(POINTS) * 6, f'{path}: incomplete predictions: {len(result)} rows')
    return result


def file_sha256(path):
    try:
        with path.open('rb') as stream:
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        return digest.hexdigest()
    except OSError as exc:
        raise CheckError(f'{path}: {exc}') from None


def read_expected_calls(path):
    fields, rows = read_csv(path)
    require(set(CALL_INPUT_HEADER).issubset(fields),
            f'{path}: expected columns {",".join(CALL_INPUT_HEADER)}')
    calls = {}
    for line, row in enumerate(rows, 2):
        where = f'{path}:{line}'
        cid = integer(row['call_id'], where + ' call_id')
        require(cid not in calls, f'{where}: duplicate call_id {cid}')
        minute = number(row['request_minute'], where + ' request_minute')
        origin, destination = row['origin'], row['destination']
        require(origin in POINTS and destination in POINTS, f'{where}: invalid point')
        passengers = integer(row['passengers'], where + ' passengers')
        require(passengers > 0, f'{where}: invalid passenger count')
        calls[cid] = (minute, origin, destination, passengers)
    return calls


def check_expected_calls(calls, expected, where):
    actual = call_inputs(calls)
    require(actual.keys() == expected.keys(), f'{where}: requested call IDs differ from expected calls')
    for cid, values in actual.items():
        wanted = expected[cid]
        require(math.isclose(values[0], wanted[0], rel_tol=0, abs_tol=.001 + 1e-12),
                f'{where}: call {cid}: request_minute differs from expected calls')
        for index, key in enumerate(('origin', 'destination', 'passengers'), 1):
            require(values[index] == wanted[index], f'{where}: call {cid}: {key} differs from expected calls')


def check_buckets(calls, ticks, path):
    # Propagate the feasible interval for events rounded to bucket boundaries.
    for point in sorted(POINTS):
        fixed = Counter()
        edge = Counter()
        for call in calls.values():
            if call['origin'] != point:
                continue
            t = call['request_minute']
            boundary = round(t / 5) * 5
            if abs(t - boundary) <= ROUNDING:
                edge[boundary] += 1
            else:
                end = (math.floor(t / 5) + 1) * 5
                fixed[end] += 1
        lo, hi = 0, edge[420]
        for end in TIMES:
            total = edge[end - 5] + fixed[end]
            wanted = ticks[(end, point)]['request_count']
            lo, hi = max(0, wanted - total + lo), min(edge[end], wanted - total + hi)
            require(lo <= hi, f'{path}: request_count inconsistent with rounded requested events at {end} {point}')


def load_mode(root, mode, selection):
    folder = root / mode
    policies, policy_source = read_policies(folder)
    if mode == 'baseline' and policy_source == 'sidecar':
        require(all(preset == 0 for preset in policies.values()),
                f'{folder / "policies.csv"}: baseline must use preset 0 at every decision minute')
    path = folder / 'run.csv'
    _, rows = read_csv(path, RUN_HEADER)
    require(len(rows) == 1, f'{path}: expected one run row')
    run = rows[0]
    require(run['mode'] == mode, f'{path}: wrong mode')
    seed = integer(run['seed'], f'{path} seed')
    sample = number(run['sample_fraction'], f'{path} sample_fraction')
    selected_date, selected_seed, selected_sample, session_id, digest = selection
    require((run['sim_date'], seed, sample) == (selected_date, selected_seed, selected_sample),
            f'{path}: sim_date, seed or sample_fraction disagrees with selection.json')
    require(run['session_id'] == session_id, f'{path}: session_id disagrees with selection.json')
    require(run['observations_sha256'] == digest, f'{path}: observations_sha256 disagrees with selection.json')
    require(seed == 1907 and sample == .002, f'{path}: unexpected seed/sample fraction')
    require(number(run['start_minute'], path) == 420 and number(run['end_minute'], path) == 1350, f'{path}: expected observation 420..1350')
    scheduled, spawned, completed = (integer(run[k], f'{path} {k}') for k in ('scheduled_calls', 'spawned_calls', 'completed_trips'))
    require(scheduled >= 0 and scheduled == spawned, f'{path}: scheduled and spawned counts differ')

    path = folder / 'fleet.csv'
    _, rows = read_csv(path, FLEET_HEADER)
    fleet = {}
    for row in rows:
        taxi = row['taxi']
        require(taxi and taxi not in fleet, f'{path}: blank or duplicate taxi')
        pickup = number(row['pickup_units'], path)
        reposition = number(row['reposition_units'], path)
        require(pickup >= 0 and reposition >= 0, f'{path}: negative distance')
        fleet[taxi] = (pickup, reposition)
    require(len(fleet) == 3, f'{path}: expected three taxis')

    path = folder / 'events.csv'
    _, rows = read_csv(path, EVENT_HEADER)
    try:
        verify(str(path), False, require_interpoint=False)
    except InvalidLog as exc:
        raise CheckError(f'{path}: {exc}') from None
    calls = {}
    intervals = defaultdict(list)
    for line, row in enumerate(rows, 2):
        where = f'{path}:{line}'
        event, cid = row['event'], integer(row['call_id'], where)
        t = number(row['event_minute'], where)
        req = number(row['request_minute'], where)
        require(420 <= req < 1320 + ROUNDING and 420 <= t <= 1350 + ROUNDING, f'{where}: event outside run horizon')
        require(row['origin'] in POINTS and row['destination'] in POINTS, f'{where}: invalid point')
        require(integer(row['passengers'], where) > 0, f'{where}: invalid passenger count')
        if event == 'requested':
            require(t >= req - .001 and t - req <= .17, f'{where}: requested time outside spawn delay')
            calls[cid] = {'request_minute': req, 'requested': t, 'origin': row['origin'], 'destination': row['destination'], 'passengers': integer(row['passengers'], where)}
        else:
            require(row['taxi'] in fleet, f'{where}: unknown taxi {row["taxi"]!r}')
            calls[cid][event] = t
            if event == 'assigned':
                calls[cid]['taxi'] = row['taxi']
            if event == 'dropped_off':
                intervals[row['taxi']].append((calls[cid]['assigned'], t, f'call {cid}'))
    for cid, call in calls.items():
        if 'assigned' in call and 'dropped_off' not in call:
            intervals[call['taxi']].append((call['assigned'], 1350 + 1, f'call {cid} (unfinished)'))
    require(len(calls) == spawned, f'{path}: requested count differs from spawned_calls')
    require(sum('dropped_off' in c for c in calls.values()) == completed, f'{path}: completed count differs from run.csv')

    path = folder / 'ticks.csv'
    _, rows = read_csv(path, TICK_HEADER)
    ticks = {}
    for line, row in enumerate(rows, 2):
        where = f'{path}:{line}'
        t = integer(row['decision_minute'], where)
        p = row['point_id']
        require(t in TIMES and p in POINTS, f'{where}: unexpected decision or point')
        key = (t, p)
        require(key not in ticks, f'{where}: duplicate tick {key}')
        tick = {k: integer(row[k], where + ' ' + k) for k in ('request_count', 'idle_taxis', 'inbound_taxis')}
        require(all(v >= 0 for v in tick.values()), f'{where}: negative count')
        for k in ('predicted_demand_30m', 'gap', 'multiplier'):
            tick[k] = number(row[k], where + ' ' + k)
        require(tick['predicted_demand_30m'] >= 0, f'{where}: negative demand')
        # Module 4 uses idle supply for its incentive; inbound supply is
        # accounted separately by Unity's reposition eligibility rule.
        gap = max(0.0, tick['predicted_demand_30m'] - tick['idle_taxis'])
        require(close(tick['gap'], gap), f'{where}: incorrect gap')
        step, cap, _ = PRESETS[policies[t]]
        require(close(tick['multiplier'], min(cap, 1.0 + step * gap)),
                f'{where}: incorrect multiplier for preset {policies[t]} (step {step}, cap {cap})')
        ticks[key] = tick
    require(len(ticks) == len(TIMES) * len(POINTS), f'{path}: expected 180 ticks with nine points each')
    for t in TIMES:
        require(sum(ticks[(t, p)]['idle_taxis'] + ticks[(t, p)]['inbound_taxis'] for p in POINTS) <= 3, f'{path}: supply exceeds fleet at {t}')
    check_buckets(calls, ticks, path)

    prediction_path = folder / 'predictions.csv'
    predictions = read_predictions(prediction_path, selected_date)
    prediction_sha256 = file_sha256(prediction_path)
    for (t, p), tick in ticks.items():
        total = sum(predictions[(t, p, h)] for h in (5, 10, 15, 20, 25, 30))
        require(close(total, tick['predicted_demand_30m']), f'{folder}: forecast sum differs from tick at {t} {p}')

    path = folder / 'reposition.csv'
    _, rows = read_csv(path, REPOSITION_HEADER)
    active = {}
    departures = set()
    starts = arrivals = 0
    last = -math.inf
    for line, row in enumerate(rows, 2):
        where = f'{path}:{line}'
        kind, taxi = row['event'], row['taxi']
        decision = integer(row['decision_minute'], where)
        t = number(row['event_minute'], where)
        require(t >= last and 420 <= t <= 1350 + ROUNDING, f'{where}: event time invalid or decreased')
        last = t
        require(taxi in fleet and row['origin'] in POINTS and row['destination'] in POINTS and row['origin'] != row['destination'], f'{where}: invalid taxi or points')
        require(decision in TIMES, f'{where}: invalid decision minute')
        if kind == 'started':
            require(mode == 'policy', f'{where}: baseline reposition')
            require(policies[decision] != 0, f'{where}: reposition while policy is OFF')
            require(taxi not in active and decision not in departures, f'{where}: duplicate active reposition or departure tick')
            require(abs(t - decision) <= ROUNDING, f'{where}: departure not at decision tick')
            # A scheduled call exactly on the boundary is processed next update.
            for cid, call in calls.items():
                if call['requested'] < decision or (call['requested'] == decision and call['request_minute'] < decision):
                    require('assigned' in call and call['assigned'] <= decision, f'{where}: call {cid} queued at reposition tick')
            source = ticks[(decision, row['origin'])]
            dest = ticks[(decision, row['destination'])]
            require(source['idle_taxis'] > source['predicted_demand_30m'] and source['idle_taxis'] >= 1, f'{where}: source not eligible')
            min_gap = PRESETS[policies[decision]][2]
            require(dest['predicted_demand_30m'] - dest['idle_taxis'] - dest['inbound_taxis'] >= min_gap - TOL and dest['multiplier'] > 1, f'{where}: destination not eligible for preset {policies[decision]}')
            active[taxi] = (decision, t, row['origin'], row['destination'])
            departures.add(decision)
            starts += 1
        elif kind == 'arrived':
            require(taxi in active, f'{where}: arrival without start')
            d, start, origin, destination = active.pop(taxi)
            require((decision, row['origin'], row['destination']) == (d, origin, destination) and t >= start, f'{where}: arrival does not match start')
            intervals[taxi].append((start, t, f'reposition {d}'))
            arrivals += 1
        else:
            raise CheckError(f'{where}: unexpected reposition event {kind!r}')
    for taxi, (d, start, _, _) in active.items():
        intervals[taxi].append((start, 1351, f'reposition {d} (unfinished)'))
    require(mode != 'baseline' or (not rows and all(v[1] == 0 for v in fleet.values())), f'{path}: baseline has reposition activity')
    for taxi, spans in intervals.items():
        # Half-open intervals; zero-duration rounded intervals have no provable overlap.
        spans = sorted((s, e, label) for s, e, label in spans if e > s)
        latest_end, latest_label = -math.inf, ''
        for start, end, label in spans:
            require(start >= latest_end, f'{folder}: taxi {taxi} overlaps {latest_label} and {label}')
            if end > latest_end:
                latest_end, latest_label = end, label
    return {'run': run, 'calls': calls, 'ticks': ticks, 'predictions': predictions,
            'prediction_sha256': prediction_sha256, 'fleet': fleet, 'starts': starts,
            'arrivals': arrivals, 'policies': policies, 'policy_source': policy_source}


def percentile(values, fraction):
    if not values:
        return None
    values = sorted(values)
    pos = (len(values) - 1) * fraction
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def wait_through_cutoff(call, cutoff):
    return call.get('picked_up', cutoff) - call['request_minute']


def delta(baseline, policy):
    return None if baseline is None or policy is None else policy - baseline


def metrics(data):
    calls = data['calls']
    waits = [c['picked_up'] - c['request_minute'] for c in calls.values() if 'picked_up' in c]
    cutoff = float(data['run']['end_minute'])
    total_wait = math.fsum(wait_through_cutoff(c, cutoff) for c in calls.values())
    pickup = sum(v[0] for v in data['fleet'].values())
    reposition = sum(v[1] for v in data['fleet'].values())
    return {
        'requested_calls': len(calls),
        'picked_up_calls': len(waits),
        'pickup_share': len(waits) / len(calls) if calls else None,
        'unpicked_calls': len(calls) - len(waits),
        'completed_trips': sum('dropped_off' in c for c in calls.values()),
        'wait_median_minutes': percentile(waits, .5),
        'wait_p90_minutes': percentile(waits, .9),
        'reposition_departures': data['starts'],
        'reposition_arrivals': data['arrivals'],
        'pickup_approach_units': pickup,
        'reposition_units': reposition,
        'nonrevenue_units': pickup + reposition,
        'all_calls_wait_total_minutes': total_wait,
        'all_calls_wait_mean_minutes': total_wait / len(calls) if calls else None,
    }


def write_objective_summary(root, a, b, selection, cutoff, baseline, policy):
    date, seed, sample, session_id, digest = selection

    def compare_metric(key):
        return {'baseline': a[key], 'policy': b[key], 'delta_policy_minus_baseline': delta(a[key], b[key])}

    unpicked = compare_metric('unpicked_calls')
    wait = compare_metric('all_calls_wait_mean_minutes')
    change = unpicked['delta_policy_minus_baseline']
    if change == 0:
        change = wait['delta_policy_minus_baseline']
        if change is not None and abs(change) <= 1e-9:
            change = 0
    if change is None:
        result = 'unmeasured'
    elif change < 0:
        result = 'improved'
    elif change > 0:
        result = 'worse'
    else:
        result = 'unchanged'
    description = policy_description(policy)
    fixed = description['presets'][0] if description['kind'] == 'fixed' else None
    step, cap, min_gap = PRESETS[fixed] if fixed is not None else (None, None, None)
    summary = {
        'settings': {
            'incentive_step': step,
            'incentive_cap': cap,
            'min_destination_gap': min_gap,
            'policy': description,
            'baseline_policy': policy_description(baseline),
            'preset_definitions': {str(k): {'incentive_step': v[0], 'incentive_cap': v[1], 'min_destination_gap': v[2]} for k, v in PRESETS.items()},
            'sim_date': date,
            'seed': seed,
            'sample_fraction': sample,
            'session_id': session_id,
            'observations_sha256': digest,
            'predictions_sha256': policy['prediction_sha256'],
            'observation_cutoff_minute': cutoff,
        },
        'objective': 'Minimize unpicked calls, then mean observed wait across all calls.',
        'wait_definition': 'Scheduled request to observed pickup, or to cutoff if unpicked.',
        'result': result,
        'unpicked_calls': unpicked,
        'all_calls_wait_mean_minutes': wait,
        'tradeoff': {'nonrevenue_units': compare_metric('nonrevenue_units')},
    }
    with (root / 'objective_summary.json').open('w', encoding='utf-8') as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
        stream.write('\n')
    return summary


def zone_metrics(data):
    grouped = defaultdict(list)
    cutoff = float(data['run']['end_minute'])
    for call in data['calls'].values():
        grouped[call['origin']].append(call)
    result = {}
    for point in sorted(POINTS):
        calls = grouped[point]
        picked = sum('picked_up' in c for c in calls)
        total_wait = math.fsum(wait_through_cutoff(c, cutoff) for c in calls)
        result[point] = (len(calls), picked, len(calls) - picked, total_wait / len(calls) if calls else None)
    return result


def write_zone_comparison(root, baseline, policy):
    a, b = zone_metrics(baseline), zone_metrics(policy)
    keys = ('requested_calls', 'picked_up_calls', 'unpicked_calls', 'all_calls_wait_mean_minutes')
    with (root / 'comparison_by_zone.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['origin'] + [f'{arm}_{key}' for key in keys for arm in ('baseline', 'policy', 'delta')])
        for point in a:
            writer.writerow([point] + [value for x, y in zip(a[point], b[point]) for value in (x, y, delta(x, y))])


def write_outputs(root, baseline, policy, selection):
    a, b = metrics(baseline), metrics(policy)
    cutoff = float(baseline['run']['end_minute'])
    with (root / 'comparison.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['metric', 'baseline', 'policy', 'delta_policy_minus_baseline'])
        for key in a:
            x, y = a[key], b[key]
            writer.writerow([key, x, y, delta(x, y)])
    with (root / 'paired_calls.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['call_id', 'request_minute', 'origin', 'destination', 'passengers',
                         'baseline_pickup_minute', 'policy_pickup_minute', 'baseline_wait_minutes',
                         'policy_wait_minutes', 'delta_wait_minutes', 'baseline_wait_through_cutoff_minutes',
                         'policy_wait_through_cutoff_minutes', 'delta_wait_through_cutoff_minutes'])
        for cid, c in sorted(baseline['calls'].items()):
            d = policy['calls'][cid]
            ap, bp = c.get('picked_up'), d.get('picked_up')
            aw = delta(c['request_minute'], ap)
            bw = delta(d['request_minute'], bp)
            observed_a, observed_b = wait_through_cutoff(c, cutoff), wait_through_cutoff(d, cutoff)
            writer.writerow([cid, c['request_minute'], c['origin'], c['destination'], c['passengers'],
                             ap, bp, aw, bw, delta(aw, bw), observed_a, observed_b, delta(observed_a, observed_b)])
    summary = write_objective_summary(root, a, b, selection, cutoff, baseline, policy)
    write_zone_comparison(root, baseline, policy)
    write_plot(root, a, b, selection[0])
    return summary


def write_plot(root, a, b, sim_date=SIM_DATE):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise CheckError(f'matplotlib is required for comparison.png: {exc}') from None
    fig, axes = plt.subplots(1, 4, figsize=(15, 4.5), constrained_layout=True,
                             gridspec_kw={'width_ratios': [1, 1.25, 2, 1.6]})
    colors = ['#4c78a8', '#f58518']
    modes = ['Baseline', 'Policy']
    panels = [
        ('Wait through cutoff\n(all requested calls)', 'Minutes',
         [('all_calls_wait_mean_minutes', 'Mean')]),
        ('Pickup wait\n(picked-up calls only)', 'Minutes',
         [('wait_median_minutes', 'Median'), ('wait_p90_minutes', '90th pct')]),
        ('Outcomes at cutoff', 'Count',
         [('picked_up_calls', 'Picked up'), ('unpicked_calls', 'Unpicked'),
          ('completed_trips', 'Completed'), ('reposition_arrivals', 'Reposition\narrivals')]),
        ('Empty travel', 'Simulated distance units',
         [('pickup_approach_units', 'Pickup\napproach'), ('reposition_units', 'Reposition'),
          ('nonrevenue_units', 'Combined')]),
    ]
    for ax, (title, ylabel, entries) in zip(axes, panels):
        for i, data in enumerate((a, b)):
            xs, vals = [], []
            for j, (key, _) in enumerate(entries):
                x = j + (i - .5) * .35
                if data[key] is None:
                    ax.text(x, .04, 'N/A', transform=ax.get_xaxis_transform(),
                            ha='center', color=colors[i], fontsize=8)
                else:
                    xs.append(x)
                    vals.append(data[key])
            ax.bar(xs, vals, .35, color=colors[i], label=modes[i])
        ax.set_xlim(-.5, len(entries) - .5)
        ax.set_xticks(range(len(entries)))
        ax.set_xticklabels([label for _, label in entries], fontsize=8)
        ax.set_ylim(bottom=0)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.grid(axis='y', alpha=.2)
        ax.set_axisbelow(True)
    axes[2].legend(frameon=False)
    fig.suptitle(f'Paired Unity experiment · {sim_date} · observation through 22:30')
    fig.savefig(root / 'comparison.png', dpi=180)
    plt.close(fig)


def call_inputs(calls):
    return {cid: tuple(c[k] for k in ('request_minute', 'origin', 'destination', 'passengers'))
            for cid, c in calls.items()}


def compare(root, expected_forecasts_sha256=None, expected_calls=None, sim_date=SIM_DATE, *,
            expected_forecasts=None, expected_observations=None):
    root = Path(root)
    require(root.is_dir(), f'{root}: run directory does not exist')
    source_predictions = None
    if expected_forecasts is not None:
        source_path = Path(expected_forecasts)
        source_digest = file_sha256(source_path)
        require(expected_forecasts_sha256 in (None, source_digest),
                f'{source_path}: SHA-256 differs from expected forecast digest')
        expected_forecasts_sha256 = source_digest
        source_predictions = read_predictions(source_path, sim_date)
    selection_path = root / 'selection.json'
    selection = read_selection(selection_path, expected_forecasts_sha256, sim_date)
    if expected_observations is not None:
        require(selection[4].lower() == file_sha256(Path(expected_observations)),
                f'{selection_path}: observations_sha256 does not match expected observations artifact')
    baseline, policy = (load_mode(root, mode, selection) for mode in ('baseline', 'policy'))
    if source_predictions is not None:
        for mode, data in (('baseline', baseline), ('policy', policy)):
            logged = data['predictions']
            path = root / mode / 'predictions.csv'
            # The validated date, minute and horizon uniquely determine both timestamps.
            require(logged.keys() == source_predictions.keys(), f'{path}: forecast tuples differ from source')
            for key, value in source_predictions.items():
                require(math.isclose(logged[key], value, rel_tol=0, abs_tol=1e-12),
                        f'{path}: forecast {key} differs from source')
    a, b = baseline['calls'], policy['calls']
    if expected_calls is not None:
        check_expected_calls(a, expected_calls, root / 'baseline' / 'events.csv')
        check_expected_calls(b, expected_calls, root / 'policy' / 'events.csv')
    require(a.keys() == b.keys(), 'requested call IDs differ between modes')
    for cid in a:
        for key in ('request_minute', 'origin', 'destination', 'passengers'):
            require(a[cid][key] == b[cid][key], f'call {cid}: {key} differs between modes')
    # Check every run field: mode and completed trips are arm-specific; all
    # others must describe the same session, inputs and observation window.
    for key in RUN_HEADER:
        if key not in ('mode', 'completed_trips'):
            require(baseline['run'][key] == policy['run'][key], f'run.csv: {key} differs between modes')
    for key in baseline['ticks']:
        require(baseline['ticks'][key]['request_count'] == policy['ticks'][key]['request_count'], f'{key}: observed request counts differ')
    require(baseline['prediction_sha256'] == policy['prediction_sha256'], 'predictions.csv bytes differ between modes')
    for key, value in baseline['predictions'].items():
        require(close(value, policy['predictions'][key]), f'{key}: predictions differ between modes')
    summary = write_outputs(root, baseline, policy, selection)
    description = policy_description(policy)
    print(f'Validated paired runs ({description["kind"]}, presets {description["presets"]}, {description["source"]}); '
          f'wrote comparison.csv, comparison_by_zone.csv, comparison.png, paired_calls.csv, objective_summary.json to {root}')
    return {'selection': selection, 'baseline': baseline, 'policy': policy, 'summary': summary}


def compare_sweep(root, expected_forecasts=None, expected_calls=None, sim_date=SIM_DATE, *,
                  expected_observations=None):
    root = Path(root)
    require(root.is_dir(), f'{root}: sweep directory does not exist')
    forecasts_digest = file_sha256(Path(expected_forecasts)) if expected_forecasts is not None else None
    calls_digest = file_sha256(Path(expected_calls)) if expected_calls is not None else None
    calls = read_expected_calls(Path(expected_calls)) if expected_calls is not None else None
    runs = {}
    reference = None
    for preset in (1, 2, 3):
        folder = root / f'preset-{preset}'
        run = compare(folder, expected_forecasts_sha256=forecasts_digest, expected_calls=calls,
                      sim_date=sim_date, expected_forecasts=expected_forecasts,
                      expected_observations=expected_observations)
        desc = policy_description(run['policy'])
        require(desc['kind'] == 'fixed' and desc['presets'] == [preset],
                f'{folder}: {desc["kind"]} presets {desc["presets"]}; cannot rank as fixed preset {preset}')
        require(desc['source'] == 'sidecar', f'{folder}: fixed preset {preset} requires policies.csv')
        if reference is None:
            reference = run
        else:
            # Session IDs identify separate launches and must not be compared.
            a, b = reference['selection'], run['selection']
            require((a[0], a[1], a[2], a[4].lower()) == (b[0], b[1], b[2], b[4].lower()),
                    f'{folder}: date, seed, sample fraction or observation digest differs across sweep')
            for key in ('start_minute', 'end_minute', 'scheduled_calls', 'spawned_calls'):
                require(reference['baseline']['run'][key] == run['baseline']['run'][key],
                        f'{folder}: run configuration {key} differs across sweep')
            require(call_inputs(reference['baseline']['calls']) == call_inputs(run['baseline']['calls']),
                    f'{folder}: requested calls differ across sweep')
            require(reference['baseline']['prediction_sha256'] == run['baseline']['prediction_sha256'],
                    f'{folder}: predictions.csv SHA-256 differs across sweep')
            # OFF is one candidate, not an average over potentially different baselines.
            require(reference['baseline']['calls'] == run['baseline']['calls'] and
                    reference['baseline']['fleet'] == run['baseline']['fleet'],
                    f'{folder}: baseline outcomes differ across sweep; cannot use a single OFF result')
        runs[preset] = run

    ref = reference['summary']
    require(ref['all_calls_wait_mean_minutes']['baseline'] is not None,
            f'{root}: no calls; cannot rank an undefined mean wait')
    rows = []
    for preset in (0, 1, 2, 3):
        summary = ref if preset == 0 else runs[preset]['summary']
        arm = 'baseline' if preset == 0 else 'policy'
        row = {
            'preset': preset,
            'label': 'OFF' if preset == 0 else f'preset-{preset}',
            'source': 'baseline' if preset == 0 else summary['settings']['policy']['source'],
            'unpicked_calls': summary['unpicked_calls'][arm],
            'all_calls_wait_mean_minutes': summary['all_calls_wait_mean_minutes'][arm],
            'nonrevenue_units': summary['tradeoff']['nonrevenue_units'][arm],
        }
        require(row['all_calls_wait_mean_minutes'] is not None, f'{root}: undefined mean wait for {row["label"]}')
        rows.append(row)
    rows.sort(key=lambda r: (r['unpicked_calls'], r['all_calls_wait_mean_minutes'], r['nonrevenue_units'], r['preset']))
    previous = None
    for index, row in enumerate(rows, 1):
        key = (row['unpicked_calls'], row['all_calls_wait_mean_minutes'], row['nonrevenue_units'])
        row['rank'] = index if key != previous else rows[index - 2]['rank']
        previous = key
    fields = ['rank', 'preset', 'label', 'source', 'unpicked_calls', 'all_calls_wait_mean_minutes', 'nonrevenue_units']
    with (root / 'sweep.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    result = {
        'scope': 'Descriptive ranking of these paired runs only; not a general optimum.',
        'objective': 'Lexicographically minimize unpicked calls, observed mean wait through cutoff, then nonrevenue units.',
        'wait_definition': 'Scheduled request to observed pickup, or to cutoff if unpicked.',
        'off_definition': 'Identical baseline outcomes across the three paired runs.',
        'settings': {'sim_date': reference['selection'][0], 'seed': reference['selection'][1],
                     'sample_fraction': reference['selection'][2],
                     'observations_sha256': reference['selection'][4],
                     'predictions_sha256': reference['baseline']['prediction_sha256'],
                     'start_minute': float(reference['baseline']['run']['start_minute']),
                     'observation_cutoff_minute': float(reference['baseline']['run']['end_minute'])},
        'runs': {f'preset-{p}': {'session_id': runs[p]['selection'][3],
                                'policy': runs[p]['summary']['settings']['policy'],
                                'objective_summary': f'preset-{p}/objective_summary.json'} for p in (1, 2, 3)},
        'ranking': rows,
    }
    if forecasts_digest is not None:
        result['settings']['selected_model'] = 'frozen_forecast'
        result['settings']['expected_forecasts_sha256'] = forecasts_digest
    if calls_digest is not None:
        result['settings']['expected_calls_sha256'] = calls_digest
    with (root / 'sweep.json').open('w', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(f'Wrote descriptive fixed-preset sweep.csv and sweep.json to {root}')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--run-dir', type=Path)
    group.add_argument('--sweep-dir', type=Path)
    parser.add_argument('--sim-date', '--date', default=SIM_DATE, metavar='YYYY-MM-DD',
                        help=f'expected simulation date (default: {SIM_DATE})')
    parser.add_argument('--expected-forecasts', type=Path, metavar='FILE',
                        help='validate the frozen forecast artifact hash and all logged forecast rows')
    parser.add_argument('--expected-calls', type=Path, metavar='FILE',
                        help='compare each arm with this immutable call schedule')
    parser.add_argument('--expected-observations', type=Path, metavar='FILE',
                        help='validate the observations artifact hash against the run selection')
    args = parser.parse_args()
    try:
        if args.run_dir is not None:
            calls = read_expected_calls(args.expected_calls) if args.expected_calls is not None else None
            compare(args.run_dir, expected_calls=calls, sim_date=args.sim_date,
                    expected_forecasts=args.expected_forecasts, expected_observations=args.expected_observations)
        else:
            compare_sweep(args.sweep_dir, args.expected_forecasts, args.expected_calls,
                          sim_date=args.sim_date, expected_observations=args.expected_observations)
    except (CheckError, OSError, UnicodeError, csv.Error) as exc:
        print(f'comparison failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
