#!/usr/bin/env python3
"""The effects that a creature pack can hold: spell, projectile and map
animation BAMs with hard edges, enlarged by enlarge.py into "I2C2" files that
go into the creature pack's folder.

Glows, fires and clouds are left out on purpose. They fade into black, the
game blends them by their brightness, and iwd2r draws them through a smooth
curve by itself (platform/glow.h), which looks better than what the rule for
creatures makes of them: it finds outlines where there are only slopes. That
also covers every effect of a mod.

Which files: the game has no list. The names of the effects are in the
program itself (all of its zero-terminated strings are looked up in the key
file); those of the maps' animations are in the area files, which also say how
they are drawn; those of the things that lie on the ground are in the item
files. pack_smooth_creatures.py already takes the arrows and other missiles.

    python3 pipeline/pack_effects.py --out DIR [--scale 2|4] [--game GAME] [--jobs 8] [--list]
"""
from __future__ import annotations

import argparse
import os
import re
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from ie.bam import decode_bamc, parse_bamc_or_bam  # noqa: E402
from ie.key import TYPE_BAM, GameData  # noqa: E402
from pack_smooth_creatures import pack_bam  # noqa: E402
from sprite_baseline import BIF_CATEGORY, frame_indices  # noqa: E402

TYPE_ARE = 0x3F2
TYPE_ITM = 0x3ED
ANIMATION = 0x4C  # bytes of one in an area file
BRIGHTEST = 2  # its flag for "the brighter of the two"
# Outline as bright as this share of the picture's bright parts: a hard edge.
HARD = 0.4
# Softer ones that the game nevertheless draws as they are, as seen by casting
# every spell in iwd2r with each drawing logged.
DRAWN_PLAIN = {"BBARRH1", "COBONH1", "FSTRIKH", "GATEX", "SHSKULL", "SPFLMARR", "SPSHADOW", "SSTONEA"}


def names_in(exe: bytes) -> set[str]:
    return {m.decode().upper() for m in re.findall(rb"(?<![A-Za-z0-9_])[A-Za-z0-9][A-Za-z0-9_#-]{1,7}(?=\0)", exe)}


def area_animations(area: bytes) -> dict[str, bool]:
    """Name -> whether it is drawn as it is (not blended by brightness)."""
    at = 16 if area[:8] == b"AREAV9.1" else 0
    count, offset = struct.unpack_from("<II", area, 0xAC + at)
    out: dict[str, bool] = {}
    for i in range(count):
        o = offset + ANIMATION * i
        name = area[o + 0x28:o + 0x30].split(b"\0")[0].decode("latin1").upper()
        plain = not struct.unpack_from("<I", area, o + 0x34)[0] & BRIGHTEST
        out[name] = out.get(name, False) or plain
    return out


def edge(raw: bytes) -> float:
    """How bright the outline is, as a share of the picture's bright parts."""
    data = decode_bamc(raw) if raw[:4] == b"BAMC" else raw
    bam = parse_bamc_or_bam(raw)
    light = np.array(bam.palette_rgb(), np.float64).sum(-1)
    outline, bright = [], []
    for e in range(0, len(bam.frames), max(1, len(bam.frames) // 12)):
        f = bam.frames[e]
        if f.width * f.height < 4:
            continue
        idx = np.frombuffer(frame_indices(bam, data, e), np.uint8).reshape(f.height, f.width)
        on = idx != bam.transparent_index
        if not on.any():
            continue
        p = np.pad(on, 1)
        inside = p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
        outline.append(light[idx][on & ~inside].mean())
        bright.append(np.percentile(light[idx][on], 90))
    return float(np.mean(outline) / max(np.mean(bright), 1.0)) if outline else 0.0


def choose(game: GameData, exe: bytes) -> dict[str, tuple[str, bool]]:
    """Every effect BAM in use: name -> (where the name is from, taken).

    The outline around a thing on the ground is entry 1, which the game
    switches on and off: it stays apart, as a creature's shadow does."""
    def read(kr):
        return game.biff(kr.bif_index).read(kr.locator)

    plain: dict[str, bool] = {}
    ground = set()
    for (_, rtype), kr in game.resources.items():
        if rtype == TYPE_ITM:
            ground.add(read(kr)[0x44:0x4C].split(b"\0")[0].decode("latin1").upper())
        if rtype == TYPE_ARE:
            for name, is_plain in area_animations(read(kr)).items():
                plain[name] = plain.get(name, False) or is_plain
    named = names_in(exe)
    out = {}
    for (name, rtype), kr in game.resources.items():
        name = name.upper()
        stem = Path(game.bif_names[kr.bif_index].replace("\\", "/")).stem.upper()
        if rtype != TYPE_BAM:
            continue
        if name in ground:
            out[name] = ("item", True)
        if stem.startswith("GUI") or stem == "MISC":
            continue
        if "ANM" in stem and BIF_CATEGORY.get(stem) != "other":
            continue  # pack_smooth_creatures.py's
        if name in plain:
            out[name] = ("area", plain[name] or edge(read(kr)) >= HARD)
        elif name in named:
            out[name] = ("program", name in DRAWN_PLAIN or edge(read(kr)) >= HARD)
    return out


_GAME: GameData | None = None


def _init(game: str) -> None:
    global _GAME
    _GAME = GameData(game)


def _work(task) -> int:
    bif, locator, out, scale, effect = task
    blob = pack_bam(_GAME.biff(bif).read(locator), scale, effect)
    tmp = f"{out}.tmp{os.getpid()}"
    Path(tmp).write_bytes(blob)
    os.replace(tmp, out)
    return len(blob)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--out", default="")
    ap.add_argument("--scale", type=int, choices=(2, 4), default=2)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--list", action="store_true", help="only say what is taken")
    a = ap.parse_args(argv)
    game_dir = os.path.expanduser(a.game)
    game = GameData(game_dir)
    chosen = choose(game, (Path(game_dir) / "iwd2.exe").read_bytes())
    take = sorted(name for name, (_, taken) in chosen.items() if taken)
    print(f"{len(chosen)} effects in use, {len(take)} with hard edges")
    if a.list:
        print(*take)
        return 0
    if not a.out:
        ap.error("--out is needed")
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    at = {name.upper(): kr for (name, rtype), kr in game.resources.items() if rtype == TYPE_BAM}
    tasks = [(at[n].bif_index, at[n].locator, str(out / f"{n}.I2C"), a.scale, chosen[n][0] != "item") for n in take if not (out / f"{n}.I2C").exists()]
    start = time.time()
    with ProcessPoolExecutor(max(1, a.jobs), initializer=_init, initargs=(game_dir,)) as pool:
        size = sum(pool.map(_work, tasks))
    print(f"{len(tasks)} files, {size / 1e6:.0f} MB, {time.time() - start:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
