#!/usr/bin/env python3
"""The map screen's overview pictures at 4x, from the areas' own maps.

    python3 pipeline/overview_maps.py --game GAME --maps PACK/areas --out DIR4X
    python3 pipeline/pack_ui.py pack  --game GAME --art DIR4X --out PACK/ui

The game shows an area on the map screen (M) as a small picture, AR1000.MOS: its
map at an eighth, in 256 colours a tile. At 4x that is the map at half its size,
so nothing has to be made up: the game's own full map has twice the detail, and
an HD map is cleaner still. --maps (may be given more than once) are folders
with HD maps, packed (AR1000.HDT) or as pack_areas.py takes them (AR1000.png,
AR1000-alt.png); an area without one is made from the game's map. Run it again
when an HD map arrives.

The small picture stays the model. Where a cell of the map has two tiles (an
open and a closed door, a ship that leaves) the one it shows is taken, and where
it is lighter or of another colour, over a few pixels, so is the big one. A
Lanczos filter takes the maps' mixing of colours from dots out: a wave of two
pixels is gone at half the size. There are no overviews by night: the game shows
the same one.
"""
from __future__ import annotations

import argparse
import io
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import pack_areas as areas  # noqa: E402
from pack_ui import MOS, SCALE, Game, pictures  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
EIGHTH = 8  # map pixels to one of the overview's
TILE = areas.TILE_SIZE
SMOOTH = 3.0  # overview pixels over which light and colour follow the original
DARK = 8.0  # levels added while they do, so that black stays black


class HdMap:
    """An area's HD tiles, each at twice the game's size (a 4x one halved)."""

    def __init__(self, folders: list[Path], name: str, layer):
        self.blob, self.maps = None, []
        for folder in folders:
            packed = folder / f"{layer.tileset}.HDT"
            if packed.exists():
                self.blob = packed.read_bytes()
                return
            if (folder / f"{name}.png").exists():
                files = [folder / f"{name}.png", folder / f"{name}-alt.png"]
                self.maps = [areas.load_map(f, layer) if f.exists() else None for f in files]
                return

    def __bool__(self) -> bool:
        return self.blob is not None or bool(self.maps)

    def tile(self, row: int, column: int, number: int, alt: bool) -> np.ndarray | None:
        n = TILE * areas.SCALE
        if self.blob is not None:
            offset, size = areas.RECORD.unpack_from(self.blob, areas.HEADER.size + areas.RECORD.size * number)
            if not size:
                return None
            big = np.asarray(Image.open(io.BytesIO(self.blob[offset:offset + size])).convert("RGB"))
        elif self.maps[alt] is not None:
            big = self.maps[alt][row * n:(row + 1) * n, column * n:(column + 1) * n]
        else:
            return None
        return shrunk(big, 2)


def shrunk(rgb: np.ndarray, n: int) -> np.ndarray:
    """n x n squares averaged."""
    h, w = rgb.shape[:2]
    return rgb.reshape(h // n, n, w // n, n, 3).mean((1, 3), dtype=np.float32)


def chosen(layer, tiles: np.ndarray, small: np.ndarray) -> list[tuple[int, int, int, bool]]:
    """(row, column, tile, whether it is the alternate): what the overview shows."""
    n = TILE // EIGHTH

    def away(row, column, number):
        part = small[row * n:(row + 1) * n, column * n:(column + 1) * n]
        return float(np.abs(shrunk(tiles[number], EIGHTH) - part).mean())

    out = {(r, c): (t, False) for r, c, t in areas.cells(layer, False) if t < len(tiles)}
    for r, c, t in areas.cells(layer, True):
        if t < len(tiles) and ((r, c) not in out or away(r, c, t) < away(r, c, out[r, c][0]) - 0.5):
            out[r, c] = (t, True)
    return [(r, c, t, alt) for (r, c), (t, alt) in sorted(out.items())]


def resized(rgb: np.ndarray, width: int, height: int, how) -> np.ndarray:
    """Without rounding in between."""
    return np.stack([np.asarray(Image.fromarray(rgb[..., c]).resize((width, height), how)) for c in range(3)], -1)


def matched(big: np.ndarray, small: np.ndarray) -> np.ndarray:
    """big with small's light and colours, as they are over a few pixels."""
    h, w = small.shape[:2]
    spread = (SMOOTH, SMOOTH, 0)
    want = gaussian_filter(small.astype(np.float32), spread, mode="nearest") + DARK
    have = gaussian_filter(shrunk(big, SCALE), spread, mode="nearest") + DARK
    return (big + DARK) * resized(want / have, w * SCALE, h * SCALE, Image.Resampling.BICUBIC) - DARK


def overview(layer, tiles: np.ndarray, hd, small: np.ndarray) -> np.ndarray:
    """small (RGB) at 4x, from the map."""
    h, w = small.shape[:2]
    if (layer.tiles_down * TILE, layer.tiles_across * TILE) != (h * EIGHTH, w * EIGHTH):
        raise ValueError(f"the overview is {w}x{h}, not an eighth of the map")
    n = TILE * (2 if hd else 1)
    whole = np.zeros((layer.tiles_down * n, layer.tiles_across * n, 3), np.float32)
    for r, c, t, alt in chosen(layer, tiles, small):
        tile = hd.tile(r, c, t, alt) if hd else tiles[t]
        if tile is None:  # a door the HD map lacks
            tile = resized(tiles[t].astype(np.float32), n, n, Image.Resampling.BICUBIC)
        whole[r * n:(r + 1) * n, c * n:(c + 1) * n] = tile
    big = resized(whole, w * SCALE, h * SCALE, Image.Resampling.LANCZOS)
    return np.clip(np.rint(matched(big, small)), 0, 255).astype(np.uint8)


def one(game_path: str, folders: list[Path], names: list[str], file: str, argb: np.ndarray, out: Path) -> str:
    game = Game(game_path)
    small = np.stack([argb >> 16 & 255, argb >> 8 & 255, argb & 255], -1).astype(np.uint8)
    best = None
    for name in names:  # areas that share one overview: any of them that is HD
        layer, tiles = areas.area(game.data, name)
        hd = HdMap(folders, name, layer)
        if best is None or hd:
            best = (name, layer, tiles, hd)
        if hd:
            break
    name, layer, tiles, hd = best
    big = overview(layer, tiles, hd, small)
    Image.fromarray(big).save(out / f"{file}.png")
    off = float(np.abs(shrunk(big, SCALE) - small).mean())
    return f"{file}: {big.shape[1]}x{big.shape[0]} from {name}'s {'HD' if hd else 'own'} map, {off:.1f} levels from the original at 1x"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("areas", nargs="*", help="AR1000 ... (default: all)")
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--maps", action="append", default=[], help="a folder with HD maps")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=4, help="the largest HD map takes 2 GB each")
    a = ap.parse_args(argv)
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    folders = [Path(m).expanduser() for m in a.maps]
    wanted = {n.upper() for n in a.areas}
    todo = []
    for p in pictures(Game(a.game)):
        names = [n for kind, n, _ in p.uses if kind == MOS and re.fullmatch(r"AR\d{4}", n)]
        if names and (not wanted or wanted & set(names)):
            todo.append((a.game, folders, names, p.file, p.argb, out))
    with ProcessPoolExecutor(a.jobs) as pool:
        for said in pool.map(one, *zip(*todo)):
            print(said, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
