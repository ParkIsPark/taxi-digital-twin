"""Adapter for immutable, precomputed five-minute demand forecasts."""
from __future__ import annotations

import numpy as np
import pandas as pd


HORIZONS = (5, 10, 15, 20, 25, 30)
COLUMNS = ("point_id", "forecast_at", "target_time", "horizon_minutes", "predicted_calls")


class FrozenForecast:
    def __init__(self, csv_path, day, seed, sample_fraction):
        self.day = pd.Timestamp(day)
        if pd.isna(self.day) or self.day.tz is not None or self.day != self.day.normalize():
            raise ValueError("day must be a naive local date")
        if not np.isfinite(sample_fraction) or not 0 <= sample_fraction <= 1:
            raise ValueError("sample_fraction must be between 0 and 1")
        if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
            raise ValueError("seed must be an integer")

        frame = pd.read_csv(csv_path, dtype={"point_id": str})
        if not set(COLUMNS).issubset(frame.columns):
            raise ValueError("forecast CSV is missing required columns")
        if frame.empty:
            raise ValueError("forecast CSV is empty")
        frame = frame.loc[:, list(COLUMNS)].copy()
        if frame["point_id"].isna().any() or (frame["point_id"].str.strip() == "").any():
            raise ValueError("forecast point_id must be nonempty")
        for column in ("forecast_at", "target_time"):
            try:
                parsed = pd.to_datetime(frame[column], errors="raise")
                if not pd.api.types.is_datetime64_ns_dtype(parsed.dtype):
                    raise ValueError("timestamps must be naive local times")
                if parsed.isna().any():
                    raise ValueError("timestamps must not be missing")
                frame[column] = parsed
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"invalid {column}: {exc}") from exc
        issue = frame["forecast_at"]
        if ((issue.dt.minute % 5 != 0) | (issue.dt.second != 0) |
                (issue.dt.microsecond != 0) | (issue.dt.nanosecond != 0)).any():
            raise ValueError("forecast_at must be a five-minute boundary")
        try:
            horizons = pd.to_numeric(frame["horizon_minutes"], errors="raise")
            values = pd.to_numeric(frame["predicted_calls"], errors="raise")
            if not horizons.isin(HORIZONS).all():
                raise ValueError("invalid forecast horizon")
            if not np.isfinite(values.to_numpy(dtype=float)).all() or (values < 0).any():
                raise ValueError("predicted_calls must be finite and nonnegative")
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid forecast values: {exc}") from exc
        frame["horizon_minutes"] = horizons.astype(int)
        frame["predicted_calls"] = values.astype(float)
        if not (frame["target_time"] == issue + pd.to_timedelta(frame["horizon_minutes"] - 5, unit="min")).all():
            raise ValueError("target_time does not match forecast_at and horizon")
        if frame.duplicated(["forecast_at", "point_id", "horizon_minutes"]).any():
            raise ValueError("duplicate forecast issue, point and horizon")
        point_set = None
        for _, group in frame.groupby("forecast_at", sort=False):
            points = frozenset(group["point_id"])
            if len(points) != 9 or len(group) != 9 * len(HORIZONS):
                raise ValueError("each forecast issue must have nine points and six horizons per point")
            if point_set is None:
                point_set = points
            elif points != point_set:
                raise ValueError("forecast issues must have the same nine points")
        self._frame = frame
        self._points = point_set
        # Match LiveDemand's selection metadata without claiming a model was fitted.
        self.selection = {
            "selected_model": "frozen_forecast",
            "selection_metric": "precomputed",
            "validation_mae": {},
            "tie_break_order": [],
            "candidate_configurations": {},
            "features": [],
            "validation_start": None,
            "test_start": self.day.isoformat(),
            "sim_date": self.day.date().isoformat(),
            "sample_fraction": float(sample_fraction),
            "seed": int(seed),
            "historical_original_volume": None,
            "historical_scaled_volume": None,
            "train_scaled_target_volume": None,
            "validation_scaled_target_volume": None,
        }

    def predict(self, minute, points):
        if isinstance(minute, bool) or not isinstance(minute, (int, np.integer)) or not 0 <= minute < 1440 or minute % 5:
            raise ValueError("minute must be a five-minute boundary within the day")
        if not isinstance(points, (list, tuple)) or len(points) != 9:
            raise ValueError("points must contain exactly nine points")
        try:
            ids = [point["point_id"] for point in points]
            if len(set(ids)) != 9 or frozenset(ids) != self._points:
                raise ValueError("points do not match the frozen forecast")
        except (KeyError, TypeError) as exc:
            raise ValueError("points must contain valid point_id values") from exc
        issue = self.day + pd.Timedelta(minutes=int(minute))
        result = self._frame.loc[self._frame["forecast_at"] == issue]
        if result.empty:
            raise ValueError(f"no frozen forecast for {issue}")
        return result.copy().reset_index(drop=True)
