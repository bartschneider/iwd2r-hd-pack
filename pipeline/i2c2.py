#!/usr/bin/env python3
"""The "I2C2" creature file: HD frames that keep the game's palette effects.

Same container as pack_creatures.py's "I2C1" (header, one 28-byte record per
frame entry, zlib data), with another signature, a scale of 2 or 4 (what
World Scale 2 can show, and what 3 and 4 can) and three planes instead of one
per image:

    first    palette index
    second   palette index
    mix      low 4 bits:  how much of the second, 0 (none) to 15 (all of it)
             high 4 bits: how much of the pixel is covered, 0 (nothing) to
             15 (all of it)

The game looks both colours up in the creature's palette as it is at that
moment (colour ranges, tints, petrified, ...), mixes them, and lays the result
over the ground as far as the pixel is covered. So:

  * shading between two steps of a colour range is a mix of the two steps, and
    stays right in every colour the player picks;
  * true-colour art of a creature with a fixed palette is stored as mixes of
    its own colours (Pairs finds them);
  * soft edges are coverage; an edge between two materials is a mix of both.

Index 1 is the shadow (the ground at half brightness) and may be mixed too.
"""
from __future__ import annotations

import struct
import zlib

import numpy as np
from numba import njit

HEADER = struct.Struct("<4sHHB3x")
RECORD = struct.Struct("<HHhhHHhhIII")
SHADOW = 1


@njit(cache=True)
def _best_pairs(colours, pal, near, usable):
    """For each colour the pair of palette entries and the 0..15 mix closest to it."""
    n = len(colours)
    out = np.zeros((n, 3), np.uint8)
    err = np.zeros(n, np.float32)
    m = len(usable)
    dist = np.zeros(m)
    for i in range(n):
        c0, c1, c2 = colours[i]
        for k in range(m):
            p = pal[usable[k]]
            dist[k] = (p[0] - c0) ** 2 + (p[1] - c1) ** 2 + (p[2] - c2) ** 2
        order = np.argsort(dist)[:near]
        best = dist[order[0]]
        out[i, 0] = usable[order[0]]
        out[i, 1] = usable[order[0]]
        for k in order:
            a = pal[usable[k]]
            for j in range(m):
                b = pal[usable[j]]
                d0, d1, d2 = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                l2 = d0 * d0 + d1 * d1 + d2 * d2
                if l2 == 0:
                    continue
                t = ((c0 - a[0]) * d0 + (c1 - a[1]) * d1 + (c2 - a[2]) * d2) / l2
                if t <= 0:
                    continue
                q = min(15, int(t * 15 + 0.5))
                f = q / 15.0
                e = (a[0] + d0 * f - c0) ** 2 + (a[1] + d1 * f - c1) ** 2 + (a[2] + d2 * f - c2) ** 2
                # Far apart colours mix less well once the game tints them.
                e += l2 * 2e-4
                if e < best:
                    best = e
                    out[i, 0] = usable[k]
                    out[i, 1] = usable[j]
                    out[i, 2] = q
        err[i] = best
    return out, err


@njit(cache=True)
def _calm(rgb, a, b, t, seen, pal, limit):
    rows, cols = a.shape
    for y in range(rows):
        for x in range(cols):
            if not seen[y, x]:
                continue
            best = limit
            by = bx = -1
            for dy, dx in ((0, -1), (-1, 0), (-1, 1), (-1, -1)):
                v, u = y + dy, x + dx
                if v < 0 or u < 0 or u >= cols or not seen[v, u]:
                    continue
                f = t[v, u] / 15.0
                e = 0.0
                for c in range(3):
                    d = pal[a[v, u], c] * (1 - f) + pal[b[v, u], c] * f - rgb[y, x, c]
                    e += d * d
                if e < best:
                    best, by, bx = e, v, u
            if by >= 0:
                a[y, x], b[y, x], t[y, x] = a[by, bx], b[by, bx], t[by, bx]


class Pairs:
    """True colours as mixes of a palette's own colours (indices 2 to 255)."""

    def __init__(self, palette_rgb: np.ndarray, near: int = 6):
        self.pal = np.asarray(palette_rgb, np.float64)
        _u, first = np.unique(self.pal[2:], axis=0, return_index=True)
        usable = np.sort(first) + 2
        # The transparent colour of the game's surface.
        self.usable = np.array([i for i in usable if tuple(self.pal[i]) != (0, 255, 0)], np.int64)
        self.near = near
        self.known: dict[int, tuple] = {}

    def __call__(self, rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(first, second, second's 0..15) for an (..., 3) uint8 array."""
        flat = rgb.reshape(-1, 3).astype(np.uint32) >> 1  # 7 bits a channel
        key = flat[:, 0] << 14 | flat[:, 1] << 7 | flat[:, 2]
        uniq, back = np.unique(key, return_inverse=True)
        new = np.array([k for k in uniq.tolist() if k not in self.known], np.uint32)
        if len(new):
            c = np.stack([new >> 14, new >> 7 & 127, new & 127], 1).astype(np.float64) * 2 + 0.5
            got, _err = _best_pairs(c, self.pal, self.near, self.usable)
            self.known.update(zip(new.tolist(), map(tuple, got.tolist())))
        table = np.array([self.known[k] for k in uniq.tolist()], np.uint8).reshape(-1, 3)
        got = table[back.reshape(-1)].reshape(*rgb.shape[:-1], 3)
        return got[..., 0], got[..., 1], got[..., 2]


    def calm(self, rgb: np.ndarray, seen: np.ndarray, off: float = 3.0):
        """The same, but a pixel takes a neighbour's mix when it is within off
        (of 255) of its own colour: a tenth less to store, nothing to see."""
        a, b, t = (np.ascontiguousarray(p) for p in self(rgb))
        _calm(np.asarray(rgb, np.float64), a, b, t, seen, self.pal, 3 * off * off)
        return a, b, t


def planes(first, second, mix15, cover15) -> bytes:
    """An image's data; what cannot be seen is zero, so that it packs well."""
    cover15 = np.asarray(cover15, np.uint8)
    seen = cover15 > 0
    mix15 = np.where(seen & (first != second), mix15, 0).astype(np.uint8)
    first = np.where(seen, first, 0).astype(np.uint8)
    second = np.where(mix15 > 0, second, first).astype(np.uint8)
    return first.tobytes() + second.tobytes() + (mix15 | cover15 << 4).tobytes()


def over_shadow(pairs: Pairs, rgb: np.ndarray, body: np.ndarray, shadow: np.ndarray, off: float = 3.0) -> bytes:
    """The planes of a true-colour figure over its shadow: what each covers of
    a pixel, 0 to 1, together at most 1."""
    seen = np.rint((body + shadow) * 15).astype(np.uint8)
    first, second, mix = pairs.calm(rgb, (seen > 0) & (body > 0.02), off)
    # A pixel with some of both is a mix of the shadow and the main colour.
    both = (shadow > 0.03) & (body > 0.03)
    only = (shadow > 0) & ~both & (shadow > body)
    main = np.where(mix > 7, second, first)
    share = np.rint(body / np.maximum(body + shadow, 1e-6) * 15)
    first = np.where(both | only, SHADOW, first)
    second = np.where(both, main, np.where(only, SHADOW, second))
    mix = np.where(both, share, np.where(only, 0, mix))
    return planes(first, second, mix, seen)


def write(transparent: int, scale: int, frames: list, level: int = 9) -> bytes:
    """frames: (w1, h1, cx1, cy1, image) with image None or (w, h, cx, cy, data)."""
    at = HEADER.size + RECORD.size * len(frames)
    records, blobs, seen = [], [], {}
    for w1, h1, cx1, cy1, image in frames:
        if image is None:
            records.append(RECORD.pack(w1, h1, cx1, cy1, 0, 0, 0, 0, 0, 0, 0))
            continue
        w, h, cx, cy, data = image
        assert len(data) == 3 * w * h
        key = (w, h, data)
        if key not in seen:
            z = zlib.compress(data, level)
            seen[key] = (at, len(z))
            blobs.append(z)
            at += len(z)
        records.append(RECORD.pack(w1, h1, cx1, cy1, w, h, cx, cy, *seen[key], 0))
    return b"".join([HEADER.pack(b"I2C2", len(frames), scale, transparent), *records, *blobs])


def read(blob: bytes):
    """[(w1, h1, cx1, cy1, None or (w, h, cx, cy, planes 3 x h x w))]."""
    sig, count, _scale, _transparent = HEADER.unpack_from(blob)
    assert sig == b"I2C2"
    out = []
    for i in range(count):
        w1, h1, cx1, cy1, w, h, cx, cy, off, n, _ = RECORD.unpack_from(blob, HEADER.size + i * RECORD.size)
        image = None
        if n:
            image = (w, h, cx, cy, np.frombuffer(zlib.decompress(blob[off:off + n]), np.uint8).reshape(3, h, w))
        out.append((w1, h1, cx1, cy1, image))
    return out


def render(image, palette_rgb: np.ndarray, ground: np.ndarray) -> np.ndarray:
    """What the game shows at the pack's scale: h x w x 3 floats over ground."""
    first, second, mix = image[4]
    pal = np.asarray(palette_rgb, np.float64)
    t = (mix & 15)[..., None] / 15.0
    cover = (mix >> 4)[..., None] / 15.0

    def ink(index):
        return np.where((index == SHADOW)[..., None], ground / 2, np.where((index == 0)[..., None], ground, pal[index]))

    return ground * (1 - cover) + (ink(first) * (1 - t) + ink(second) * t) * cover
