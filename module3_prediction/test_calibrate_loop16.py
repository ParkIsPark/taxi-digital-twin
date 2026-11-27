"""Pre-holdout Loop 16 protocol regressions.

Run: python -m unittest module3_prediction.test_calibrate_loop16
For the CPU E1 inference check, run this file as a module with --e1-causality
and --e1-input pointing to a local counts snapshot ending no later than
2025-02-07. Alternatively set LOOP16_E1_CAUSALITY=1 and LOOP16_E1_INPUT.
Only provide a pre-holdout snapshot: the E1 loader reads the supplied file.
The E1 check uses a seeded untrained E1 architecture and an input hook, not
frozen weights; it tests the inference boundary, not forecast quality.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
import pandas as pd

from module3_prediction import calibrate_loop16 as cal


E1_CAUSALITY = os.environ.get('LOOP16_E1_CAUSALITY') == '1'
E1_INPUT = os.environ.get('LOOP16_E1_INPUT')


class ProtocolTests(unittest.TestCase):
    def test_wide_counts_header_and_fit_cutoff(self):
        # Timestamp plus the nine point columns, as in the model input CSV.
        ticks = pd.date_range('2025-02-01', '2025-02-07 23:55', freq='5min')
        wide = pd.DataFrame(3, index=range(len(ticks)), columns=cal.POINTS)
        wide.insert(0, 'timestamp', ticks)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'counts.csv'
            wide.to_csv(path, index=False)
            counts = cal.load_counts(path, cal.VALIDATION[-1])
            self.assertEqual(counts.loc[(pd.Timestamp('2025-02-07 23:55'), 'A1')], 3)
            self.assertEqual(len(counts), len(ticks) * 9)
            # Include the legitimate final bucket too: extra future rows must
            # not be silently truncated to the requested fitting interval.
            extra = wide.iloc[[-1]].copy()
            extra['timestamp'] = pd.Timestamp('2025-02-08 00:00')
            pd.concat([wide, extra], ignore_index=True).to_csv(path, index=False)
            with self.assertRaises(ValueError):
                cal.load_counts(path, cal.VALIDATION[-1])

    def test_forecast_file_signature_and_canonical_order(self):
        day = '2025-02-04'
        frame = cal.expected_keys(day)
        frame['predicted_calls'] = 0.002
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'predictions.csv'

            def read(df):
                df.to_csv(path, index=False)
                return cal.forecast_frame(path, day)

            result = read(frame)
            pd.testing.assert_frame_equal(result[cal.COLUMNS], frame[cal.COLUMNS])
            variants = {}
            variants['short'] = frame.iloc[:-1]
            variants['reshuffled'] = frame.iloc[::-1].reset_index(drop=True)
            bad = frame.copy()
            bad.loc[0, 'horizon_minutes'] = 35
            variants['invalid horizon'] = bad
            bad = frame.copy()
            bad.loc[0, 'horizon_minutes'] = 10
            variants['inconsistent horizon and target'] = bad
            bad = frame.copy()
            bad.loc[0, 'target_time'] += pd.Timedelta(days=1)
            variants['wrong target date'] = bad
            bad = frame.copy()
            bad.loc[0, 'point_id'] = 'Z9'
            variants['wrong point'] = bad
            bad = frame.copy()
            bad.iloc[0] = bad.iloc[1]
            variants['duplicate key'] = bad
            for name, variant in variants.items():
                with self.subTest(name=name), self.assertRaises(ValueError):
                    read(variant)

    def test_seasonal_lookup_keys_and_sample_units(self):
        origin = pd.Timestamp('2025-02-07 07:05')
        targets = [origin, origin + pd.Timedelta(minutes=25)]
        frame = pd.DataFrame({
            'point_id': ['A1', 'A1'], 'forecast_at': [origin, origin],
            'target_time': targets, 'horizon_minutes': [5, 30],
            'predicted_calls': [0.020, 0.006],
        })
        week = [t - pd.Timedelta(days=7) for t in targets]
        # Decoy values at a wrong lag and in the future expose accidental
        # lookups; record actual requested keys rather than only outputs.
        index = pd.MultiIndex.from_tuples(
            [(targets[0], 'A1'), (targets[1], 'A1'),
             (week[0], 'A1'), (week[1], 'A1'),
             (origin - pd.Timedelta(days=1), 'A1'),
             (origin + pd.Timedelta(days=1), 'A1')], names=['timestamp', 'point_id'])
        series = pd.Series([11, 12, 21, 22, 900, 999], index=index)

        class ObservedCounts:
            def __init__(self):
                self.index = series.index
                self.lookups = []

            def reindex(self, keys):
                self.lookups.append(list(keys))
                return series.reindex(keys)

        counts = ObservedCounts()
        joined = cal.joined(frame, counts)
        self.assertEqual(counts.lookups[0], [(t, 'A1') for t in targets])
        self.assertEqual(counts.lookups[1], [(t, 'A1') for t in week])
        self.assertTrue(all(t <= origin - pd.Timedelta(minutes=5)
                            for t, _ in counts.lookups[1]))
        np.testing.assert_allclose(joined['seasonal'], [21, 22])
        np.testing.assert_allclose(joined['e1'], [10, 3])  # divide exactly once
        candidate = {'id': 'C0', 'w': 0.0, 'rates': [1.0] * 9}
        full = cal.predict(joined, candidate)
        np.testing.assert_allclose(full, [10, 3])
        np.testing.assert_allclose(full * cal.FRACTION, [0.020, 0.006])
        mixed = {'id': 'regional-w0.2', 'w': 0.2, 'rates': [1.0] * 9}
        np.testing.assert_allclose(cal.predict(joined, mixed), [12.2, 6.8])

    def test_bad_fraction_provenance_refused_before_forecasts_or_labels(self):
        # Values alone cannot identify a factor when metadata is falsified.
        # Test the explicit metadata gate, not an impossible value heuristic.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reference_sha = 'c' * 64
            day = '2025-02-04'
            prov = {'input_sha256': 'a' * 64, 'selection_sha256': 'b' * 64,
                    'winner': 'E1', 'selected_checkpoints': [], 'device': 'cuda',
                    'point_ids': cal.POINTS, 'sample_fraction': 0.001,
                    'forecasts': {day: {}}}
            path = root / 'provenance.json'
            path.write_bytes(cal.json_bytes(prov))
            with mock.patch.object(cal, 'safe_forecast_path', side_effect=AssertionError('forecast access')) as forecast_path, \
                 mock.patch.object(cal, 'forecast_frame', side_effect=AssertionError('forecast read')) as forecast, \
                 mock.patch.object(cal, 'verify_regression', side_effect=AssertionError('regression read')) as regression, \
                 mock.patch.object(cal, 'load_counts', side_effect=AssertionError('label read')) as labels:
                with self.assertRaisesRegex(
                        ValueError, '^forecast provenance input, selection, points, checkpoints or sample fraction mismatch$'):
                    cal.load_provenance(root, 'a' * 64, 'b' * 64, [], [day], reference_sha)
                forecast_path.assert_not_called()
                forecast.assert_not_called()
                regression.assert_not_called()
                labels.assert_not_called()
            prov['sample_fraction'] = 0.002
            path.write_bytes(cal.json_bytes(prov))
            with mock.patch.object(cal, 'verify_regression') as regression:
                loaded, frames = cal.load_provenance(root, 'a' * 64, 'b' * 64, [], [], reference_sha)
            self.assertEqual(loaded['sample_fraction'], 0.002)
            self.assertEqual(frames, {})
            regression.assert_called_once_with(prov, root, reference_sha)

    def test_rates_are_clipped_and_lock_validation_rejects_out_of_range(self):
        for actual, expected in ((100.0, 1.25), (0.1, 0.8)):
            data = pd.DataFrame({'point_id': cal.POINTS, 'actual': actual, 'e1': 1.0})
            candidates = cal.candidates(data)
            self.assertEqual(len(candidates), 9)
            for i, candidate in enumerate(candidates):
                cal.validate_candidate(candidate, i)
                self.assertEqual(candidate['rates'], [1.0 if i == 0 else expected] * 9)
        for invalid in (0.799, 1.251, float('nan'), True):
            candidate = {'id': 'regional-w0.0', 'w': 0.0, 'rates': [1.0] * 9}
            candidate['rates'][0] = invalid
            with self.subTest(rate=invalid), self.assertRaises(ValueError):
                cal.validate_candidate(candidate, 5)

    def test_evaluate_digest_gate_precedes_holdout_access(self):
        args = mock.Mock()
        args.lock_sha256 = 'not-a-sha256'
        args.counts.open.side_effect = AssertionError('holdout counts read')
        args.forecasts_dir.__truediv__ = mock.Mock(side_effect=AssertionError('holdout forecast read'))
        with self.assertRaises(ValueError):
            cal.evaluate(args)
        args.lock.read_bytes.assert_not_called()
        args.counts.open.assert_not_called()


class E1CausalityTest(unittest.TestCase):
    @unittest.skipUnless(E1_CAUSALITY, 'opt in with --e1-causality or LOOP16_E1_CAUSALITY=1')
    def test_real_replay_issue_history_boundary(self):
        if not E1_INPUT:
            self.fail('E1 causality requires --e1-input or LOOP16_E1_INPUT: a pre-holdout counts snapshot')
        import torch
        from module3_prediction import export_replay_forecasts as replay
        from module3_prediction import train_transformer_loop7 as loop7

        base = loop7.base
        # This must be a snapshot, not a file containing later holdout rows:
        # load_data reads the input file before it can validate its endpoint.
        grid, points, counts, _ = base.load_data(Path(E1_INPUT))
        self.assertLessEqual(grid[-1], pd.Timestamp('2025-02-07 23:55'))
        self.assertEqual(list(points), cal.POINTS)
        ticks, origins, data, calendar = replay.replay_window(pd.Timestamp('2025-02-07'), grid, counts)
        origin = int(origins[0])
        self.assertEqual(ticks[0], pd.Timestamp('2025-02-07 07:05'))
        # Restore actual origin-and-later counts, which replay_window deliberately
        # masks after the final origin. The chosen origin is a real replay issue.
        replay_grid = pd.date_range(ticks[0] - base.HISTORY * base.FREQ,
                                    periods=len(data), freq=base.FREQ)
        source = grid.get_indexer(replay_grid)
        present = source >= 0
        data[present] = counts[source[present]]
        self.assertTrue(np.isfinite(data[origin:origin + base.HORIZONS]).all())
        self.assertTrue(np.isfinite(data[origin - base.HISTORY:origin]).all())
        altered = data.copy()
        altered[origin:] = np.where(np.isfinite(altered[origin:]), altered[origin:] + 1000, altered[origin:])
        history_changed = data.copy()
        history_changed[origin - 1] += 1000
        device = torch.device('cpu')
        torch.manual_seed(19)
        model = loop7.make_model('E1', calendar.shape[1], None, device).eval()
        seen = []
        hook = model.register_forward_pre_hook(lambda _model, inputs: seen.append(inputs[0].detach().clone()))
        try:
            with torch.no_grad():
                results = [loop7.forward(model, 'E1', np.array([origin]), values,
                                         calendar, device, None, False)
                           for values in (data, altered, history_changed)]
        finally:
            hook.remove()
        self.assertEqual(len(seen), 3)
        self.assertTrue(torch.isfinite(results[0]).all().item())
        torch.testing.assert_close(results[0], results[1], rtol=0, atol=0)
        # Inspect what make_batch actually supplied to the E1 model: no origin
        # or later count is included, while the t-5 history bucket is included.
        torch.testing.assert_close(seen[0], seen[1], rtol=0, atol=0)
        self.assertFalse(torch.equal(seen[0], seen[2]), 't-5 must be in model history')
        batch = base.make_batch(np.array([origin]), data, calendar, device, targets=False)
        torch.testing.assert_close(batch[0], seen[0], rtol=0, atol=0)


if __name__ == '__main__':
    if '--e1-causality' in sys.argv:
        E1_CAUSALITY = True
        sys.argv.remove('--e1-causality')
    if '--e1-input' in sys.argv:
        i = sys.argv.index('--e1-input')
        if i + 1 >= len(sys.argv):
            raise SystemExit('--e1-input requires a pre-holdout CSV path')
        E1_INPUT = sys.argv[i + 1]
        del sys.argv[i:i + 2]
    # skipUnless is evaluated at class definition, before CLI parsing.
    if E1_CAUSALITY:
        E1CausalityTest.test_real_replay_issue_history_boundary.__unittest_skip__ = False
    unittest.main()
