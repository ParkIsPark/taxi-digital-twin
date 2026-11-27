"""Seasonal lag and known-calendar features for six five-minute horizons."""

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
import torch
import torch.nn.functional as F


_HORIZONS = 6
_POINTS = 9
_DAY = 288
_WEEK = 2016


def seasonal_horizon_features(grid, observed, origins):
    """Build float32 features for each origin and target horizon.

    ``grid`` is a continuous, timezone-naive five-minute NYC wall-clock
    grid; missing buckets in ``observed`` are NaN. Origins are indices of
    first target buckets, and can equal the grid length for a forecast just
    beyond its end. No observation at or after an origin is used.

    Columns are day log-counts, day missing masks, week log-counts, week
    missing masks (nine columns each), target time-of-day sine and cosine,
    target weekday one-hot (Monday first), and observed federal holiday
    indicators for the target, prior-day and prior-week dates. Missing lag
    counts are filled with zero before taking log1p.
    """
    grid = pd.DatetimeIndex(grid)
    observed = np.asarray(observed)
    origins = np.asarray(origins)
    if grid.tz is not None or grid.hasnans:
        raise ValueError("grid must contain naive, nonmissing wall timestamps")
    if len(grid) > 1 and not np.all(np.diff(grid.asi8) == pd.Timedelta(minutes=5).value):
        raise ValueError("grid must be continuous at five-minute intervals")
    if observed.shape != (len(grid), _POINTS):
        raise ValueError("observed must have shape (len(grid), 9)")
    if origins.ndim != 1 or (origins.size and not np.issubdtype(origins.dtype, np.integer)):
        raise ValueError("origins must be a one-dimensional integer array")
    if np.any(origins < 0) or np.any(origins > len(grid)):
        raise ValueError("origins must lie between 0 and len(grid)")
    if not origins.size:
        return np.empty((0, _HORIZONS, 48), dtype=np.float32)
    if not len(grid):
        raise ValueError("a nonempty grid is required to project target dates")

    origins = origins.astype(np.int64, copy=False)
    target_indices = origins[:, None] + np.arange(_HORIZONS, dtype=np.int64)
    blocks = []
    for lag in (_DAY, _WEEK):
        indices = target_indices - lag
        valid = (indices >= 0) & (indices < len(grid)) & (indices < origins[:, None])
        lagged = np.zeros((len(origins), _HORIZONS, _POINTS), dtype=observed.dtype)
        lagged[valid] = observed[indices[valid]]
        missing = ~valid[..., None] | np.isnan(lagged)
        blocks.append(np.log1p(np.where(missing, 0, lagged)).astype(np.float32))
        blocks.append(missing.astype(np.float32))

    # Project dates instead of indexing the grid: lag dates may precede its
    # beginning, and a forecast can extend beyond its end.
    targets = pd.DatetimeIndex(
        grid[0] + pd.to_timedelta(target_indices.ravel() * 5, unit="min")
    )
    minute = np.asarray(targets.hour * 60 + targets.minute, dtype=np.float32)
    angle = 2.0 * np.pi * minute / 1440.0
    time_of_day = np.column_stack((np.sin(angle), np.cos(angle)))
    weekday = np.eye(7, dtype=np.float32)[np.asarray(targets.dayofweek)]
    target_dates = targets.normalize()
    day_dates = target_dates - pd.Timedelta(days=1)
    week_dates = target_dates - pd.Timedelta(days=7)
    holidays = USFederalHolidayCalendar().holidays(
        start=week_dates.min(), end=target_dates.max()
    )
    holiday_flags = np.column_stack(
        (target_dates.isin(holidays), day_dates.isin(holidays), week_dates.isin(holidays))
    )
    calendar = np.column_stack((time_of_day, weekday, holiday_flags)).astype(np.float32)
    blocks.append(calendar.reshape(len(origins), _HORIZONS, -1))
    return np.concatenate(blocks, axis=-1)


def aggregate_poisson(log_rates, target, weight=0.5):
    """Mean per-bucket Poisson loss plus weighted six-bucket total loss."""
    elementwise = F.poisson_nll_loss(log_rates, target, log_input=True, reduction="mean")
    aggregate = F.poisson_nll_loss(
        torch.logsumexp(log_rates, dim=-1),
        target.sum(dim=-1),
        log_input=True,
        reduction="mean",
    )
    return elementwise + weight * aggregate
