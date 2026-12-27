#!/usr/bin/env python3
"""Painted people for the creature pack: shade and parts PNGs to "I2C2".

A frame is two PNGs at 4 times the game's size plus a margin of 8 pixels:

    <RESREF>_c<cycle>_f<frame>_shade.png   greyscale with alpha: white is the
                                           lightest step of the material
    <RESREF>_c<cycle>_f<frame>_parts.png   the material of each pixel, flat
                                           colours (PARTS)

    # what an artist starts from, made from the game's own frames
    python3 pipeline/pack_painted_creatures.py --template DIR --only CHMB1G11,CHMB1A1
    # the painted folder to pack files; frames not there are the game's, enlarged
    python3 pipeline/pack_painted_creatures.py --art DIR --out DIR [--scale 2|4]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import enlarge  # noqa: E402
import i2c2  # noqa: E402
from ie.bam import decode_bamc, parse_bamc_or_bam  # noqa: E402
from ie.key import GameData  # noqa: E402
from pack_hds_creatures import half, soft_shadow  # noqa: E402
from pack_smooth_creatures import look_palette  # noqa: E402
from sprite_baseline import frame_indices, palette_model  # noqa: E402

S = 4
MARGIN = 2  # in the game's pixels
PARTS = {"metal": (0xC0, 0xC0, 0xC0), "minor cloth": (0x00, 0xA0, 0xFF), "main cloth": (0xE0, 0x00, 0x00), "skin": (0xFF, 0xC0, 0x80),
         "leather": (0xA0, 0x60, 0x20), "armour": (0x00, 0xC0, 0x00), "hair": (0xC0, 0x00, 0xFF)}
COLOURS = np.array(list(PARTS.values()), np.int64)
NAME = re.compile(r"([A-Z0-9]{1,8})_c(\d+)_f(\d+)_shade\.png", re.IGNORECASE)
LAST = enlarge.STEPS - 1


def load_bam(game: GameData, name: str):
    raw = game.load(name + ".BAM").data
    data = decode_bamc(raw) if raw[:4] == b"BAMC" else raw
    bam = parse_bamc_or_bam(raw)
    if palette_model(bam) != "false_color_ranges":
        raise SystemExit(f"{name} has no colour ranges")
    return bam, data


def source_of(bam, data, e: int) -> np.ndarray:
    f = bam.frames[e]
    return np.frombuffer(frame_indices(bam, data, e), np.uint8).reshape(f.height, f.width)


def compose(part: np.ndarray, step: np.ndarray, cover: np.ndarray, shadow: np.ndarray, scale: int) -> bytes:
    """The planes of a 4x image: part 0 to 6, step 0 to 11 (light to dark),
    and what the figure and its shadow cover, 0 to 1."""
    share = np.stack([(part == r) * cover for r in range(enlarge.RANGES)], -1)
    steps = share * step[..., None]
    if scale == 2:
        share, steps, cover, shadow = half(share), half(steps), half(cover), half(shadow)
    order = np.argsort(-share, axis=-1, kind="stable")[..., :2]
    w = np.take_along_axis(share, order, -1)
    s = np.take_along_axis(steps, order, -1) / np.maximum(w, 1e-9)
    base = 4 + enlarge.STEPS * order
    # One material: between two of its steps. Two: between them.
    low = np.minimum(np.floor(s[..., 0]), LAST - 1)
    one = w[..., 1] < 0.1 * w.sum(-1)
    first = np.where(one, base[..., 0] + low, base[..., 0] + np.rint(s[..., 0]))
    second = np.where(one, base[..., 0] + low + 1, base[..., 1] + np.rint(s[..., 1]))
    mix = np.where(one, (s[..., 0] - low) * 15, w[..., 1] / np.maximum(w.sum(-1), 1e-9) * 15)
    # The shadow is what the figure leaves of the pixel.
    shadow = np.minimum(shadow, 1 - cover)
    both = (shadow > 0.03) & (cover > 0.03)
    only = (shadow > 0.03) & ~both
    main = np.where(mix > 7.5, second, first)
    total = np.where(shadow > 0.03, cover + shadow, cover)
    first = np.where(both | only, i2c2.SHADOW, first)
    second = np.where(both, main, np.where(only, i2c2.SHADOW, second))
    mix = np.where(both, cover / np.maximum(total, 1e-9) * 15, np.where(only, 0, mix))
    return i2c2.planes(first.astype(np.uint8), second.astype(np.uint8), np.rint(mix).astype(np.uint8), np.rint(total * 15).astype(np.uint8))


def paint(shade: Image.Image, parts: Image.Image, source: np.ndarray, scale: int) -> bytes:
    la = np.asarray(shade.convert("LA"), np.float64)
    rgb = np.asarray(parts.convert("RGB"), np.int64)
    want = tuple((n + 2 * MARGIN) * S for n in source.shape)
    if la.shape[:2] != want or rgb.shape[:2] != want:
        raise ValueError(f"is {la.shape[1]}x{la.shape[0]} and {rgb.shape[1]}x{rgb.shape[0]}, not {want[1]}x{want[0]}")
    part = ((rgb[..., None, :] - COLOURS) ** 2).sum(-1).argmin(-1)
    return compose(part, (1 - la[..., 0] / 255) * LAST, la[..., 1] / 255, soft_shadow(np.pad(source, MARGIN)), scale)


def template(source: np.ndarray) -> tuple[Image.Image, Image.Image]:
    """The two PNGs of a game's frame, enlarged by rule."""
    first, second, mix = np.frombuffer(enlarge.people(np.pad(source, MARGIN - 1), look_palette(), S), np.uint8).reshape(3, *((n + 2 * MARGIN) * S for n in source.shape))
    share, cover = (mix & 15) / 15.0, (mix >> 4) / 15.0
    shadow = np.where(first == 1, np.where(second == 1, 1.0, 1 - share), np.where(second == 1, share, 0.0))
    main = np.where((share > 0.5) & (second > 1) | (first <= 1), second, first)
    entry = enlarge.TABLE[main]
    part = np.where(main > 3, entry[..., 0], 0)
    same = (first > 3) & (second > 3) & (enlarge.TABLE[first][..., 0] == enlarge.TABLE[second][..., 0])
    step = np.where(same, enlarge.TABLE[first][..., 1] * (1 - share) + enlarge.TABLE[second][..., 1] * share, entry[..., 1])
    grey = np.where(main > 3, (1 - step / LAST) * 255, 0)
    la = np.stack([grey, cover * (1 - shadow) * 255], -1)
    return Image.fromarray(np.rint(la).clip(0, 255).astype(np.uint8), "LA"), Image.fromarray(COLOURS[part].astype(np.uint8), "RGB")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template")
    ap.add_argument("--art")
    ap.add_argument("--out")
    ap.add_argument("--only", default="")
    ap.add_argument("--scale", type=int, choices=(2, 4), default=2)
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    a = ap.parse_args(argv)
    game = GameData(os.path.expanduser(a.game))
    if a.template:
        out = Path(a.template)
        out.mkdir(parents=True, exist_ok=True)
        for name in a.only.upper().split(","):
            bam, data = load_bam(game, name)
            for c in range(bam.cycle_count):
                for k, e in enumerate(bam.cycle_frames(c)):
                    if e is None or bam.frames[e].width * bam.frames[e].height <= 1:
                        continue
                    shade, parts = template(source_of(bam, data, e))
                    shade.save(out / f"{name}_c{c:02d}_f{k:02d}_shade.png")
                    parts.save(out / f"{name}_c{c:02d}_f{k:02d}_parts.png")
        return 0
    if not a.art or not a.out:
        ap.error("--template, or --art and --out")
    found: dict[str, dict[int, Path]] = {}
    for p in sorted(Path(a.art).iterdir()):
        m = NAME.fullmatch(p.name)
        if m:
            found.setdefault(m[1].upper(), {})[(int(m[2]), int(m[3]))] = p
    bad = 0
    Path(a.out).mkdir(parents=True, exist_ok=True)
    for name, art in found.items():
        bam, data = load_bam(game, name)
        painted = {}
        for (c, k), p in art.items():
            e = bam.cycle_frames(c)[k]
            try:
                shade, parts = Image.open(p), Image.open(p.with_name(p.name[:-len("shade.png")] + "parts.png"))
                painted[e] = paint(shade, parts, source_of(bam, data, e), a.scale)
            except (OSError, ValueError) as exc:
                print(f"{p.name}: {exc}")
                bad += 1
        frames, look = [], look_palette()
        for e, f in enumerate(bam.frames):
            image = None
            m = MARGIN if e in painted else 1
            if f.width and f.height:
                planes = painted[e] if e in painted else enlarge.people(source_of(bam, data, e), look, a.scale)
                image = ((f.width + 2 * m) * a.scale, (f.height + 2 * m) * a.scale, (f.center_x + m) * a.scale, (f.center_y + m) * a.scale, planes)
            frames.append((f.width, f.height, f.center_x, f.center_y, image))
        (Path(a.out) / f"{name}.I2C").write_bytes(i2c2.write(0, a.scale, frames))
        print(f"{name}: {len(painted)} painted frames of {bam.frame_count}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
