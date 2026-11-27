import unittest

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F


class SeasonalHorizonFeaturesTests(unittest.TestCase):
    def setUp(self):
        # A continuous, naive wall-clock grid includes the nonexistent local
        # hour at the 2024 spring DST transition.
        self.grid = pd.date_range("2024-03-01", periods=3300, freq="5min")
        values = np.arange(len(self.grid) * 9, dtype=np.float32).reshape(-1, 9)
        self.observed = (values % 37).astype(np.float32)
        dst = (self.grid >= pd.Timestamp("2024-03-10 02:00")) & (
            self.grid < pd.Timestamp("2024-03-10 03:00")
        )
        self.observed[dst] = np.nan

        # Explicit zeros and missing observations at both lag periods and
        # at both ends of the six-step forecast horizon.
        origin = 2400
        for horizon in (0, 5):
            for lag in (288, 2016):
                self.observed[origin + horizon - lag, 0] = 0.0
                self.observed[origin + horizon - lag, 1] = np.nan

    def test_lag_blocks_masks_boundaries_and_dst(self):
        from module3_prediction.loop7_features import seasonal_horizon_features

        # 500 has previous-day history but no previous-week history; 2904
        # maps the previous day to the missing spring-forward hour.
        origins = np.array([0, 500, 2400, 2904], dtype=np.int64)
        features = seasonal_horizon_features(self.grid, self.observed, origins)

        self.assertEqual(features.dtype, np.dtype(np.float32))
        self.assertEqual(features.ndim, 3)
        self.assertEqual(features.shape[:2], (len(origins), 6))
        self.assertGreater(features.shape[2], 36)

        for row, origin in enumerate(origins):
            for horizon in range(6):
                for lag, log_start, mask_start in ((288, 0, 9), (2016, 18, 27)):
                    index = int(origin) + horizon - lag
                    if index < 0:
                        lagged = np.full(9, np.nan, dtype=np.float32)
                    else:
                        lagged = self.observed[index]
                    missing = np.isnan(lagged)
                    np.testing.assert_array_equal(
                        features[row, horizon, mask_start:mask_start + 9],
                        missing.astype(np.float32),
                    )
                    # The contract specifies log1p for observed values. The
                    # mask, rather than a particular missing-value fill, is
                    # what distinguishes missing from a genuine zero.
                    np.testing.assert_allclose(
                        features[row, horizon, log_start:log_start + 9][~missing],
                        np.log1p(lagged[~missing]),
                        rtol=1e-6,
                        atol=1e-6,
                    )

        for horizon in (0, 5):
            for log_start, mask_start in ((0, 9), (18, 27)):
                self.assertEqual(features[2, horizon, log_start], 0.0)
                self.assertEqual(features[2, horizon, mask_start], 0.0)
                self.assertEqual(features[2, horizon, mask_start + 1], 1.0)
            np.testing.assert_array_equal(features[3, horizon, 9:18], np.ones(9))
            np.testing.assert_array_equal(features[1, horizon, 27:36], np.ones(9))

    def test_no_future_observations_and_deterministic_calendar(self):
        from module3_prediction.loop7_features import seasonal_horizon_features

        origin = 2904
        origins = np.array([origin], dtype=np.int64)
        original = seasonal_horizon_features(self.grid, self.observed, origins)
        repeated = seasonal_horizon_features(self.grid, self.observed, origins)
        np.testing.assert_array_equal(original, repeated)

        changed_future = self.observed.copy()
        changed_future[origin:] = 12345.0
        changed_future[origin + 1::2] = np.nan
        without_future = seasonal_horizon_features(self.grid, changed_future, origins)
        np.testing.assert_array_equal(original, without_future)

        # Calendar and holiday features must depend on dates, not observations.
        changed_history = np.full_like(self.observed, 7.0)
        other = seasonal_horizon_features(self.grid, changed_history, origins)
        self.assertGreater(original.shape[-1], 36)
        np.testing.assert_array_equal(original[..., 36:], other[..., 36:])
        self.assertTrue(np.isfinite(original[..., 36:]).all())


class AggregatePoissonTests(unittest.TestCase):
    def test_combines_elementwise_and_aggregated_poisson_losses(self):
        from module3_prediction.loop7_features import aggregate_poisson

        log_rates = torch.linspace(-1.1, 1.2, 2 * 9 * 6).reshape(2, 9, 6)
        target = (torch.arange(2 * 9 * 6).reshape(2, 9, 6) % 5).float()
        elementwise = F.poisson_nll_loss(log_rates, target, log_input=True, reduction="mean")
        aggregate = F.poisson_nll_loss(
            torch.logsumexp(log_rates, dim=-1),
            target.sum(dim=-1),
            log_input=True,
            reduction="mean",
        )
        expected = elementwise + 0.5 * aggregate
        actual = aggregate_poisson(log_rates, target, weight=0.5)
        torch.testing.assert_close(actual, expected)
        torch.testing.assert_close(aggregate_poisson(log_rates, target), expected)


if __name__ == "__main__":
    unittest.main()
