#!/usr/bin/env python3
"""Verify Loop 17 OFF/ON parity and independently audit decision traces."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

import compare_taxi_policy as policy

DATES = ('2025-02-08', '2025-02-12')
ARMS = ('E1', 'candidate')
FILES = ('assignment_effects.csv', 'events.csv', 'reposition.csv', 'eta_candidates.csv',
         'eta_settings.csv', 'eta_trips.csv', 'fleet.csv', 'policies.csv',
         'predictions.csv', 'ticks.csv', 'run.csv')
FORECAST_SHA = {
    'E1': {'2025-02-08': '67d61a3f0ec248c75c0e3fbd52986fdab20654da7f0edbdf8a98bd62060868cd',
           '2025-02-12': '61e7a699813344ccdcf84e80cb99af63e34739429e7f28f7534e9832de311488'},
    'candidate': {'2025-02-08': '671f8cd6ff1256315c5d4d28e158d01408ca0e4926f8aebc19abb66ae15c0fe9',
                  '2025-02-12': '549465c71d10d2f2d0f4cd49e80f54e410b12fe632815a6155fcb87cffa63640'}}
OBS_SHA = 'fa7631faa4b7f1a0182eb5b0e498fdfe180dfd8a17187ddb8edb158b1bb9a7be'
SCALE_SHA = '3fdf219b017575f13b49bc9db4fd91620bdcefbdffb761096cab5236c5882f79'
RATE = Decimal('0.23251647577353432')
TOL = Decimal('1e-12')
ROW_FIELDS = {'minute', 'preset', 'waiting', 'minimum_shortage', 'outcome', 'points',
              'fleet', 'attempts', 'started_taxi', 'started_origin', 'started_destination'}
POINT_FIELDS = {'point_id', 'request_count', 'idle_taxis', 'inbound_taxis', 'demand',
                'multiplier', 'gap', 'net_shortage', 'rank'}
FLEET_FIELDS = {'taxi', 'location', 'active_call', 'reposition_destination', 'x', 'y', 'z'}
ATTEMPT_FIELDS = {'rank', 'taxi', 'origin', 'destination', 'outcome', 'eta', 'limit', 'route_units'}
ETA_HEADER = ['decision_minute', 'taxi', 'origin', 'destination', 'route_units',
              'unimpeded_eta_minutes', 'max_eta_minutes', 'decision']
SOURCE_FILES = ('module1_simulation/Assets/Scripts/TaxiDemandSimulation.cs',
                'module1_simulation/Assets/Scripts/TaxiPolicyLoop.cs',
                'module1_simulation/ProjectSettings/ProjectVersion.txt',
                'scripts/run_loop10_scale.ps1', 'scripts/run_loop17_trace.ps1')
UNITY_VERSION = '6000.3.27f1'
RUNTIME_FILES = ('loop10-service-command.txt', 'policy/unity-command.txt',
                 'policy/loop10-unity.log')


class InvalidEvidence(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InvalidEvidence(str(message))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def contained(base, relative):
    base = base.resolve()
    path = Path(relative)
    require(not path.is_absolute() and '..' not in path.parts, f'invalid relative path: {relative}')
    resolved = (base / path).resolve()
    require(resolved != base and base in resolved.parents, f'path escapes {base}: {relative}')
    return resolved


def verify_hashes(base, mapping, expected, label):
    require(isinstance(mapping, dict) and set(mapping) == set(expected), f'{label}: incorrect path set')
    for name in expected:
        value = mapping[name]
        require(isinstance(value, str) and re.fullmatch(r'[0-9a-fA-F]{64}', value),
                f'{label}: invalid digest for {name}')
        require(sha(contained(base, name)) == value.lower(), f'{label}: digest mismatch for {name}')


def csv_snapshot(root, group):
    return {name: sha(contained(root, (group / 'policy' / name).relative_to(root))) for name in FILES}


def raw_csv_rows(data):
    rows, row, i, n = [], [], 0, len(data)
    while i < n:
        start = i
        if data[i:i + 1] == b'"':
            i += 1
            while True:
                require(i < n, 'unterminated quoted CSV field')
                if data[i:i + 1] == b'"':
                    if data[i + 1:i + 2] == b'"':
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    i += 1
            require(i == n or data[i:i + 1] in (b',', b'\r', b'\n'),
                    'characters after closing CSV quote')
        else:
            while i < n and data[i:i + 1] not in (b',', b'\r', b'\n'):
                require(data[i:i + 1] != b'"', 'quote in unquoted CSV field')
                i += 1
        row.append((start, i))
        if i == n:
            rows.append(row)
            break
        if data[i:i + 1] == b',':
            i += 1
            if i == n:
                row.append((i, i))
                rows.append(row)
            continue
        if data[i:i + 1] == b'\r':
            require(data[i:i + 2] == b'\r\n', 'bare CR in CSV')
            i += 2
        else:
            i += 1
        rows.append(row)
        row = []
    return rows


def normalize_run(data):
    parsed = list(csv.reader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True))
    spans = raw_csv_rows(data)
    require(parsed and len(parsed) == len(spans), 'empty or malformed run CSV')
    header = parsed[0]
    require(len(header) == len(set(header)) and header.count('session_id') == 1,
            'run CSV requires exactly one session_id column')
    require(len(parsed) >= 2 and all(len(r) == len(header) for r in parsed)
            and all(len(r) == len(header) for r in spans), 'run CSV row width/count')
    index, pos, chunks = header.index('session_id'), 0, []
    for row in spans[1:]:
        start, end = row[index]
        chunks.extend((data[pos:start], b'<SESSION_ID>'))
        pos = end
    chunks.append(data[pos:])
    return b''.join(chunks)


def compare(left, right, name):
    a, b = left.read_bytes(), right.read_bytes()
    if name == 'run.csv':
        a, b = normalize_run(a), normalize_run(b)
    return a == b


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate JSON key: ' + key)
        result[key] = value
    return result


def json_value(text):
    def reject(x):
        raise InvalidEvidence('nonfinite JSON number: ' + x)
    return json.loads(text, object_pairs_hook=unique_object, parse_float=Decimal,
                      parse_constant=reject)


def read_json(path):
    return json_value(path.read_text(encoding='utf-8-sig'))


def decimal(value, where, finite=True):
    require(not isinstance(value, bool) and isinstance(value, (str, int, Decimal)),
            f'{where}: expected number')
    try:
        n = Decimal(value)
    except (InvalidOperation, ValueError):
        raise InvalidEvidence(f'{where}: invalid number {value!r}') from None
    require(not finite or n.is_finite(), f'{where}: nonfinite number')
    return n


def integer(value, where):
    n = decimal(value, where)
    require(n == n.to_integral_value(), f'{where}: expected integer')
    return int(n)


def near(a, b, where):
    require(abs(decimal(a, where) - decimal(b, where)) <= TOL, f'{where}: numeric mismatch')


def csv_rows(path, header):
    return policy.read_csv(path, header)[1]


def queue_options(events, minute):
    # Event times are rounded to milliseconds of a simulation minute. Events
    # printed at the boundary can straddle the snapshot; their file order is
    # preserved. Calls exactly at the boundary are spawned after the tick.
    t = Decimal(minute)
    queue = set()
    boundary = []
    for e in events:
        if e['event'] not in ('requested', 'assigned'):
            continue
        et = decimal(e['event_minute'], 'event minute')
        if et < t:
            if e['event'] == 'requested':
                queue.add(e['call_id'])
            else:
                require(e['call_id'] in queue, 'assignment without queued request')
                queue.remove(e['call_id'])
        elif et == t:
            boundary.append(e)
    possible = {len(queue)}
    for e in boundary:
        if e['event'] == 'requested':
            if decimal(e['request_minute'], 'request minute') >= t:
                break
            queue.add(e['call_id'])
        else:
            if e['call_id'] not in queue:
                break
            queue.remove(e['call_id'])
        possible.add(len(queue))
    return possible


def read_trace(path):
    rows = []
    with path.open(encoding='utf-8-sig') as stream:
        for line_no, line in enumerate(stream, 1):
            require(line.strip(), f'{path}:{line_no}: blank line')
            row = json_value(line)
            require(isinstance(row, dict) and set(row) == ROW_FIELDS,
                    f'{path}:{line_no}: incorrect row schema')
            require(type(row['minute']) is int and row['minute'] == 425 + 5 * (line_no - 1),
                    f'{path}:{line_no}: unexpected minute')
            require(type(row['preset']) is int and type(row['waiting']) is int and row['waiting'] >= 0,
                    f'{path}:{line_no}: invalid preset/waiting')
            for key, fields in (('points', POINT_FIELDS), ('fleet', FLEET_FIELDS), ('attempts', ATTEMPT_FIELDS)):
                require(isinstance(row[key], list) and all(isinstance(x, dict) and set(x) == fields
                                                           for x in row[key]),
                        f'{path}:{line_no}: invalid {key} schema')
            rows.append(row)
    require(len(rows) == 180, f'{path}: expected 180 rows, got {len(rows)}')
    return rows


def audit_trace(group, trace, case):
    folder = group / 'policy'
    ticks = csv_rows(folder / 'ticks.csv', policy.TICK_HEADER)
    tick_map = {(integer(x['decision_minute'], 'tick minute'), x['point_id']): x for x in ticks}
    require(len(tick_map) == 180 * 9, 'duplicate or missing tick points')
    policies = csv_rows(folder / 'policies.csv', policy.POLICY_HEADER)
    preset_map = {integer(x['decision_minute'], 'policy minute'): integer(x['policy_preset'], 'preset') for x in policies}
    require(len(preset_map) == 180, 'duplicate or missing policy rows')
    fleet = csv_rows(folder / 'fleet.csv', policy.FLEET_HEADER)
    fleet_ids = [x['taxi'] for x in fleet]
    require(len(fleet_ids) == 3 and len(set(fleet_ids)) == 3 and all(fleet_ids), 'invalid fleet order')
    events = csv_rows(folder / 'events.csv', policy.EVENT_HEADER)
    candidates = csv_rows(folder / 'eta_candidates.csv', ETA_HEADER)
    reposition = csv_rows(folder / 'reposition.csv', policy.REPOSITION_HEADER)
    expected_starts = [(integer(x['decision_minute'], 'reposition minute'), x['taxi'], x['origin'], x['destination'])
                       for x in reposition if x['event'] == 'started']
    starts, routed = [], []
    rows = read_trace(trace)
    for row in rows:
        t = row['minute']
        where = f'trace minute {t}'
        require(row['preset'] == 3 and preset_map.get(t) == 3, f'{where}: expected P3')
        near(row['minimum_shortage'], '0.08', where + ' threshold')
        require(row['waiting'] in queue_options(events, t), f'{where}: queue inconsistent with events')
        points = row['points']
        ids = [p['point_id'] for p in points]
        require(len(ids) == 9 and set(ids) == policy.POINTS, f'{where}: point set')
        point_map = {p['point_id']: p for p in points}
        # ticks.csv records the service's round-trippable doubles; JsonUtility
        # trace decimals can round across a decision threshold or a tie.
        authoritative = {}
        for p in points:
            ident = p['point_id']
            tick = tick_map[(t, ident)]
            for k in ('request_count', 'idle_taxis', 'inbound_taxis'):
                require(type(p[k]) is int and p[k] >= 0 and p[k] == integer(tick[k], where),
                        f'{where} {ident}: {k} mismatch')
            require(type(p['rank']) is int and p['rank'] >= 0, f'{where} {ident}: rank')
            for a, b in (('demand', 'predicted_demand_30m'), ('gap', 'gap'), ('multiplier', 'multiplier')):
                near(p[a], tick[b], f'{where} {ident} {a}')
            near(p['net_shortage'], decimal(p['demand'], where) - p['idle_taxis'] - p['inbound_taxis'],
                 f'{where} {ident} net shortage')
            demand = float(decimal(tick['predicted_demand_30m'], where))
            multiplier = float(decimal(tick['multiplier'], where))
            require(math.isfinite(demand) and math.isfinite(multiplier), f'{where} {ident}: nonfinite tick double')
            shortage = demand - p['idle_taxis'] - p['inbound_taxis']
            near(p['net_shortage'], repr(shortage), f'{where} {ident} tick net shortage')
            authoritative[ident] = (demand, multiplier, shortage)
        vehicles = row['fleet']
        require([v['taxi'] for v in vehicles] == fleet_ids, f'{where}: fleet count/order')
        for v in vehicles:
            require(v['location'] in point_map and v['reposition_destination'] in policy.POINTS | {''},
                    f'{where}: fleet location')
            require(isinstance(v['active_call'], str) and
                    (not v['active_call'] or v['active_call'].isdigit()), f'{where}: active call')
            for k in ('x', 'y', 'z'):
                decimal(v[k], where + ' ' + k)
        for ident, p in point_map.items():
            require(p['idle_taxis'] == sum(not v['active_call'] and not v['reposition_destination'] and v['location'] == ident for v in vehicles),
                    f'{where}: fleet idle mismatch {ident}')
            require(p['inbound_taxis'] == sum(v['reposition_destination'] == ident for v in vehicles),
                    f'{where}: fleet inbound mismatch {ident}')
        eligible = sorted((p for p in points if authoritative[p['point_id']][2] >= 0.08),
                          key=lambda p: (-authoritative[p['point_id']][1],
                                         -authoritative[p['point_id']][2], p['point_id']))
        early = row['waiting'] != 0
        ranks = {p['point_id']: i + 1 for i, p in enumerate(eligible)} if not early else {}
        require(all(p['rank'] == ranks.get(p['point_id'], 0) for p in points), f'{where}: rank mismatch')
        expected_pairs = [(i, p, v) for i, p in enumerate(eligible, 1) for v in vehicles] if not early else []
        attempts = row['attempts']
        require(len(attempts) <= len(expected_pairs), f'{where}: excess attempts')
        started = None
        for idx, attempt in enumerate(attempts):
            rank, dest, v = expected_pairs[idx]
            require(type(attempt['rank']) is int and attempt['rank'] == rank and
                    (attempt['taxi'], attempt['origin'], attempt['destination']) ==
                    (v['taxi'], v['location'], dest['point_id']), f'{where}: traversal mismatch at {idx}')
            source = point_map[v['location']]
            gate = ('busy' if v['active_call'] else 'relocating' if v['reposition_destination'] else
                    'source_demand' if authoritative[source['point_id']][0] >= source['idle_taxis'] else
                    'multiplier' if authoritative[source['point_id']][1] >= authoritative[dest['point_id']][1] else None)
            for k in ('eta', 'limit', 'route_units'):
                require(isinstance(attempt[k], str), f'{where}: {k} must be a string')
            if gate:
                require(attempt['outcome'] == gate and all(attempt[k] == '' for k in ('eta', 'limit', 'route_units')),
                        f'{where}: failed gate mismatch')
                continue
            require(all(attempt[k] for k in ('eta', 'limit', 'route_units')), f'{where}: missing routed values')
            eta = decimal(attempt['eta'], where, finite=False)
            limit = decimal(attempt['limit'], where)
            units = decimal(attempt['route_units'], where, finite=False)
            require(not eta.is_snan() and not units.is_snan(), f'{where}: signaling NaN')
            require(limit == min(Decimal(30), Decimal(1350 - t)), f'{where}: wrong ETA limit')
            decision = 'invalid_eta' if not eta.is_finite() else 'over_limit' if eta > limit else 'started'
            require(attempt['outcome'] == decision, f'{where}: ETA decision mismatch')
            routed.append((str(t), v['taxi'], v['location'], dest['point_id'], attempt['route_units'],
                           attempt['eta'], attempt['limit'], decision))
            if decision == 'started':
                require(idx == len(attempts) - 1, f'{where}: attempts after start')
                started = (t, v['taxi'], v['location'], dest['point_id'])
                break
        if started is None:
            require(len(attempts) == len(expected_pairs), f'{where}: traversal stopped prematurely')
        require(row['outcome'] == ('waiting_queue' if early else 'started' if started else 'no_start'),
                f'{where}: outcome mismatch')
        actual_start = tuple(row[k] for k in ('started_taxi', 'started_origin', 'started_destination'))
        require(all(isinstance(x, str) for x in actual_start), f'{where}: invalid start fields')
        require(actual_start == (started[1:] if started else ('', '', '')), f'{where}: start fields mismatch')
        if started:
            starts.append(started)
    csv_routed = [tuple(x[k] for k in ETA_HEADER) for x in candidates]
    require(routed == csv_routed, 'trace and eta_candidates.csv routed values/order differ')
    require(starts == expected_starts, 'trace and reposition.csv starts differ')
    case['evidence'].update(trace=str(trace), trace_sha256=sha(trace), trace_rows=len(rows),
                            events_sha256=sha(folder / 'events.csv'), routed_attempts=len(routed), starts=len(starts))


def command_tokens(path):
    tokens = read_json(path)
    require(isinstance(tokens, list) and tokens and all(isinstance(x, str) and x for x in tokens),
            f'{path}: expected nonempty JSON argv array of nonempty strings')
    return tokens


def command_options(path, tokens, start, flags, switches=()):
    options, i = {}, start
    while i < len(tokens):
        name = tokens[i]
        require(name in flags or name in switches, f'{path}: unexpected option {name!r}')
        require(name not in options, f'{path}: duplicate option {name}')
        if name in switches:
            options[name] = None
            i += 1
        else:
            require(i + 1 < len(tokens), f'{path}: missing value for {name}')
            options[name] = tokens[i + 1]
            i += 2
    require(set(options) == set(flags) | set(switches), f'{path}: missing required options')
    return options


def command_signature(group, trace, on, date, forecast, calls, observations):
    service_path = group / 'loop10-service-command.txt'
    unity_path = group / 'policy' / 'unity-command.txt'
    service = command_tokens(service_path)
    unity = command_tokens(unity_path)
    require(len(service) >= 2 and service[1] == 'scripts/taxi_policy_service.py',
            f'{service_path}: unexpected service script')
    service_expected = {'--observations': str(observations), '--forecasts': str(forecast),
                        '--output-dir': str(group), '--sim-date': date,
                        '--sample-fraction': '0.002', '--seed': '1907'}
    service_options = command_options(service_path, service, 2, service_expected)
    require(service_options == service_expected, f'{service_path}: service arguments mismatch')
    unity_expected = {'-projectPath': None, '-executeMethod': 'TaxiPolicySmoke.Run',
                      '-taxiLoopMode': 'policy', '-taxiLoopUrl': None,
                      '-taxiLoopOut': str(group / 'policy'), '-taxiLoopCalls': str(calls),
                      '-taxiLoopSimDate': date, '-taxiLoopMinutesPerSecond': str(RATE),
                      '-taxiLoopEtaDiagnostics': 'true',
                      '-logFile': str(group / 'policy' / 'loop10-unity.log'),
                      '-taxiLoopPreset': '3', '-taxiLoopMaxRepositionMinutes': '30'}
    if on:
        unity_expected['-taxiLoopDecisionTrace'] = str(group / 'policy' / 'decision_trace.jsonl')
        require(trace is not None and trace == group / 'policy' / 'decision_trace.jsonl',
                f'{unity_path}: trace is not in the policy directory')
    options = command_options(unity_path, unity, 1, unity_expected, ('-batchmode', '-nographics'))
    for name, value in unity_expected.items():
        if value is not None:
            require(options[name] == value, f'{unity_path}: invalid {name}')
    require(Path(options['-projectPath']).is_absolute(), f'{unity_path}: project path must be absolute')
    url = re.fullmatch(r'http://127\.0\.0\.1:([0-9]+)/tick', options['-taxiLoopUrl'])
    require(url is not None and 1 <= int(url.group(1)) <= 65535, f'{unity_path}: invalid local URL')

    def normalized(tokens, replacements, remove=()):
        result, i = [], 0
        while i < len(tokens):
            token = tokens[i]
            if token in remove:
                i += 2
            elif token in replacements:
                result.extend((token, replacements[token]))
                i += 2
            else:
                result.append(token)
                i += 1
        return result

    service_sig = normalized(service, {'--output-dir': '<GROUP>'})
    unity_sig = normalized(unity, {'-taxiLoopUrl': '<URL>', '-taxiLoopOut': '<POLICY>',
                                   '-logFile': '<LOG>'}, ('-taxiLoopDecisionTrace',))
    return (service_sig, unity_sig), str(service_path), sha(service_path), str(unity_path), sha(unity_path)


def validate_group(group, date, forecast, forecast_hash, calls, trace_on):
    require((group / 'loop10-unity.complete').read_text(encoding='utf-8-sig').strip() == date,
            f'{group}: completion marker mismatch')
    require((group / 'loop10-scale.sha256').read_text(encoding='utf-8-sig').strip().lower() == SCALE_SHA,
            f'{group}: scale marker mismatch')
    selection = policy.read_selection(group / 'selection.json', forecast_hash, date)
    require(selection[1] == 1907 and selection[2] == .002 and selection[4].lower() == OBS_SHA,
            f'{group}: selection seed, fraction or observation hash mismatch')
    data = policy.load_mode(group, 'policy', selection)
    policy.check_expected_calls(data['calls'], calls, group / 'policy' / 'events.csv')
    require(data['policy_source'] == 'sidecar' and set(data['policies'].values()) == {3},
            f'{group}: expected fixed P3')
    source = policy.read_predictions(forecast, date)
    require(source.keys() == data['predictions'].keys(), f'{group}: forecast keys mismatch')
    for key, expected in source.items():
        require(math.isclose(data['predictions'][key], expected, rel_tol=0, abs_tol=1e-12),
                f'{group}: forecast mismatch at {key}')
    settings = csv_rows(group / 'policy' / 'eta_settings.csv',
                        ['sim_minutes_per_second', 'vehicle_speed', 'step_seconds', 'max_eta_minutes'])
    require(len(settings) == 1 and decimal(settings[0]['sim_minutes_per_second'], 'rate') == RATE and
            decimal(settings[0]['max_eta_minutes'], 'ETA limit') == 30,
            f'{group}: expected ETA30 and canonical simulation rate')
    traces = sorted(group.rglob('*.jsonl'))
    require(len(traces) == (1 if trace_on else 0), f'{group}: wrong JSONL count')
    if trace_on:
        require(traces[0].name == 'decision_trace.jsonl', f'{group}: wrong trace name')
    return traces[0] if traces else None


def verify(root, reference, inputs):
    report = {'passed': False, 'cases': [], 'errors': [],
              'historic_policy': 'Historic differences are reported separately and do not determine OFF/ON parity.'}
    proof_snapshot = None
    try:
        proof_path = contained(root, 'build-proof.json')
        proof = read_json(proof_path)
        require(isinstance(proof, dict), 'build proof must be an object')
        a, b = proof.get('off_assembly_sha256'), proof.get('on_assembly_sha256')
        require(isinstance(a, str) and isinstance(b, str) and re.fullmatch(r'[0-9a-fA-F]{64}', a)
                and re.fullmatch(r'[0-9a-fA-F]{64}', b) and a.lower() == b.lower(),
                'build proof assembly digests missing, malformed or unequal')
        require(proof.get('source_hashes_verified') is True, 'build proof source hashes not verified')
        require(proof.get('assembly_artifact') == 'build-artifacts/Assembly-CSharp.dll',
                'unexpected assembly artifact path')
        require(sha(contained(root, proof['assembly_artifact'])) == a.lower(),
                'archived assembly digest mismatch')
        require(proof.get('unity_version') == UNITY_VERSION, 'unexpected Unity version')
        repo = Path(__file__).resolve().parent.parent
        verify_hashes(repo, proof.get('source_sha256'), SOURCE_FILES, 'source proof')
        version_text = contained(repo, 'module1_simulation/ProjectSettings/ProjectVersion.txt').read_text(encoding='utf-8-sig')
        versions = re.findall(r'^m_EditorVersion:\s*(\S+)\s*$', version_text, re.MULTILINE)
        require(versions == [UNITY_VERSION], 'project Unity version mismatch')
        runtime_files = tuple(f'{mode}/{arm}/{date}/{name}' for mode in ('off', 'on')
                              for arm in ARMS for date in DATES for name in RUNTIME_FILES)
        verify_hashes(root, proof.get('runtime_sha256'), runtime_files, 'runtime proof')
        proof_snapshot = sha(proof_path)
        report['build'] = {'proof_sha256': proof_snapshot, 'assembly_sha256': a.lower(),
                           'source_hashes_verified': True}
    except (OSError, UnicodeError, ValueError, TypeError, ArithmeticError) as exc:
        report['errors'].append('build proof: ' + str(exc))
    for arm in ARMS:
        for date in DATES:
            case = {'arm': arm, 'date': date, 'off_on': {}, 'historic': {}, 'evidence': {}, 'errors': []}
            report['cases'].append(case)
            off, on = root / 'off' / arm / date, root / 'on' / arm / date
            historic = reference / arm / date
            snapshots = None
            try:
                snapshots = (csv_snapshot(root, off), csv_snapshot(root, on),
                             sha(contained(root, (on / 'policy' / 'decision_trace.jsonl').relative_to(root))))
            except (OSError, ValueError, TypeError) as exc:
                case['errors'].append('evidence snapshot: ' + str(exc))
            for name in FILES:
                for label, left, right in (('off_on', off, on), ('historic', historic, off)):
                    try:
                        case[label][name] = 'match' if compare(left / 'policy' / name, right / 'policy' / name, name) else 'mismatch'
                    except (OSError, UnicodeError, ValueError, csv.Error) as exc:
                        case[label][name] = 'unavailable: ' + str(exc)
                    if label == 'off_on' and case[label][name] != 'match':
                        case['errors'].append(name + ': OFF/ON parity failed')
            try:
                source = inputs / arm / date
                forecast = source / 'predictions.csv'
                digest = sha(forecast)
                require(digest == FORECAST_SHA[arm][date], 'archived forecast SHA mismatch')
                # The candidate uses the E1 call schedule and its same-day manifest.
                e1 = inputs / 'E1' / date
                manifest = read_json(e1 / 'calls.json')
                calls_path = e1 / 'calls.csv'
                calls_sha = sha(calls_path)
                require(isinstance(manifest, dict) and manifest.get('sim_date') == date and
                        type(manifest.get('seed')) is int and manifest['seed'] == 1907 and
                        decimal(manifest.get('sample_fraction'), 'call sample') == Decimal('.002') and
                        manifest.get('csv_sha256') == calls_sha, 'E1 calls manifest mismatch')
                if arm == 'candidate':
                    require(sha(source / 'calls.csv') == calls_sha, 'candidate calls differ from E1')
                calls = policy.read_expected_calls(calls_path)
                if 'calls_after_sampling' in manifest:
                    require(type(manifest['calls_after_sampling']) is int and manifest['calls_after_sampling'] == len(calls),
                            'manifest call count mismatch')
                case['evidence'].update(forecast_sha256=digest, calls_sha256=calls_sha,
                                        calls_manifest=str(e1 / 'calls.json'), calls_manifest_sha256=sha(e1 / 'calls.json'),
                                        calls_count=len(calls), observations_sha256=OBS_SHA, scale_sha256=SCALE_SHA)
                off_trace = validate_group(off, date, forecast, digest, calls, False)
                on_trace = validate_group(on, date, forecast, digest, calls, True)
                sig_off, service_off, service_sha_off, path_off, sha_off = command_signature(
                    off, off_trace, False, date, forecast, source / 'calls.csv', inputs.parent / 'counts-through-feb14.csv')
                sig_on, service_on, service_sha_on, path_on, sha_on = command_signature(
                    on, on_trace, True, date, forecast, source / 'calls.csv', inputs.parent / 'counts-through-feb14.csv')
                require(sig_off == sig_on, 'commands differ beyond trace and allowed local output/URL/log values')
                case['evidence']['commands'] = {'off': path_off, 'on': path_on,
                                                'off_sha256': sha_off, 'on_sha256': sha_on,
                                                'service_off': service_off, 'service_on': service_on,
                                                'service_off_sha256': service_sha_off, 'service_on_sha256': service_sha_on,
                                                'normalized_match': True}
                audit_trace(on, on_trace, case)
            except (policy.CheckError, OSError, UnicodeError, ValueError, TypeError, ArithmeticError,
                    KeyError, csv.Error) as exc:
                case['errors'].append(str(exc))
            if snapshots is not None:
                try:
                    require(snapshots == (csv_snapshot(root, off), csv_snapshot(root, on),
                                          sha(contained(root, (on / 'policy' / 'decision_trace.jsonl').relative_to(root)))),
                            'CSV or trace evidence changed during case verification')
                    if not case['errors']:
                        require(case['evidence']['trace_sha256'] == snapshots[2] and
                                case['evidence']['events_sha256'] == snapshots[1]['events.csv'],
                                'trace or events evidence digest mismatch')
                        case['evidence']['off_csv_sha256'] = snapshots[0]
                        case['evidence']['on_csv_sha256'] = snapshots[1]
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    case['errors'].append('evidence snapshot: ' + str(exc))
            case['passed'] = not case['errors']
    if proof_snapshot is not None:
        try:
            require(sha(contained(root, 'build-proof.json')) == proof_snapshot, 'build proof changed during verification')
            require(sha(contained(root, proof['assembly_artifact'])) == a.lower(), 'assembly changed during verification')
            verify_hashes(repo, proof['source_sha256'], SOURCE_FILES, 'source proof')
            verify_hashes(root, proof['runtime_sha256'], runtime_files, 'runtime proof')
        except (OSError, UnicodeError, ValueError, TypeError, ArithmeticError) as exc:
            report['errors'].append('build proof: ' + str(exc))
    report['passed'] = not report['errors'] and len(report['cases']) == 4 and all(c['passed'] for c in report['cases'])
    report['status'] = 'passed' if report['passed'] else 'failed'
    return report


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--reference', type=Path, default=Path('output/sdlc/loop16/unity'))
    parser.add_argument('--inputs', type=Path, default=Path('output/sdlc/loop16/inputs'))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    root, reference, inputs = args.root.resolve(), args.reference.resolve(), args.inputs.resolve()
    output = (args.output or root / 'parity.json').resolve()
    protected = (root / 'off', root / 'on', root / 'build-artifacts', reference, inputs)
    if output == root / 'build-proof.json' or any(output == p or p in output.parents for p in protected):
        print('loop17: output must not overwrite evidence', file=sys.stderr)
        return 1
    try:
        report = verify(root, reference, inputs)
        write_report(output, report)
    except (OSError, UnicodeError, ValueError, TypeError, ArithmeticError) as exc:
        print(f'loop17: failed to produce report: {exc}', file=sys.stderr)
        return 1
    for error in report['errors']:
        print('loop17: ' + error, file=sys.stderr)
    for case in report['cases']:
        for error in case['errors']:
            print(f"loop17: {case['arm']} {case['date']}: {error}", file=sys.stderr)
    print(f"loop17: {report['status']} ({output})", file=sys.stderr)
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
