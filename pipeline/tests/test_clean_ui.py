"""The clean-up of the interface art (clean_ui.py), on drawn pictures.

Run from pipeline/:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from clean_ui import File, clean, packed, soft, stairs  # noqa: E402
from pack_ui import SCALE, build  # noqa: E402


def four(a: np.ndarray) -> np.ndarray:
    return a.repeat(SCALE, 0).repeat(SCALE, 1)


class OutlineTests(unittest.TestCase):
    def test_a_box_and_a_frame_stay_exact(self):
        mask = np.zeros((30, 40), bool)
        mask[5:25, 6:34] = True
        mask[10:20, 12:28] = False
        np.testing.assert_array_equal(soft(mask), four(mask) * 255)
        self.assertEqual(stairs(mask), 0)

    def test_what_touches_the_edge_goes_on_there(self):
        mask = np.zeros((20, 20), bool)
        mask[8:] = True
        np.testing.assert_array_equal(soft(mask), four(mask) * 255)
        np.testing.assert_array_equal(soft(np.ones((9, 7), bool)), 255)

    def test_a_slope_loses_its_stairs(self):
        y, x = np.mgrid[:40, :40]
        mask = x > y
        self.assertGreater(stairs(mask), 20)
        a = soft(mask) / 255
        y, x = (np.mgrid[:160, :160] + 0.5) / SCALE
        off = x - y - 0.5  # the line through the middle of the stairs
        far = (np.abs(off) > 0.3) & (np.minimum(x, y) > 3) & (np.maximum(x, y) < 37)
        np.testing.assert_array_equal(a[far], (off > 0)[far])
        self.assertTrue(((a > 0.1) & (a < 0.9)).any())

    def test_a_pointer_has_an_even_rim(self):
        y, x = np.mgrid[:40, :40] - 19.5
        far = np.hypot(y, x)
        argb = np.where(far < 14, 0xFFC08040, 0).astype(np.uint32)
        argb[(far < 14) & (far >= 12.6) & ((x + y) % 2 == 0)] = 0xFF000000  # a black line that comes and goes
        big = four(np.dstack([argb >> 16 & 255, argb >> 8 & 255, argb & 255, argb >> 24]).astype(np.uint8))
        y, x = (np.mgrid[:160, :160] - 79.5) / 4
        ring = np.abs(np.hypot(y, x) - 13.6) < 0.2
        out, item = clean(big, argb, "CURSORS"), clean(big, argb, "IRING")
        self.assertLess(out[ring][:, 0].std(), 0.6 * item[ring][:, 0].std())
        middle = np.hypot(y, x) < 11
        np.testing.assert_array_equal(out[middle], big[middle])

    def test_a_disc_keeps_its_size(self):
        y, x = np.mgrid[:40, :40] - 19.5
        mask = np.hypot(y, x) < 14
        self.assertAlmostEqual(soft(mask).mean() / 255, mask.mean(), delta=0.01)


class MeshTests(unittest.TestCase):
    def setUp(self):
        y, x = np.mgrid[:48, :48]
        level = (60 + 2 * x + y).astype(np.uint32)
        self.argb = 0xFF000000 | level * 0x010101
        y, x = np.mgrid[:192, :192]
        self.smooth = 60 + 2 * x / 4 + y / 4
        net = self.smooth + 30 * ((x + y) % 6 < 3) - 15
        self.big = np.dstack([net.astype(np.uint8)] * 3 + [np.full(net.shape, 255, np.uint8)])

    def test_a_net_in_a_glow_goes(self):
        for name in ("DIVINCG", "TOOLTIP"):
            out = clean(self.big, self.argb, name)
            left = np.abs(out[..., 0] - self.smooth)[8:-8, 8:-8].mean()
            self.assertLess(left, 3, name)
            self.assertTrue((out[..., 3] == 255).all())

    def test_an_item_keeps_its_detail(self):
        np.testing.assert_array_equal(clean(self.big, self.argb, "ICHANML"), self.big)


class FileTests(unittest.TestCase):
    def test_a_piece_comes_back(self):
        rng = np.random.default_rng(1)
        solid = rng.integers(0, 256, (8, 12, 4), np.uint8)
        solid[..., 3] = 255
        holes = rng.integers(0, 256, (8, 12, 4), np.uint8)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "X.HDB"
            path.write_bytes(build([(3, 2, 7)] * 3, {0: packed(solid), 2: packed(holes)}))
            f = File(path)
            np.testing.assert_array_equal(f.picture(0), solid)
            self.assertIsNone(f.picture(1))
            np.testing.assert_array_equal(f.picture(2), holes)


if __name__ == "__main__":
    unittest.main()
