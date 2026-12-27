#!/usr/bin/env python3
"""Clean the packed interface art: smooth outlines, and no mesh in smooth colour.

    python3 pipeline/clean_ui.py --game GAME --ui PACK/ui --out NEW/ui [CURSORS ...]

No AI. It reads what pack_ui.py wrote and the game's own pictures, and writes
the same files again: the same pieces, sizes and checks. A file with nothing to
clean is copied as it is.

Outlines. The game's art has holes, not soft edges, and the upscaled alpha
follows them pixel by pixel, a staircase. Here the outline goes through the
middle of each step and is evened out along its length, no point of it by more
than REACH of the game's pixels, and is then drawn with soft edges. The colours
stay. Sides of a box stay where they are and as sharp, corners too, so pieces
that join still do. The pointers have a black line round them that is one of
the game's pixels wide and has the same stairs in its colour: there the colour
of the rim is evened out along the outline.

Mesh. Where the original has smooth colour the upscaler drew nets and rings of
its own, most of all in glows and gold. SMOOTH names the art it is taken out
of: there, detail finer than the original's pixels and stronger than what the
original has at that place is averaged away, over neighbours of the same
colour in the original. Items, spells, stone and wood are left alone: chain
mail and grain look like a mesh to any measure.

Needs numpy, scipy and pillow.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import sys
import zlib
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter, grey_erosion, map_coordinates, uniform_filter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack_ui  # noqa: E402
from pack_ui import BAM, HEADER, MOS, RECORD, SCALE, SUFFIX  # noqa: E402

# The spell schools' glows; and gold in thin strips, where an edge is never far
# and all the fine detail goes.
SMOOTH = re.compile(r"(ABJUR|ALTER|CONJU|DIVIN|ENCHA|ILLUS|INVOC|NECRO)CG")
THIN = re.compile(r"TOOLTIP|CURSARW")
RIMMED = re.compile(r"CURSORS")  # a black line round it
# Digits and the little signs beside the portraits: 10 pixels, no outline to even out.
SIGNS = re.compile(r"NUMBER|NUMFONT|STATES")
REACH = 0.8
ROUNDS = 40
FINER = 4  # an outline is drawn this much finer than the picture
LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def outlines(mask: np.ndarray) -> list[np.ndarray]:
    """The outlines of a mask as closed walks (y, x) from corner to corner of
    its pixels, one pixel a step, the inside on the right hand."""
    q = np.pad(mask, 1).astype(np.int8)
    to: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    down, across = np.diff(q, axis=0), np.diff(q, axis=1)
    for y, x in np.argwhere(down == 1).tolist():
        to[y + 1, x].append((y + 1, x + 1))
    for y, x in np.argwhere(down == -1).tolist():
        to[y + 1, x + 1].append((y + 1, x))
    for y, x in np.argwhere(across == 1).tolist():
        to[y + 1, x + 1].append((y, x + 1))
    for y, x in np.argwhere(across == -1).tolist():
        to[y, x + 1].append((y + 1, x + 1))
    walks = []
    while to:
        start = next((at for at, ways in to.items() if len(ways) == 1), next(iter(to)))
        walk, at = [], start
        while True:
            ways = to[at]
            way = ways[0]
            if len(ways) == 2 and walk:
                # Two pixels touch by a corner: they join up if there are few round it.
                y, x = at
                dy, dx = y - walk[-1][0], x - walk[-1][1]
                few = q[max(y - 2, 0):y + 2, max(x - 2, 0):x + 2].sum() <= 8
                way = (y - dx, x + dy) if few else (y + dx, x - dy)
            ways.remove(way)
            if not ways:
                del to[at]
            walk.append(at)
            at = way
            if at == start:
                break
        walks.append(np.array(walk, np.float32) - 1)
    return walks


def turns(walk: np.ndarray) -> np.ndarray:
    """At each point: 1 or -1 for a turn, 0 for straight on."""
    step = np.roll(walk, -1, 0) - walk
    last = np.roll(step, 1, 0)
    return last[:, 1] * step[:, 0] - last[:, 0] * step[:, 1]


def sides(walk: np.ndarray, turn: np.ndarray) -> np.ndarray:
    """The steps that stay where they are: a straight side up to its corners,
    or up to a little before an end that goes on after a small step to the
    side, as a slope does; and what is next to a square corner."""
    n = len(walk)
    at = np.flatnonzero(turn)
    k = len(at)
    length = [int(at[(i + 1) % k] - at[i]) % n for i in range(k)]
    kept = np.zeros(n, bool)
    for i in range(k):
        before, after = (i - 1) % k, (i + 1) % k
        slope = [length[j] <= 2 and turn[at[j]] != turn[at[(j + 1) % k]] for j in (before, after)]
        if length[i] >= (8 if any(slope) else 5):
            kept[(at[i] + np.arange(3 * slope[0], length[i] - 3 * slope[1])) % n] = True
        if min(length[i], length[before]) >= 4:
            kept[(at[i] + np.arange(-2, 2)) % n] = True
    return kept


def even(walk: np.ndarray) -> np.ndarray:
    """The walk without its stairs."""
    middle = walk + (np.roll(walk, -1, 0) - walk) / 2
    if len(walk) < 6:
        return middle
    turn = turns(walk)
    kept = sides(walk, turn)
    v = middle
    for _ in range(ROUNDS):
        for pull in (0.5, -0.53):  # in, and out again: it does not shrink
            v = v + pull * ((np.roll(v, 1, 0) + np.roll(v, -1, 0)) / 2 - v)
            v = middle + np.clip(v - middle, -REACH, REACH)
            v[kept] = middle[kept]
    corner = kept & np.roll(kept, 1) & (turn != 0)
    return np.insert(v, np.flatnonzero(corner), walk[corner], axis=0)


def soft(mask: np.ndarray) -> np.ndarray:
    """The alpha (0-255) of the mask at SCALE times its size."""
    pad = 6  # what touches the edge of the picture goes on there
    m = np.pad(mask, pad, "edge")
    n = SCALE * FINER
    h, w = m.shape[0] * n, m.shape[1] * n
    # Where each row's middle crosses an outline it goes in or out.
    cross = np.zeros((h, w + 1), np.uint8)
    for walk in outlines(m):
        a = even(walk) * n
        b = np.roll(a, -1, 0)
        a, b = np.where(a[:, :1] < b[:, :1], a, b), np.where(a[:, :1] < b[:, :1], b, a)
        first = np.ceil(a[:, 0] - 0.5).astype(int)
        count = np.ceil(b[:, 0] - 0.5).astype(int) - first
        e = np.repeat(np.arange(len(a)), count)
        y = np.arange(len(e)) - np.repeat(np.cumsum(count) - count, count) + first[e]
        x = a[e, 1] + (y + 0.5 - a[e, 0]) * (b[e, 1] - a[e, 1]) / (b[e, 0] - a[e, 0])
        there = (y >= 0) & (y < h)
        y, x = y[there], x[there]
        np.add.at(cross, (y, np.clip(np.ceil(x - 0.5).astype(int), 0, w)), 1)
    big = np.cumsum(cross, 1, dtype=np.uint8)[:, :w] & 1
    a = big.reshape(m.shape[0] * SCALE, FINER, m.shape[1] * SCALE, FINER).mean((1, 3), dtype=np.float32)
    cut = pad * SCALE
    return np.rint(a[cut:-cut, cut:-cut] * 255).astype(np.uint8)


def stairs(mask: np.ndarray) -> int:
    """How many small steps its outlines have."""
    count = 0
    for walk in outlines(np.pad(mask, 6, "edge")):
        turn = turns(walk)
        at = np.flatnonzero(turn)
        near = (np.roll(at, -1) - at) % len(walk) <= 2
        count += int((near & (turn[at] != turn[np.roll(at, -1)])).sum())
    return count


def ramp(v: np.ndarray, low: float, high: float) -> np.ndarray:
    t = np.clip((v - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def mesh(rgb: np.ndarray, small: np.ndarray, mask: np.ndarray, thin: bool) -> np.ndarray:
    """Where (0-1) there is detail of the upscaler's own making. small is the
    original's colours, holes filled, mask where it has any."""
    pad = 6 * SCALE
    luma = np.pad(rgb @ LUMA, pad, "symmetric")
    fy = np.fft.fftfreq(luma.shape[0])[:, None] * SCALE
    fx = np.fft.rfftfreq(luma.shape[1])[None] * SCALE
    f = np.hypot(fy, fx)
    band = np.clip((f - 0.5) / 0.05 + 0.5, 0, 1) * np.clip((1.3 - f) / 0.05 + 0.5, 0, 1)
    fine = np.fft.irfft2(np.fft.rfft2(luma) * band, s=luma.shape)[pad:-pad, pad:-pad].astype(np.float32)
    inside = grey_erosion(np.pad(mask, 1, constant_values=True), (3, 3))[1:-1, 1:-1].astype(np.float32)

    def rms(part, where, window):
        share = np.maximum(uniform_filter(where, window), 0.03)
        return np.sqrt(np.maximum(uniform_filter(part * part * where, window), 0) / share)

    now = rms(fine, inside.repeat(SCALE, 0).repeat(SCALE, 1), 21)
    if thin:
        w = ramp(now, 4, 10)
    else:
        luma1 = small @ LUMA
        was = rms(luma1 - uniform_filter(luma1, 3), inside, 5).repeat(SCALE, 0).repeat(SCALE, 1)
        w = ramp(now / (was + 2), 0.6, 1.0) * ramp(now, 3, 6)
    return gaussian_filter(w, 2, mode="nearest")


def same_colour_mean(rgb: np.ndarray, small: np.ndarray, reach=9, near=3.5, alike=30.0) -> np.ndarray:
    """Each pixel's mean with those near it that had about its colour in the original."""
    pad = 2
    edge = np.pad(small, ((pad, pad), (pad, pad), (0, 0)), "edge")
    size = (edge.shape[1] * SCALE, edge.shape[0] * SCALE)
    guide = np.stack([np.asarray(Image.fromarray(edge[..., c]).resize(size, Image.BICUBIC)) for c in range(3)], -1)
    guide = guide[pad * SCALE:-pad * SCALE, pad * SCALE:-pad * SCALE]
    h, w = rgb.shape[:2]
    around = ((reach, reach), (reach, reach), (0, 0))
    a, g = np.pad(rgb, around, "symmetric"), np.pad(guide, around, "symmetric")
    total, weight = np.zeros_like(rgb), np.zeros((h, w, 1), np.float32)
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            if dy * dy + dx * dx > reach * reach:
                continue
            there = np.s_[reach + dy:reach + dy + h, reach + dx:reach + dx + w]
            off = ((g[there] - guide) ** 2).sum(-1, keepdims=True)
            k = np.exp(-(dy * dy + dx * dx) / (2 * near * near) - off / (2 * alike * alike))
            total += a[there] * k
            weight += k
    return total / weight


def even_rim(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """The colours, those up to a pixel of the game's from the outline averaged along it."""
    pad = 8
    a = np.pad(alpha, pad, "edge") > 127
    deep = gaussian_filter(np.where(a, distance_transform_edt(a) - 0.5, 0.5 - distance_transform_edt(~a)), 1.5)
    gy, gx = np.gradient(gaussian_filter(deep, 2))
    steep = np.maximum(np.hypot(gy, gx), 1e-3)
    inner = np.s_[pad:-pad, pad:-pad]
    along_y, along_x = (gx / steep)[inner], (-gy / steep)[inner]
    y, x = np.mgrid[:alpha.shape[0], :alpha.shape[1]]
    w = (1 - ramp(deep[inner], 2, 5))[..., None]
    for _ in range(3):  # short pieces, so that it follows a bend
        total = np.zeros_like(rgb)
        share = 0.0
        for i in range(-3, 4):
            k = float(np.exp(-i * i / 8))
            at = (y + 2 * i * along_y, x + 2 * i * along_x)
            total += k * np.stack([map_coordinates(rgb[..., c], at, order=1, mode="nearest") for c in range(3)], -1)
            share += k
        rgb = rgb * (1 - w) + total / share * w
    return rgb


def clean(big: np.ndarray, argb: np.ndarray, name: str) -> np.ndarray:
    """The picture (RGBA at 4x) cleaned; argb is the game's."""
    out = big.copy()
    mask = argb >> 24 != 0
    if SMOOTH.match(name) or THIN.match(name):
        small = pack_ui.filled(argb)[..., :3].astype(np.float32)
        rgb = big[..., :3].astype(np.float32)
        w = mesh(rgb, small, mask, bool(THIN.match(name)))
        if w.max() > 0.02:
            w = w[..., None]
            out[..., :3] = np.clip(rgb * (1 - w) + same_colour_mean(rgb, small) * w + 0.5, 0, 255)
    if not mask.all() and not SIGNS.match(name):
        out[..., 3] = soft(mask)
        if RIMMED.match(name):
            out[..., :3] = np.clip(even_rim(out[..., :3].astype(np.float32), out[..., 3]) + 0.5, 0, 255)
    return out


class File:
    """A packed file: its pieces' records and pictures."""

    def __init__(self, path: Path):
        self.raw = path.read_bytes()
        kind, count, scale, _ = HEADER.unpack_from(self.raw)
        if kind != b"HDU1" or scale != SCALE:
            raise SystemExit(f"{path}: not the interface's art")
        self.pieces = [RECORD.unpack_from(self.raw, HEADER.size + RECORD.size * i) for i in range(count)]

    def packed(self, i: int) -> bytes:
        *_, at, size = self.pieces[i]
        return self.raw[at:at + size]

    def picture(self, i: int) -> np.ndarray | None:
        w, h, _, _, size = self.pieces[i]
        if size == 0:
            return None
        raw = np.frombuffer(zlib.decompress(self.packed(i)), np.uint8)
        each = int(raw[0])
        a = np.cumsum(raw[1:].reshape(h * SCALE, w * SCALE * each), 0, dtype=np.uint8).reshape(h * SCALE, w * SCALE, each)
        if each == 3:
            a = np.dstack([a, np.full(a.shape[:2], 255, np.uint8)])
        return a[..., [2, 1, 0, 3]]


def packed(rgba: np.ndarray) -> bytes:
    c = rgba.astype(np.uint32)
    return pack_ui.blob(c[..., 3] << 24 | c[..., 0] << 16 | c[..., 1] << 8 | c[..., 2])


def tiles(shape):
    """(index, y, x) of a mosaic's 64x64 tiles."""
    return [(i, y, x) for i, (y, x) in enumerate((y, x) for y in range(0, shape[0], 64) for x in range(0, shape[1], 64))]


UI = Path()


def one(p):
    """[(kind, name, piece, its new packed picture)], how many steps, whether a mesh went."""
    kind, name, index = p.uses[0]
    path = UI / (name + SUFFIX[kind])
    if not path.exists():
        return [], 0, False
    f = File(path)
    if kind == MOS:
        big = np.zeros((p.argb.shape[0] * SCALE, p.argb.shape[1] * SCALE, 4), np.uint8)
        for i, y, x in tiles(p.argb.shape):
            t = f.picture(i)
            if t is None:
                return [], 0, False
            big[y * SCALE:y * SCALE + t.shape[0], x * SCALE:x * SCALE + t.shape[1]] = t
    else:
        big = f.picture(index)
        if big is None:
            return [], 0, False
    new = clean(big, p.argb, name)
    off = np.abs(new[..., :3].astype(np.int16) - big[..., :3]).max(-1)
    smoothed = not RIMMED.match(name) and bool((off > 3).mean() > 0.03)
    if (new == big).all():
        return [], 0, False
    made = []
    n = 64 * SCALE
    for k, other, i in p.uses:
        if k == BAM:
            made.append((k, other, i, None))
        else:
            made += [(k, other, j, packed(new[y * SCALE:y * SCALE + n, x * SCALE:x * SCALE + n])) for j, y, x in tiles(p.argb.shape)]
    if any(m[3] is None for m in made):
        whole = packed(new)
        made = [m[:3] + (whole,) if m[3] is None else m for m in made]
    return made, stairs(p.argb >> 24 != 0) if p.holes else 0, smoothed


def start(ui: Path):
    global UI
    UI = ui


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--ui", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("names", nargs="*", help="default: every file in the folder")
    a = ap.parse_args(argv)
    if a.ui.resolve() == a.out.resolve():
        ap.error("--out must be another folder than --ui")
    a.out.mkdir(parents=True, exist_ok=True)
    wanted = {n.upper() for n in a.names}
    todo = [p for p in pack_ui.pictures(pack_ui.Game(a.game)) if not wanted or wanted & {n for _, n, _ in p.uses}]
    new: dict[tuple[int, str], dict[int, bytes]] = defaultdict(dict)
    stepped = meshed = 0
    with Pool(a.jobs, start, (a.ui,)) as pool:
        for made, steps, smoothed in pool.imap_unordered(one, todo, 8):
            stepped += steps > 0
            meshed += smoothed
            for kind, name, i, blob in made:
                new[kind, name][i] = blob
    files = changed = 0
    for path in sorted(a.ui.iterdir()):
        kind = {s: k for k, s in SUFFIX.items()}.get(path.suffix.upper())
        if kind is None or wanted and path.stem.upper() not in wanted:
            continue
        files += 1
        blobs = new.get((kind, path.stem.upper()))
        if not blobs:
            shutil.copyfile(path, a.out / path.name)
            continue
        changed += 1
        f = File(path)
        pieces = [r[:3] for r in f.pieces]
        have = {i: blobs.get(i, f.packed(i)) for i in range(len(pieces)) if f.pieces[i][4]}
        tmp = a.out / (path.name + ".tmp")
        tmp.write_bytes(pack_ui.build(pieces, have))
        os.replace(tmp, a.out / path.name)
    print(f"{a.out}: {files} files, {changed} changed; {stepped} pictures had stepped outlines, {meshed} a mesh")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
