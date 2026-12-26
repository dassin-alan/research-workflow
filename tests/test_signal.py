import importlib.util
from pathlib import Path
import unittest

import numpy as np

src = Path(__file__).resolve().parents[1] / "skills/physics-signal-modeling/scripts/signal_checks.py"
spec = importlib.util.spec_from_file_location("signal_checks", src)
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class SensorChecks(unittest.TestCase):
    def test_volume(self):
        for flow, expected in [([2, 2, 2], True), ([2, 3, 2], False), ([-1, 5, -1], False)]:
            ok, _ = checks.check_flow_conservation([0, 1, 2], [4, 6, 8], flow)
            self.assertEqual(ok, expected)

    def test_nonmonotone_clock(self):
        with self.assertRaises(ValueError):
            checks.check_flow_conservation([0, 0], [1, 1], [1, 1])

    def test_saturated_nan_cannot_pass(self):
        with self.assertRaises(ValueError):
            checks.check_censoring_lower_bound([65535], [np.nan])

    def test_forecast_alignment(self):
        with self.assertRaises(ValueError):
            checks.check_causal_invariance(lambda x: x[:1], np.arange(5), 2)

    def test_reused_output_buffer(self):
        buf = np.zeros(6)
        def leaky(x):
            buf[:] = x.mean()
            return buf
        self.assertFalse(checks.check_causal_invariance(leaky, np.arange(6), 2)[0])

    def test_reset_and_gap(self):
        summary = checks.detect_staircase_gaps([0, 1, 20, 0])
        self.assertEqual(summary["gap_indices"], [1])
        self.assertEqual(summary["negative_reversals"], [2])
