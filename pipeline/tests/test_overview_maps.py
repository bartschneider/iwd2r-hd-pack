"""The overviews (overview_maps.py) against the installed game data.

Run from pipeline/:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import pack_areas as areas  # noqa: E402
from ie.key import GameData  # noqa: E402
from overview_maps import HdMap, chosen, main, matched, overview, shrunk  # noqa: E402
from pack_ui import MOS, SCALE, Game, pictures  # noqa: E402

GAME = os.environ.get("IWD2_GAME", os.path.expanduser("~/.local/share/iwd2r/game"))


def small(name: str) -> np.ndarray:
    for p in pictures(Game(GAME)):
        if any(kind == MOS and n == name for kind, n, _ in p.uses):
            return np.stack([p.argb >> 16 & 255, p.argb >> 8 & 255, p.argb & 255], -1).astype(np.uint8)
    raise KeyError(name)


class MatchTests(unittest.TestCase):
    def test_light_follows_the_original_and_black_stays(self):
        big = np.zeros((64, 64, 3), np.float32)
        big[:, 32:] = 100
        want = np.zeros((16, 16, 3), np.uint8)
        want[:, 8:] = 150
        got = matched(big, want)
        self.assertLess(np.abs(got[:, :16]).max(), 3)
        self.assertLess(np.abs(got[:, -16:] - 150).max(), 8)


@unittest.skipUnless(os.path.isdir(GAME), "game data directory not present")
class OverviewTests(unittest.TestCase):
    def test_a_small_area_has_the_maps_detail_and_the_originals_look(self):
        layer, tiles = areas.area(GameData(GAME), "AR6005")
        was = small("AR6005")
        big = overview(layer, tiles, None, was)
        self.assertEqual(big.shape, (was.shape[0] * SCALE, was.shape[1] * SCALE, 3))
        self.assertLess(np.abs(shrunk(big, SCALE) - was).mean(), 2.5)
        blown = np.asarray(Image.fromarray(was).resize(big.shape[1::-1], Image.Resampling.BICUBIC), np.float32)

        def edges(a):
            return np.abs(np.diff(a.astype(np.float32), axis=1)).mean()

        self.assertGreater(edges(big), 1.5 * edges(blown))

    def test_the_ship_is_there_as_in_the_original(self):
        layer, tiles = areas.area(GameData(GAME), "AR1100")
        self.assertGreater(sum(alt for *_, alt in chosen(layer, tiles, small("AR1100"))), 50)

    def test_an_hd_map_is_taken_packed_or_not(self):
        layer, tiles = areas.area(GameData(GAME), "AR6005")
        base, _ = areas.assemble(layer, tiles)
        whole = np.asarray(Image.fromarray(base).resize((base.shape[1] * 4, base.shape[0] * 4), Image.Resampling.BICUBIC))
        was = small("AR6005")
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(HdMap([Path(folder)], "AR6005", layer))
            Image.fromarray(whole).save(Path(folder) / "AR6005.png")
            from_png = overview(layer, tiles, HdMap([Path(folder)], "AR6005", layer), was)
            (Path(folder) / f"{layer.tileset}.HDT").write_bytes(areas.build(layer, len(tiles), whole, None))
            from_pack = overview(layer, tiles, HdMap([Path(folder)], "AR6005", layer), was)
        np.testing.assert_array_equal(from_png, from_pack)
        self.assertLess(np.abs(from_png - overview(layer, tiles, None, was).astype(np.float32)).mean(), 3)

    def test_the_command_writes_what_pack_ui_takes(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(main(["AR6005", "--game", GAME, "--out", folder, "--jobs", "1"]), 0)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["AR6005.png"])


if __name__ == "__main__":
    unittest.main()
