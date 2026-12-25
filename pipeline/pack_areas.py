#!/usr/bin/env python3
"""The HD maps iwd2r loads (Program Options/HD Pack=<folder>, <folder>/areas).

    python3 pipeline/pack_areas.py export --game GAME --out DIR AR1000
    python3 pipeline/pack_areas.py pack   --game GAME --maps DIR --out PACK/areas AR1000

export writes the game's map as it is, to be upscaled: AR1000.png with every
cell's first tile, and AR1000-alt.png, the same map with the alternate tile in
the cells that have one (open doors and the like). There is no alt file when no
cell has one. The day/night tint and the fog are the game's own work and are
not in them.

pack takes both files back at exactly 4x (AR1000.png is 200 x 144 tiles of 64
pixels for a map of 50 x 36) and cuts them into the file the game reads. Shrunk
back to 1x they must match the original; pack says how close they are.

File <TILESET>.HDT, little endian:

    0   4s   "HDT1"
    4   u16  tiles, as many as the game's .TIS has and in its order
    6   u16  scale (4)
    8   u32  zero
    12  one record per tile: u32 offset, u32 size of a 256x256 8-bit RGB PNG;
        size 0: no picture, the game draws its own tile
"""
from __future__ import annotations

import argparse
import io
import os
import struct
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from ie.key import GameData  # noqa: E402
from ie.tis import TILE_SIZE, decode_tis_tiles, parse_wed  # noqa: E402

Image.MAX_IMAGE_PIXELS = None  # a map at 4x is over 100 megapixels
SCALE = 4
HEADER = struct.Struct("<4sHHI")
RECORD = struct.Struct("<II")
NONE = 0xFFFF


def area(game: GameData, name: str):
    """(base layer of the WED, its tiles as (n, 64, 64, 3) RGB)."""
    layer = parse_wed(game.load(name + ".WED").data).layers[0]
    raw, count, size, offset = game.tileset(layer.tileset)
    return layer, decode_tis_tiles(raw, offset, count, size)[..., :3]


def cells(layer, alt: bool):
    """(row, column, tile number) of each cell of the map, or of its alternates."""
    for i, t in enumerate(layer.tile_data):
        if alt and t.secondary == NONE:
            continue
        yield i // layer.tiles_across, i % layer.tiles_across, t.secondary if alt else layer.tile_list[t.starting_tile]


def assemble(layer, tiles) -> tuple[np.ndarray, np.ndarray | None]:
    """The map and, when a cell has an alternate tile, the map with those."""
    n = TILE_SIZE
    out = np.zeros((layer.tiles_down * n, layer.tiles_across * n, 3), np.uint8)
    for r, c, t in cells(layer, False):
        if t < len(tiles):
            out[r * n:(r + 1) * n, c * n:(c + 1) * n] = tiles[t]
    alts = list(cells(layer, True))
    if not alts:
        return out, None
    alt = out.copy()
    for r, c, t in alts:
        if t < len(tiles):
            alt[r * n:(r + 1) * n, c * n:(c + 1) * n] = tiles[t]
    return out, alt


def load_map(path: Path, layer) -> np.ndarray:
    with Image.open(path) as im:
        want = (layer.tiles_across * TILE_SIZE * SCALE, layer.tiles_down * TILE_SIZE * SCALE)
        if im.size != want:
            raise SystemExit(f"{path}: {im.size[0]}x{im.size[1]}, must be {want[0]}x{want[1]}")
        return np.asarray(im.convert("RGB"))


def difference(big: np.ndarray, small: np.ndarray) -> float:
    """Mean difference per channel (0-255) of the map shrunk back to 1x."""
    h, w = small.shape[:2]
    total = 0.0
    for y in range(0, h, TILE_SIZE):  # a row of tiles at a time, for memory
        part = big[y * SCALE:(y + TILE_SIZE) * SCALE].reshape(TILE_SIZE, SCALE, w, SCALE, 3).mean((1, 3))
        total += float(np.abs(part - small[y:y + TILE_SIZE]).sum())
    return total / (h * w * 3)


def png(tile: np.ndarray) -> bytes:
    f = io.BytesIO()
    Image.fromarray(tile).save(f, "PNG", compress_level=6)
    return f.getvalue()


def build(layer, count: int, base: np.ndarray, alt: np.ndarray | None, jobs: int = 8) -> bytes:
    n = TILE_SIZE * SCALE
    where: dict[int, np.ndarray] = {}
    for source, which in ((base, False), (alt, True)):
        if source is None:
            continue
        for r, c, t in cells(layer, which):
            if t < count:  # a tile used in several cells is taken from the first
                where.setdefault(t, source[r * n:(r + 1) * n, c * n:(c + 1) * n])
    order = sorted(where)
    with ThreadPoolExecutor(jobs) as pool:
        blobs = dict(zip(order, pool.map(lambda t: png(where[t]), order)))
    records, at = [], HEADER.size + RECORD.size * count
    for t in range(count):
        size = len(blobs.get(t, b""))
        records.append(RECORD.pack(at if size else 0, size))
        at += size
    return b"".join([HEADER.pack(b"HDT1", count, SCALE, 0), *records, *(blobs[t] for t in order)])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("export", "pack"))
    ap.add_argument("areas", nargs="+", help="WED names: AR1000 ...")
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--maps", help="pack: the folder with the 4x maps")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args(argv)
    game = GameData(os.path.expanduser(a.game))
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    for name in (x.upper() for x in a.areas):
        layer, tiles = area(game, name)
        base, alt = assemble(layer, tiles)
        alts = sum(1 for _ in cells(layer, True))
        if a.what == "export":
            Image.fromarray(base).save(out / f"{name}.png")
            if alt is not None:
                Image.fromarray(alt).save(out / f"{name}-alt.png")
            print(f"{name}: {base.shape[1]}x{base.shape[0]}, {alts} cells with an alternate tile")
            continue
        if not a.maps:
            ap.error("pack needs --maps")
        maps = Path(a.maps).expanduser()
        big = load_map(maps / f"{name}.png", layer)
        big_alt = None
        if alt is not None:
            if (maps / f"{name}-alt.png").exists():
                big_alt = load_map(maps / f"{name}-alt.png", layer)
            else:
                print(f"{name}: no {name}-alt.png; the game's own tiles stay in {alts} cells when their doors change")
        blob = build(layer, len(tiles), big, big_alt, a.jobs)
        path = out / f"{layer.tileset}.HDT"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(blob)
        os.replace(tmp, path)
        have = sum(1 for i in range(len(tiles)) if RECORD.unpack_from(blob, HEADER.size + RECORD.size * i)[1])
        print(f"{path}: {have} of {len(tiles)} tiles, {len(blob) / 1e6:.0f} MB; differs from the original by {difference(big, base):.2f} levels at 1x")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
