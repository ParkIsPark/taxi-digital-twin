"""Predeclared Loop 19 peak-demand diagnostic for the Module 3 backtest.

The protocol must already exist and is never modified. --output is a new or
empty directory. The diagnostic never changes forecast selection or artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from . import forecast


PROTOCOL = {
    "protocol": "loop19-v1",
    "validation_start": "2025-01-22T00:00:00",
    "test_start": "2025-01-27T00:00:00",
    "test_end_exclusive": "2025-02-01T00:00:00",
    "peak_quantile": 0.9,
    "quantile_method": "higher",
    "forecast_primary": "pooled_30min_mae_peak",
    "forecast_baseline": "last_observed",
    "acceptance": "strictly lower",
}
KEYS = ["point_id", "forecast_at", "target_time", "horizon_minutes"]
MODELS = ["selected_hgb", "last_observed", "same_week"]
SPLITS = ["train", "validation", "test"]


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_protocol(path):
    path = Path(path)
    with path.open(encoding="utf-8") as handle:
        saved = json.load(handle)
    if not isinstance(saved, dict) or any(
        key not in saved or type(saved[key]) is not type(value) or saved[key] != value
        for key, value in PROTOCOL.items()
    ):
        raise ValueError("Protocol does not match the required loop19-v1 keys; do not amend it during evaluation")
    return sha256_file(path)


def check_calendar_coverage(examples):
    """Require all possible within-fold issues for each expected point."""
    points = sorted(forecast.POINTS)
    for split, start, end in (
        ("validation", PROTOCOL["validation_start"], PROTOCOL["test_start"]),
        ("test", PROTOCOL["test_start"], PROTOCOL["test_end_exclusive"]),
    ):
        expected = pd.date_range(start, pd.Timestamp(end) - pd.Timedelta(minutes=30), freq="5min")
        subset = examples.loc[examples["split"] == split]
        for point in points:
            actual = pd.DatetimeIndex(subset.loc[subset["point_id"] == point, "forecast_at"].unique()).sort_values()
            if not actual.equals(expected):
                raise ValueError(f"Incomplete or unexpected {split} issue calendar for {point}; refusing a changed subset")


def check_example_integrity(observations, examples):
    """Check cohort, fold containment, and observed provenance before fitting."""
    expected_points = {f"{row}{column}" for row in "ABC" for column in range(1, 4)}
    if len(forecast.POINTS) != 9 or set(forecast.POINTS) != expected_points:
        raise ValueError("forecast.POINTS must contain exactly A1 through C3")
    if set(observations["point_id"]) != expected_points:
        raise ValueError("Observations must contain all nine forecast points")
    if set(examples["split"]) != set(SPLITS):
        raise ValueError("Unexpected or missing example splits")
    for split in SPLITS:
        if set(examples.loc[examples["split"] == split, "point_id"]) != expected_points:
            raise ValueError(f"{split} examples must contain all nine forecast points")

    validation_start = pd.Timestamp(PROTOCOL["validation_start"])
    test_start = pd.Timestamp(PROTOCOL["test_start"])
    test_end = pd.Timestamp(PROTOCOL["test_end_exclusive"])
    issue = examples["forecast_at"]
    target = examples["target_time"]
    expected_target = issue + pd.to_timedelta(examples["horizon_minutes"] - 5, unit="min")
    if not examples["horizon_minutes"].isin(forecast.HORIZONS).all() or not (target == expected_target).all():
        raise ValueError("Unexpected target time or horizon")
    for split, start, end in (("train", None, validation_start),
                              ("validation", validation_start, test_start),
                              ("test", test_start, test_end)):
        mask = examples["split"] == split
        contained = (issue < end) & (target < end)
        if start is not None:
            contained &= (issue >= start) & (target >= start)
        if not contained.loc[mask].all():
            raise ValueError(f"{split} issues and targets must remain within their fold")

    source = observations.set_index(["point_id", "timestamp_nyc"])["request_count"]
    def observed_at(times):
        keys = pd.MultiIndex.from_arrays([examples["point_id"], times])
        return source.reindex(keys).to_numpy(dtype=float)

    previous = observed_at(issue - pd.Timedelta(minutes=5))
    if not np.isfinite(previous).all() or not np.array_equal(
            previous, examples["last_observed"].to_numpy(dtype=float)):
        raise ValueError("last_observed must come from the prior five-minute observation")
    week_time = target - pd.Timedelta(days=7)
    if not (week_time < issue).all():
        raise ValueError("Prior-week observations must precede the forecast issue")
    weekly = observed_at(week_time)
    expected_weekly = np.where(np.isnan(weekly), previous, weekly)
    if not np.array_equal(expected_weekly, examples["same_week"].to_numpy(dtype=float)):
        raise ValueError("same_week must come from prior-week observations or the last-observed fallback")


def read_evaluation(path):
    frame = pd.read_csv(path)
    required = KEYS + ["actual_calls", "predicted_calls"]
    missing = set(required) - set(frame.columns)
    if missing:
        raise ValueError(f"evaluation.csv is missing columns: {sorted(missing)}")
    frame = frame[required].copy()
    for col in ("forecast_at", "target_time"):
        frame[col] = pd.to_datetime(frame[col], format="mixed", errors="raise")
        if not pd.api.types.is_datetime64_ns_dtype(frame[col].dtype) or frame[col].isna().any():
            raise ValueError(f"evaluation.csv {col} must be non-null naive local timestamps")
    if frame["point_id"].isna().any() or not frame["point_id"].isin(forecast.POINTS).all():
        raise ValueError("Invalid point_id in evaluation.csv")
    for col in ("horizon_minutes", "actual_calls", "predicted_calls"):
        frame[col] = pd.to_numeric(frame[col], errors="raise")
        if not np.isfinite(frame[col].to_numpy(dtype=float)).all():
            raise ValueError(f"Non-finite {col} in evaluation.csv")
    if (frame["actual_calls"] < 0).any() or (frame["predicted_calls"] < 0).any():
        raise ValueError("Negative actual or prediction in evaluation.csv")
    if frame.duplicated(KEYS).any():
        raise ValueError("Duplicate evaluation.csv forecast keys")
    return frame


def load_selection(directory):
    with (directory / "selection.json").open(encoding="utf-8") as handle:
        selection = json.load(handle)
    selected = selection.get("selected_model")
    if selected not in forecast.MODEL_CONFIGS:
        raise ValueError(f"The existing validation-selected model is {selected!r}, not an HGB; refusing to substitute a model")
    if (selection.get("validation_start") != PROTOCOL["validation_start"]
            or selection.get("test_start") != PROTOCOL["test_start"]
            or selection.get("selection_metric") != "overall validation MAE"
            or selection.get("tie_break_order") != forecast.MODEL_ORDER
            or selection.get("candidate_configurations") != forecast.MODEL_CONFIGS
            or selection.get("features") != forecast.FEATURES):
        raise ValueError("selection.json is incompatible with the declared split or current forecast code")
    return selection


def checked_predictions(values, name):
    values = np.asarray(values, dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError(f"Invalid predictions for {name}")
    return values


def fit_and_check_selection(examples, selection):
    train = examples.loc[examples["split"] == "train"]
    validation = examples.loc[examples["split"] == "validation"]
    if train["actual_calls"].sum() <= 0:
        raise ValueError("Poisson candidates require a positive training target")
    fitted = {
        name: HistGradientBoostingRegressor(**config).fit(train[forecast.FEATURES], train["actual_calls"])
        for name, config in forecast.MODEL_CONFIGS.items()
    }
    maes = {}
    for name in forecast.MODEL_ORDER:
        values = (validation[name].to_numpy() if name in ("last_observed", "same_week")
                  else fitted[name].predict(validation[forecast.FEATURES]))
        values = checked_predictions(forecast._checked_prediction(values), name)
        maes[name] = float(np.mean(np.abs(values - validation["actual_calls"].to_numpy(dtype=float))))
    recorded = selection.get("validation_mae", {})
    if set(recorded) != set(maes):
        raise ValueError("selection.json does not contain all validation candidate scores")
    for name, value in maes.items():
        try:
            saved = float(recorded[name])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid recorded validation MAE for {name}") from exc
        if not np.isfinite(saved) or not np.isclose(saved, value, rtol=1e-10, atol=1e-10):
            raise ValueError(f"Validation MAE for {name} does not reproduce selection.json")
    selected = min(forecast.MODEL_ORDER, key=lambda name: (maes[name], forecast.MODEL_ORDER.index(name)))
    if selected != selection["selected_model"]:
        raise ValueError("Reproduced validation selection differs from the locked model")
    return fitted[selected], maes


def match_saved_test(examples, evaluation, model):
    truth = examples.loc[examples["split"] == "test"].copy()
    if truth.duplicated(KEYS).any():
        raise ValueError("Duplicate truth keys from build_examples")
    matched = truth.merge(evaluation, on=KEYS, how="outer", validate="one_to_one",
                          indicator=True, suffixes=("", "_saved"))
    if not (matched["_merge"] == "both").all():
        counts = matched["_merge"].value_counts().to_dict()
        raise ValueError(f"Saved evaluation and declared test truth have different keys: {counts}")
    if not np.array_equal(matched["actual_calls"].to_numpy(dtype=float),
                          matched["actual_calls_saved"].to_numpy(dtype=float)):
        raise ValueError("Saved evaluation labels differ from build_examples truth")
    reproduced = forecast._checked_prediction(model.predict(matched[forecast.FEATURES]))
    saved = checked_predictions(matched["predicted_calls"], "saved HGB")
    if not np.allclose(reproduced, saved, rtol=1e-10, atol=1e-10):
        raise ValueError("Refitted locked HGB does not reproduce saved evaluation predictions")
    # Keep the saved predictions themselves, not rounded or refitted substitutes.
    return matched[KEYS + ["predicted_calls"]]


def aggregate_issues(examples):
    if examples.duplicated(KEYS).any():
        raise ValueError("Duplicate keys in build_examples output")
    groups = examples.groupby(["point_id", "forecast_at"], sort=False)
    horizons = groups["horizon_minutes"].agg(lambda x: tuple(sorted(x)))
    if not horizons.map(lambda x: x == tuple(forecast.HORIZONS)).all():
        raise ValueError("Each issue must contain exactly the six declared horizons")
    if (groups["split"].nunique() != 1).any():
        raise ValueError("Issue crosses splits")
    expected_target = examples["forecast_at"] + pd.to_timedelta(examples["horizon_minutes"] - 5, unit="min")
    if not (examples["target_time"] == expected_target).all():
        raise ValueError("Unexpected target time for horizon")
    numeric = ["actual_calls", *MODELS]
    if not np.isfinite(examples[numeric].to_numpy(dtype=float)).all():
        raise ValueError("Non-finite actual or prediction before aggregation")
    issues = groups.agg(split=("split", "first"), actual_calls=("actual_calls", "sum"),
                        selected_hgb=("selected_hgb", "sum"),
                        last_observed=("last_observed", "sum"), same_week=("same_week", "sum")).reset_index()
    if not np.isfinite(issues[numeric].to_numpy(dtype=float)).all():
        raise ValueError("Non-finite 30-minute sum")
    return issues


def make_metrics(issues):
    rows = []
    for split in SPLITS:
        for peak_class in ("all", "peak", "nonpeak"):
            subset = issues.loc[issues["split"] == split]
            if peak_class != "all":
                subset = subset.loc[subset["peak"] == (peak_class == "peak")]
            for scope, group, data in [("pooled", "all", subset)] + [
                ("point_id", point, subset.loc[subset["point_id"] == point])
                for point in sorted(issues["point_id"].unique())
            ]:
                for model in MODELS:
                    n = len(data)
                    if n:
                        residual = data[model].to_numpy(dtype=float) - data["actual_calls"].to_numpy(dtype=float)
                        mae = float(np.mean(np.abs(residual)))
                        rmse = float(np.sqrt(np.mean(np.square(residual))))
                        if not np.isfinite([mae, rmse]).all():
                            raise ValueError("Non-finite metric")
                    else:
                        mae = rmse = None
                    rows.append({"split": split, "peak_class": peak_class, "scope": scope,
                                 "group": group, "model": model, "n": n, "mae": mae, "rmse": rmse})
    return pd.DataFrame(rows)


def run(observations_path, forecast_dir, protocol_path, output_path):
    protocol_hash = load_protocol(protocol_path)
    output = Path(output_path)
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("--output must be a new or empty directory; refusing to overwrite results")
    directory = Path(forecast_dir)
    selection = load_selection(directory)
    observations = forecast.read_observations(observations_path)
    examples = forecast.build_examples(observations, PROTOCOL["validation_start"], PROTOCOL["test_start"])
    # Keep only complete test issues whose six targets precede Feb 1.
    test_end = pd.Timestamp(PROTOCOL["test_end_exclusive"])
    examples = examples.loc[(examples["split"] != "test") | (
        examples["forecast_at"] + pd.Timedelta(minutes=30) <= test_end)].copy()
    check_example_integrity(observations, examples)
    check_calendar_coverage(examples)
    model, validation_mae = fit_and_check_selection(examples, selection)
    saved = match_saved_test(examples, read_evaluation(directory / "evaluation.csv"), model)
    examples["selected_hgb"] = forecast._checked_prediction(model.predict(examples[forecast.FEATURES]))
    # Replace all test predictions with the matching values actually saved by forecast.run.
    examples = examples.merge(saved.rename(columns={"predicted_calls": "saved_prediction"}),
                              on=KEYS, how="left", validate="one_to_one")
    is_test = examples["split"] == "test"
    if examples.loc[is_test, "saved_prediction"].isna().any() or examples.loc[~is_test, "saved_prediction"].notna().any():
        raise ValueError("Unexpected saved prediction coverage")
    examples.loc[is_test, "selected_hgb"] = examples.loc[is_test, "saved_prediction"]
    for name in MODELS:
        examples[name] = checked_predictions(examples[name], name)
    issues = aggregate_issues(examples)
    train = issues.loc[issues["split"] == "train"]
    thresholds = train.groupby("point_id")["actual_calls"].agg(
        lambda x: float(np.quantile(x.to_numpy(dtype=float), PROTOCOL["peak_quantile"],
                                    method=PROTOCOL["quantile_method"])))
    if set(thresholds.index) != set(issues["point_id"]):
        raise ValueError("Every evaluated point must have complete training issues for its threshold")
    issues["threshold"] = issues["point_id"].map(thresholds)
    issues["peak"] = issues["actual_calls"] >= issues["threshold"]
    metrics = make_metrics(issues)
    primary = metrics.loc[(metrics["split"] == "test") & (metrics["peak_class"] == "peak")
                          & (metrics["scope"] == "pooled") & (metrics["group"] == "all")]
    selected_metric = primary.loc[primary["model"] == "selected_hgb"].iloc[0]
    baseline_metric = primary.loc[primary["model"] == PROTOCOL["forecast_baseline"]].iloc[0]
    n = int(selected_metric["n"])
    if n != int(baseline_metric["n"]):
        raise ValueError("Selected model and baseline have different test peak populations")
    selected_mae = float(selected_metric["mae"]) if n else None
    baseline_mae = float(baseline_metric["mae"]) if n else None
    criterion_met = bool(n and selected_mae < baseline_mae)
    acceptance = {
        "metric": PROTOCOL["forecast_primary"], "split": "test",
        "baseline": PROTOCOL["forecast_baseline"], "rule": PROTOCOL["acceptance"],
        "n": n, "selected_model_mae": selected_mae, "baseline_mae": baseline_mae,
        "criterion_met": criterion_met,
        "result": "criterion met" if criterion_met else "criterion not met",
    }
    # Verify that the predeclaration did not change while computing results.
    if sha256_file(protocol_path) != protocol_hash:
        raise ValueError("Protocol changed during evaluation")
    output.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(output / "metrics.csv", index=False)
    thresholds.rename("threshold").reset_index().to_csv(output / "thresholds.csv", index=False)
    issues.to_csv(output / "paired_issues.csv", index=False, date_format="%Y-%m-%dT%H:%M:%S")
    metadata = {
        "protocol": str(protocol_path), "protocol_sha256": protocol_hash,
        "observations_sha256": sha256_file(observations_path),
        "selection_sha256": sha256_file(directory / "selection.json"),
        "evaluation_sha256": sha256_file(directory / "evaluation.csv"),
        "selected_model": selection["selected_model"],
        "reproduced_validation_mae": validation_mae,
        "forecast_acceptance": acceptance,
        "test_predictions": "saved evaluation.csv; refit checked at rtol=atol=1e-10",
        "other_predictions": "refit locked HGB; forecast.py causal baseline features",
        "same_week_fallback": "forecast.build_features uses last_observed when prior-week data is missing",
        "unit": "overlapping per-point forecast issues, each summing six five-minute horizons",
        "evaluator_operational_choices": {
            "status": "specified by this evaluator before scoring; the plan and protocol do not uniquely specify these details",
            "threshold_scope": "per point, from training issues only",
            "window": "six consecutive five-minute bins per issue; issues advance every five minutes and overlap",
            "peak_comparison": "actual 30-minute sum >= its point's threshold, including ties",
        },
        "unchanged_gates": "forecast MAE must be strictly lower than last_observed; the protocol's operational cost guard remains 1.40 times baseline",
        "empty_group_metrics": "null/blank; n=0",
        "interpretation": "forecast acceptance is evaluated as preregistered; no policy effect is asserted",
    }
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Protocol SHA-256: {protocol_hash}; selected HGB: {selection['selected_model']}")
    print(f"Forecast acceptance: {acceptance['result']}")
    print("Pooled metrics (point-issue pairs):")
    print(metrics.loc[(metrics["scope"] == "pooled") & (metrics["peak_class"] != "all")].to_string(index=False))
    print(f"Artifacts: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", required=True, help="Module 2 observed_features.csv")
    parser.add_argument("--forecast-dir", required=True, help="Existing forecast output with selection.json and evaluation.csv")
    parser.add_argument("--protocol", required=True, help="Existing predeclared loop19-v1 JSON")
    parser.add_argument("--output", required=True, help="New or empty diagnostic output directory")
    args = parser.parse_args()
    run(args.observations, args.forecast_dir, args.protocol, args.output)


if __name__ == "__main__":
    main()
