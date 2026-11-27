"""Train a joint demand forecaster and freeze a historical replay forecast.

Input is a long CSV of full-scale TLC counts, with columns timestamp_nyc,
point_id, and network_request_count. Naive timestamps mean New York wall time;
offset-aware timestamps are converted to New York. The repeated fall-back hour
is deliberately discarded, and nonexistent local times are discarded. Windows
crossing any missing five-minute bucket are excluded, not filled with zeros.

An origin is the first target bucket: its input ends at origin - five minutes.
All fitting, model selection, and offline evaluation targets precede sim-date.
The simulation CSV uses observed historical counts through each tick - five
minutes, never future observations. It is a sampled-scale expected-count CSV:
full-scale predictions are multiplied by --sample-fraction exactly once here.
Consumers must not apply a second sample-fraction multiplier. Both OFF and all
other policies must read the very same frozen CSV.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
from sklearn.ensemble import HistGradientBoostingRegressor

HISTORY = 24
HORIZONS = 6
POINTS = 9
FREQ = pd.Timedelta(minutes=5)


def split_origins(length, validation_start, test_start, history, horizons):
    """Indices of first target buckets, excluding split-crossing targets.

    History may precede a split boundary; every target must be in its split.
    The test split ends at ``length`` (exclusive).
    """
    values = (length, validation_start, test_start, history, horizons)
    if any(int(x) != x for x in values):
        raise ValueError("split arguments must be integers")
    length, validation_start, test_start, history, horizons = map(int, values)
    if not (0 <= history <= validation_start <= test_start <= length and horizons > 0):
        raise ValueError("invalid split boundaries, history, or horizons")
    return {
        "train": np.arange(history, max(history, validation_start - horizons + 1), dtype=np.int64),
        "validation": np.arange(validation_start, max(validation_start, test_start - horizons + 1), dtype=np.int64),
        "test": np.arange(test_start, max(test_start, length - horizons + 1), dtype=np.int64),
    }


def local_timestamp(value):
    """Return a naive NYC wall timestamp, or NaT for DST-ambiguous times."""
    try:
        stamp = pd.Timestamp(value)
        if pd.isna(stamp):
            return pd.NaT
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT")
        else:
            stamp = stamp.tz_convert("America/New_York")
        if pd.isna(stamp):
            return pd.NaT
        wall = stamp.tz_localize(None)
        # Drop both occurrences of an ambiguous wall time, including aware input.
        if pd.isna(wall.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT")):
            return pd.NaT
        return wall
    except (TypeError, ValueError, OverflowError):
        return pd.NaT


def load_data(path):
    required = ["timestamp_nyc", "point_id", "network_request_count"]
    frame = pd.read_csv(path, usecols=required, dtype={"point_id": "string"})
    if frame.empty:
        raise ValueError("input CSV is empty")
    if frame["point_id"].isna().any() or (frame["point_id"].str.len() == 0).any():
        raise ValueError("point_id must be nonempty")
    # Parse separately because mixed UTC offsets are possible around DST.
    frame["timestamp_nyc"] = pd.to_datetime(frame["timestamp_nyc"].map(local_timestamp))
    dropped = int(frame["timestamp_nyc"].isna().sum())
    if dropped:
        print(f"Discarding {dropped} invalid or DST-ambiguous timestamp rows", flush=True)
        frame = frame.dropna(subset=["timestamp_nyc"])
    if frame.empty:
        raise ValueError("no usable timestamps")
    ts = frame["timestamp_nyc"]
    if ((ts.dt.second != 0) | (ts.dt.microsecond != 0) | (ts.dt.nanosecond != 0) | (ts.dt.minute % 5 != 0)).any():
        raise ValueError("timestamps must lie exactly on a local five-minute grid")
    frame["network_request_count"] = pd.to_numeric(frame["network_request_count"], errors="raise")
    counts = frame["network_request_count"].to_numpy(dtype=np.float64)
    if not np.isfinite(counts).all() or (counts < 0).any():
        raise ValueError("counts must be finite and nonnegative")
    if frame.duplicated(["timestamp_nyc", "point_id"]).any():
        raise ValueError("duplicate timestamp_nyc/point_id rows")
    points = sorted(frame["point_id"].astype(str).unique().tolist())
    if len(points) != POINTS:
        raise ValueError(f"expected exactly {POINTS} point IDs, found {len(points)}")
    grid = pd.date_range(ts.min(), ts.max(), freq="5min")
    table = frame.pivot(index="timestamp_nyc", columns="point_id", values="network_request_count")
    table = table.reindex(index=grid, columns=points)
    data = table.to_numpy(dtype=np.float32)
    print(f"Loaded {len(grid)} grid buckets, {len(points)} points; "
          f"{int((~np.isfinite(data)).any(axis=1).sum())} incomplete buckets", flush=True)
    return grid, points, data, dropped


def calendar_features(grid):
    minute = np.asarray(grid.hour * 60 + grid.minute, dtype=np.float32)
    angle = 2.0 * np.pi * minute / 1440.0
    weekday = np.eye(7, dtype=np.float32)[np.asarray(grid.dayofweek)]
    return np.column_stack((np.sin(angle), np.cos(angle), weekday)).astype(np.float32)


def valid_origins(origins, data, with_targets=True):
    good = np.isfinite(data).all(axis=1).astype(np.int64)
    bad_prefix = np.concatenate(([0], np.cumsum(1 - good)))
    end = origins + (HORIZONS if with_targets else 0)
    inside = (origins >= HISTORY) & (end <= len(data))
    result = origins[inside]
    end = end[inside]
    return result[(bad_prefix[end] - bad_prefix[result - HISTORY]) == 0]


def make_batch(origins, data, calendar, device, targets=True):
    history_indices = origins[:, None] - HISTORY + np.arange(HISTORY)[None, :]
    x = np.concatenate((np.log1p(data[history_indices]), calendar[history_indices]), axis=2)
    # The target origin's calendar is known at issue time.
    issue_calendar = calendar[origins]
    xt = torch.from_numpy(x).to(device)
    ct = torch.from_numpy(issue_calendar).to(device)
    if not targets:
        return xt, ct
    target_indices = origins[:, None] + np.arange(HORIZONS)[None, :]
    y = data[target_indices].transpose(0, 2, 1).copy()
    return xt, ct, torch.from_numpy(y).to(device)


class DemandTransformer(nn.Module):
    def __init__(self, calendar_dim, width=64, heads=4):
        super().__init__()
        self.input = nn.Linear(POINTS + calendar_dim, width)
        self.position = nn.Parameter(torch.zeros(1, HISTORY, width))
        layer = nn.TransformerEncoderLayer(d_model=width, nhead=heads, dim_feedforward=128,
                                           dropout=0.1, batch_first=True, activation="gelu")
        self.encoder = nn.TransformerEncoder(layer, num_layers=2)
        self.head = nn.Sequential(nn.Linear(width * 2 + calendar_dim, 128), nn.GELU(),
                                  nn.Linear(128, POINTS * HORIZONS))

    def forward(self, x, calendar):
        encoded = self.encoder(self.input(x) + self.position)
        recent12 = encoded[:, -12:].mean(dim=1)
        recent24 = encoded.mean(dim=1)
        log_rate = self.head(torch.cat((recent12, recent24, calendar), dim=1))
        return log_rate.reshape(-1, POINTS, HORIZONS).clamp(-12.0, 15.0)


def transformer_predict(model, origins, data, calendar, device, batch_size):
    model.eval()
    outputs = []
    with torch.no_grad():
        for start in range(0, len(origins), batch_size):
            batch = origins[start:start + batch_size]
            x, c = make_batch(batch, data, calendar, device, targets=False)
            outputs.append(model(x, c).exp().cpu().numpy())
    return np.concatenate(outputs, axis=0)


def actuals(origins, data):
    indices = origins[:, None] + np.arange(HORIZONS)[None, :]
    return data[indices].transpose(0, 2, 1)


def metric_summary(y, pred):
    """Compare full-scale predictions to full-scale TLC counts.

    The 30-minute total MAE compares sums across all six buckets per origin
    and zone. The 30-minute horizon MAE compares only the sixth bucket.
    Conditional PP is positive predictive precision: P(actual >= 1 call |
    predicted >= 1 call). Its denominator and the positive-observed conditional
    MAE are included so this thresholded statistic is not mistaken for recall.
    """
    y = np.asarray(y, dtype=np.float64)
    pred = np.asarray(pred, dtype=np.float64)
    predicted_positive = pred >= 1.0
    actual_positive = y >= 1.0
    denominator = int(predicted_positive.sum())
    positives = int(actual_positive.sum())
    error = np.abs(pred - y)
    safe = np.maximum(pred, 1e-12)
    terms = safe - y
    nonzero = y > 0
    terms[nonzero] += y[nonzero] * np.log(y[nonzero] / safe[nonzero])
    return {
        "origins": int(y.shape[0]),
        "target_values": int(y.size),
        "mae_all_horizons": float(error.mean()),
        "mae_30min_total": float(np.abs(pred.sum(axis=2) - y.sum(axis=2)).mean()),
        "mae_horizon_30min": float(error[:, :, -1].mean()),
        "conditional_pp": float((predicted_positive & actual_positive).sum() / denominator) if denominator else None,
        "conditional_pp_predicted_positive_count": denominator,
        "conditional_mae_given_observed_positive": float(error[actual_positive].mean()) if positives else None,
        "observed_positive_count": positives,
        "mean_poisson_deviance": float(2.0 * terms.mean()),
    }


def hgb_features(origins, point_idx, horizon_idx, data, calendar):
    """One shared HGB on joint history, origin calendar, point and horizon."""
    hist = origins[:, None] - HISTORY + np.arange(HISTORY)[None, :]
    logged = np.log1p(data[hist]).reshape(len(origins), -1)
    point_onehot = np.eye(POINTS, dtype=np.float32)[point_idx]
    horizon_onehot = np.eye(HORIZONS, dtype=np.float32)[horizon_idx]
    return np.concatenate((logged, calendar[origins], point_onehot, horizon_onehot), axis=1)


def fit_hgb(origins, data, calendar, seed, max_rows):
    # Uniformly sample origin/point/horizon cells, without materializing 54x data.
    rng = np.random.default_rng(seed)
    total = len(origins) * POINTS * HORIZONS
    cells = rng.choice(total, size=min(total, max_rows), replace=False)
    origin_idx = cells // (POINTS * HORIZONS)
    remainder = cells % (POINTS * HORIZONS)
    p, h = remainder // HORIZONS, remainder % HORIZONS
    selected = origins[origin_idx]
    x = hgb_features(selected, p, h, data, calendar)
    y = data[selected + h, p]
    model = HistGradientBoostingRegressor(loss="poisson", max_iter=100, max_leaf_nodes=15,
                                          learning_rate=0.08, min_samples_leaf=30,
                                          early_stopping=False, random_state=seed)
    model.fit(x, y)
    return model, len(cells)


def hgb_predict(model, origins, data, calendar, batch_origins=128):
    result = np.empty((len(origins), POINTS, HORIZONS), dtype=np.float32)
    point = np.repeat(np.arange(POINTS), HORIZONS)
    horizon = np.tile(np.arange(HORIZONS), POINTS)
    for start in range(0, len(origins), batch_origins):
        batch = origins[start:start + batch_origins]
        o = np.repeat(batch, POINTS * HORIZONS)
        p = np.tile(point, len(batch))
        h = np.tile(horizon, len(batch))
        x = hgb_features(o, p, h, data, calendar)
        result[start:start + len(batch)] = model.predict(x).reshape(-1, POINTS, HORIZONS)
    return result


def parse_day(value):
    try:
        return pd.Timestamp(date.fromisoformat(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected YYYY-MM-DD") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    parser.add_argument("--epochs", type=int, default=16)
    parser.add_argument("--validation-start", type=parse_day, default=parse_day("2025-01-17"))
    parser.add_argument("--test-start", type=parse_day, default=parse_day("2025-01-22"))
    parser.add_argument("--sim-date", type=parse_day, default=parse_day("2025-01-27"))
    parser.add_argument("--sample-fraction", type=float, default=0.002)
    parser.add_argument("--seed", type=int, default=1907)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--patience", type=int, default=4)
    parser.add_argument("--hgb-max-rows", type=int, default=30000)
    args = parser.parse_args(argv)
    if args.device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("--device cuda requested, but CUDA is not available")
    if args.epochs < 1 or args.batch_size < 1 or args.patience < 1 or args.hgb_max_rows < 1:
        parser.error("epochs, batch-size, patience and hgb-max-rows must be positive")
    if not 0 < args.sample_fraction <= 1:
        parser.error("sample-fraction must be in (0, 1]")
    if not args.validation_start < args.test_start < args.sim_date:
        parser.error("validation-start < test-start < sim-date is required")
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if args.device == "cuda":
        torch.cuda.manual_seed_all(args.seed)
    device = torch.device(args.device)
    print(f"Device: {device}" + (f" ({torch.cuda.get_device_name(device)})" if device.type == "cuda" else ""), flush=True)
    grid, points, data, dropped = load_data(args.input)
    if args.validation_start <= grid[0] or args.sim_date > grid[-1]:
        raise ValueError("input must cover training before validation-start and the sim-date")
    # Test ends before sim-date even when later data are present.
    length = int(grid.searchsorted(args.sim_date))
    val_start = int(grid.searchsorted(args.validation_start))
    test_start = int(grid.searchsorted(args.test_start))
    splits = split_origins(length, val_start, test_start, HISTORY, HORIZONS)
    splits = {name: valid_origins(origins, data) for name, origins in splits.items()}
    for name, origins in splits.items():
        print(f"{name}: {len(origins)} complete origins", flush=True)
        if len(origins) == 0:
            raise ValueError(f"no complete {name} windows")
    cal = calendar_features(grid)
    ticks = pd.date_range(args.sim_date + pd.Timedelta(hours=7, minutes=5),
                          args.sim_date + pd.Timedelta(hours=22), freq="5min")
    sim_origins = grid.get_indexer(ticks)
    if (sim_origins < 0).any() or len(valid_origins(sim_origins, data, with_targets=False)) != len(ticks):
        raise ValueError("simulation requires a complete 24-bucket observed history through t-5 at every 07:05..22:00 tick")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    model = DemandTransformer(cal.shape[1]).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0005, weight_decay=0.0001)
    loss_fn = nn.PoissonNLLLoss(log_input=True, full=False)
    rng = np.random.default_rng(args.seed)
    best = math.inf
    best_epoch = 0
    stale = 0
    history = []
    checkpoint_path = args.output_dir / "transformer.pt"
    for epoch in range(1, args.epochs + 1):
        model.train()
        order = rng.permutation(splits["train"])
        total_loss = 0.0
        for start in range(0, len(order), args.batch_size):
            batch = order[start:start + args.batch_size]
            x, c, y = make_batch(batch, data, cal, device)
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(model(x, c), y)
            if not torch.isfinite(loss):
                raise RuntimeError("non-finite training loss")
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            total_loss += float(loss.detach().cpu()) * len(batch)
        val_pred = transformer_predict(model, splits["validation"], data, cal, device, args.batch_size)
        val_y = actuals(splits["validation"], data)
        val_metrics = metric_summary(val_y, val_pred)
        val_mae_total = val_metrics["mae_30min_total"]
        val_mae_horizon = val_metrics["mae_horizon_30min"]
        history.append({"epoch": epoch, "train_poisson_nll": total_loss / len(order),
                        "validation_mae_30min_total": val_mae_total,
                        "validation_mae_horizon_30min": val_mae_horizon})
        print(f"epoch {epoch}/{args.epochs}: train Poisson NLL={history[-1]['train_poisson_nll']:.6f} "
              f"validation 30-min total MAE (calls/zone/30min)={val_mae_total:.6f} "
              f"validation 30-min horizon MAE (calls/zone/5min)={val_mae_horizon:.6f}", flush=True)
        pd.DataFrame(history).to_csv(args.output_dir / "training.csv", index=False)
        if val_mae_total < best:
            best, best_epoch, stale = val_mae_total, epoch, 0
            torch.save({"model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
                        "point_ids": points, "history": HISTORY, "horizons": HORIZONS,
                        "calendar_dim": cal.shape[1], "best_epoch": epoch,
                        "validation_mae_30min_total": best,
                        "validation_mae_horizon_30min": val_mae_horizon, "seed": args.seed}, checkpoint_path)
        else:
            stale += 1
            if stale >= args.patience:
                print(f"Early stopping after epoch {epoch}", flush=True)
                break
    checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=True)
    model.load_state_dict(checkpoint["model_state_dict"])
    print("Fitting pooled Poisson HGB baseline on training cells", flush=True)
    hgb, hgb_rows = fit_hgb(splits["train"], data, cal, args.seed, args.hgb_max_rows)
    results = {}
    for split in ("validation", "test"):
        origins = splits[split]
        y = actuals(origins, data)
        pred = transformer_predict(model, origins, data, cal, device, args.batch_size)
        hgb_pred = hgb_predict(hgb, origins, data, cal)
        results[split] = {
            "transformer": metric_summary(y, pred),
            "zero": metric_summary(y, np.zeros_like(y)),
            "hgb_poisson": metric_summary(y, hgb_pred),
        }
        print(f"{split} 30-min total MAE (calls/zone/30min): transformer={results[split]['transformer']['mae_30min_total']:.6f}, "
              f"zero={results[split]['zero']['mae_30min_total']:.6f}, "
              f"HGB={results[split]['hgb_poisson']['mae_30min_total']:.6f}", flush=True)
        print(f"{split} 30-min horizon MAE (calls/zone/5min): transformer={results[split]['transformer']['mae_horizon_30min']:.6f}, "
              f"zero={results[split]['zero']['mae_horizon_30min']:.6f}, "
              f"HGB={results[split]['hgb_poisson']['mae_horizon_30min']:.6f}", flush=True)
    sim_pred = transformer_predict(model, sim_origins, data, cal, device, args.batch_size)
    sim_pred *= args.sample_fraction
    rows = []
    for i, tick in enumerate(ticks):
        for p, point in enumerate(points):
            for h in range(HORIZONS):
                rows.append((point, tick, tick + h * FREQ, (h + 1) * 5, float(sim_pred[i, p, h])))
    pd.DataFrame(rows, columns=["point_id", "forecast_at", "target_time", "horizon_minutes", "predicted_calls"]).to_csv(
        args.output_dir / "predictions.csv", index=False, date_format="%Y-%m-%d %H:%M:%S")
    metrics = {
        "input": str(args.input), "device": str(device), "seed": args.seed,
        "point_ids": points, "validation_start": str(args.validation_start.date()),
        "test_start": str(args.test_start.date()), "sim_date": str(args.sim_date.date()),
        "timezone": "America/New_York wall time, naive in CSV",
        "dst_policy": "discard ambiguous and nonexistent wall times; exclude windows containing missing buckets",
        "discarded_timestamp_rows": dropped,
        "split_origins": {name: int(len(origins)) for name, origins in splits.items()},
        "best_epoch": best_epoch, "selection": "minimum validation mae_30min_total (absolute error of six-bucket sums averaged over origins and zones); test not used for selection",
        "hgb_training_cells": hgb_rows,
        "baseline_description": "zero and pooled Poisson HGB; same train split and joint 24-bucket history/calendar features, plus point/horizon identifiers",
        "metric_units": "Full-scale TLC counts for predictions and observations. mae_30min_total is calls per zone per 30 minutes, comparing sums of all six buckets per origin and zone; mae_horizon_30min is calls per zone per five-minute bucket at the sixth horizon. Other count-based metrics use calls per zone per five-minute bucket over all horizons.",
        "conditional_pp_definition": "P(observed >= 1 call | predicted >= 1 call), full-scale counts; null when denominator is zero",
        "forecast_units": "expected sampled calls per bucket; full-scale model output multiplied by sample_fraction once",
        "sample_fraction": args.sample_fraction,
        "consumer_contract": "Use this same frozen CSV for OFF and every policy; do not multiply by sample_fraction again.",
        "forecast_contract": "forecast_at is first target bucket; horizon 5 targets forecast_at; each history ends at forecast_at minus 5 minutes",
        "results": results,
    }
    with (args.output_dir / "metrics.json").open("w", encoding="utf-8") as handle:
        json.dump(metrics, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    print(f"Wrote checkpoint, metrics, training history and {len(rows)} fixed forecast rows to {args.output_dir}", flush=True)


if __name__ == "__main__":
    main()
