"""Scaled historical observations and in-memory Module 3 model for live ticks."""
from __future__ import annotations

import os
os.environ.setdefault("OMP_NUM_THREADS", "2")

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from module3_prediction import forecast


class LiveDemand:
    def __init__(self, observations, sim_date="2025-01-27", sample_fraction=0.002, seed=1907,
                 validation_start=None):
        self.day = pd.Timestamp(sim_date)
        if pd.isna(self.day) or self.day.tz is not None or self.day != self.day.normalize():
            raise ValueError("sim_date must be a naive local date")
        if not np.isfinite(sample_fraction) or not 0 <= sample_fraction <= 1:
            raise ValueError("sample_fraction must be between 0 and 1")
        validation_start = (forecast._local_aligned_cut(validation_start, "validation_start")
                            if validation_start else self.day - pd.Timedelta(days=5))
        if validation_start >= self.day:
            raise ValueError("validation_start must precede simulation day")
        source = forecast.read_observations(observations)
        # Discard the entire simulation day and later before sampling or constructing labels.
        history = source.loc[source["timestamp_nyc"] < self.day].copy().reset_index(drop=True)
        if history.empty:
            raise ValueError("No history before simulation day")
        original_volume = int(history["request_count"].sum())
        rng = np.random.default_rng(seed)
        history["request_count"] = rng.binomial(history["request_count"].to_numpy(dtype=np.int64), sample_fraction)
        self.history = history
        examples = forecast.build_examples(history, validation_start, self.day, require_test=False)
        train = examples.loc[examples["split"] == "train"]
        validation = examples.loc[examples["split"] == "validation"]
        if train["actual_calls"].sum() <= 0:
            raise ValueError("Poisson candidates require a positive scaled training target")
        fitted = {}
        scores = {}
        for name, config in forecast.MODEL_CONFIGS.items():
            model = HistGradientBoostingRegressor(**config).fit(train[forecast.FEATURES], train["actual_calls"])
            predicted = forecast._checked_prediction(model.predict(validation[forecast.FEATURES]))
            scores[name] = forecast._score(validation["actual_calls"], predicted)[0]
            fitted[name] = model
        order = list(forecast.MODEL_CONFIGS)
        selected = min(order, key=lambda name: (scores[name], order.index(name)))
        self.model = fitted[selected]
        self.selection = {
            "selected_model": selected, "selection_metric": "overall validation MAE",
            "validation_mae": scores, "tie_break_order": order,
            "candidate_configurations": forecast.MODEL_CONFIGS, "features": forecast.FEATURES,
            "validation_start": validation_start.isoformat(), "test_start": self.day.isoformat(),
            "sim_date": self.day.date().isoformat(), "sample_fraction": sample_fraction, "seed": seed,
            "historical_original_volume": original_volume,
            "historical_scaled_volume": int(history["request_count"].sum()),
            "train_scaled_target_volume": int(train["actual_calls"].sum()),
            "validation_scaled_target_volume": int(validation["actual_calls"].sum()),
        }

    def predict(self, decision_minute, points):
        """Construct inference features only; no target observation join is performed."""
        issue = self.day + pd.Timedelta(minutes=decision_minute)
        rows = [{"point_id": point["point_id"], "forecast_at": issue,
                 "last_observed": point["request_count"], "horizon_minutes": horizon,
                 "target_time": issue + pd.Timedelta(minutes=horizon - 5)}
                for point in points for horizon in forecast.HORIZONS]
        frame = forecast.build_features(pd.DataFrame(rows), self.history, require_week=True)
        frame["predicted_calls"] = forecast._checked_prediction(self.model.predict(frame[forecast.FEATURES]))
        return frame
