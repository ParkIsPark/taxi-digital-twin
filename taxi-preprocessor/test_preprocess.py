import csv
import tempfile
import unittest
from pathlib import Path

from preprocess import preprocess


class PreprocessTests(unittest.TestCase):
    def test_counts_lag_zero_hours_and_chronological_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'calls.csv'
            source.write_text('timestamp,region\n2026-01-01 00:05,A\n2026-01-01 00:10,A\n2026-01-01 02:01,A\n2026-01-01 01:00,B\n', encoding='utf-8')
            preprocess(source, root / 'out', '2026-01-01 02:00', '2026-01-01 00:00', '2026-01-01 03:00')
            def read(name):
                with (root / 'out' / name).open(encoding='utf-8', newline='') as f:
                    return list(csv.DictReader(f))
            train, valid = read('train.csv'), read('validation.csv')
            self.assertEqual(len(train), 2)
            self.assertEqual(len(valid), 4)
            a1 = next(r for r in train if r['region'] == 'A')
            self.assertEqual((a1['timestamp'], a1['lag_1h'], a1['target_calls']), ('2026-01-01 01:00:00', '2', '0'))
            a2 = next(r for r in valid if r['region'] == 'A' and r['timestamp'].endswith('02:00:00'))
            self.assertEqual((a2['lag_1h'], a2['target_calls']), ('0', '1'))

    def test_rejects_missing_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'calls.csv'
            source.write_text('timestamp\n2026-01-01 00:00\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'region'):
                preprocess(source, root / 'out', '2026-01-02 00:00', '2026-01-01 00:00', '2026-01-03 00:00')


if __name__ == '__main__':
    unittest.main()
