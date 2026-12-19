"""Deterministic control scalers and RGBA helpers for the pilot.

Nearest is implemented directly (exact integer block replication).
xBRZ and Scale2x are GPL-licensed third-party tools; this MIT pipeline invokes
them as external processes (never links or copies their code):
  * xBRZ: ~/hd-exp/tools/xbrz_raw/xbrzraw (built from T1T4N/xBRZ-cli,
    GPL-3.0, https://github.com/T1T4N/xBRZ-cli).
  * Scale2x: /opt/homebrew/bin/scalex (brew `scale2x` 4.0, GPL-2.0,
    https://www.scale2x.it).
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import tempfile

import numpy as np

DEFAULT_XBRZ_BIN = os.path.expanduser("~/hd-exp/tools/xbrz_raw/xbrzraw")
DEFAULT_SCALEX_BIN = "/opt/homebrew/bin/scalex"


def nearest_upscale(arr: np.ndarray, factor: int) -> np.ndarray:
    return np.repeat(np.repeat(arr, factor, axis=0), factor, axis=1)


def box_downsample(arr: np.ndarray, factor: int) -> np.ndarray:
    """Alpha-aware integer BOX downsample (premultiplied RGB, mean, unpremultiply)."""
    if arr.ndim == 2:
        a = arr.astype(np.float64)
        h, w = a.shape
        h2, w2 = h // factor, w // factor
        return a[:h2 * factor, :w2 * factor].reshape(h2, factor, w2, factor).mean(axis=(1, 3)).round().astype(np.uint8)
    h, w, c = arr.shape
    h2, w2 = h // factor, w // factor
    crop = arr[:h2 * factor, :w2 * factor].astype(np.float64)
    if c == 4:
        alpha = crop[..., 3:4] / 255.0
        prem = crop[..., :3] * alpha
        mp = prem.reshape(h2, factor, w2, factor, 3).mean(axis=(1, 3))
        ma = alpha.reshape(h2, factor, w2, factor, 1).mean(axis=(1, 3))
        rgb = np.where(ma > 1e-12, mp / np.maximum(ma, 1e-12), 0.0)
        out = np.empty((h2, w2, 4), dtype=np.uint8)
        out[..., :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
        out[..., 3] = np.clip(np.round(ma[..., 0] * 255.0), 0, 255).astype(np.uint8)
        return out
    return np.clip(np.round(crop.reshape(h2, factor, w2, factor, c).mean(axis=(1, 3))), 0, 255).astype(np.uint8)


def flatten_on(rgba: np.ndarray, bg=(128, 128, 128)) -> np.ndarray:
    """Composite RGBA uint8 onto a solid background -> RGB uint8."""
    a = rgba[..., 3:4].astype(np.float64) / 255.0
    rgb = rgba[..., :3].astype(np.float64) * a + np.array(bg, dtype=np.float64) * (1 - a)
    return np.clip(np.round(rgb), 0, 255).astype(np.uint8)


def xbrz_upscale(rgba: np.ndarray, factor: int = 4, binary: str = DEFAULT_XBRZ_BIN) -> np.ndarray:
    if not os.path.exists(binary):
        raise FileNotFoundError(f"xbrzraw not found at {binary}")
    h, w = rgba.shape[:2]
    payload = struct.pack("<ii", w, h) + np.ascontiguousarray(rgba, dtype=np.uint8).tobytes()
    proc = subprocess.run([binary, str(factor)], input=payload, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"xbrzraw failed: {proc.stderr.decode('utf-8', 'replace')}")
    ow, oh = struct.unpack("<ii", proc.stdout[:8])
    if (ow, oh) != (w * factor, h * factor):
        raise RuntimeError(f"xbrzraw returned {ow}x{oh}, expected {w * factor}x{h * factor}")
    return np.frombuffer(proc.stdout[8:], dtype=np.uint8).reshape(oh, ow, 4).copy()


def scale2x_upscale(rgba: np.ndarray, factor: int = 4, binary: str = DEFAULT_SCALEX_BIN) -> np.ndarray:
    if not os.path.exists(binary):
        raise FileNotFoundError(f"scalex not found at {binary}")
    from PIL import Image

    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in.png")
        dst = os.path.join(td, "out.png")
        Image.fromarray(rgba, "RGBA").save(src)
        proc = subprocess.run([binary, "-k", str(factor), src, dst],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"scalex failed: {proc.stderr}")
        out = np.array(Image.open(dst).convert("RGBA"))
    h, w = rgba.shape[:2]
    if out.shape[:2] != (h * factor, w * factor):
        raise RuntimeError(f"scalex returned {out.shape[1]}x{out.shape[0]}")
    return out


def tool_version(binary: str) -> str | None:
    try:
        proc = subprocess.run([binary, "--help"], capture_output=True, text=True, timeout=10)
        first = (proc.stdout or proc.stderr).splitlines()[:2]
        return " | ".join(s.strip() for s in first if s.strip()) or None
    except Exception:
        return None
