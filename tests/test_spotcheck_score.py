"""Wilson and Newcombe intervals used by the resonance spot-check scorer."""
import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "spotcheck_score", Path(__file__).resolve().parents[1] / "py scripts" / "resonance_spotcheck_score.py")
sc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sc)


class Intervals(unittest.TestCase):
    def test_wilson_known_values(self):
        lo, hi = sc.wilson(50, 100)           # textbook: 0.404-0.596
        self.assertAlmostEqual(lo, 0.404, places=3)
        self.assertAlmostEqual(hi, 0.596, places=3)
        lo, hi = sc.wilson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.2775, places=3)

    def test_empty(self):
        self.assertEqual(sc.wilson(0, 0), (None, None))
        self.assertIsNone(sc.newcombe_diff(1, 0, 1, 2))

    def test_newcombe_contains_point_estimate_and_orders(self):
        d, lo, hi = sc.newcombe_diff(45, 60, 30, 60)
        self.assertAlmostEqual(d, 0.25)
        self.assertLess(lo, d)
        self.assertGreater(hi, d)
        self.assertGreater(lo, 0.0)           # 75% vs 50% at n=60 is a detectable gap


if __name__ == "__main__":
    unittest.main()
