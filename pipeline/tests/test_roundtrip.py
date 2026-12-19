"""Round-trip tests for the IE codecs against the installed game data.

Run from pipeline/:  python -m unittest discover -s tests -v
Set IWD2_GAME to override the default game directory.
"""

from __future__ import annotations

import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ie.key import GameData, TYPE_BAM, TYPE_TIS  # noqa: E402
from ie.bam import (decode_bamc, encode_bam, encode_bamc, parse_bam,  # noqa: E402
                    decode_rle, encode_rle, bam_to_rgba)
from ie.bmp import decode_bmp  # noqa: E402
from ie.tis import assemble_area, decode_tis_tiles, parse_wed  # noqa: E402

GAME = os.environ.get("IWD2_GAME", os.path.expanduser("~/.local/share/iwd2r/game"))
SAMPLES = ["GBTNSTD.BAM", "CDMB1G11.BAM", "WQLAXG1.BAM", "FIREBAX.BAM", "1000MS1.BAM"]


@unittest.skipUnless(os.path.isdir(GAME), "game data directory not present")
class CodecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = GameData(GAME)

    def test_key_inventory(self):
        self.assertEqual(len(self.game.bifs), 133)
        self.assertEqual(len(self.game.resources), 25819)
        with open(os.path.join(GAME, "CHITIN.KEY"), "rb") as f:
            import hashlib
            self.assertEqual(
                hashlib.sha256(f.read()).hexdigest(),
                "4e157c811ffe059f65a2d1135a5c85b550796b3e98c6b848c49107c87d5ed531")

    def test_bamc_roundtrip_byte_identical(self):
        for name in SAMPLES:
            with self.subTest(name=name):
                res = self.game.load(name, override_first=False)
                bam_bytes = decode_bamc(res.data)
                bam = parse_bam(bam_bytes)
                rebuilt = encode_bam(bam, layout="preserve")
                self.assertEqual(rebuilt, bam_bytes)
                self.assertEqual(encode_bamc(rebuilt, level=1), res.data)

    def test_bam_semantic_roundtrip(self):
        for name in SAMPLES:
            with self.subTest(name=name):
                res = self.game.load(name, override_first=False)
                bam = parse_bam(decode_bamc(res.data))
                canon = parse_bam(encode_bam(bam, layout="canonical"))
                self.assertEqual(canon.palette, bam.palette)
                self.assertEqual(canon.transparent_index, bam.transparent_index)
                self.assertEqual(canon.frame_lut, bam.frame_lut)
                self.assertEqual([(c.frames, c.start) for c in canon.cycles],
                                 [(c.frames, c.start) for c in bam.cycles])
                self.assertEqual(
                    [(f.width, f.height, f.center_x, f.center_y) for f in canon.frames],
                    [(f.width, f.height, f.center_x, f.center_y) for f in bam.frames])
                self.assertEqual(canon.indices, bam.indices)

    def test_rle_roundtrip(self):
        res = self.game.load("FIREBAX.BAM", override_first=False)
        bam = parse_bam(decode_bamc(res.data))
        for i, (f, idx) in enumerate(zip(bam.frames, bam.indices)):
            if not f.compressed:
                continue
            enc = encode_rle(idx, bam.transparent_index)
            dec, used = decode_rle(enc, f.width, f.height, bam.transparent_index)
            self.assertEqual(dec, idx, f"frame {i}")
            self.assertEqual(used, len(enc))

    def test_bam_metadata_facts(self):
        ui = parse_bam(decode_bamc(self.game.load("GBTNSTD.BAM", override_first=False).data))
        self.assertEqual((ui.frame_count, ui.cycle_count), (12, 3))
        self.assertTrue(all((f.width, f.height) == (117, 25) for f in ui.frames))
        self.assertEqual(ui.transparent_index, 0)
        spell = parse_bam(decode_bamc(self.game.load("FIREBAX.BAM", override_first=False).data))
        self.assertEqual(spell.frame_count, 30)
        area_anim = parse_bam(decode_bamc(
            self.game.load("1000MS1.BAM", override_first=False).data))
        self.assertEqual(area_anim.frame_count, 16)
        rgba = bam_to_rgba(ui, 0)
        self.assertEqual(rgba.shape, (25, 117, 4))

    def test_bmp_portrait(self):
        res = self.game.load("HMF_L.BMP", override_first=False)
        bmp = decode_bmp(res.data)
        self.assertEqual((bmp.width, bmp.height, bmp.bit_count), (210, 330, 24))
        self.assertEqual(bmp.pixels.shape, (330, 210, 4))
        self.assertTrue(np.all(bmp.pixels[:, :, 3] == 255))

    def test_wed_tis_area(self):
        wed = parse_wed(self.game.load("AR1000.WED").data)
        self.assertEqual((wed.layers[0].tiles_across, wed.layers[0].tiles_down), (50, 36))
        raw, count, size, off = self.game.tileset("AR1000.TIS")
        self.assertEqual((count, size), (1845, 5120))
        tiles = decode_tis_tiles(raw, off, count, size)
        area = assemble_area(wed, {0: tiles})
        self.assertEqual(area.shape, (2304, 3200, 3))
        self.assertGreater(int(area.std()), 10)


if __name__ == "__main__":
    unittest.main()
