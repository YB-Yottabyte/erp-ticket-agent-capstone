"""Checks for the trust report's statistics (no model calls)."""

import unittest

from eval.trust_report import upper_bound


class UpperBoundTests(unittest.TestCase):
    def test_zero_errors_matches_closed_form(self):
        # With 0 errors the exact bound is 1 - 0.05 ** (1/n) (close to the "rule of three", 3/n).
        self.assertAlmostEqual(upper_bound(0, 43), 1 - 0.05 ** (1 / 43), places=9)
        self.assertAlmostEqual(upper_bound(0, 100), 0.0295, places=3)

    def test_bound_is_above_the_observed_rate(self):
        for errors, n in [(1, 20), (5, 100), (10, 30)]:
            self.assertGreater(upper_bound(errors, n), errors / n)
            self.assertLess(upper_bound(errors, n), 1.0)

    def test_more_evidence_tightens_the_bound(self):
        self.assertLess(upper_bound(0, 100), upper_bound(0, 43))


if __name__ == "__main__":
    unittest.main()
