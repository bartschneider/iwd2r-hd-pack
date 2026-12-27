#!/usr/bin/env python3
"""Creature files (.I2C, "I2C2") from PST:EE Forever's upscaled .HDS sprites.

The art is by the author of PST:EE Forever (https://github.com/b5635/pst-ee-forever-assets,
folder stash/pst-encounters-hd-sprites), offered to this pack in issue #30;
credit goes with every release that has it.

For each .HDS file whose frames the game's BAM of the same name has too (sizes
and centres, looked up slot by slot of the cycles, so that a file that leaves
out held frames still fits): the 4x RGBA frame becomes mixes of the BAM's own
palette colours with soft edges (i2c2.py), and the shadow, which .HDS does not
have, comes from the BAM, enlarged with a soft edge.

    python3 pipeline/pack_hds_creatures.py --hds DIR --out DIR [--scale 2|4] [--game GAME] [--jobs 8]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import struct
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import enlarge  # noqa: E402
import i2c2  # noqa: E402
from ie.bam import decode_bamc, parse_bamc_or_bam  # noqa: E402
from ie.key import GameData  # noqa: E402
from sprite_baseline import frame_indices  # noqa: E402

S = 4
MAX_STREAM = 1 << 28
# So many frames of a file may be missing in the .HDS.
MAX_ODD = 4


class Hds:
    """An .HDS file; the format is described in pst_ee_forever.py."""

    def __init__(self, raw: bytes):
        self.raw = raw
        (sig, _version, scale, self.margin, n, cycles, o_frames, o_cycles, o_lookup, lookup, _crc) = struct.unpack_from("<4sHBBHHIIIII", raw)
        if sig != b"HDS1" or scale != S or self.margin > 8:
            raise ValueError("not a 4x HDS1 file")
        self.frames = [struct.unpack_from("<HHhhII", raw, o_frames + 16 * i) for i in range(n)]
        self.cycles = [struct.unpack_from("<HH", raw, o_cycles + 4 * i) for i in range(cycles)]
        self.lookup = struct.unpack_from(f"<{lookup}H", raw, o_lookup)

    def image(self, i: int) -> np.ndarray:
        """The 4x RGBA frame with its margin."""
        w, h, _cx, _cy, off, size = self.frames[i]
        w, h = (w + 2 * self.margin) * S, (h + 2 * self.margin) * S
        if size == 0:
            return np.zeros((h, w, 4), np.uint8)
        blob = self.raw[off:off + size]
        if blob[:4] == b"\x28\xb5\x2f\xfd":
            import zstandard
            blob = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(blob)).read(MAX_STREAM)
        else:
            blob = zlib.decompressobj().decompress(blob, MAX_STREAM)
        n = (w + 3) // 4 * ((h + 3) // 4) * 16
        if len(blob) < n:
            raise ValueError(f"frame {i} is cut short")
        dds = struct.pack("<4sIIIIIII44sII4sIIIIIIIIII", b"DDS ", 124, 0x81007, h, w, n, 0, 1, b"", 32, 4, b"DXT5", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0)
        return np.asarray(Image.open(io.BytesIO(dds + blob[:n])).convert("RGBA"))


def match(bam, hds: Hds) -> tuple[dict[int, int], int]:
    """BAM frame entry -> .HDS frame, and how many used entries have none."""
    def same(e: int, i: int) -> bool:
        f = bam.frames[e]
        return (f.width, f.height, f.center_x, f.center_y) == hds.frames[i][:4]

    out: dict[int, int] = {}
    if len(hds.frames) == bam.frame_count and all(same(e, e) for e in range(bam.frame_count)):
        return {e: e for e in range(bam.frame_count)}, 0
    used = set()
    for c in range(bam.cycle_count):
        theirs = []
        if c < len(hds.cycles):
            n, start = hds.cycles[c]
            theirs = [i for i in hds.lookup[start:start + n] if i < len(hds.frames)]
        for k, e in enumerate(bam.cycle_frames(c)):
            if e is None or e >= bam.frame_count:
                continue
            used.add(e)
            if e in out:
                continue
            if k < len(theirs) and same(e, theirs[k]):
                out[e] = theirs[k]
            else:  # a held frame: the nearest slot with the same shape
                near = [i for i in sorted(theirs, key=lambda i: abs(theirs.index(i) - k)) if same(e, i)]
                if near:
                    out[e] = near[0]
    return out, len([e for e in used if e not in out and bam.frames[e].width * bam.frames[e].height > 1])


def soft_shadow(source: np.ndarray) -> np.ndarray:
    """The shadow of 1x palette indices at 4x: 0 to 1 with a soft edge half a
    game pixel wide. It goes on under the figure, whose edge is not where the
    original's was."""
    mask = source == i2c2.SHADOW
    mask = mask | ndimage.binary_dilation(mask, iterations=2) & (source > i2c2.SHADOW)
    big = ndimage.zoom(mask.astype(np.float32), S, order=1, mode="nearest", grid_mode=True)
    big = ndimage.gaussian_filter(big, S * 0.45)
    return np.clip((big - 0.5) * 1.6 + 0.5, 0, 1)


def clean_edge(rgba: np.ndarray, depth: int = 2) -> np.ndarray:
    """The colours, with the outermost pixels' taken from just inside: the
    upscaler left a light fringe there, which glitters over dark ground."""
    core = ndimage.binary_erosion(rgba[..., 3] > 250, iterations=depth, border_value=0)
    if not core.any():
        return rgba[..., :3]
    away, (y, x) = ndimage.distance_transform_edt(~core, return_indices=True)
    # A thin part with no inside of its own (a claw, a string) keeps its colours.
    near = away <= depth * 2 + 2
    return np.where(near[..., None], rgba[y, x, :3], rgba[..., :3])


def near_source(rgb: np.ndarray, source: np.ndarray, palette: np.ndarray, margin: int = 12) -> np.ndarray:
    """The colours, kept within a margin of what the original has in the 3 x 3
    pixels there. What the upscaler makes up goes: cracks on smooth skin that
    change from frame to frame, and specks of its light matte in small holes.
    Edges and folds the original has stay sharp."""
    body = (source > i2c2.SHADOW)[..., None]
    own = palette[source].astype(np.float32)
    size = (3, 3, 1)
    high = ndimage.maximum_filter(np.where(body, own, -1000), size) + margin
    low = ndimage.minimum_filter(np.where(body, own, 1000), size) - margin
    known = high > 0
    high, low = np.where(known, high, 255), np.where(known, low, 0)
    grow = np.ones((S, S, 1), np.float32)
    return np.clip(rgb, np.kron(low, grow), np.kron(high, grow))


def half(a: np.ndarray) -> np.ndarray:
    """The means of 2 x 2 pixels."""
    return a.reshape(a.shape[0] // 2, 2, a.shape[1] // 2, 2, *a.shape[2:]).mean((1, 3))


def convert(rgba: np.ndarray, source: np.ndarray, pairs: i2c2.Pairs, margin: int, scale: int) -> bytes:
    """The planes of one frame."""
    alpha = rgba[..., 3].astype(np.float32) / 255
    rgb = near_source(clean_edge(rgba), np.pad(source, margin), pairs.pal)
    shadow = soft_shadow(np.pad(source, margin))
    # DXT5 leaves a haze of nearly nothing around the figure.
    cover = np.clip((alpha - 0.06) / 0.88, 0, 1)
    if scale == 2:
        weight = cover[..., None] + 1e-4
        rgb = half(rgb * weight) / half(weight)
        cover, shadow = half(cover), half(shadow)
    # The figure lies over its shadow: the shadow is what the figure leaves.
    return i2c2.over_shadow(pairs, np.rint(rgb).astype(np.uint8), cover, np.minimum(shadow, 1 - cover))


_GAME: GameData | None = None


def _init(game: str) -> None:
    global _GAME
    _GAME = GameData(game)


def work(task: tuple[str, str, int]) -> dict:
    path, out, s = task
    name = Path(path).stem.upper()
    row = {"name": name}
    try:
        raw = _GAME.load(name + ".BAM").data
    except Exception:
        return row | {"skipped": "the game has no such BAM"}
    try:
        data = decode_bamc(raw) if raw[:4] == b"BAMC" else raw
        bam = parse_bamc_or_bam(raw)
        hds = Hds(Path(path).read_bytes())
        found, missing = match(bam, hds)
        sibling = {"SC": "SD", "SD": "SC", "SCE": "SDE", "SDE": "SCE"}.get(name[4:])
        if missing > MAX_ODD and sibling and Path(path).with_name(name[:4] + sibling + ".HDS").exists():
            # The umber hulk's two are stored under each other's name.
            hds = Hds(Path(path).with_name(name[:4] + sibling + ".HDS").read_bytes())
            found, missing = match(bam, hds)
            row["from"] = name[:4] + sibling
        row |= {"frames": bam.frame_count, "theirs": len(hds.frames), "matched": len(found), "missing": missing}
        if missing > MAX_ODD:
            return row | {"skipped": f"{missing} frames without a match"}
        pairs = i2c2.Pairs(np.array(bam.palette_rgb(), np.uint8))
        frames = []
        for e, f in enumerate(bam.frames):
            image = None
            w, h = f.width, f.height
            if e in found and w * h > 1:
                m = hds.margin
                source = np.frombuffer(frame_indices(bam, data, e), np.uint8).reshape(h, w)
                planes = convert(hds.image(found[e]), source, pairs, m, s)
                image = ((w + 2 * m) * s, (h + 2 * m) * s, (f.center_x + m) * s, (f.center_y + m) * s, planes)
            elif w * h > 1:  # one they do not have: the game's own, enlarged
                source = np.frombuffer(frame_indices(bam, data, e), np.uint8).reshape(h, w)
                image = ((w + 2) * s, (h + 2) * s, (f.center_x + 1) * s, (f.center_y + 1) * s, enlarge.monster(source, pairs, s))
            elif w * h > 0:  # blank
                image = (w * s, h * s, f.center_x * s, f.center_y * s, bytes(3 * w * h * s * s))
            frames.append((w, h, f.center_x, f.center_y, image))
        blob = i2c2.write(bam.transparent_index, s, frames)
        tmp = Path(out) / f"{name}.tmp{os.getpid()}"
        tmp.write_bytes(blob)
        os.replace(tmp, Path(out) / f"{name}.I2C")
        return row | {"bytes": len(blob)}
    except Exception as exc:
        return row | {"skipped": repr(exc)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hds", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--scale", type=int, choices=(2, 4), default=2)
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args(argv)
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    tasks = [(str(p), str(out), a.scale) for p in sorted(Path(a.hds).expanduser().glob("*.HDS"))]
    rows = []
    with ProcessPoolExecutor(max(1, a.jobs), initializer=_init, initargs=(os.path.expanduser(a.game),)) as pool:
        for row in pool.map(work, tasks):
            rows.append(row)
            print(json.dumps(row), flush=True)
    done = [r for r in rows if "bytes" in r]
    print(f"{len(done)} files, {sum(r['bytes'] for r in done) / 1e6:.0f} MB; {len(rows) - len(done)} skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
