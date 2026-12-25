#!/usr/bin/env python3
"""Builds the creature pack iwd2r loads (Program Options/Creature Pack).

One file per creature or equipment BAM of the ANM*.bif archives (ANMgen's
effects excepted): the palette-exact EPX/Scale2x x4 baseline of
sprite_baseline.py, one image per frame entry, each zlib-compressed. The images
hold palette indices only. The game supplies the colours at draw time (colour
ranges, tints, shadows), so nothing here depends on them.

File <RESREF>.I2C, little endian:

    0   4s   "I2C1"
    4   u16  frame entries (the BAM's own count, in the BAM's order)
    6   u16  scale (4)
    8   u8   transparent index, then 3 zero bytes
    12  one 28-byte record per frame entry:
        u16 u16  the original frame's width and height
        s16 s16  the original centre
        u16 u16  the pack image's width and height, in pack pixels
        s16 s16  its centre, in pack pixels
        u32      offset of its data from the start of the file
        u32      compressed size; 0: no image, the game draws its own frame
        u32      zero

The game checks the original sizes and centres against the BAM it loaded and
draws its own frame when they differ (a mod's creature, for one). An image may
be larger than scale times the original, as a redrawn creature's can be.

    python3 pipeline/pack_creatures.py --game GAME --out DIR [--jobs 8] [--only CHMB1G1,...]
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from ie.bam import decode_bamc, parse_bamc_or_bam  # noqa: E402
from ie.key import TYPE_BAM, GameData  # noqa: E402
from sprite_baseline import BIF_CATEGORY, SCALE, epx_x4_idx, frame_indices  # noqa: E402

HEADER = struct.Struct("<4sHHB3x")
RECORD = struct.Struct("<HHhhHHhhIII")


def pack_bam(raw: bytes, level: int = 6) -> tuple[bytes, int]:
    """The pack file for one BAM, and its images' uncompressed size."""
    data = decode_bamc(raw) if raw[:4] == b"BAMC" else raw
    bam = parse_bamc_or_bam(raw)
    base = HEADER.size + RECORD.size * bam.frame_count
    records, blobs, seen, at, size = [], [], {}, base, 0
    for e, f in enumerate(bam.frames):
        w, h = f.width, f.height
        if w == 0 or h == 0:
            records.append(RECORD.pack(w, h, f.center_x, f.center_y, 0, 0, 0, 0, 0, 0, 0))
            continue
        idx = np.frombuffer(frame_indices(bam, data, e), dtype=np.uint8).reshape(h, w)
        x4 = epx_x4_idx(idx).tobytes()
        size += len(x4)
        key = (w, h, x4)
        if key not in seen:
            z = zlib.compress(x4, level)
            seen[key] = (at, len(z))
            blobs.append(z)
            at += len(z)
        off, n = seen[key]
        records.append(RECORD.pack(w, h, f.center_x, f.center_y, w * SCALE, h * SCALE,
                                   f.center_x * SCALE, f.center_y * SCALE, off, n, 0))
    head = HEADER.pack(b"I2C1", bam.frame_count, SCALE, bam.transparent_index)
    return b"".join([head, *records, *blobs]), size


_GAME: GameData | None = None


def _init(game_dir: str) -> None:
    global _GAME
    _GAME = GameData(game_dir)


def _work(task: tuple[str, int, int, str]) -> tuple[str, int, int, str]:
    name, bif, locator, out = task
    try:
        blob, size = pack_bam(_GAME.biff(bif).read(locator))
        tmp = f"{out}.tmp{os.getpid()}"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, out)
        return name, len(blob), size, ""
    except Exception as exc:  # reported at the end; the game draws its own frames
        return name, 0, 0, repr(exc)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--only", default="", help="comma-separated resource names")
    a = ap.parse_args(argv)
    game_dir = os.path.expanduser(a.game)
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    only = {x.strip().upper() for x in a.only.split(",") if x.strip()}
    game = GameData(game_dir)
    tasks = []
    for (name, rtype), kr in game.resources.items():
        stem = Path(game.bif_names[kr.bif_index].replace("\\", "/")).stem.upper()
        if rtype != TYPE_BAM or "ANM" not in stem or BIF_CATEGORY.get(stem) == "other":
            continue
        if only and name.upper() not in only:
            continue
        path = out / f"{name.upper()}.I2C"
        if path.exists() and not only:
            continue  # resumes
        tasks.append((name, kr.bif_index, kr.locator, str(path)))
    tasks.sort(key=lambda t: (t[1], t[0]))
    t0, packed, size, failed = time.time(), 0, 0, []
    with ProcessPoolExecutor(max(1, a.jobs), initializer=_init, initargs=(game_dir,)) as pool:
        for i, (name, n, s, err) in enumerate(pool.map(_work, tasks, chunksize=8), 1):
            packed, size = packed + n, size + s
            if err:
                failed.append((name, err))
            if i % 500 == 0:
                print(f"{i}/{len(tasks)}  {packed / 1e9:.2f} GB from {size / 1e9:.1f} GB  {time.time() - t0:.0f}s", flush=True)
    print(f"{len(tasks) - len(failed)} files, {packed / 1e9:.2f} GB from {size / 1e9:.1f} GB, {len(failed)} failed, {time.time() - t0:.0f}s")
    for name, err in failed:
        print(f"  {name}: {err}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
