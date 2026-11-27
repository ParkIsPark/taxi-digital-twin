import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd


class TransformerContractTests(unittest.TestCase):
    def test_split_origins_respects_future_bucket_boundaries(self):
        from module3_prediction.train_transformer import split_origins

        splits = split_origins(
            length=36,
            validation_start=18,
            test_start=27,
            history=4,
            horizons=6,
        )

        self.assertIsInstance(splits, dict)
        self.assertEqual(set(splits), {"train", "validation", "test"})
        for name, expected in {
            "train": np.arange(4, 13),
            "validation": np.arange(18, 22),
            "test": np.arange(27, 31),
        }.items():
            with self.subTest(split=name):
                self.assertIsInstance(splits[name], np.ndarray)
                np.testing.assert_array_equal(splits[name], expected)

    def test_frozen_forecast_single_tick_is_independent_of_supply(self):
        from module3_prediction.frozen_forecast import FrozenForecast

        tick = datetime(2025, 1, 27, 7, 5)
        point_ids = [f"zone_{i}" for i in range(9)]
        horizons = [5, 10, 15, 20, 25, 30]
        columns = [
            "point_id",
            "forecast_at",
            "target_time",
            "horizon_minutes",
            "predicted_calls",
        ]
        fixture = pd.DataFrame(
            [
                {
                    "point_id": point_id,
                    "forecast_at": tick,
                    "target_time": tick + timedelta(minutes=horizon - 5),
                    "horizon_minutes": horizon,
                    "predicted_calls": float(i + horizon / 10),
                }
                for i, point_id in enumerate(point_ids)
                for horizon in horizons
            ],
            columns=columns,
        )
        points = [{"point_id": point_id, "supply": 0} for point_id in point_ids]
        changed_supply = [
            {"point_id": point_id, "supply": 100 + i}
            for i, point_id in enumerate(point_ids)
        ]

        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory) / "forecast.csv"
            fixture.to_csv(csv_path, index=False)
            forecast = FrozenForecast(
                csv_path=csv_path,
                day=date(2025, 1, 27),
                seed=42,
                sample_fraction=1.0,
            )
            first = forecast.predict(minute=425, points=points)
            second = forecast.predict(minute=425, points=changed_supply)

        for result in (first, second):
            self.assertIsInstance(result, pd.DataFrame)
            self.assertEqual(len(result), 54)
            self.assertTrue(set(columns).issubset(result.columns))
            self.assertEqual(
                set(zip(result["point_id"], result["horizon_minutes"])),
                {(point_id, horizon) for point_id in point_ids for horizon in horizons},
            )
            self.assertTrue((pd.to_datetime(result["forecast_at"]) == tick).all())
            expected_targets = tick + pd.to_timedelta(
                result["horizon_minutes"] - 5, unit="min"
            )
            pd.testing.assert_series_equal(
                pd.to_datetime(result["target_time"]).reset_index(drop=True),
                pd.Series(expected_targets).reset_index(drop=True),
                check_names=False,
            )

        def canonical(result):
            return result.sort_values(["point_id", "horizon_minutes"]).reset_index(drop=True)

        pd.testing.assert_frame_equal(canonical(first), canonical(second))


if __name__ == "__main__":
    unittest.main()
