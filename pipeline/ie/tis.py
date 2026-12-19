"""TIS V1 tileset and WED V1.3 area-layout decoder + whole-area assembler.

Engine oracle: src/CResTile.cpp (each fixed tile = 1024-byte BGRA palette +
4096 indices for a 64x64 tile), src/CResWED.cpp (WED V1.3 header and layer
headers), src/CInfinity.cpp (2540-2640: base layer render; layer 0 base tile
= tileList[startingTile + (time/animSpeed) % numTiles], secondary tile
override when wFlags has STATE_SECONDARY_TILE and nSecondary != -1).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

TILE_SIZE = 64
TILE_BYTES = 5120


class IEError2(Exception):
    pass


def decode_tis_tiles(raw: bytes, offset: int, count: int, size: int = TILE_BYTES):
    """Return numpy array (count, 64, 64, 4) RGBA uint8 for a tileset."""
    import numpy as np

    if size != TILE_BYTES:
        raise IEError2(f"unexpected TIS tile size {size}")
    if offset + count * TILE_BYTES > len(raw):
        raise IEError2("TIS data runs past archive end")
    out = np.empty((count, TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
    for t in range(count):
        base = offset + t * TILE_BYTES
        pal = np.frombuffer(raw, dtype=np.uint8, count=1024, offset=base).reshape(256, 4)
        idx = np.frombuffer(raw, dtype=np.uint8, count=4096, offset=base + 1024).reshape(TILE_SIZE, TILE_SIZE)
        tile = np.empty((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
        tile[:, :, 0] = pal[idx, 2]  # RGBQUAD is B,G,R,reserved
        tile[:, :, 1] = pal[idx, 1]
        tile[:, :, 2] = pal[idx, 0]
        tile[:, :, 3] = 255
        out[t] = tile
    return out


@dataclass
class WedTile:
    starting_tile: int
    num_tiles: int
    secondary: int
    flags: int
    anim_speed: int
    wflags: int


@dataclass
class WedLayer:
    tiles_across: int
    tiles_down: int
    tileset: str
    num_unique: int
    flags: int
    tile_data: list[WedTile]
    tile_list: list[int]


@dataclass
class Wed:
    header: dict
    layers: list[WedLayer]


def parse_wed(data: bytes) -> Wed:
    if data[:4] != b"WED " or data[4:8] != b"V1.3":
        raise IEError2(f"not WED V1.3 ({data[:8]!r})")
    (n_layers, n_tiled_objects, off_layers, off_poly, off_tiled_objects,
     off_object_list) = struct.unpack_from("<6I", data, 8)
    vis, rain, fog, snow = struct.unpack_from("<4H", data, 32)
    dw_flags, = struct.unpack_from("<I", data, 40)
    header = dict(layers=n_layers, tiled_objects=n_tiled_objects,
                  offset_layers=off_layers, offset_poly=off_poly,
                  offset_tiled_objects=off_tiled_objects,
                  offset_object_list=off_object_list, visibility_range=vis,
                  rain=rain, fog=fog, snow=snow, flags=dw_flags)
    layers = []
    for li in range(n_layers):
        p = off_layers + 24 * li
        across, down = struct.unpack_from("<HH", data, p)
        raw_ts = data[p + 4:p + 12].split(b"\0", 1)[0]
        tileset = raw_ts.decode("latin-1").upper()
        num_unique, flags = struct.unpack_from("<HH", data, p + 12)
        off_tile_data, off_tile_list = struct.unpack_from("<II", data, p + 16)
        n_cells = across * down
        tiles = []
        for i in range(n_cells):
            st, nt, sec, bflags, speed, wflags = struct.unpack_from("<HHHBBH", data, off_tile_data + 10 * i)
            tiles.append(WedTile(st, nt, sec, bflags, speed, wflags))
        tile_list = []
        # tile list runs as far as needed by tiles; bounded by layer count/unique
        max_needed = max((t.starting_tile + t.num_tiles for t in tiles), default=0)
        max_needed = max(max_needed, max((t.secondary + 1 for t in tiles if t.secondary != 0xFFFF), default=0))
        for i in range(max_needed):
            tile_list.append(struct.unpack_from("<H", data, off_tile_list + 2 * i)[0])
        layers.append(WedLayer(across, down, tileset, num_unique, flags, tiles, tile_list))
    return Wed(header, layers)


def assemble_area(wed: Wed, tiles_by_layer: dict[int, "object"], layer: int = 0, frame_time: int = 0):
    """Compose the base layer into an RGB uint8 array (H, W, 3).

    `tiles_by_layer` maps layer index to numpy (n, 64, 64, 4) RGBA from
    decode_tis_tiles.  Animation cell picks the first frame (frame_time=0)
    by default; pass frame_time > 0 to sample another frame.
    """
    import numpy as np

    lay = wed.layers[layer]
    tiles = tiles_by_layer[layer]
    W = lay.tiles_across * TILE_SIZE
    H = lay.tiles_down * TILE_SIZE
    area = np.zeros((H, W, 3), dtype=np.uint8)
    for ty in range(lay.tiles_down):
        for tx in range(lay.tiles_across):
            td = lay.tile_data[ty * lay.tiles_across + tx]
            speed = td.anim_speed or 1
            if (td.wflags & 0x0002) and td.secondary != 0xFFFF:  # STATE_SECONDARY_TILE
                tile_index = td.secondary
            else:
                tile_index = lay.tile_list[td.starting_tile + (frame_time // speed) % td.num_tiles]
            if tile_index < len(tiles):
                area[ty * TILE_SIZE:(ty + 1) * TILE_SIZE, tx * TILE_SIZE:(tx + 1) * TILE_SIZE] = tiles[tile_index][:, :, :3]
    return area
