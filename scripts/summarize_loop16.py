#!/usr/bin/env python3
"""Validate and summarize the two-date Loop 16 forecast swap.

Authenticate the frozen model, evaluation, counts and replay inputs before
reading Unity outcomes. No OFF-policy comparison is made here.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from pathlib import Path

# Also support `python -m scripts.summarize_loop16`: the existing scripts use
# sibling imports rather than package-relative imports.
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from compare_taxi_policy import (  # noqa: E402
    CheckError, check_expected_calls, file_sha256, load_mode, read_expected_calls,
    read_predictions, read_selection,
)
from loop15_matched_metrics import _arm, _json  # noqa: E402
from summarize_loop15_matched import (  # noqa: E402
    FILES, InvalidEvidence, digest, frozen_calls, integer, load_json, number,
    one_csv, require, validate_arm_evidence, validate_grid, validate_predictions,
    validate_ticks,
)

REPO = SCRIPTS.parent
DATES = ("2025-02-08", "2025-02-12")
ARMS = ("E1", "candidate")
POINTS = tuple(f"{row}{col}" for row in "ABC" for col in "123")
LOCK_SHA = "52b9ce12db3befd29613fd7956dfbd8ac42a97701902483c850160d891fdc2e4"
MANIFEST_SHA = "642056c808b4266a95fa8c6ff8f8f989b00d4fb5b2f235019c2a3b56bcf9d3bd"
COUNTS_SHA = "fa7631faa4b7f1a0182eb5b0e498fdfe180dfd8a17187ddb8edb158b1bb9a7be"
FORECAST_SHA = {
    "E1": {"2025-02-08": "67d61a3f0ec248c75c0e3fbd52986fdab20654da7f0edbdf8a98bd62060868cd",
           "2025-02-12": "61e7a699813344ccdcf84e80cb99af63e34739429e7f28f7534e9832de311488"},
    "candidate": {"2025-02-08": "671f8cd6ff1256315c5d4d28e158d01408ca0e4926f8aebc19abb66ae15c0fe9",
                  "2025-02-12": "549465c71d10d2f2d0f4cd49e80f54e410b12fe632815a6155fcb87cffa63640"},
}


def preflight(root):
    """Authenticate frozen evidence and independently check the postprocessor.

    Only the candidate and identity fields of evaluation records are used; no
    held-out score or comparative outcome is used for validation.
    """
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from module3_prediction.calibrate_loop16 import counts_manifest, load_counts

    lock_path = root / 'candidate-lock.json'
    manifest_path = root / 'counts-through-feb14.json'
    counts_path = root / 'counts-through-feb14.csv'
    lock_marker = root / 'lock.sha256'
    manifest_marker = root / 'counts-manifest.sha256'
    baseline_path = root / 'e1-test' / 'provenance.json'
    evaluation_path = root / 'evaluation' / 'provenance.json'
    summary_path = root / 'evaluation' / 'summary.json'
    receipt_path = root / 'candidate-lock.evaluation-receipt.json'
    selection_path = REPO / 'output/sdlc/loop7/experiment/selection.json'
    paths = [lock_path, manifest_path, counts_path, lock_marker, manifest_marker,
             baseline_path, evaluation_path, summary_path, receipt_path, selection_path]
    require(lock_marker.read_text(encoding='utf-8-sig').strip() == LOCK_SHA and
            digest(lock_path) == LOCK_SHA, 'candidate lock marker or digest mismatch')
    require(manifest_marker.read_text(encoding='utf-8-sig').strip() == MANIFEST_SHA and
            digest(manifest_path) == MANIFEST_SHA, 'counts manifest marker or digest mismatch')
    lock = load_json(lock_path)
    manifest = counts_manifest(manifest_path, MANIFEST_SHA, lock, LOCK_SHA)
    require(manifest['sha256']['output'] == COUNTS_SHA and digest(counts_path) == COUNTS_SHA,
            'extended counts digest mismatch')
    h = hashlib.sha256()
    with counts_path.open('rb') as stream:
        remaining = lock['fit_counts_bytes']
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            require(bool(block), 'extended counts shorter than fit prefix')
            h.update(block)
            remaining -= len(block)
    require(h.hexdigest() == lock['fit_counts_sha256'], 'fit counts prefix mismatch')
    baseline, evaluation, summary, receipt = (load_json(p) for p in
                                               (baseline_path, evaluation_path, summary_path, receipt_path))
    candidate = lock['candidate']
    require(lock['protocol'] == 'loop16-v1' and candidate['id'] == manifest['candidate_id'] and
            len(candidate['rates']) == len(POINTS) and
            Decimal(0) <= number(candidate['w'], 'candidate w') <= Decimal(1) and
            all(Decimal('0.8') <= number(x, 'candidate rate') <= Decimal('1.25')
                for x in candidate['rates']), 'invalid locked candidate')
    for record in (evaluation, summary, receipt):
        require(record['protocol'] == 'loop16-v1' and record['lock_sha256'] == LOCK_SHA and
                record['counts_manifest_sha256'] == MANIFEST_SHA and
                record['input_sha256'] == COUNTS_SHA and record['candidate'] == candidate,
                'evaluation/summary/receipt identity mismatch')
    require(evaluation['baseline_provenance_sha256'] == digest(baseline_path) and
            evaluation['fit_forecasts_provenance_sha256'] == lock['fit_forecasts_provenance_sha256'] and
            evaluation['selection_sha256'] == lock['selection_sha256'] and
            evaluation['code_sha256'] == lock['code_sha256'] and
            digest(REPO / 'module3_prediction/calibrate_loop16.py') == lock['code_sha256'] and
            evaluation['sample_fraction'] == Decimal('0.002') and evaluation['point_ids'] == list(POINTS),
            'evaluation provenance chain mismatch')
    paths.append(REPO / 'module3_prediction/calibrate_loop16.py')
    require(baseline['input_sha256'] == COUNTS_SHA and baseline['winner'] == 'E1' and
            baseline['selection_sha256'] == lock['selection_sha256'] == digest(selection_path) and
            baseline['selected_checkpoints'] == evaluation['selected_checkpoints'] == lock['selected_checkpoints'] and
            baseline['point_ids'] == list(POINTS) and baseline['sample_fraction'] == Decimal('0.002') and
            baseline['device'] == 'cuda', 'E1 provenance chain mismatch')
    selection = load_json(selection_path)
    entries = [entry for entry in selection['checkpoint_manifest'] if entry['candidate'] == 'E1']
    require(selection['winner'] == 'E1' and entries == lock['selected_checkpoints'] and
            len(entries) == 3 and len({entry['seed'] for entry in entries}) == 3,
            'checkpoint selection mismatch')
    for entry in entries:
        require(entry['checkpoint'] == f"E1_seed{entry['seed']}.pt", 'checkpoint name mismatch')
        path = selection_path.parent / entry['checkpoint']
        require(digest(path) == entry['sha256'], 'checkpoint digest mismatch')
        paths.append(path)
    # Locate the fit export by its locked digest, without inspecting evaluation scores.
    fit_matches = [p for p in root.glob('*/provenance.json')
                   if p not in (baseline_path, evaluation_path) and
                   digest(p) == lock['fit_forecasts_provenance_sha256']]
    require(len(fit_matches) == 1, 'missing or ambiguous locked fit provenance')
    paths.extend(fit_matches)
    fit = load_json(fit_matches[0])
    require(fit['input_sha256'] == lock['fit_counts_sha256'] and
            fit['selection_sha256'] == lock['selection_sha256'] and
            fit['selected_checkpoints'] == entries and fit['winner'] == 'E1',
            'fit provenance mismatch')
    for date in DATES:
        for label, record, directory in (('E1', baseline, root / 'e1-test'),
                                         ('candidate', evaluation, root / 'evaluation')):
            entry = record['forecasts'][date]
            relative = (f'{date}/predictions.csv' if label == 'E1' else
                        f'candidate/{date}/predictions.csv')
            expected = FORECAST_SHA[label][date]
            require(entry['path'] == relative and entry['rows'] == 9720 and entry['sha256'] == expected,
                    f'{date}/{label}: invalid forecast provenance')
            source = directory / relative
            copy = root / 'inputs' / label / date / 'predictions.csv'
            require(digest(source) == expected and digest(copy) == expected and
                    len(read_predictions(source, date)) == 9720 and
                    len(read_predictions(copy, date)) == 9720,
                    f'{date}/{label}: forecast copy mismatch')
            paths.append(source)
        calls_manifest = root / 'inputs' / 'E1' / date / 'calls.json'
        calls = load_json(calls_manifest)
        source_calls = root / 'inputs' / 'E1' / date / 'calls.csv'
        other_calls = root / 'inputs' / 'candidate' / date / 'calls.csv'
        raw_sha = digest(source_calls)
        require(calls['sim_date'] == date and calls['seed'] == 1907 and
                calls['sample_fraction'] == Decimal('0.002') and
                calls['csv_sha256'] == raw_sha == digest(other_calls) and
                calls['calls_after_sampling'] == len(frozen_calls(source_calls)),
                f'{date}: calls manifest or raw fingerprints mismatch')
        paths.append(calls_manifest)
    counts = load_counts(counts_path, '2025-02-14')
    require(len(counts) == manifest['output_rows'], 'counts row count mismatch')
    weight = float(candidate['w'])
    rates = dict(zip(POINTS, map(float, candidate['rates'])))
    for date in DATES:
        e1 = read_predictions(root / 'inputs' / 'E1' / date / 'predictions.csv', date)
        cal = read_predictions(root / 'inputs' / 'candidate' / date / 'predictions.csv', date)
        require(e1.keys() == cal.keys(), f'{date}: forecast keys differ')
        for (minute, point, horizon), value in e1.items():
            forecast = datetime.fromisoformat(date) + timedelta(minutes=minute)
            seasonal_time = forecast + timedelta(minutes=horizon - 5, days=-7)
            require(seasonal_time <= forecast - timedelta(minutes=5), 'seasonal value not observable')
            seasonal = counts.get((seasonal_time, point), None)
            base = rates[point] * value
            expected = (base if seasonal is None or math.isnan(float(seasonal)) else
                        (1 - weight) * base + weight * float(seasonal) * 0.002)
            require(math.isclose(cal[(minute, point, horizon)], expected, rel_tol=1e-12, abs_tol=1e-12),
                    f'{date}: calibrated formula mismatch at {(minute, point, horizon)}')
    return paths, candidate



def command(path):
    with path.open(encoding="utf-8-sig") as stream:
        value = json.load(stream)
    require(isinstance(value, list) and len(value) >= 2 and
            all(isinstance(item, str) and item for item in value),
            f"{path}: expected a nonempty argv array of strings")
    return value


def option(argv, name, path):
    positions = [i for i, token in enumerate(argv) if token == name]
    require(len(positions) == 1 and positions[0] + 1 < len(argv),
            f"{path}: expected one value for {name}")
    value = argv[positions[0] + 1]
    require(not value.startswith('-'), f"{path}: missing value for {name}")
    return value


def same_path(value, expected, where):
    path = Path(value)
    if not path.is_absolute():
        path = REPO / path
    require(path.resolve() == expected.resolve(),
            f"{where}: expected {expected}, got {value}")


def normalized_command(argv, substitutions):
    """Normalize only explicitly checked path/endpoint option values."""
    result = list(argv)
    for name in substitutions:
        i = result.index(name)
        result[i + 1] = f"<{name}>"
    return result


def validate_commands(group, inputs, counts, date, rate):
    service_path = group / "loop10-service-command.txt"
    unity_path = group / "policy" / "unity-command.txt"
    service = command(service_path)
    unity = command(unity_path)
    require(service[1].replace('\\', '/').endswith('scripts/taxi_policy_service.py'),
            f"{service_path}: unexpected service entry point")
    for key, target in (("--observations", counts),
                        ("--forecasts", inputs / "predictions.csv"),
                        ("--output-dir", group)):
        same_path(option(service, key, service_path), target, f"{service_path} {key}")
    require(option(service, "--sim-date", service_path) == date and
            number(option(service, "--seed", service_path), str(service_path)) == 1907 and
            number(option(service, "--sample-fraction", service_path), str(service_path)) == Decimal("0.002"),
            f"{service_path}: incorrect service date, seed or sample")

    for key, target in (("-projectPath", REPO / "module1_simulation"),
                        ("-taxiLoopOut", group / "policy"),
                        ("-taxiLoopCalls", inputs / "calls.csv"),
                        ("-logFile", group / "policy" / "loop10-unity.log")):
        same_path(option(unity, key, unity_path), target, f"{unity_path} {key}")
    for flag in ("-batchmode", "-nographics"):
        require(unity.count(flag) == 1, f"{unity_path}: expected {flag}")
    for key, expected in (("-executeMethod", "TaxiPolicySmoke.Run"),
                          ("-taxiLoopMode", "policy"),
                          ("-taxiLoopSimDate", date),
                          ("-taxiLoopEtaDiagnostics", "true")):
        require(option(unity, key, unity_path) == expected,
                f"{unity_path}: incorrect {key}")
    for key, expected in (("-taxiLoopMinutesPerSecond", rate),
                          ("-taxiLoopPreset", Decimal(3)),
                          ("-taxiLoopMaxRepositionMinutes", Decimal(30))):
        require(number(option(unity, key, unity_path), str(unity_path)) == expected,
                f"{unity_path}: incorrect {key}")
    url = option(unity, "-taxiLoopUrl", unity_path)
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]+)/tick", url)
    require(match is not None and 1 <= int(match.group(1)) <= 65535,
            f"{unity_path}: invalid local tick URL")
    return (normalized_command(service, ("--observations", "--forecasts", "--output-dir")),
            normalized_command(unity, ("-projectPath", "-taxiLoopOut", "-taxiLoopCalls",
                                       "-logFile", "-taxiLoopUrl")))


def checked_arm(root, counts, scale_hash, rate, date, label):
    group = root / "unity" / label / date
    folder = group / "policy"
    inputs = root / "inputs" / label / date
    calls_path, forecast_path = inputs / "calls.csv", inputs / "predictions.csv"
    for path in (calls_path, forecast_path, group / "selection.json",
                 group / "loop10-unity.complete", group / "loop10-scale.sha256",
                 group / "loop10-service-command.txt", folder / "unity-command.txt"):
        require(path.is_file(), f"missing evidence: {path}")
    for name in FILES:
        require((folder / name).is_file(), f"missing evidence: {folder / name}")
    require((group / "loop10-unity.complete").read_text(encoding="utf-8-sig").strip() == date,
            f"{group}: completion marker mismatch")
    require((group / "loop10-scale.sha256").read_text(encoding="utf-8-sig").strip().lower() == scale_hash,
            f"{group}: scale hash mismatch")
    forecast_hash = file_sha256(forecast_path)
    selection = read_selection(group / "selection.json", forecast_hash, date)
    require(selection[1] == 1907 and Decimal(str(selection[2])) == Decimal("0.002") and
            selection[4].lower() == file_sha256(counts),
            f"{group}: selection seed, sample or observation hash mismatch")
    data = load_mode(group, "policy", selection)
    run = data['run']
    require(run['sim_date'] == date and integer(run['seed'], str(folder)) == 1907 and
            number(run['sample_fraction'], str(folder)) == Decimal('0.002') and
            number(run['start_minute'], str(folder)) == 420 and
            number(run['end_minute'], str(folder)) == 1350,
            f"{folder}: incorrect run date, seed, sample or observation window")
    require(data['policy_source'] == 'sidecar' and set(data['policies'].values()) == {3},
            f"{folder}: expected explicit P3 policies")
    expected = frozen_calls(calls_path)
    check_expected_calls(data['calls'], read_expected_calls(calls_path), folder)
    validate_grid(folder / "assignment_effects.csv", 3)
    identities, request_counts = validate_arm_evidence(folder, 3)
    require(identities == expected, f"{folder}: event identities differ from frozen calls")
    require(integer(data['run']['scheduled_calls'], str(folder)) == len(expected),
            f"{folder}: scheduled calls differ from input")
    ticks = validate_ticks(folder / "ticks.csv")
    validate_predictions(folder / "predictions.csv")
    source = read_predictions(forecast_path, date)
    replayed = data['predictions']
    require(source.keys() == replayed.keys() and
            all(math.isclose(source[k], replayed[k], rel_tol=0, abs_tol=1e-12) for k in source),
            f"{folder}: replayed service forecasts differ from designated input")
    eta = one_csv(folder / "eta_settings.csv")
    for key, value in (("sim_minutes_per_second", rate),
                       ("max_eta_minutes", Decimal(30)),
                       ("vehicle_speed", Decimal(16)),
                       ("step_seconds", Decimal("0.033333333333333333"))):
        require(number(eta[key], f"{folder} {key}") == value,
                f"{folder}: incorrect {key}")
    commands = validate_commands(group, inputs, counts, date, rate)
    metrics = _arm(folder)
    require(metrics['metrics']['requests'] == len(expected) and len(expected) > 0,
            f"{folder}: no calls or terminal call count mismatch")
    return {"calls": expected, "request_counts": request_counts, "ticks": ticks,
            "source": source, "forecast_hash": forecast_hash, "session": selection[3],
            "selection_hash": digest(group / "selection.json"),
            "commands": commands, "arm": metrics}


def daily_metrics(arm):
    data = arm['metrics']
    cells = arm['samples'] * 9
    require(cells > 0, "zero shortage proxy denominator")
    return {"calls": data['requests'], "final_unpicked": data['unpicked'],
            "all_calls_mean_wait_minutes": data['mean_wait'],
            "wait_mean_times_calls": data['mean_wait'] * data['requests'],
            "shortage_proxy_sum": data['deficit_points'],
            "shortage_proxy_cell_count": cells,
            "mean_shortage_proxy": Decimal(data['deficit_points']) / cells,
            "empty_distance_units": data['empty_units'],
            "reposition_starts": data['starts'], "reposition_arrivals": data['arrivals'],
            "snapshot_minutes": arm['samples'], "decision_minutes": arm['tick_minutes']}


def pooled_metrics(days, label):
    rows = [day[label] for day in days]
    calls = sum(row['calls'] for row in rows)
    cells = sum(row['shortage_proxy_cell_count'] for row in rows)
    require(calls > 0 and cells > 0, "undefined pooled mean")
    wait_sum = sum((row['wait_mean_times_calls'] for row in rows), Decimal(0))
    shortage = sum(row['shortage_proxy_sum'] for row in rows)
    return {"calls": calls, "final_unpicked": sum(row['final_unpicked'] for row in rows),
            "wait_mean_times_calls": wait_sum,
            "all_calls_mean_wait_minutes": wait_sum / calls,
            "shortage_proxy_sum": shortage, "shortage_proxy_cell_count": cells,
            "mean_shortage_proxy": Decimal(shortage) / cells,
            "empty_distance_units": sum((row['empty_distance_units'] for row in rows), Decimal(0)),
            "reposition_starts": sum(row['reposition_starts'] for row in rows),
            "reposition_arrivals": sum(row['reposition_arrivals'] for row in rows)}


def input_paths(root, scale, frozen_paths):
    paths = [root / "counts-through-feb14.csv", scale] + frozen_paths
    for label in ARMS:
        for date in DATES:
            group = root / "unity" / label / date
            inputs = root / "inputs" / label / date
            paths.extend([inputs / "calls.csv", inputs / "predictions.csv",
                          group / "selection.json", group / "loop10-unity.complete",
                          group / "loop10-scale.sha256", group / "loop10-service-command.txt",
                          group / "policy" / "unity-command.txt"])
            paths.extend(group / "policy" / name for name in FILES)
    return paths


def summarize(root, scale, output):
    require(not output.exists(), f"output directory must be fresh: {output}")
    frozen_paths, locked_candidate = preflight(root)
    paths = input_paths(root, scale, frozen_paths)
    hashes = {path: digest(path) for path in paths}
    scale_data = load_json(scale)
    require(isinstance(scale_data, dict) and
            type(scale_data.get('minutes_per_second')) in (int, Decimal),
            f"{scale}: expected numeric minutes_per_second")
    rate = number(scale_data['minutes_per_second'], str(scale))
    require(rate > 0, f"{scale}: nonpositive rate")
    counts = root / "counts-through-feb14.csv"
    daily = []
    with localcontext() as ctx:
        ctx.prec = 100
        for date in DATES:
            a, b = (checked_arm(root, counts, hashes[scale], rate, date, label) for label in ARMS)
            require(a['calls'] == b['calls'] and a['request_counts'] == b['request_counts'] and
                    a['ticks'] == b['ticks'], f"{date}: matched call or tick evidence differs")
            require(a['forecast_hash'] != b['forecast_hash'] and a['source'] != b['source'],
                    f"{date}: forecast inputs must be genuinely distinct")
            require(a['commands'] == b['commands'], f"{date}: matched commands differ after path normalization")
            left, right = daily_metrics(a['arm']), daily_metrics(b['arm'])
            nonworse = (right['final_unpicked'], right['all_calls_mean_wait_minutes']) <= (
                left['final_unpicked'], left['all_calls_mean_wait_minutes'])
            daily.append({"date": date, "E1": left, "candidate": right,
                          "candidate_nonworse": nonworse,
                          "evidence": {label: {"forecast_sha256": result['forecast_hash'],
                                               "calls_sha256": hashes[root / 'inputs' / label / date / 'calls.csv'],
                                               "service_selection_sha256": result['selection_hash'],
                                               "selection_sha256": result['selection_hash'],
                                               "session_id": result['session']}
                                       for label, result in (("E1", a), ("candidate", b))}})
        base, candidate = (pooled_metrics(daily, label) for label in ARMS)
        strict = (candidate['final_unpicked'] < base['final_unpicked'] or
                  (candidate['final_unpicked'] == base['final_unpicked'] and
                   candidate['wait_mean_times_calls'] * base['calls'] <
                   base['wait_mean_times_calls'] * candidate['calls']))
        eligible = all(day['candidate_nonworse'] for day in daily) and strict
        result = {"dates": list(DATES), "E1": base, "candidate": candidate,
                  "daily_nonworse_count": sum(day['candidate_nonworse'] for day in daily),
                  "pooled_strict_improvement": strict, "eligible": eligible,
                  "objective": "Minimize final unpicked calls, then F3 all-calls mean wait; daily non-worse and pooled strict improvement.",
                  "wait_definition": "Terminal assignment-effects F3 mean exported with round-trip floating precision, weighted by requested calls and compared without further rounding; the independent verifier reconciles against three-decimal event times within its tolerance.",
                  "shortage_proxy_definition": "Mean of max(0, pending minus idle) over 187 snapshots and nine zones per date; not latent demand.",
                  "empty_distance_definition": "Sum of pickup and reposition simulation distance units.",
                  "provenance": {"observations_sha256": hashes[counts], "scale_sha256": hashes[scale],
                                 "model_selection_sha256": hashes[REPO / 'output/sdlc/loop7/experiment/selection.json'],
                                 "locked_candidate_id": locked_candidate['id'],
                                 "forecast_source": "Frozen E1 and calibrated forecast copies, model selection, checkpoints, counts manifest and evaluation identity verified; formula checked using observed seasonal counts.",
                                 "input_sha256": {str(path): sha for path, sha in hashes.items()}}}
        daily_bytes = (_json({"dates": daily}) + "\n").encode('utf-8')
        pooled_bytes = (_json(result) + "\n").encode('utf-8')
    for path, expected in hashes.items():
        require(digest(path) == expected, f"evidence changed during analysis: {path}")
    output.mkdir(parents=True, exist_ok=False)
    # pooled.json is written last and serves as the completion marker.
    with (output / "daily.json").open('xb') as stream:
        stream.write(daily_bytes)
    with (output / "pooled.json").open('xb') as stream:
        stream.write(pooled_bytes)
    return eligible


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=REPO / 'output/sdlc/loop16',
                        help='Loop 16 root containing unity, inputs and counts')
    parser.add_argument('--scale', type=Path, default=REPO / 'output/sdlc/loop10/scale.json')
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        eligible = summarize(args.root.resolve(), args.scale.resolve(), args.output_dir.resolve())
    except (InvalidEvidence, CheckError, OSError, UnicodeError, ValueError, KeyError,
            TypeError, csv.Error, json.JSONDecodeError) as exc:
        print(f"loop16: {exc}", file=sys.stderr)
        return 1
    print(f"loop16: validated two dates; eligible={str(eligible).lower()}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
