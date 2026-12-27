#!/usr/bin/env python3
"""A whole creature pack without any new art: every creature and equipment BAM
that pack_creatures.py takes, enlarged by enlarge.py into "I2C2" files.

People keep their colour ranges, monsters their palette. Redrawn or upscaled
creatures (pack_hds_creatures.py) replace the files of the same name.

    python3 pipeline/pack_smooth_creatures.py --out DIR [--scale 2|4] [--game GAME] [--jobs 8] [--only CHMB1G1,...]
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import enlarge  # noqa: E402
import i2c2  # noqa: E402
from ie.bam import decode_bamc, parse_bamc_or_bam  # noqa: E402
from ie.key import TYPE_BAM, GameData  # noqa: E402
from sprite_baseline import BIF_CATEGORY, frame_indices, palette_model  # noqa: E402

# Any plausible colours: they only tell the enlarger where the edges are, and
# so how strong a border between two materials is.
LOOK = ((200, 205, 215), (150, 60, 50), (70, 90, 150), (225, 170, 130), (120, 80, 45), (150, 150, 140), (90, 60, 30))


def look_palette() -> np.ndarray:
    """Seven ramps from light to dark, as the game's own (MPALETTE), and their mixes."""
    p = np.zeros((256, 3))
    p[2] = p[3] = 128
    for r, colour in enumerate(LOOK):
        for s in range(12):
            p[4 + 12 * r + s] = np.array(colour) * (1.1 - 0.085 * s)
    for i in range(88, 256):
        a, s, b, _ = enlarge.TABLE[i]
        p[i] = (p[4 + 12 * a + s] + p[4 + 12 * b + s]) / 2
    return p.clip(0, 255)


def pack_bam(raw: bytes, scale: int, effect: bool = False) -> bytes:
    """effect: no colour ranges, and entry 1 is a colour unless it is black."""
    data = decode_bamc(raw) if raw[:4] == b"BAMC" else raw
    bam = parse_bamc_or_bam(raw)
    people = not effect and palette_model(bam) == "false_color_ranges"
    look = look_palette()
    pairs = None if people else i2c2.Pairs(np.array(bam.palette_rgb(), np.uint8))
    instead = None
    if effect and any(bam.palette_rgb()[1]):
        off = ((pairs.pal[2:] - pairs.pal[1]) ** 2).sum(1)
        instead = 2 + int(off.argmin())
    frames, done = [], {}
    for e, f in enumerate(bam.frames):
        w, h = f.width, f.height
        if w == 0 or h == 0:
            frames.append((w, h, f.center_x, f.center_y, None))
            continue
        raw_idx = frame_indices(bam, data, e)
        key = (w, h, raw_idx)
        if key not in done:
            idx = np.frombuffer(raw_idx, np.uint8).reshape(h, w)
            if bam.transparent_index != 0:
                idx = np.where(idx == bam.transparent_index, 0, np.where(idx == 0, 2, idx))
            if instead is not None:
                idx = np.where(idx == 1, instead, idx)
            if not idx.any():
                done[key] = bytes(3 * (w + 2) * (h + 2) * scale * scale)
            else:
                done[key] = enlarge.people(idx, look, scale) if people else enlarge.monster(idx, pairs, scale)
        frames.append((w, h, f.center_x, f.center_y,
                       ((w + 2) * scale, (h + 2) * scale, (f.center_x + 1) * scale, (f.center_y + 1) * scale, done[key])))
    return i2c2.write(0, scale, frames)


_GAME: GameData | None = None


def _init(game: str) -> None:
    global _GAME
    _GAME = GameData(game)


def _work(task) -> tuple[str, int, str]:
    name, bif, locator, out, scale = task
    try:
        blob = pack_bam(_GAME.biff(bif).read(locator), scale)
        tmp = f"{out}.tmp{os.getpid()}"
        Path(tmp).write_bytes(blob)
        os.replace(tmp, out)
        return name, len(blob), ""
    except Exception as exc:  # reported at the end; the game draws its own frames
        return name, 0, repr(exc)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=int, choices=(2, 4), default=2)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--only", default="", help="comma-separated beginnings of resource names")
    a = ap.parse_args(argv)
    game_dir = os.path.expanduser(a.game)
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    only = tuple(x.strip().upper() for x in a.only.split(",") if x.strip())
    game = GameData(game_dir)
    tasks = []
    for (name, rtype), kr in game.resources.items():
        stem = Path(game.bif_names[kr.bif_index].replace("\\", "/")).stem.upper()
        if rtype != TYPE_BAM or "ANM" not in stem or BIF_CATEGORY.get(stem) == "other":
            continue
        path = out / f"{name.upper()}.I2C"
        if (only and not name.upper().startswith(only)) or path.exists():
            continue  # resumes
        tasks.append((name, kr.bif_index, kr.locator, str(path), a.scale))
    tasks.sort(key=lambda t: (t[1], t[0]))
    t0, size, failed = time.time(), 0, []
    with ProcessPoolExecutor(max(1, a.jobs), initializer=_init, initargs=(game_dir,)) as pool:
        for i, (name, n, err) in enumerate(pool.map(_work, tasks, chunksize=2), 1):
            size += n
            if err:
                failed.append((name, err))
            if i % 200 == 0:
                print(f"{i}/{len(tasks)}  {size / 1e6:.0f} MB  {time.time() - t0:.0f}s", flush=True)
    print(f"{len(tasks) - len(failed)} files, {size / 1e6:.0f} MB, {len(failed)} failed, {time.time() - t0:.0f}s")
    for name, err in failed:
        print(f"  {name}: {err}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
