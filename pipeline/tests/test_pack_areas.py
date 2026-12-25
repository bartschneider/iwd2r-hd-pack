"""The area map file (pack_areas.py) against the installed game data.

Run from pipeline/:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import os
import sys
import unittest

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ie.key import GameData  # noqa: E402
from pack_areas import HEADER, RECORD, area, assemble, build, cells, difference  # noqa: E402

GAME = os.environ.get("IWD2_GAME", os.path.expanduser("~/.local/share/iwd2r/game"))


@unittest.skipUnless(os.path.isdir(GAME), "game data directory not present")
class AreaTests(unittest.TestCase):
    def test_docks_enlarged_give_the_games_tiles_back(self):
        layer, tiles = area(GameData(GAME), "AR1000")
        self.assertEqual((layer.tiles_across, layer.tiles_down), (50, 36))
        base, alt = assemble(layer, tiles)
        self.assertEqual(sum(1 for _ in cells(layer, True)), 45)
        big, big_alt = (np.repeat(np.repeat(m, 4, 0), 4, 1) for m in (base, alt))
        self.assertEqual(difference(big, base), 0)
        blob = build(layer, len(tiles), big, big_alt)
        magic, count, scale, zero = HEADER.unpack_from(blob)
        self.assertEqual((magic, count, scale, zero), (b"HDT1", len(tiles), 4, 0))
        end = HEADER.size + RECORD.size * count
        for t in range(count):
            offset, size = RECORD.unpack_from(blob, HEADER.size + RECORD.size * t)
            self.assertEqual(offset, end)
            end += size
            if t % 40 and t < 1800:  # all of the alternates, some of the rest
                continue
            tile = np.asarray(Image.open(io.BytesIO(blob[offset:offset + size])))
            self.assertTrue(np.array_equal(tile[::4, ::4], tiles[t]), t)
        self.assertEqual(end, len(blob))


if __name__ == "__main__":
    unittest.main()
