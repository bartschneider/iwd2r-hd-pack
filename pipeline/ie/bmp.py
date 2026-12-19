"""BMP decoder (uncompressed 4/8/24-bit) for IWD2 portraits.

Engine oracle: src/CResBitmap.cpp (Parse, 4/8/24-bit, biCompression == 0);
24-bit images are BGR rows bottom-up, padded to 4 bytes.  24-bit keyed
rendering treats pure green as a colour key (CVidBitmap.cpp); portraits are
opaque painted images and usually have no keyed pixels, which the extractor
records rather than masking.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass


class BmpError(Exception):
    pass


@dataclass
class BmpImage:
    width: int
    height: int
    bit_count: int
    pixels: "object"  # numpy uint8 array HxWx4 RGBA (top-down)
    palette: list[tuple[int, int, int, int]] | None
    green_keyed_pixels: int


def decode_bmp(data: bytes):
    import numpy as np

    if data[:2] != b"BM":
        raise BmpError("not a BMP")
    if len(data) < 14 + 40:
        raise BmpError("BMP header truncated")
    off_bits, = struct.unpack_from("<I", data, 10)
    info_size, width, height, planes, bpp, compression = struct.unpack_from("<IiiHHI", data, 14)
    if compression != 0:
        raise BmpError(f"compressed BMP not supported (compression={compression})")
    if bpp not in (4, 8, 24):
        raise BmpError(f"unsupported BMP depth {bpp}")
    top_down = height < 0
    height = abs(height)
    if info_size < 40:
        raise BmpError("unsupported BMP info header")
    palette = None
    if bpp in (4, 8):
        n_colors = 1 << bpp
        pal_off = 14 + info_size
        palette = []
        for i in range(n_colors):
            b, g, r, _ = data[pal_off + 4 * i:pal_off + 4 * i + 4]
            palette.append((r, g, b, 255))
        pal_arr = np.array(palette, dtype=np.uint8)
    stride = ((width * bpp + 31) // 32) * 4
    if off_bits + stride * height > len(data):
        raise BmpError("BMP pixel data runs past end of file")
    rows = []
    for y in range(height):
        src_y = y if top_down else height - 1 - y
        row = data[off_bits + src_y * stride:off_bits + src_y * stride + stride]
        if bpp == 24:
            arr = np.frombuffer(row, dtype=np.uint8, count=width * 3).reshape(width, 3)
            rgba = np.empty((width, 4), dtype=np.uint8)
            rgba[:, 0] = arr[:, 2]
            rgba[:, 1] = arr[:, 1]
            rgba[:, 2] = arr[:, 0]
            rgba[:, 3] = 255
        elif bpp == 8:
            idx = np.frombuffer(row, dtype=np.uint8, count=width)
            rgba = pal_arr[idx]
        else:
            packed = np.frombuffer(row, dtype=np.uint8, count=(width + 1) // 2)
            hi = packed >> 4
            lo = packed & 0x0F
            idx = np.empty(len(packed) * 2, dtype=np.uint8)
            idx[0::2] = hi
            idx[1::2] = lo
            rgba = pal_arr[idx[:width]]
        rows.append(rgba)
    pixels = np.stack(rows, axis=0)
    # Pure green key check for 24-bit (CVidBitmap keyed rendering).
    green = int(np.sum((pixels[:, :, 0] == 0) & (pixels[:, :, 1] == 255) & (pixels[:, :, 2] == 0))) if bpp == 24 else 0
    return BmpImage(width, height, bpp, pixels, palette, green)
