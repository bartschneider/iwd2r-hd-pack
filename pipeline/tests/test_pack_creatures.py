"""The creature pack file (pack_creatures.py) against the installed game data.

Run from pipeline/:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import unittest
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ie.bam import decode_bamc, parse_bamc_or_bam  # noqa: E402
from ie.key import GameData  # noqa: E402
from pack_creatures import HEADER, RECORD, pack_bam  # noqa: E402
from sprite_baseline import epx_x4_idx, frame_indices  # noqa: E402

GAME = os.environ.get("IWD2_GAME", os.path.expanduser("~/.local/share/iwd2r/game"))
# A body, a weapon layer, and one with zero-size entries that share an offset.
SAMPLES = ["CHMB1G1.BAM", "WQLAXG1.BAM", "MWY2G22.BAM"]


@unittest.skipUnless(os.path.isdir(GAME), "game data directory not present")
class PackTests(unittest.TestCase):
    def test_every_frame_is_the_baseline(self):
        game = GameData(GAME)
        for name in SAMPLES:
            raw = game.load(name).data
            bam = parse_bamc_or_bam(raw)
            data = decode_bamc(raw) if raw[:4] == b"BAMC" else raw
            blob, _ = pack_bam(raw)
            self.assertEqual(HEADER.unpack_from(blob), (b"I2C1", bam.frame_count, 4, bam.transparent_index))
            for e, f in enumerate(bam.frames):
                w1, h1, cx1, cy1, w, h, cx, cy, off, n, zero = RECORD.unpack_from(blob, HEADER.size + e * RECORD.size)
                self.assertEqual((w1, h1, cx1, cy1, zero), (f.width, f.height, f.center_x, f.center_y, 0))
                if f.width == 0 or f.height == 0:
                    self.assertEqual(n, 0)
                    continue
                self.assertEqual((w, h, cx, cy), (4 * w1, 4 * h1, 4 * cx1, 4 * cy1))
                idx = np.frombuffer(frame_indices(bam, data, e), dtype=np.uint8).reshape(h1, w1)
                self.assertEqual(zlib.decompress(blob[off:off + n]), epx_x4_idx(idx).tobytes())


if __name__ == "__main__":
    unittest.main()
