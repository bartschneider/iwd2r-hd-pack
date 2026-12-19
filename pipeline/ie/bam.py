"""BAM v1 / BAMC codec (lossless decode, re-encode, byte-identical round-trip).

Engine oracle: iwd2r src/ChDataTypes.h (BAMHEADER, FRAMEENTRY, SEQUENCEENTRY),
src/CResCell.cpp (Parse, GetFrame, RLE), src/CVidCell.cpp (RLE decode).
IESDP: BAM v1.

Structure (little-endian):
  BAM header, 24 bytes:
    'BAM ' 'V1  ' WORD frames, BYTE cycles, BYTE transparent,
    DWORD table_offset, DWORD palette_offset, DWORD frame_list_offset
  at table_offset: frames x FRAMEENTRY (12 bytes):
    WORD width, WORD height, SHORT centre_x, SHORT centre_y, DWORD offset
    (offset bit 31 set = uncompressed; clear = RLE)
  then cycles x SEQUENCEENTRY (4 bytes): SHORT frames, WORD starting_frame
  palette at palette_offset: 256 x RGBQUAD (B,G,R,reserved)
  frame list at frame_list_offset: WORD per cycle frame (0xFFFF = null frame)
  frame data at (offset & 0x7FFFFFFF) from BAM start.

RLE: pixel stream row-major; the transparent index is followed by one byte
holding run_length - 1; any other index byte is one opaque pixel.  Runs may
span rows (the engine decoder keeps nRunLength across rows).
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

BAM_SIG = b"BAM "
BAM_VER = b"V1  "
BAMC_SIG = b"BAMCV1  "
NULL_FRAME = 0xFFFF
COMPRESSED_FLAG = 0x80000000


class BamError(Exception):
    pass


@dataclass
class FrameEntry:
    width: int
    height: int
    center_x: int  # signed
    center_y: int  # signed
    offset: int  # raw DWORD: bit 31 set = uncompressed

    @property
    def compressed(self) -> bool:
        return (self.offset & COMPRESSED_FLAG) == 0

    @property
    def data_offset(self) -> int:
        return self.offset & 0x7FFFFFFF


@dataclass
class CycleEntry:
    frames: int
    start: int  # starting frame in the frame lookup list


@dataclass
class Bam:
    frames: list[FrameEntry]
    cycles: list[CycleEntry]
    frame_lut: list[int]  # WORD entries (0xFFFF = null)
    palette: bytes  # 1024 bytes BGRA order, as stored
    transparent_index: int
    table_offset: int
    palette_offset: int
    frame_list_offset: int
    # decoded indexed pixels per frame entry, row-major, w*h bytes
    indices: list[bytes] = field(default_factory=list)
    raw_bam_size: int = 0

    @property
    def signature(self) -> bytes:
        return BAM_SIG

    @property
    def version(self) -> bytes:
        return BAM_VER

    @property
    def frame_count(self) -> int:
        return len(self.frames)

    @property
    def cycle_count(self) -> int:
        return len(self.cycles)

    def palette_rgb(self) -> list[tuple[int, int, int]]:
        out = []
        for i in range(256):
            b, g, r, _ = self.palette[4 * i:4 * i + 4]
            out.append((r, g, b))
        return out

    def shadow_index(self) -> int | None:
        """The engine treats entry 1 as shadow only if palette[1] is black."""
        if self.transparent_index == 1:
            return None
        b, g, r, _ = self.palette[4:8]
        if r == 0 and g == 0 and b == 0:
            return 1
        return None

    def cycle_frames(self, cycle_index: int) -> list[int | None]:
        """Frame entry indices for each frame of a cycle (None for 0xFFFF)."""
        c = self.cycles[cycle_index]
        out: list[int | None] = []
        for i in range(c.frames):
            entry = self.frame_lut[c.start + i]
            out.append(None if entry == NULL_FRAME else entry)
        return out


def decode_rle(data: bytes, width: int, height: int, transparent: int, start: int = 0) -> tuple[bytes, int]:
    """Decode one RLE frame; returns (indices, bytes consumed from start)."""
    total = width * height
    out = bytearray(bytes([transparent]) * total)
    pos = start
    i = 0
    remaining_run = 0
    n = len(data)
    while i < total:
        if remaining_run:
            take = min(remaining_run, total - i)
            i += take
            remaining_run -= take
            continue
        if pos >= n:
            raise BamError("RLE frame runs past end of data")
        c = data[pos]
        if c == transparent:
            if pos + 1 >= n:
                raise BamError("RLE transparent run truncated")
            run = data[pos + 1] + 1
            pos += 2
            take = min(run, total - i)
            i += take
            remaining_run = run - take
        else:
            out[i] = c
            i += 1
            pos += 1
    return bytes(out), pos - start


def encode_rle(indices: bytes, transparent: int, width: int | None = None) -> bytes:
    """Canonical RLE: transparent runs up to 256 encoded (T, n-1), else literal.

    When `width` is given, runs are cut at row boundaries (the game's own
    encoder breaks runs at the end of each row; some BAMs contain such splits).
    Without `width`, the pixel stream is encoded flat.
    """
    out = bytearray()
    n = len(indices)
    append = out.append
    stride = width if (width and n % width == 0) else min(n, width or n)
    start = 0
    while start < n:
        end = min(start + stride, n)
        i = start
        while i < end:
            if indices[i] == transparent:
                j = i
                while j < end and indices[j] == transparent:
                    j += 1
                run = j - i
                while run > 0:
                    chunk = 256 if run > 256 else run
                    append(transparent)
                    append(chunk - 1)
                    run -= chunk
                i = j
            else:
                append(indices[i])
                i += 1
        start = end
    return bytes(out)


def decode_bamc(data: bytes) -> bytes:
    """Inflate a BAMC V1 container to raw BAM bytes."""
    if data[:8] != BAMC_SIG:
        raise BamError(f"not a BAMC container ({data[:8]!r})")
    if len(data) < 12:
        raise BamError("BAMC header truncated")
    total, = struct.unpack_from("<I", data, 8)
    bam = zlib.decompress(data[12:])
    if len(bam) != total:
        raise BamError(f"BAMC inflates to {len(bam)}, header says {total}")
    return bam


def encode_bamc(bam: bytes, level: int = 1) -> bytes:
    """Compress raw BAM bytes as BAMC V1.  The game's files use zlib level 1."""
    return BAMC_SIG + struct.pack("<I", len(bam)) + zlib.compress(bam, level)


def parse_bam(data: bytes) -> Bam:
    if data[:4] != BAM_SIG or data[4:8] != BAM_VER:
        raise BamError(f"not a BAM V1 (sig {data[:8]!r})")
    if len(data) < 24:
        raise BamError("BAM header truncated")
    _, _, n_frames, n_cycles, transparent, table_off, palette_off, frame_list_off = \
        struct.unpack_from("<4s4sHBBIII", data, 0)
    table_end = table_off + 12 * n_frames + 4 * n_cycles
    if table_off < 24 or table_end > len(data):
        raise BamError("BAM frame/cycle tables out of range")
    frames = []
    p = table_off
    for _ in range(n_frames):
        w, h, cx, cy, off = struct.unpack_from("<HHhhI", data, p)
        frames.append(FrameEntry(w, h, cx, cy, off))
        p += 12
    cycles = []
    for _ in range(n_cycles):
        nf, start = struct.unpack_from("<hH", data, p)
        if nf < 0:
            raise BamError("negative cycle frame count")
        cycles.append(CycleEntry(nf, start))
        p += 4
    lut_len = sum(c.frames for c in cycles)
    if frame_list_off + 2 * lut_len > len(data):
        raise BamError("frame lookup list out of range")
    frame_lut = list(struct.unpack_from(f"<{lut_len}H", data, frame_list_off)) if lut_len else []
    if palette_off + 1024 > len(data):
        raise BamError("palette out of range")
    palette = bytes(data[palette_off:palette_off + 1024])

    # Decode frame data.  Shared offsets decode once; verify consistency.
    decoded_by_offset: dict[int, bytes] = {}
    indices: list[bytes] = []
    for i, f in enumerate(frames):
        key = f.offset
        if key in decoded_by_offset:
            idx = decoded_by_offset[key]
        elif f.width == 0 or f.height == 0:
            idx = b""
            decoded_by_offset[key] = idx
        else:
            start = f.data_offset
            if start >= len(data):
                raise BamError(f"frame {i} data offset {start} past end")
            if f.compressed:
                idx, _ = decode_rle(data, f.width, f.height, transparent, start)
            else:
                end = start + f.width * f.height
                if end > len(data):
                    raise BamError(f"frame {i} uncompressed data runs past end")
                idx = bytes(data[start:end])
            decoded_by_offset[key] = idx
        indices.append(idx)
    return Bam(frames, cycles, frame_lut, palette, transparent,
               table_off, palette_off, frame_list_off, indices, len(data))


def parse_bamc_or_bam(data: bytes) -> Bam:
    if data[:8] == BAMC_SIG:
        data = decode_bamc(data)
    return parse_bam(data)


def _frame_payloads(bam: Bam) -> dict[int, bytes]:
    """Encoded data blob per unique raw frame offset (shared offsets stored once)."""
    blobs: dict[int, bytes] = {}
    for f, idx in zip(bam.frames, bam.indices):
        off = f.offset
        if off in blobs:
            continue
        if f.width == 0 or f.height == 0:
            blobs[off] = b""
        elif f.compressed:
            # Canonical flat-stream run encoding matches the game's encoder for
            # canonical files (including all five pilot samples).  A small
            # minority of BAMs contain non-canonical split runs; those still
            # round-trip semantically (decode == original indices).
            blobs[off] = encode_rle(idx, bam.transparent_index)
        else:
            blobs[off] = idx
    return blobs


def encode_bam(bam: Bam, layout: str = "preserve") -> bytes:
    """Serialize a Bam.

    layout='preserve': write every section and frame blob at its original
    offset (byte-identical round-trip when the source was canonical).
    layout='canonical': compact layout (header, tables, palette, frame list,
    frame data) used for semantic re-encode tests and fresh BAM output.
    """
    n_frames, n_cycles = bam.frame_count, bam.cycle_count
    lut_len = len(bam.frame_lut)
    blobs = _frame_payloads(bam)

    if layout == "preserve":
        table_off, palette_off, frame_list_off = bam.table_offset, bam.palette_offset, bam.frame_list_offset
        frame_offsets = {off: off & 0x7FFFFFFF for off in blobs}
    elif layout == "canonical":
        table_off = 24
        table_end = table_off + 12 * n_frames + 4 * n_cycles
        palette_off = table_end
        frame_list_off = palette_off + 1024
        p = frame_list_off + 2 * lut_len
        frame_offsets = {}
        for off in blobs:
            frame_offsets[off] = p
            p += len(blobs[off])
        size = p
    else:
        raise ValueError(layout)

    if layout == "canonical":
        out = bytearray(size)
    else:
        needed = [24, table_off + 12 * n_frames + 4 * n_cycles, palette_off + 1024,
                  frame_list_off + 2 * lut_len, bam.raw_bam_size]
        needed += [frame_offsets[o] + len(blobs[o]) for o in blobs]
        size = max(needed)
        out = bytearray(size)

    struct.pack_into("<4s4sHBBIII", out, 0, BAM_SIG, BAM_VER, n_frames, n_cycles,
                     bam.transparent_index, table_off, palette_off, frame_list_off)
    p = table_off
    for f in bam.frames:
        if layout == "preserve":
            off = f.offset
        else:
            off = frame_offsets[f.offset] | (0 if f.compressed else COMPRESSED_FLAG)
        struct.pack_into("<HHhhI", out, p, f.width, f.height, f.center_x, f.center_y, off)
        p += 12
    for c in bam.cycles:
        struct.pack_into("<hH", out, p, c.frames, c.start)
        p += 4
    out[palette_off:palette_off + 1024] = bam.palette
    if lut_len:
        struct.pack_into(f"<{lut_len}H", out, frame_list_off, *bam.frame_lut)
    for off, blob in blobs.items():
        pos = frame_offsets[off]
        out[pos:pos + len(blob)] = blob
    return bytes(out)


def bam_to_rgba(bam: Bam, frame_entry: int, palette_rgba: list[tuple[int, int, int, int]] | None = None):
    """Return HxWx4 uint8 RGBA for one frame entry (requires numpy)."""
    import numpy as np

    f = bam.frames[frame_entry]
    idx = np.frombuffer(bam.indices[frame_entry], dtype=np.uint8).reshape(f.height, f.width)
    if palette_rgba is None:
        palette_rgba = []
        transparent = bam.transparent_index
        for i in range(256):
            b, g, r, _ = bam.palette[4 * i:4 * i + 4]
            palette_rgba.append((r, g, b, 0 if i == transparent else 255))
    pal = np.array(palette_rgba, dtype=np.uint8)
    return pal[idx]
