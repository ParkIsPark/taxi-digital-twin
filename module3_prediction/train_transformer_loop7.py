"""Four predeclared NYC Transformer experiments and a frozen replay forecast.

All model selection uses validation labels only. Test is evaluated once, after
selection, for E0 and the winner. Replay assumes observations through t-5 are
available; it does not establish their real-time availability.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from module3_prediction import train_transformer as base
from module3_prediction import loop7_features as features

H, P, K = base.HISTORY, base.POINTS, base.HORIZONS
DAY0 = base.parse_day("2024-07-01")
NOV = base.parse_day("2024-11-01")
VAL = base.parse_day("2025-01-17")
TEST = base.parse_day("2025-01-22")
SIM = base.parse_day("2025-01-27")
NAMES = ("E0", "E1", "E2", "E3")


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def feature_spec(dim):
    return {"shape": [K, dim], "dtype": "float32", "timezone": "NYC wall time",
            "blocks": ["previous day log1p counts (9)", "previous day missing mask (9)",
                       "previous week log1p counts (9)", "previous week missing mask (9)",
                       "known target and lag calendar/holiday features (remaining columns)"],
            "mask": "1 means missing; missing lag values are zero; observed zero has mask 0",
            "lags": "target bucket minus 288 or 2016 five-minute buckets; each precedes origin",
            "calendar": "loop7_features seasonal_horizon_features; US federal holidays"}


class SeasonalCache:
    """Compute each origin once, in vectorized chunks; no simulation labels used."""
    def __init__(self, grid, data):
        self.grid, self.data = grid, data
        self.lookup = np.full(len(grid), -1, dtype=np.int64)
        self.values = None
        self.dim = None

    def add(self, origins):
        origins = np.unique(np.asarray(origins, dtype=np.int64))
        origins = origins[self.lookup[origins] < 0]
        if not len(origins):
            return
        parts = []
        for start in range(0, len(origins), 4096):
            a = np.asarray(features.seasonal_horizon_features(
                self.grid, self.data, origins[start:start + 4096]), dtype=np.float32)
            if a.ndim != 3 or a.shape[:2] != (min(4096, len(origins) - start), K) or a.shape[2] < 36:
                raise ValueError("invalid seasonal feature shape")
            if not np.isfinite(a).all() or (self.dim is not None and a.shape[2] != self.dim):
                raise ValueError("invalid or inconsistent seasonal features")
            self.dim = a.shape[2]
            parts.append(a)
        new = np.concatenate(parts)
        offset = 0 if self.values is None else len(self.values)
        self.values = new if self.values is None else np.concatenate((self.values, new))
        self.lookup[origins] = np.arange(offset, offset + len(origins))
        print(f"Cached {len(origins)} seasonal origins; width={self.dim}", flush=True)

    def get(self, origins):
        indices = self.lookup[origins]
        if (indices < 0).any():
            raise ValueError("seasonal origins not cached")
        return self.values[indices]


class HorizonTransformer(nn.Module):
    """Same history encoder as E0/E1, with a shared per-horizon decoder."""
    def __init__(self, calendar_dim, feature_dim):
        super().__init__()
        self.input = nn.Linear(P + calendar_dim, 64)
        self.position = nn.Parameter(torch.zeros(1, H, 64))
        layer = nn.TransformerEncoderLayer(d_model=64, nhead=4, dim_feedforward=128,
                                           dropout=0.1, batch_first=True, activation="gelu")
        self.encoder = nn.TransformerEncoder(layer, num_layers=2)
        self.head = nn.Sequential(nn.Linear(128 + feature_dim, 128), nn.GELU(), nn.Linear(128, P))

    def forward(self, x, horizon_features):
        encoded = self.encoder(self.input(x) + self.position)
        context = torch.cat((encoded[:, -12:].mean(1), encoded.mean(1)), dim=1)
        context = context[:, None, :].expand(-1, K, -1)
        return self.head(torch.cat((context, horizon_features), dim=2)).transpose(1, 2).clamp(-12, 15)


def make_model(name, calendar_dim, feature_dim, device):
    if name in ("E0", "E1"):
        return base.DemandTransformer(calendar_dim).to(device)
    return HorizonTransformer(calendar_dim, feature_dim).to(device)


def forward(model, name, origins, data, calendar, device, cache, targets):
    batch = base.make_batch(origins, data, calendar, device, targets=targets)
    x, c = batch[:2]
    if name in ("E2", "E3"):
        c = torch.from_numpy(cache.get(origins)).to(device)
    result = model(x, c)
    return (result, batch[2]) if targets else result


def predict(model, name, origins, data, calendar, device, cache, batch_size):
    model.eval()
    result = []
    with torch.no_grad():
        for start in range(0, len(origins), batch_size):
            o = origins[start:start + batch_size]
            result.append(forward(model, name, o, data, calendar, device, cache, False).exp().cpu().numpy())
    pred = np.concatenate(result)
    if not np.isfinite(pred).all() or (pred < 0).any():
        raise ValueError("non-finite or negative predictions")
    return pred


def calibration(y, pred):
    y, pred = np.asarray(y, dtype=np.float64), np.asarray(pred, dtype=np.float64)
    ps, ys = float(pred.sum()), float(y.sum())
    safe = np.maximum(pred, 1e-12)
    term = safe - y
    mask = y > 0
    term[mask] += y[mask] * np.log(y[mask] / safe[mask])
    return {"count": int(y.size), "predicted_sum": ps, "actual_sum": ys,
            "ratio_predicted_to_actual": ps / ys if ys else None,
            "mae": float(np.abs(pred - y).mean()), "mean_poisson_deviance": float(2 * term.mean())}


def report(y, pred, origins, grid, points):
    result = base.metric_summary(y, pred)
    result["calibration"] = calibration(y, pred)
    result["by_point"] = {point: calibration(y[:, p, :], pred[:, p, :]) for p, point in enumerate(points)}
    result["by_horizon_minutes"] = {str(5 * (h + 1)): calibration(y[:, :, h], pred[:, :, h]) for h in range(K)}
    target_hours = np.asarray(grid.hour)[origins[:, None] + np.arange(K)].reshape(-1, K)
    result["by_target_hour"] = {}
    for hour in range(24):
        mask = target_hours == hour
        if mask.any():
            # Transpose to select target cells, retaining every point.
            result["by_target_hour"][str(hour)] = calibration(y.transpose(0, 2, 1)[mask], pred.transpose(0, 2, 1)[mask])
    return result


def save_validation(path, origins, grid, points, y, pred):
    n = len(origins)
    pd.DataFrame({"forecast_at": np.repeat(grid[origins].to_numpy(), P * K),
                  "point_id": np.tile(np.repeat(points, K), n),
                  "horizon_minutes": np.tile(np.arange(1, K + 1) * 5, n * P),
                  "actual_calls": y.reshape(-1), "predicted_calls": pred.reshape(-1)}).to_csv(path, index=False)


def train(name, seed, eligible, budget, validation, data, calendar, device, cache, points, args):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if device.type == "cuda":
        torch.cuda.manual_seed_all(seed)
    rng = np.random.default_rng(seed)
    model = make_model(name, calendar.shape[1], cache.dim, device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0005, weight_decay=0.0001)
    loss_fn = nn.PoissonNLLLoss(log_input=True, full=False)
    val_y = base.actuals(validation, data)
    prefix = f"{name}_seed{seed}"
    checkpoint = args.output_dir / f"{prefix}.pt"
    best, best_epoch, stale, steps, seen = math.inf, 0, 0, 0, 0
    history = []
    print(f"Training {name} seed={seed}: eligible={len(eligible)}, samples/epoch={budget}, "
          f"steps/epoch={math.ceil(budget / args.batch_size)}", flush=True)
    for epoch in range(1, args.epochs + 1):
        start_time = time.monotonic()
        order = rng.permutation(eligible)[:budget]
        model.train()
        total = torch.zeros((), device=device)
        epoch_steps = 0
        for start in range(0, len(order), args.batch_size):
            o = order[start:start + args.batch_size]
            optimizer.zero_grad(set_to_none=True)
            log_rate, y = forward(model, name, o, data, calendar, device, cache, True)
            loss = (features.aggregate_poisson(log_rate, y, weight=0.5) if name == "E3"
                    else loss_fn(log_rate, y))
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            total += loss.detach() * len(o)
            epoch_steps += 1
        train_loss = float(total.cpu()) / len(order)
        if not math.isfinite(train_loss):
            raise RuntimeError(f"non-finite training loss: {name}, seed {seed}, epoch {epoch}")
        steps += epoch_steps
        seen += len(order)
        pred = predict(model, name, validation, data, calendar, device, cache, args.batch_size)
        score = base.metric_summary(val_y, pred)["mae_30min_total"]
        if not math.isfinite(score):
            raise RuntimeError("non-finite validation score")
        history.append({"epoch": epoch, "training_loss": train_loss, "validation_mae_30min_total": score,
                        "samples": len(order), "steps": epoch_steps, "seconds": time.monotonic() - start_time})
        pd.DataFrame(history).to_csv(args.output_dir / f"{prefix}_training.csv", index=False)
        print(f"{name} seed={seed} epoch={epoch}/{args.epochs} loss={train_loss:.6f} "
              f"val_30min_MAE={score:.6f} steps={epoch_steps} seconds={history[-1]['seconds']:.1f}", flush=True)
        if score < best:
            best, best_epoch, stale = score, epoch, 0
            torch.save({"model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
                        "candidate": name, "seed": seed, "point_ids": points, "history": H,
                        "horizons": K, "calendar_dim": calendar.shape[1],
                        "feature_spec": feature_spec(cache.dim) if name in ("E2", "E3") else None,
                        "best_epoch": epoch, "validation_mae_30min_total": score}, checkpoint)
            save_validation(args.output_dir / f"{prefix}_validation.csv", validation, cache.grid, points, val_y, pred)
            val_report = report(val_y, pred, validation, cache.grid, points)
        else:
            stale += 1
            if stale >= args.patience:
                print(f"{name} seed={seed}: early stopping", flush=True)
                break
    return {"candidate": name, "seed": seed, "checkpoint": checkpoint.name, "sha256": digest(checkpoint),
            "best_epoch": best_epoch, "validation": val_report, "epochs_run": len(history),
            "total_steps": steps, "total_samples": seen}


def load_model(entry, calendar_dim, cache, points, device, output_dir):
    path = output_dir / entry["checkpoint"]
    if digest(path) != entry["sha256"]:
        raise ValueError("checkpoint hash mismatch")
    state = torch.load(path, map_location=device, weights_only=True)
    name = entry["candidate"]
    expected_spec = feature_spec(cache.dim) if name in ("E2", "E3") else None
    if (state["candidate"] != name or state["seed"] != entry["seed"] or state["point_ids"] != points
            or state["history"] != H or state["horizons"] != K or state["calendar_dim"] != calendar_dim
            or state["feature_spec"] != expected_spec):
        raise ValueError("checkpoint model/feature specification mismatch")
    model = make_model(name, calendar_dim, cache.dim, device)
    model.load_state_dict(state["model_state_dict"])
    return model


def numeric_summary(reports):
    keys = ("mae_all_horizons", "mae_30min_total", "mae_horizon_30min", "conditional_pp",
            "conditional_mae_given_observed_positive", "mean_poisson_deviance")
    result = {}
    for key in keys:
        values = [r[key] for r in reports]
        if all(v is not None for v in values):
            result[key] = {"mean": float(np.mean(values)), "variance_population": float(np.var(values))}
        else:
            result[key] = None
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--seeds", type=int, nargs=3, default=[1907, 1908, 1909])
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--patience", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=128)
    args = parser.parse_args(argv)
    if min(args.epochs, args.patience, args.batch_size) < 1 or len(set(args.seeds)) != 3:
        parser.error("epochs, patience and batch-size must be positive; seeds must be distinct")
    if args.device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable")
    device = torch.device(args.device)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Loading {args.input}; device={device}", flush=True)
    grid, points, data, dropped = base.load_data(args.input)
    original_end = grid[-1]
    if grid[0] > DAY0 or grid[-1] < SIM + pd.Timedelta(hours=22):
        raise ValueError("input must span July 1, 2024 through January 27, 2025 22:00 NYC wall time")
    # Known future calendars may extend beyond the last observed replay bucket.
    last_target = SIM + pd.Timedelta(hours=22, minutes=25)
    if grid[-1] < last_target:
        extension = pd.date_range(grid[-1] + base.FREQ, last_target, freq=base.FREQ)
        grid = grid.append(extension)
        data = np.concatenate((data, np.full((len(extension), P), np.nan, dtype=np.float32)))
    calendar = base.calendar_features(grid)
    length, val_i, test_i = (int(grid.searchsorted(t)) for t in (SIM, VAL, TEST))
    raw = base.split_origins(length, val_i, test_i, H, K)
    raw["train"] = raw["train"][raw["train"] >= grid.searchsorted(DAY0) + H]
    split = {k: base.valid_origins(v, data) for k, v in raw.items()}
    e0 = split["train"][split["train"] >= grid.searchsorted(NOV) + H]
    if not len(e0) or not len(split["validation"]) or not len(split["test"]):
        raise ValueError("empty E0 training, validation or test split")
    ticks = pd.date_range(SIM + pd.Timedelta(hours=7, minutes=5), SIM + pd.Timedelta(hours=22), freq=base.FREQ)
    sim_origins = grid.get_indexer(ticks)
    if len(ticks) != 180 or (sim_origins < 0).any() or len(base.valid_origins(sim_origins, data, with_targets=False)) != len(ticks):
        raise ValueError("replay requires all 180 complete histories through each tick minus five minutes")
    counts = {k: {"candidate_origins": len(raw[k]), "valid_origins": len(split[k]),
                  "excluded_incomplete": len(raw[k]) - len(split[k])} for k in raw}
    counts["E0_train"] = {"candidate_origins": int((raw["train"] >= grid.searchsorted(NOV) + H).sum()),
                          "valid_origins": len(e0)}
    counts["E0_train"]["excluded_incomplete"] = counts["E0_train"]["candidate_origins"] - len(e0)
    print(f"Split counts: {counts}", flush=True)
    cache = SeasonalCache(grid, data)
    cache.add(np.concatenate((split["train"], split["validation"])))
    # Validation-only diagnostic: equal mean of available observed day/week lags,
    # falling back to zero when both are missing. Never used for selection.
    f = cache.get(split["validation"])
    day, week = np.expm1(f[:, :, :P]), np.expm1(f[:, :, 2 * P:3 * P])
    dm, wm = f[:, :, P:2 * P], f[:, :, 3 * P:4 * P]
    available = (1 - dm) + (1 - wm)
    naive = ((day * (1 - dm) + week * (1 - wm)) / np.maximum(available, 1)).transpose(0, 2, 1)
    val_y = base.actuals(split["validation"], data)
    naive_report = report(val_y, naive, split["validation"], grid, points)
    del f, day, week, dm, wm, available, naive
    manifest = []
    for name in NAMES:
        eligible = e0 if name == "E0" else split["train"]
        for seed in args.seeds:
            manifest.append(train(name, seed, eligible, len(e0), split["validation"], data,
                                  calendar, device, cache, points, args))
    means = {name: float(np.mean([e["validation"]["mae_30min_total"] for e in manifest
                                  if e["candidate"] == name])) for name in NAMES}
    winner = min(NAMES, key=lambda name: means[name])
    selection = {"winner": winner, "validation_mean_30min_total_mae": means,
                 "tie_break": list(NAMES), "checkpoint_manifest": manifest,
                 "validation_seasonal_naive": naive_report}
    # Persist the decision before computing any test predictions or replay features.
    write_json(args.output_dir / "selection.json", selection)
    print(f"Frozen selection: {winner}; validation means={means}", flush=True)
    allowed = ["E0"] if winner == "E0" else ["E0", winner]
    if any(name in ("E2", "E3") for name in allowed):
        cache.add(split["test"])
    test_y = base.actuals(split["test"], data)
    test_results, test_predictions = {}, {}
    for name in allowed:
        preds, reports = [], {}
        for entry in [e for e in manifest if e["candidate"] == name]:
            print(f"Testing frozen {name} seed={entry['seed']}", flush=True)
            model = load_model(entry, calendar.shape[1], cache, points, device, args.output_dir)
            pred = predict(model, name, split["test"], data, calendar, device, cache, args.batch_size)
            preds.append(pred)
            reports[str(entry["seed"])] = report(test_y, pred, split["test"], grid, points)
        ensemble = np.mean(np.stack(preds).astype(np.float64), axis=0)
        test_predictions[name] = {str(seed): pred for seed, pred in zip(args.seeds, preds)}
        test_predictions[name]["ensemble"] = ensemble
        test_results[name] = {"per_seed": reports, "seed_mean_and_population_variance": numeric_summary(list(reports.values())),
                              "ensemble": report(test_y, ensemble, split["test"], grid, points)}
    days = grid[split["test"]].normalize()
    paired = []
    for day in pd.date_range(TEST, SIM - pd.Timedelta(days=1), freq="D"):
        mask = np.asarray(days == day)
        if not mask.any():
            paired.append({"date": str(day.date()), "origins": 0, "comparisons": None})
            continue
        comparisons = {}
        for key in [str(s) for s in args.seeds] + ["ensemble"]:
            y = test_y[mask]
            a = base.metric_summary(y, test_predictions["E0"][key][mask])["mae_30min_total"]
            b = base.metric_summary(y, test_predictions[winner][key][mask])["mae_30min_total"]
            comparisons[key] = {"E0": a, "winner": b, "winner_minus_E0": b - a}
        paired.append({"date": str(day.date()), "origins": int(mask.sum()), "comparisons": comparisons})
    if winner in ("E2", "E3"):
        cache.add(sim_origins)
    replay = []
    for entry in [e for e in manifest if e["candidate"] == winner]:
        model = load_model(entry, calendar.shape[1], cache, points, device, args.output_dir)
        replay.append(predict(model, winner, sim_origins, data, calendar, device, cache, args.batch_size))
    sampled = np.mean(np.stack(replay).astype(np.float64), axis=0) * 0.002
    if sampled.shape != (180, P, K) or not np.isfinite(sampled).all() or (sampled < 0).any():
        raise ValueError("invalid replay forecast")
    rows = [(point, tick, tick + h * base.FREQ, (h + 1) * 5, float(sampled[i, p, h]))
            for i, tick in enumerate(ticks) for p, point in enumerate(points) for h in range(K)]
    forecast = args.output_dir / "predictions.csv"
    pd.DataFrame(rows, columns=["point_id", "forecast_at", "target_time", "horizon_minutes", "predicted_calls"]).to_csv(
        forecast, index=False, date_format="%Y-%m-%d %H:%M:%S")
    if len(rows) != 9720:
        raise ValueError("wrong replay row count")
    metrics = {
        "input": str(args.input), "input_sha256": digest(args.input), "device": str(device),
        "device_name": torch.cuda.get_device_name(device) if device.type == "cuda" else "CPU",
        "versions": {"numpy": np.__version__, "pandas": pd.__version__, "torch": torch.__version__},
        "input_grid_start": str(grid[0]), "input_grid_end": str(original_end), "input_grid_buckets": int(grid.searchsorted(original_end) + 1),
        "observed_values_per_point": {p: int(np.isfinite(data[:, i]).sum()) for i, p in enumerate(points)},
        "discarded_timestamp_rows": dropped, "point_ids": points, "split_counts": counts,
        "splits": {"E0_train": "2024-11-01 plus 24 history buckets through 2025-01-16",
                   "E1_E2_E3_train": "2024-07-01 plus 24 history buckets through 2025-01-16",
                   "validation": "2025-01-17 through 2025-01-21", "test": "2025-01-22 through 2025-01-26",
                   "replay": "2025-01-27 07:05 through 22:00"},
        "split_contract": "All six labels must be within the split; recent 24 history buckets and all labels must be complete. Replay requires history only. Ambiguous/nonexistent NYC wall times discarded.",
        "training": {"seeds": args.seeds, "epochs_max": args.epochs, "patience": args.patience,
                     "batch_size": args.batch_size, "samples_per_epoch": len(e0),
                     "steps_per_epoch": math.ceil(len(e0) / args.batch_size),
                     "sampling": "per-seed RNG permutation without replacement from eligible origins each epoch; same sample count and steps for every candidate",
                     "optimizer": "AdamW lr=0.0005 weight_decay=0.0001; gradient norm clipped to 1",
                     "loss": "Poisson NLL log_input=True full=False; E3 adds 0.5 times Poisson NLL of logsumexp of six rates and sum of labels",
                     "early_stopping": "minimum validation 30-minute total MAE, earlier epoch on tie; stop after patience non-improvements",
                     "determinism": "per-candidate seed reset; CUDA numerical operations are not guaranteed deterministic"},
        "candidates": {"E0": "November training, base DemandTransformer", "E1": "July training, base DemandTransformer",
                       "E2": "July training, seasonal features and shared horizon decoder", "E3": "E2 plus aggregate Poisson loss"},
        "seasonal_feature_spec": feature_spec(cache.dim), "selection": selection,
        "test": test_results, "paired_daily_30min_total_mae": paired,
        "metric_definitions": {
            "units": "Full-scale TLC calls; 5-minute metrics average origin, point and horizon cells.",
            "mae_30min_total": "mean absolute difference between six-bucket prediction and actual sums, over origins and points",
            "mae_horizon_30min": "MAE of sixth five-minute bucket, not the 30-minute sum",
            "conditional_pp": "P(actual >= 1 | predicted >= 1), null if no predicted positives",
            "conditional_mae_given_observed_positive": "MAE over actual >= 1 cells, null if none",
            "calibration": "sum predictions / sum actuals; null for zero actual sum, with both sums reported; target-hour uses target bucket hour",
            "deviance": "mean 2*(prediction - actual + actual*log(actual/prediction)), zero log term when actual=0; prediction floored at 1e-12"},
        "limitations": "Only five test dates with overlapping origin windows; paired daily MAEs are descriptive, not significance tests. Validation includes MLK Jan 20, test does not; replay's week lag can refer to MLK. Summer distribution shift and pointwise missingness can matter. Replay assumes observed counts available through t-5, not proven operational availability.",
        "forecast": {"path": forecast.name, "sha256": digest(forecast), "rows": len(rows),
                     "ensemble": "arithmetic mean of the three winner seed predictions before scaling",
                     "sample_fraction": 0.002, "units": "sampled expected calls per five-minute target bucket, scaled exactly once",
                     "contract": "forecast_at is first target bucket; horizon 5 targets forecast_at; use this identical CSV for OFF and all policies without rescaling"}}
    write_json(args.output_dir / "metrics.json", metrics)
    print(f"Wrote {len(rows)} frozen forecast rows and metrics to {args.output_dir}", flush=True)


if __name__ == "__main__":
    main()
