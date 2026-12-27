"""The interface art's files (pack_ui.py) against the installed game data.

Run from pipeline/:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import csv
import os
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from pack_ui import (BAM, HEADER, MOS, RECORD, SCALE, Game, bam_frames, blob, build, check, extract, filled,  # noqa: E402
                     mos_tiles, pack, pictures)

GAME = os.environ.get("IWD2_GAME", os.path.expanduser("~/.local/share/iwd2r/game"))


def read(data: bytes, i: int) -> np.ndarray | None:
    """Piece i of a file, as the game reads it."""
    w, h, _, at, size = RECORD.unpack_from(data, HEADER.size + RECORD.size * i)
    if not size:
        return None
    raw = np.frombuffer(zlib.decompress(data[at:at + size]), np.uint8)
    each, w, h = int(raw[0]), w * SCALE, h * SCALE
    rows = np.cumsum(raw[1:].reshape(h, w * each), axis=0, dtype=np.uint8).reshape(h, w, each)
    if each == 3:
        rows = np.concatenate([rows, np.full((h, w, 1), 255, np.uint8)], -1)
    return np.ascontiguousarray(rows).view("<u4").reshape(h, w)


class FormatTests(unittest.TestCase):
    def test_pictures_come_back_and_are_shared(self):
        rng = np.random.default_rng(3)
        solid = rng.integers(0, 1 << 24, (8, 12), np.uint32) | 0xFF000000
        holes = rng.integers(0, 1 << 32, (8, 12), np.uint32)
        data = build([(3, 2, 7)] * 4, {0: blob(solid), 1: blob(holes), 3: blob(solid)})
        self.assertEqual(HEADER.unpack_from(data)[:3], (b"HDU1", 4, SCALE))
        np.testing.assert_array_equal(read(data, 0), solid)
        np.testing.assert_array_equal(read(data, 1), holes)
        self.assertIsNone(read(data, 2))
        self.assertEqual(RECORD.unpack_from(data, HEADER.size), RECORD.unpack_from(data, HEADER.size + 3 * RECORD.size))

    def test_the_check_is_the_games(self):
        self.assertEqual(check(np.array([[0, 0xFF030201]], np.uint32)), 0xD835D02C)  # tests/test_ui_layer.cpp

    def test_holes_take_the_nearest_colour(self):
        argb = np.zeros((3, 5), np.uint32)
        argb[1, 1] = 0xFF102030
        rgba = filled(argb)
        self.assertTrue((rgba[..., :3] == (0x10, 0x20, 0x30)).all())
        self.assertEqual(int((rgba[..., 3] != 0).sum()), 1)


@unittest.skipUnless(os.path.isdir(GAME), "game data directory not present")
class GameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Game(GAME)

    def test_every_piece_gets_its_part_of_the_enlarged_picture(self):
        known = {p.file: p for p in pictures(self.game)}
        self.assertEqual(len({p.argb.tobytes() + str(p.size).encode() for p in known.values()}), len(known))
        with tempfile.TemporaryDirectory() as folder:
            art, out = Path(folder, "art"), Path(folder, "ui")
            (art / "any").mkdir(parents=True)
            for name in ("STON10L", "GACTN118", "GBTNMED-001"):
                p = known[name]
                rgba = np.stack([p.argb >> s & 255 for s in (16, 8, 0, 24)], -1).astype(np.uint8)
                Image.fromarray(rgba.repeat(SCALE, 0).repeat(SCALE, 1)).save(art / "any" / f"{name}.png")
            pack(self.game, art, out, 2)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ["GACTN118.HDM", "GBTNMED.HDB", "STON10L.HDM"])
            for name, kind in (("STON10L", MOS), ("GACTN118", MOS), ("GBTNMED", BAM)):
                raw = self.game.read(name, kind)
                parts = mos_tiles(raw)[3] if kind == MOS else bam_frames(raw)
                data = (out / (name + (".HDM" if kind == MOS else ".HDB"))).read_bytes()
                self.assertEqual(HEADER.unpack_from(data)[1], len(parts))
                for i, part in enumerate(parts):
                    if kind == BAM and check(part) != check(parts[1]):
                        self.assertIsNone(read(data, i))
                        continue
                    self.assertEqual(RECORD.unpack_from(data, HEADER.size + RECORD.size * i)[:3], (part.shape[1], part.shape[0], check(part)))
                    np.testing.assert_array_equal(read(data, i), part.repeat(SCALE, 0).repeat(SCALE, 1))

            Image.new("RGB", (100, 100)).save(art / "any" / "START.png")
            with self.assertRaisesRegex(SystemExit, "START.png: 100x100, must be 3200x2400"):
                pack(self.game, art, out, 2)

    def test_extract_lists_what_it_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            extract(self.game, Path(folder))
            with open(Path(folder, "ui.csv"), encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(sorted(r["file"] for r in rows), sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*.png")))
            with Image.open(Path(folder, rows[0]["file"])) as im:
                self.assertEqual(im.size, (int(rows[0]["width"]), int(rows[0]["height"])))


if __name__ == "__main__":
    unittest.main()
