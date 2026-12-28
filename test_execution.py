import unittest

import numpy as np

from execution import H, labels, masks
from fresh import saving
from micro import book, describe, ofi, vwap
from routing import cost_paths
from study import replay


class Books(unittest.TestCase):
    def setUp(self):
        self.raw = {
            "b": [[100 - i, 3] for i in range(15)],
            "a": [[101 + i, 1] for i in range(15)],
        }

    def test_microprice(self):
        z = book(self.raw)
        x = describe(z, z, [20, -5])
        self.assertAlmostEqual(x[1], 0.5)
        self.assertAlmostEqual(x[2], 0.25 * 10000 / 100.5)
        self.assertAlmostEqual(x[-2], 0.6)

    def test_ofi(self):
        old = book(self.raw)
        self.raw["b"][0] = [100.1, 20]
        self.raw["a"][0][1] = 4
        self.assertEqual(ofi(book(self.raw), old)[0], 17)

    def test_invalid(self):
        self.raw["b"][0][0] = 101
        with self.assertRaises(ValueError):
            book(self.raw)

    def test_vwap(self):
        bids, _ = book(self.raw)
        self.assertAlmostEqual(vwap(bids, 4), 99.75)
        with self.assertRaises(ValueError):
            vwap(bids, 46)


class Execution(unittest.TestCase):
    def setUp(self):
        self.x = np.full((160, 4), 100.0)
        self.r = np.full(160, 10.0)

    def label(self, stress=False):
        return labels(self.x, self.r, 0.01, 1, True, stress)

    def test_no_touch_credit(self):
        self.x[2, 2] = 99.96
        self.assertFalse(self.label().fill[0])
        self.x[2, 2] = 99.95
        self.assertTrue(self.label().fill[0])
        self.assertFalse(self.label(True).fill[0])

    def test_cannot_cross_post_only(self):
        self.x[2, 0] = 99.95
        self.x[2, 2] = 99.94
        self.assertFalse(self.label().fill[0])

    def test_target_before_fill_unknown(self):
        self.x[2, 1:3] = [110, 99.95]
        self.assertEqual(self.label().duration[0], H)
        self.x[2, 2] = 99.0
        self.assertEqual(self.label().duration[0], 1)
        self.assertLess(self.label().gross[0], 0)

    def test_guard_boundaries(self):
        eligible = masks(np.ones(1440, bool))
        self.assertFalse(eligible[479])
        self.assertTrue(eligible[480])
        self.assertFalse(eligible[119])
        self.assertFalse(labels(self.x, self.r, 0.01, 1, False).fill[-H - 1 :].any())

    def test_no_overlap(self):
        y = labels(self.x, self.r, 0.01, 1, False)
        _, _, log = replay(np.ones((160, 2)), np.ones(160, bool), [y, y], 0, 160, 2)
        self.assertEqual(len(log), 0)
        x = np.full((1440, 4), 100.0)
        y = labels(x, np.full(1440, 10.0), 0.01, 1, False)
        _, _, log = replay(np.ones((1440, 2)), np.ones(1440, bool), [y, y], 0, 1440, 0)
        self.assertTrue((np.diff(log[:, 0]) >= H + 2).all())

    def test_fallback_not_free(self):
        self.x[3, 0] = 101.0
        val, fill, post = cost_paths(self.x, 0.01, np.ones(len(self.x)))
        self.assertFalse(fill[0])
        self.assertTrue(post[0])
        self.assertLess(val[0], -100)

    def test_sign_and_fees(self):
        self.assertAlmostEqual(saving(1, 100, 100, 100, True, 0), 4.54)
        self.assertAlmostEqual(saving(-1, 100, 100, 100, False, 1), -1)
