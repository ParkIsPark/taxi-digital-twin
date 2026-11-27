import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from tlc_embedding import build_dataset


class TlcEmbeddingTests(unittest.TestCase):
    def test_time_split_and_past_only_vectors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = []
            for hour in pd.date_range('2025-01-01', periods=40, freq='h'):
                for region in (1, 2):
                    rows.extend({'request_datetime': hour + pd.Timedelta(minutes=1), 'PULocationID': region} for _ in range(region))
            pd.DataFrame(rows).to_csv(root / 'trips.csv', index=False)
            train, validation, _ = build_dataset(root / 'trips.csv', root / 'output', '2025-01-02 06:00', lookback=4, dimensions=2)
            self.assertTrue((train.timestamp < pd.Timestamp('2025-01-02 06:00')).all())
            self.assertTrue((validation.timestamp >= pd.Timestamp('2025-01-02 06:00')).all())
            self.assertEqual(set(train.target_calls), {1, 2})
            self.assertTrue(np.isfinite(validation[['embedding_1', 'embedding_2']].to_numpy()).all())
            self.assertEqual(train.loc[train.region == '1', 'lag_1h'].iloc[0], 1)
            self.assertTrue((root / 'output' / 'embedding_model.joblib').exists())
            pd.DataFrame(rows).to_parquet(root / 'trips.parquet', index=False)
            parquet_train, _, _ = build_dataset(root / 'trips.parquet', root / 'parquet_output', '2025-01-02 06:00', lookback=4, dimensions=2)
            pd.testing.assert_frame_equal(train, parquet_train)

    def test_rejects_missing_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pd.DataFrame({'request_datetime': ['2025-01-01']}).to_csv(root / 'trips.csv', index=False)
            with self.assertRaisesRegex(ValueError, 'PULocationID'):
                build_dataset(root / 'trips.csv', root / 'output', '2025-01-02')


if __name__ == '__main__':
    unittest.main()
