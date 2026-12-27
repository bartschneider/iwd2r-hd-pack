#!/usr/bin/env python3
"""Take the dot mesh out of upscaled area maps.

    python3 pipeline/dedot.py --maps DIR --out DIR [AR1004 ...]

The original maps have 256 colours a tile and mix the rest from dots, every
other pixel. The upscaler takes those dots for a pattern and draws them as a
fine mesh, plain to see on dark, even floors. It always has the same width:
0.42 to 0.78 waves per original pixel down and 0.40 to 0.66 across. This
finds the places where that wave is most of the fine detail, and takes it and
its overtones out there. Everywhere else the picture stays as it was.

Needs numpy, scipy and pillow. The largest map takes about 10 GB of memory.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import scipy.fft as sf
from PIL import Image
from scipy.ndimage import uniform_filter

Image.MAX_IMAGE_PIXELS = None
SCALE = 4
WORKERS = 6
# Share of the mesh in the fine detail: plain texture has about 0.14.
LOW, HIGH = 0.30, 0.45


def band(f, a, b, edge=0.05):
    """1 for frequencies between a and b, with soft edges."""
    return (np.clip((f - a) / edge + 0.5, 0, 1) * np.clip((b - f) / edge + 0.5, 0, 1)).astype(np.float32)


def dedot(rgb):
    """(the map without the mesh, the share of it that was treated)."""
    h, w = rgb.shape[:2]
    fy = np.abs(sf.fftfreq(h)).astype(np.float32)[:, None] * SCALE
    fx = np.arange(w // 2 + 1, dtype=np.float32)[None] / w * SCALE

    def back(spectrum):
        return sf.irfft2(spectrum, s=(h, w), workers=WORKERS)

    def energy(part):
        return uniform_filter(part * part, 41)

    mesh = band(fy, 0.42, 0.78) * band(fx, 0.40, 0.66)
    fine = band(np.sqrt(fy * fy + fx * fx), 0.55, 1.05)
    luma = sf.rfft2(rgb @ np.array([0.299, 0.587, 0.114], np.float32), workers=WORKERS)
    share = energy(back(luma * mesh)) / (energy(back(luma * fine)) + 0.05)
    del luma, fine
    t = np.clip((share - LOW) / (HIGH - LOW), 0, 1)
    weight = uniform_filter(t * t * (3 - 2 * t), 25)
    del share, t
    down = band(fy, 0.84, 1.56)
    overtones = down * band(fx, 0, 1.32) + band(fy, 0, 1.56) * band(fx, 0.80, 1.32) * (1 - down)
    cut = np.maximum(mesh, np.clip(overtones, 0, 1))
    out = np.empty_like(rgb)
    for c in range(3):
        plane = rgb[..., c].astype(np.float32)
        plane -= weight * back(sf.rfft2(plane, workers=WORKERS) * cut)
        out[..., c] = np.clip(plane + 0.5, 0, 255).astype(np.uint8)
    return out, float(weight.mean())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--maps", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("areas", nargs="*", help="default: every map in the folder")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.maps.resolve() == a.out.resolve():
        ap.error("--out must be another folder than --maps")
    files = sorted(p for p in a.maps.glob("AR*.png") if not a.areas or p.stem.split("-")[0] in a.areas)
    for p in files:
        rgb = np.asarray(Image.open(p).convert("RGB"))
        out, treated = dedot(rgb)
        Image.fromarray(out).save(a.out / p.name, compress_level=1)
        print(f"{p.name}: mesh taken out of {treated:.0%} of the map", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
