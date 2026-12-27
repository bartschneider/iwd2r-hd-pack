#!/usr/bin/env python3
"""Enlarges a creature's palette-index frames 2x or 4x by rule (no AI, no
invention: the same frame gives the same result everywhere).

Every finer pixel is a weighted mean of the game's pixels around it. The
weights follow the picture (steering kernels: a kernel stretched along the
local edge, computed from a structure tensor), so that outlines, blades and
folds come out as smooth lines instead of stairs, and flat shading as a slope.

The mean is not taken over colours but over what the palette means. For people
(the seven-range key palette) each index is a step of one colour range, or
half of each of two (88 to 255, CVidPalette::CalculateSubRanges); the mean
keeps the two ranges with the most weight, each with its mean step, and
i2c2.py stores exactly that: a fractional step within a range is a mix of two
steps, a border between ranges a mix of both. Monsters with a palette of their
own are averaged as colours and stored as mixes of their colours.
"""
from __future__ import annotations

import numpy as np
from numba import njit
from scipy import ndimage

import i2c2

RANGES = 7
STEPS = 12
SHADOW_BUCKET = RANGES
FIXED_BUCKET = RANGES + 1
BUCKETS = RANGES + 2


def index_table() -> np.ndarray:
    """index -> (range, step, range, step), the two halves it stands for."""
    t = np.zeros((256, 4), np.int64)
    t[1] = (SHADOW_BUCKET, 0, SHADOW_BUCKET, 0)
    t[2] = (FIXED_BUCKET, 2, FIXED_BUCKET, 2)
    t[3] = (FIXED_BUCKET, 3, FIXED_BUCKET, 3)
    for r in range(RANGES):
        for s in range(STEPS):
            t[4 + STEPS * r + s] = (r, s, r, s)
    at = 88
    for i in range(6):
        for j in range(i + 1, RANGES):
            for s in range(8):
                t[at] = (i, s + 2, j, s + 2)
                at += 1
    return t


TABLE = index_table()

# Kernel widths in the game's pixels: across an edge, on flat ground, along an
# edge; the squared gradient (of 255) at which an edge counts half; how much
# steeper than the kernel the outline is; how much the shading is sharpened.
THIN, EVEN, WIDE, HALF, CRISP, SHARP = 0.30, 0.40, 0.80, 150.0, 2.0, 1.0


def _tensor(guide: np.ndarray, sigma: float = 0.8) -> np.ndarray:
    """h x w x 3: the smoothed structure tensor (xx, xy, yy) of h x w x c."""
    p = np.pad(guide, ((2, 2), (2, 2), (0, 0)))
    side, slope = [0.21, 0.58, 0.21], [-0.5, 0, 0.5]
    gx = ndimage.correlate1d(ndimage.correlate1d(p, slope, axis=1), side, axis=0)
    gy = ndimage.correlate1d(ndimage.correlate1d(p, slope, axis=0), side, axis=1)
    j = np.stack([(gx * gx).sum(-1), (gx * gy).sum(-1), (gy * gy).sum(-1)], -1)
    return ndimage.gaussian_filter(j, (sigma, sigma, 0))[2:-2, 2:-2]


@njit(cache=True, fastmath=True)
def _weights(tensor, y, x, cy, cx, out):
    """The kernel at (y, x) of the game's pixel grid, over the 5 x 5 around (cy, cx)."""
    h, w = tensor.shape[:2]
    fy, fx = np.floor(y), np.floor(x)
    ty, tx = y - fy, x - fx
    a = b = c = 0.0
    for dy in range(2):
        for dx in range(2):
            v = min(max(int(fy) + dy, 0), h - 1)
            u = min(max(int(fx) + dx, 0), w - 1)
            k = (ty if dy else 1 - ty) * (tx if dx else 1 - tx)
            a += k * tensor[v, u, 0]
            b += k * tensor[v, u, 1]
            c += k * tensor[v, u, 2]
    mean, diff = (a + c) / 2, (a - c) / 2
    r = np.sqrt(diff * diff + b * b)
    big, small = mean + r, mean - r
    # How much of an edge there is, and how much of one direction it has.
    edge = big / (big + HALF)
    line = 2 * r / (big + small + HALF * 0.1)
    s1 = EVEN + (THIN - EVEN) * edge
    s2 = s1 + (WIDE - s1) * edge * line
    p1, p2 = 0.5 / (s1 * s1), 0.5 / (s2 * s2)
    # The exponent as a quadratic form: p1 along the gradient, p2 across it.
    f = (p1 - p2) / (2 * r) if r > 1e-9 else 0.0
    xx = p2 + f * (a - small)
    xy = f * b
    yy = p2 + f * (c - small)
    if r <= 1e-9:
        xx = yy = p1
    total = 0.0
    for dy in range(5):
        oy = cy + dy - 2 - y
        for dx in range(5):
            ox = cx + dx - 2 - x
            k = np.exp(-(ox * ox * xx + 2 * ox * oy * xy + oy * oy * yy))
            out[dy * 5 + dx] = k
            total += k
    out /= total


@njit(cache=True, fastmath=True)
def _people(idx, tensor, table, scale, sub):
    """first, second, mix (0..15), cover (0..15) of an enlarged range frame."""
    h, w = idx.shape
    H, W = h * scale, w * scale
    planes = np.zeros((4, H, W), np.uint8)
    k = np.zeros(25)
    n = scale * sub
    own, steps, around, about = np.zeros(BUCKETS), np.zeros(BUCKETS), np.zeros(BUCKETS), np.zeros(BUCKETS)
    low, high = np.zeros(BUCKETS), np.zeros(BUCKETS)
    weight, step = np.zeros(BUCKETS), np.zeros(BUCKETS)
    for cy in range(h):
        for cx in range(w):
            any_ = False
            for v in range(max(cy - 1, 0), min(cy + 2, h)):
                for u in range(max(cx - 1, 0), min(cx + 2, w)):
                    any_ = any_ or idx[v, u] != 0
            if not any_:
                continue
            for Y in range(cy * scale, cy * scale + scale):
                for X in range(cx * scale, cx * scale + scale):
                    weight[:] = 0
                    step[:] = 0
                    fixed = 2
                    for s in range(sub * sub):
                        y = (Y * sub + s // sub + 0.5) / n - 0.5
                        x = (X * sub + s % sub + 0.5) / n - 0.5
                        _weights(tensor, y, x, cy, cx, k)
                        own[:] = 0
                        steps[:] = 0
                        around[:] = 0
                        about[:] = 0
                        low[:] = 99
                        high[:] = -1
                        body = shade = 0.0
                        for i in range(25):
                            v, u = cy + i // 5 - 2, cx + i % 5 - 2
                            if v < 0 or u < 0 or v >= h or u >= w or idx[v, u] == 0:
                                continue
                            p = idx[v, u]
                            far = (v - y) ** 2 + (u - x) ** 2
                            g = np.exp(-far * 0.6)
                            for q in (0, 2):
                                r, t = table[p, q], table[p, q + 1]
                                own[r] += k[i] / 2
                                steps[r] += t * k[i] / 2
                                around[r] += g
                                about[r] += t * g
                                if far < 2.3:
                                    low[r] = min(low[r], t)
                                    high[r] = max(high[r], t)
                            if p == 1:
                                shade += k[i]
                            else:
                                body += k[i]
                            if p == 2 or p == 3:
                                fixed = p
                        # The outline: crisp, and the shadow goes on under it.
                        c = min(max((body + shade - 0.5) * CRISP + 0.5, 0.0), 1.0)
                        if c <= 0:
                            continue
                        b = min(max((body / (body + shade) - 0.5) * CRISP + 0.5, 0.0), 1.0)
                        weight[SHADOW_BUCKET] += c * (1 - b)
                        if b <= 0:
                            continue
                        for r in range(BUCKETS):
                            if r == SHADOW_BUCKET or own[r] <= 1e-9:
                                continue
                            mean = steps[r] / own[r]
                            if high[r] >= 0:  # sharper than the mean, within what is there
                                mean += SHARP * (mean - about[r] / around[r])
                                mean = min(max(mean, low[r]), high[r])
                            share = c * b * own[r] / body
                            weight[r] += share
                            step[r] += share * mean
                    total = weight.sum()
                    c15 = int(total / (sub * sub) * 15 + 0.5)
                    if c15 == 0:
                        continue
                    r1 = int(np.argmax(weight))
                    w1 = weight[r1]
                    weight[r1] = -1
                    r2 = int(np.argmax(weight))
                    w2 = max(weight[r2], 0.0)
                    s1 = step[r1] / w1
                    s2 = step[r2] / w2 if w2 > 0 else 0.0
                    mix = 0
                    if w2 >= 0.1 * (w1 + w2):
                        first = 1 if r1 == SHADOW_BUCKET else fixed if r1 == FIXED_BUCKET else 4 + STEPS * r1 + int(s1 + 0.5)
                        second = 1 if r2 == SHADOW_BUCKET else fixed if r2 == FIXED_BUCKET else 4 + STEPS * r2 + int(s2 + 0.5)
                        share = (w2 / (w1 + w2) - 0.5) * (1 + SHARP / 2) + 0.5
                        mix = int(min(max(share, 0.0), 1.0) * 15 + 0.5)
                    elif r1 >= RANGES:
                        first = second = 1 if r1 == SHADOW_BUCKET else fixed
                    else:
                        at = min(int(s1), STEPS - 2)
                        first = 4 + STEPS * r1 + at
                        second = first + 1
                        mix = int((s1 - at) * 15 + 0.5)
                    planes[0, Y, X] = first
                    planes[1, Y, X] = second
                    planes[2, Y, X] = mix
                    planes[3, Y, X] = c15
    return planes


@njit(cache=True, fastmath=True)
def _colours(idx, rgb, tensor, scale, sub):
    """Colour of the figure, its coverage and the shadow's, of an enlarged
    frame with a palette of its own."""
    h, w = idx.shape
    H, W = h * scale, w * scale
    out = np.zeros((H, W, 5))
    k = np.zeros(25)
    n = scale * sub
    mean, wide = np.zeros(3), np.zeros(3)
    low, high = np.zeros(3), np.zeros(3)
    for cy in range(h):
        for cx in range(w):
            any_ = False
            for v in range(max(cy - 1, 0), min(cy + 2, h)):
                for u in range(max(cx - 1, 0), min(cx + 2, w)):
                    any_ = any_ or idx[v, u] != 0
            if not any_:
                continue
            for Y in range(cy * scale, cy * scale + scale):
                for X in range(cx * scale, cx * scale + scale):
                    for s in range(sub * sub):
                        y = (Y * sub + s // sub + 0.5) / n - 0.5
                        x = (X * sub + s % sub + 0.5) / n - 0.5
                        _weights(tensor, y, x, cy, cx, k)
                        mean[:] = 0
                        wide[:] = 0
                        low[:] = 255
                        high[:] = 0
                        body = shade = around = 0.0
                        for i in range(25):
                            v, u = cy + i // 5 - 2, cx + i % 5 - 2
                            if v < 0 or u < 0 or v >= h or u >= w or idx[v, u] == 0:
                                continue
                            if idx[v, u] == 1:
                                shade += k[i]
                                continue
                            far = (v - y) ** 2 + (u - x) ** 2
                            g = np.exp(-far * 0.6)
                            body += k[i]
                            around += g
                            for c in range(3):
                                t = rgb[v, u, c]
                                mean[c] += t * k[i]
                                wide[c] += t * g
                                if far < 2.3:
                                    low[c] = min(low[c], t)
                                    high[c] = max(high[c], t)
                        c = min(max((body + shade - 0.5) * CRISP + 0.5, 0.0), 1.0)
                        if c <= 0:
                            continue
                        b = min(max((body / (body + shade) - 0.5) * CRISP + 0.5, 0.0), 1.0)
                        out[Y, X, 4] += c * (1 - b)
                        if b <= 0 or body <= 1e-9:
                            continue
                        out[Y, X, 3] += c * b
                        for q in range(3):
                            t = mean[q] / body
                            if low[q] <= high[q]:
                                t = min(max(t + SHARP * (t - wide[q] / around), low[q]), high[q])
                            out[Y, X, q] += t * c * b
    return out / (sub * sub)


def _guide(idx: np.ndarray, palette: np.ndarray) -> np.ndarray:
    guide = np.asarray(palette, np.float64)[idx]
    guide[idx <= 1] = 0
    alpha = np.where(idx == 0, 0.0, np.where(idx == 1, 90.0, 255.0))[..., None]
    return _tensor(np.concatenate([guide, alpha], -1))


def people(idx: np.ndarray, look: np.ndarray, scale: int) -> bytes:
    """i2c2.planes of a frame of range indices, with one pixel of margin
    around it. look (256 x 3), any plausible colours, only tells where the
    edges are."""
    idx = np.pad(idx, 1)
    first, second, mix, cover = _people(idx, _guide(idx, look), TABLE, scale, 4 // scale)
    # A fifth of a step is finer than the eye, and stores better than a fifteenth.
    mix = (mix + 1) // 3 * 3
    return i2c2.planes(first, second, mix, cover)


def monster(idx: np.ndarray, pairs: i2c2.Pairs, scale: int) -> bytes:
    """The same for a frame with a palette of its own."""
    idx = np.pad(idx, 1)
    out = _colours(idx, pairs.pal[idx], _guide(idx, pairs.pal), scale, 4 // scale)
    body, shade = out[..., 3], out[..., 4]
    rgb = np.rint(out[..., :3] / np.maximum(body, 1e-6)[..., None]).clip(0, 255).astype(np.uint8)
    return i2c2.over_shadow(pairs, rgb, body, shade, 5.0)
