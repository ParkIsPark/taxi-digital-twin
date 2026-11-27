"""Chronological, per-bucket taxi-demand backtest for Module 3."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

POINTS = [f"{row}{column}" for row in "ABC" for column in range(1, 4)]
HORIZONS = (5, 10, 15, 20, 25, 30)
POINT_FEATURES = [f"point_{point}" for point in POINTS]
FEATURES = [
    "last_observed", "same_week", "horizon_minutes", "target_hour",
    "target_day_of_week", "target_day_of_month", "target_month",
    "target_minute_sin", "target_minute_cos", *POINT_FEATURES,
]
MODEL_CONFIGS = {
    "hgb_poisson_15": {"loss": "poisson", "max_leaf_nodes": 15, "max_iter": 100,
                       "early_stopping": False, "random_state": 42},
    "hgb_poisson_31": {"loss": "poisson", "max_leaf_nodes": 31, "max_iter": 120,
                       "early_stopping": False, "random_state": 42},
}
MODEL_ORDER = ["last_observed", "same_week", *MODEL_CONFIGS]


def _local_aligned_cut(value, name):
    try:
        cut = pd.Timestamp(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a naive local timestamp") from exc
    if pd.isna(cut) or cut.tz is not None or cut != cut.floor("5min"):
        raise ValueError(f"{name} must be a naive timestamp aligned to 5 minutes")
    return cut


def read_observations(path):
    """Read and validate the per-point, naive-local, five-minute observations."""
    required = ["point_id", "timestamp_nyc", "request_count"]
    data = pd.read_csv(path, usecols=lambda column: column in required)
    missing = set(required) - set(data.columns)
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(sorted(missing))}")
    if data.empty:
        raise ValueError("Input contains no observations")
    if data["point_id"].isna().any() or not data["point_id"].isin(POINTS).all():
        raise ValueError("point_id must be one of A1 through C3")
    try:
        timestamps = pd.to_datetime(data["timestamp_nyc"], format="mixed", errors="raise")
    except (ValueError, TypeError) as exc:
        raise ValueError("timestamp_nyc must contain valid naive local timestamps") from exc
    if not pd.api.types.is_datetime64_ns_dtype(timestamps.dtype):
        raise ValueError("timestamp_nyc must contain naive local timestamps, without offsets")
    if timestamps.isna().any() or (timestamps != timestamps.dt.floor("5min")).any():
        raise ValueError("timestamp_nyc must be non-null and aligned to 5 minutes")
    data["timestamp_nyc"] = timestamps
    try:
        counts = pd.to_numeric(data["request_count"], errors="raise").to_numpy(dtype=float)
    except (ValueError, TypeError) as exc:
        raise ValueError("request_count must contain nonnegative integers") from exc
    if not np.isfinite(counts).all() or (counts < 0).any() or (counts != np.floor(counts)).any():
        raise ValueError("request_count must contain finite nonnegative integers")
    data["request_count"] = counts
    if data.duplicated(["point_id", "timestamp_nyc"]).any():
        raise ValueError("Duplicate (point_id, timestamp_nyc) observation")
    data = data.sort_values(["point_id", "timestamp_nyc"]).reset_index(drop=True)
    differences = data.groupby("point_id", sort=False)["timestamp_nyc"].diff().dropna()
    if (differences != pd.Timedelta(minutes=5)).any():
        raise ValueError("Each point must have a complete contiguous 5-minute series")
    return data


def build_features(examples, observations, require_week=False):
    """Add inference features without joining targets; observations provide weekly history only."""
    examples = examples.copy()
    examples["week_time"] = examples["target_time"] - pd.Timedelta(days=7)
    weekly = observations[["point_id", "timestamp_nyc", "request_count"]].rename(
        columns={"timestamp_nyc": "week_time", "request_count": "same_week"})
    examples = examples.merge(weekly, on=["point_id", "week_time"], how="left", validate="many_to_one")
    if require_week and examples["same_week"].isna().any():
        raise ValueError("Missing prior-week observations for inference")
    examples["same_week"] = examples["same_week"].fillna(examples["last_observed"])
    examples = examples.drop(columns="week_time")
    target = examples["target_time"].dt
    examples["target_hour"] = target.hour
    examples["target_day_of_week"] = target.dayofweek
    examples["target_day_of_month"] = target.day
    examples["target_month"] = target.month
    minute_of_day = target.hour * 60 + target.minute
    examples["target_minute_sin"] = np.sin(2 * np.pi * minute_of_day / 1440)
    examples["target_minute_cos"] = np.cos(2 * np.pi * minute_of_day / 1440)
    for point in POINTS:
        examples[f"point_{point}"] = (examples["point_id"] == point).astype(int)
    return examples


def build_examples(observations, validation_start, test_start, require_test=True):
    """Build offline labeled examples, keeping each six-target issue in its fold."""
    validation_start = _local_aligned_cut(validation_start, "validation_start")
    test_start = _local_aligned_cut(test_start, "test_start")
    if test_start <= validation_start:
        raise ValueError("test_start must be later than validation_start")
    source = observations[["point_id", "timestamp_nyc", "request_count"]]
    issues = source.rename(columns={"timestamp_nyc": "observed_at", "request_count": "last_observed"}).copy()
    issues["forecast_at"] = issues["observed_at"] + pd.Timedelta(minutes=5)
    issues["split"] = np.select(
        [issues["forecast_at"] < validation_start, issues["forecast_at"] < test_start],
        ["train", "validation"], default="test",
    )
    last_target = issues["forecast_at"] + pd.Timedelta(minutes=25)
    issues = issues.loc[
        ((issues["split"] == "train") & (last_target < validation_start))
        | ((issues["split"] == "validation") & (last_target < test_start))
        | (issues["split"] == "test")
    ].drop(columns="observed_at")
    examples = issues.merge(pd.DataFrame({"horizon_minutes": HORIZONS}), how="cross")
    examples["target_time"] = examples["forecast_at"] + pd.to_timedelta(examples["horizon_minutes"] - 5, unit="min")
    targets = source.rename(columns={"timestamp_nyc": "target_time", "request_count": "actual_calls"})
    examples = examples.merge(targets, on=["point_id", "target_time"], how="inner", validate="many_to_one")
    complete = examples.groupby(["point_id", "forecast_at"])["horizon_minutes"].transform("size") == len(HORIZONS)
    examples = examples.loc[complete].copy()
    examples = build_features(examples, source)
    examples = examples.sort_values(["point_id", "forecast_at", "horizon_minutes"]).reset_index(drop=True)
    for split in (("train", "validation", "test") if require_test else ("train", "validation")):
        if not (examples["split"] == split).any():
            raise ValueError(f"No complete six-horizon issues in {split} split")
    return examples


def _score(actual, predicted):
    residual = np.asarray(predicted, dtype=float) - np.asarray(actual, dtype=float)
    return float(np.mean(np.abs(residual))), float(np.sqrt(np.mean(residual ** 2)))


def _checked_prediction(values):
    values = np.asarray(values, dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Model produced a non-finite prediction")
    return np.maximum(values, 0.0)


def _metric_row(split, model, scope, group, actual, prediction):
    mae, rmse = _score(actual, prediction)
    return {"split": split, "model": model, "scope": scope, "group": str(group),
            "n": len(actual), "mae": mae, "rmse": rmse}


def run(input_path, output_dir, validation_start, test_start):
    observations = read_observations(input_path)
    examples = build_examples(observations, validation_start, test_start)
    train = examples.loc[examples["split"] == "train"]
    validation = examples.loc[examples["split"] == "validation"]
    test = examples.loc[examples["split"] == "test"]
    if train["actual_calls"].sum() <= 0:
        raise ValueError("Poisson candidates require at least one positive training target")
    fitted = {}
    for name, config in MODEL_CONFIGS.items():
        fitted[name] = HistGradientBoostingRegressor(**config).fit(train[FEATURES], train["actual_calls"])

    def predict(frame, name):
        if name in ("last_observed", "same_week"):
            return _checked_prediction(frame[name].to_numpy())
        return _checked_prediction(fitted[name].predict(frame[FEATURES]))

    metrics = []
    validation_predictions = {name: predict(validation, name) for name in MODEL_ORDER}
    validation_mae = {}
    for name in MODEL_ORDER:
        row = _metric_row("validation", name, "overall", "all", validation["actual_calls"], validation_predictions[name])
        metrics.append(row)
        validation_mae[name] = row["mae"]
    selected = min(MODEL_ORDER, key=lambda name: (validation_mae[name], MODEL_ORDER.index(name)))
    test_predictions = {name: predict(test, name) for name in MODEL_ORDER}
    for name in MODEL_ORDER:
        metrics.append(_metric_row("test", name, "overall", "all", test["actual_calls"], test_predictions[name]))
    evaluation = test[["point_id", "forecast_at", "target_time", "horizon_minutes", "actual_calls"]].copy()
    evaluation["predicted_calls"] = test_predictions[selected]
    for scope, groups in (
        ("point_id", evaluation["point_id"]),
        ("target_hour", evaluation["target_time"].dt.hour),
        ("horizon_minutes", evaluation["horizon_minutes"]),
    ):
        for group, subset in evaluation.groupby(groups, sort=True):
            metrics.append(_metric_row("test", selected, scope, group, subset["actual_calls"], subset["predicted_calls"]))
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp_format = "%Y-%m-%dT%H:%M:%S"
    prediction_columns = ["point_id", "forecast_at", "target_time", "horizon_minutes", "predicted_calls"]
    evaluation[prediction_columns].to_csv(output_dir / "predictions.csv", index=False, date_format=timestamp_format)
    evaluation.to_csv(output_dir / "evaluation.csv", index=False, date_format=timestamp_format)
    pd.DataFrame(metrics, columns=["split", "model", "scope", "group", "n", "mae", "rmse"]).to_csv(output_dir / "metrics.csv", index=False)
    selection = {
        "selected_model": selected,
        "validation_start": _local_aligned_cut(validation_start, "validation_start").isoformat(),
        "test_start": _local_aligned_cut(test_start, "test_start").isoformat(),
        "selection_metric": "overall validation MAE",
        "tie_break_order": MODEL_ORDER,
        "validation_mae": validation_mae,
        "candidate_configurations": MODEL_CONFIGS,
        "features": FEATURES,
    }
    (output_dir / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    first_day = evaluation["forecast_at"].min().normalize()
    day_rows = evaluation.loc[(evaluation["forecast_at"] >= first_day) &
                              (evaluation["forecast_at"] < first_day + pd.Timedelta(days=1)) &
                              (evaluation["horizon_minutes"] == 5)]
    point = sorted(day_rows["point_id"].unique())[0]
    chart = day_rows.loc[day_rows["point_id"] == point].sort_values("forecast_at")
    fig, ax = plt.subplots(figsize=(13, 4.5), constrained_layout=True)
    ax.plot(chart["forecast_at"], chart["actual_calls"], label="Actual", linewidth=1)
    ax.plot(chart["forecast_at"], chart["predicted_calls"], label=f"Predicted ({selected})", linewidth=1)
    ax.set_xlim(first_day, first_day + pd.Timedelta(days=1))
    ax.xaxis.set_major_locator(mdates.HourLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.set(title=f"{point}: first test day {first_day:%Y-%m-%d}, 5-minute horizon",
           xlabel="Forecast issue time (NYC local)", ylabel="Calls per 5-minute bucket")
    ax.grid(alpha=0.25)
    ax.legend()
    fig.savefig(output_dir / "actual_vs_predicted.png", dpi=150)
    plt.close(fig)
    test_row = next(row for row in metrics if row["split"] == "test" and row["model"] == selected and row["scope"] == "overall")
    print(f"Selected {selected}: validation MAE {validation_mae[selected]:.4f}; "
          f"test MAE {test_row['mae']:.4f}, RMSE {test_row['rmse']:.4f} (n={test_row['n']})")
    print(f"Artifacts: {output_dir}")


def main():
    parser = argparse.ArgumentParser(description="Train and backtest the Module 3 demand forecast")
    parser.add_argument("--input", required=True, help="Module 2 observed_features.csv")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--validation-start", default="2025-01-22T00:00:00")
    parser.add_argument("--test-start", default="2025-01-27T00:00:00")
    args = parser.parse_args()
    run(args.input, args.output_dir, args.validation_start, args.test_start)


if __name__ == "__main__":
    main()
