"""Real-ESRGAN general x4 (RealESRGAN_x4plus) RRDBNet runner with explicit tiling.

Architecture follows BasicSR/Real-ESRGAN RRDBNet (BSD-3-Clause,
https://github.com/xinntao/Real-ESRGAN).  Only the network definition needed
for inference is included here; training/loss code is not used.

Weights: RealESRGAN_x4plus.pth from the official release
(https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth).
Code is BSD-3-Clause; upstream does not publish an equally explicit separate
grant for the pretrained weights, so record weight SHA-256 and treat weight
redistribution as pending (research §5.5).

Deterministic feed-forward model: no seed, RGB only, no face enhancement.
Tiling: core tiles of `tile` px with `overlap` px of context per side; the
margin is discarded and never blended.  Tiles are padded to a multiple of
`pad_multiple` with reflection so MPS kernels see aligned sizes.
"""

from __future__ import annotations

import threading
import time

import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
except Exception as exc:  # pragma: no cover - optional dependency
    torch = None
    nn = None
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None

WEIGHT_URL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth"


if nn is not None:
    class ResidualDenseBlock(nn.Module):
        def __init__(self, num_feat=64, num_grow_ch=32):
            super().__init__()
            self.conv1 = nn.Conv2d(num_feat, num_grow_ch, 3, 1, 1)
            self.conv2 = nn.Conv2d(num_feat + num_grow_ch, num_grow_ch, 3, 1, 1)
            self.conv3 = nn.Conv2d(num_feat + 2 * num_grow_ch, num_grow_ch, 3, 1, 1)
            self.conv4 = nn.Conv2d(num_feat + 3 * num_grow_ch, num_grow_ch, 3, 1, 1)
            self.conv5 = nn.Conv2d(num_feat + 4 * num_grow_ch, num_feat, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

        def forward(self, x):
            x1 = self.lrelu(self.conv1(x))
            x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
            x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
            x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
            x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
            return x5 * 0.2 + x

    class RRDB(nn.Module):
        def __init__(self, num_feat, num_grow_ch=32):
            super().__init__()
            self.rdb1 = ResidualDenseBlock(num_feat, num_grow_ch)
            self.rdb2 = ResidualDenseBlock(num_feat, num_grow_ch)
            self.rdb3 = ResidualDenseBlock(num_feat, num_grow_ch)

        def forward(self, x):
            out = self.rdb3(self.rdb2(self.rdb1(x)))
            return out * 0.2 + x

    class RRDBNet(nn.Module):
        def __init__(self, num_in_ch=3, num_out_ch=3, num_feat=64,
                     num_block=23, num_grow_ch=32):
            super().__init__()
            self.conv_first = nn.Conv2d(num_in_ch, num_feat, 3, 1, 1)
            self.body = nn.Sequential(*[RRDB(num_feat, num_grow_ch)
                                        for _ in range(num_block)])
            self.conv_body = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_up1 = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_up2 = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_hr = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_last = nn.Conv2d(num_feat, num_out_ch, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

        def forward(self, x):
            feat = self.conv_first(x)
            feat = feat + self.conv_body(self.body(feat))
            feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
            feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
            return self.conv_last(self.lrelu(self.conv_hr(feat)))


def load_model(weights_path: str, device: str = "mps"):
    if torch is None:
        raise RuntimeError(f"torch unavailable: {_IMPORT_ERROR}")
    sd = torch.load(weights_path, map_location="cpu", weights_only=False)
    if isinstance(sd, dict) and "params_ema" in sd:
        sd = sd["params_ema"]
    elif isinstance(sd, dict) and "params" in sd:
        sd = sd["params"]
    model = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64, num_block=23,
                    num_grow_ch=32)
    model.load_state_dict(sd, strict=True)
    model.eval()
    model.to(device)
    for p in model.parameters():
        p.requires_grad_(False)
    return model


def _infer_tile(model, tile_rgb_u8: np.ndarray, device: str, pad_multiple: int):
    x = torch.from_numpy(tile_rgb_u8.astype(np.float32) / 255.0)
    x = x.permute(2, 0, 1).unsqueeze(0).to(device)
    h, w = tile_rgb_u8.shape[:2]
    ph = (-h) % pad_multiple
    pw = (-w) % pad_multiple
    if ph or pw:
        # replicate (edge extension) works for any input size, including
        # tiny sprites where reflect padding would exceed the dimension.
        x = F.pad(x, (0, pw, 0, ph), mode="replicate")
    with torch.no_grad():
        y = model(x)
    y = y[:, :, : 4 * h, : 4 * w]
    y = y.clamp_(0, 1)[0].permute(1, 2, 0).mul_(255.0).round_().to(torch.uint8)
    return y.cpu().numpy()


class PeakMemorySampler:
    """Sample MPS driver allocation in a background thread to estimate peak."""

    def __init__(self, device: str, interval: float = 0.02):
        self.device = device
        self.interval = interval
        self.peak_driver = 0
        self.peak_allocated = 0
        self._stop = threading.Event()
        self._thread = None

    def __enter__(self):
        if torch is not None and self.device.startswith("mps"):
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            try:
                self.peak_driver = max(self.peak_driver, int(torch.mps.driver_allocated_memory()))
                self.peak_allocated = max(self.peak_allocated, int(torch.mps.current_allocated_memory()))
            except Exception:
                pass
            time.sleep(self.interval)

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        if torch is not None and self.device.startswith("mps"):
            try:
                self.peak_driver = max(self.peak_driver, int(torch.mps.driver_allocated_memory()))
            except Exception:
                pass


def upscale_rgb_tiled(model, rgb_u8: np.ndarray, tile: int = 256,
                      overlap: int = 16, device: str = "mps",
                      pad_multiple: int = 16) -> tuple[np.ndarray, dict]:
    """Upscale HxWx3 uint8 RGB image 4x with explicit overlapping tiles.

    Tiles of core size `tile` get `overlap` px of context on each side,
    clamped to the image.  The context margin is discarded after inference.
    Returns (H*4 x W*4 x 3 uint8, info dict).
    """
    if torch is None:
        raise RuntimeError(f"torch unavailable: {_IMPORT_ERROR}")
    if device.startswith("mps"):
        torch.mps.synchronize()
    H, W = rgb_u8.shape[:2]
    scale = 4
    out = np.empty((H * scale, W * scale, 3), dtype=np.uint8)
    xs = list(range(0, W, tile))
    ys = list(range(0, H, tile))
    tile_rects = []
    t0 = time.time()
    for y0 in ys:
        y1 = min(y0 + tile, H)
        ey0 = max(0, y0 - overlap)
        ey1 = min(H, y1 + overlap)
        for x0 in xs:
            x1 = min(x0 + tile, W)
            ex0 = max(0, x0 - overlap)
            ex1 = min(W, x1 + overlap)
            crop = rgb_u8[ey0:ey1, ex0:ex1]
            res = _infer_tile(model, crop, device, pad_multiple)
            my0 = (y0 - ey0) * scale
            mx0 = (x0 - ex0) * scale
            my1 = my0 + (y1 - y0) * scale
            mx1 = mx0 + (x1 - x0) * scale
            out[y0 * scale:y1 * scale, x0 * scale:x1 * scale] = \
                res[my0:my1, mx0:mx1]
            tile_rects.append({"core": [x0, y0, x1, y1],
                               "context": [ex0, ey0, ex1, ey1]})
    if device.startswith("mps"):
        torch.mps.synchronize()
    elapsed = time.time() - t0
    return out, {"tile": tile, "overlap": overlap, "pad_multiple": pad_multiple,
                 "tiles": len(tile_rects), "tile_rects": tile_rects,
                 "elapsed_s": round(elapsed, 4)}
