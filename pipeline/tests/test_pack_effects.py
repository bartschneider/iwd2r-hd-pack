"""The choice of effect BAMs (pack_effects.py) against the installed game data.

Run from pipeline/:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import i2c2  # noqa: E402
from ie.key import GameData  # noqa: E402
from pack_effects import choose, names_in  # noqa: E402
from pack_smooth_creatures import pack_bam  # noqa: E402

GAME = os.environ.get("IWD2_GAME", os.path.expanduser("~/.local/share/iwd2r/game"))


class NamesTests(unittest.TestCase):
    def test_only_whole_strings_are_names(self):
        self.assertEqual(names_in(b"\0FIREH\0xx SPBLOOD\0toolonganame\0a\0"), {"FIREH", "SPBLOOD"})


@unittest.skipUnless(os.path.isdir(GAME), "game data directory not present")
class ChoiceTests(unittest.TestCase):
    def test_glows_are_left_to_the_game_and_the_rest_is_taken(self):
        game = GameData(GAME)
        chosen = choose(game, Path(GAME, "iwd2.exe").read_bytes())
        for name in ("INVOCCG", "BLESSH", "SMOKE", "TORCH_LR", "FIRE_1"):
            self.assertFalse(chosen[name][1], name)
        for name in ("SPBLOOD", "SPFLMARR", "5004R01", "GAROW01"):
            self.assertTrue(chosen[name][1], name)
        self.assertNotIn("ARARROW", chosen)  # pack_smooth_creatures.py's

    def test_a_colour_in_entry_1_is_not_a_shadow(self):
        raw = GameData(GAME).load("SKLH.BAM").data
        for *_, image in i2c2.read(pack_bam(raw, 2, effect=True)):
            if image is not None:
                self.assertFalse((image[4][:2] == i2c2.SHADOW).any())


if __name__ == "__main__":
    unittest.main()
