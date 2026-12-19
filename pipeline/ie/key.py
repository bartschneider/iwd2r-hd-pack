"""KEY V1 + BIFF V1 / BIFC V1.0 reader with Override precedence.

Layouts (IESDP; engine: CResFile.cpp, CDimm.cpp):
  KEY header 24 bytes: 'KEY V1  ', nBif, nRes, offBif, offRes.
  Bif entry 12 bytes: size, nameOff, nameLen, locationFlags.
  Resource entry 14 bytes: RESREF[8], WORD type, DWORD locator.
    locator bits 20-31 = BIF index
    locator bits 14-19 = fixed-resource (tileset) index, 1-based; 0 = variable
    locator bits  0-13 = variable file index, or fixed tile index
  BIFF header 20 bytes: 'BIFFV1  ', nVarRes, nFixedRes, tableOff.
  Variable entry 16 bytes: id, offset, size, type, at tableOff.
  Fixed (tileset) entry 20 bytes: id, offset, number, size, type, right after
  the variable table.
  BIFC: 12-byte header 'BIFCV1.0' + uncompressed size + blocks of
  (uncompressed size, compressed size, zlib data).

Override files win over KEY/BIFF, exactly as the engine loads them.
"""

from __future__ import annotations

import os
import struct
import zlib
from dataclasses import dataclass

# Resource type codes used by the pipeline (IESDP).
TYPE_BMP = 0x001
TYPE_BAM = 1000  # 0x3E8
TYPE_WED = 1001  # 0x3E9
TYPE_TIS = 1003  # 0x3EB
TYPE_MOS = 1004  # 0x3EC
TYPE_ARE = 1010  # 0x3F2

EXT_BY_TYPE = {
    TYPE_BMP: "BMP",
    TYPE_BAM: "BAM",
    TYPE_WED: "WED",
    TYPE_TIS: "TIS",
    TYPE_MOS: "MOS",
    TYPE_ARE: "ARE",
}
TYPE_BY_EXT = {v: k for k, v in EXT_BY_TYPE.items()}


class IEError(Exception):
    pass


@dataclass(frozen=True)
class BifEntry:
    size: int
    name_offset: int
    name_len: int
    location_flags: int


@dataclass(frozen=True)
class KeyResource:
    resref: str
    rtype: int
    locator: int

    @property
    def bif_index(self) -> int:
        return (self.locator >> 20) & 0xFFF

    @property
    def fixed_index(self) -> int:
        """Tileset/fixed-resource index, 1-based; 0 means variable resource."""
        return (self.locator >> 14) & 0x3F

    @property
    def index(self) -> int:
        return self.locator & 0x3FFF


def parse_key(data: bytes) -> tuple[list[BifEntry], dict[tuple[str, int], KeyResource]]:
    if data[:8] != b"KEY V1  ":
        raise IEError("not a KEY V1 file")
    if len(data) < 24:
        raise IEError("KEY header truncated")
    n_bif, n_res, off_bif, off_res = struct.unpack_from("<4I", data, 8)
    if off_bif + 12 * n_bif > len(data) or off_res + 14 * n_res > len(data):
        raise IEError("KEY tables run past end of file")
    bifs: list[BifEntry] = []
    for i in range(n_bif):
        size, name_off, name_len, flags = struct.unpack_from("<IIHH", data, off_bif + 12 * i)
        if name_off + name_len > len(data):
            raise IEError(f"KEY bif {i} name past end of file")
        raw_name = data[name_off:name_off + name_len].split(b"\0", 1)[0]
        # The name bytes live in data; keep a decoded copy on the entry via dict.
        # BifEntry has no name field by design (struct layout mirrors the file);
        # names are returned alongside through _key_bif_names.  See parse_key_full.
        bifs.append(BifEntry(size, name_off, name_len, flags))
        del raw_name
    resources: dict[tuple[str, int], KeyResource] = {}
    for i in range(n_res):
        raw, rtype, locator = struct.unpack_from("<8sHI", data, off_res + 14 * i)
        resref = raw.split(b"\0", 1)[0].decode("latin-1").upper()
        resources[(resref, rtype)] = KeyResource(resref, rtype, locator)
    return bifs, resources


def bif_names(key_data: bytes, bifs: list[BifEntry]) -> list[str]:
    names = []
    for b in bifs:
        raw = key_data[b.name_offset:b.name_offset + b.name_len].split(b"\0", 1)[0]
        names.append(raw.decode("latin-1").replace("\\", "/"))
    return names


def unpack_bifc(data: bytes) -> bytes:
    """The BIFF V1 archive inside a BIFC V1.0 container."""
    if len(data) < 12:
        raise IEError("BIFC header truncated")
    if data[:8] != b"BIFCV1.0":
        raise IEError("not a BIFC V1.0 container")
    total, = struct.unpack_from("<I", data, 8)
    off = 12
    out = bytearray()
    while len(out) < total:
        if off + 8 > len(data):
            raise IEError("BIFC block runs past end of archive")
        size, packed = struct.unpack_from("<II", data, off)
        off += 8
        if off + packed > len(data):
            raise IEError("BIFC block runs past end of archive")
        block = zlib.decompress(data[off:off + packed])
        if len(block) != size:
            raise IEError(f"BIFC block inflates to {len(block)}, not {size}")
        out += block
        off += packed
    if len(out) != total:
        raise IEError(f"BIFC inflates to {len(out)}, header says {total}")
    return bytes(out)


@dataclass(frozen=True)
class VarEntry:
    res_id: int
    offset: int
    size: int
    rtype: int


@dataclass(frozen=True)
class FixedEntry:
    res_id: int
    offset: int
    number: int
    size: int
    rtype: int


@dataclass
class Biff:
    data: bytes
    var_entries: list[VarEntry]
    fixed_entries: list[FixedEntry]

    @classmethod
    def load(cls, raw: bytes) -> "Biff":
        data = unpack_bifc(raw) if raw[:8] == b"BIFCV1.0" else raw
        if data[:8] != b"BIFFV1  ":
            raise IEError(f"not a BIFF V1 archive ({data[:8]!r})")
        if len(data) < 20:
            raise IEError("BIFF header truncated")
        n_var, n_fixed, table_off = struct.unpack_from("<3I", data, 8)
        if table_off + 16 * n_var + 20 * n_fixed > len(data):
            raise IEError("BIFF tables run past end of archive")
        var = []
        p = table_off
        for _ in range(n_var):
            res_id, offset, size, rtype = struct.unpack_from("<4I", data, p)
            var.append(VarEntry(res_id, offset, size, rtype))
            p += 16
        fixed = []
        for _ in range(n_fixed):
            res_id, offset, number, size, rtype = struct.unpack_from("<5I", data, p)
            fixed.append(FixedEntry(res_id, offset, number, size, rtype))
            p += 20
        return cls(data, var, fixed)

    def read(self, locator: int) -> bytes:
        fixed_idx = (locator >> 14) & 0x3F
        index = locator & 0x3FFF
        if fixed_idx:
            if fixed_idx > len(self.fixed_entries):
                raise IEError(f"fixed resource {fixed_idx} out of range")
            e = self.fixed_entries[fixed_idx - 1]
            if index >= e.number:
                raise IEError(f"fixed tile {index} >= {e.number}")
            start = e.offset + index * e.size
            if start + e.size > len(self.data):
                raise IEError("fixed resource runs past end of archive")
            return self.data[start:start + e.size]
        if index >= len(self.var_entries):
            raise IEError(f"variable resource {index} out of range")
        e = self.var_entries[index]
        if e.offset + e.size > len(self.data):
            raise IEError("variable resource runs past end of archive")
        return self.data[e.offset:e.offset + e.size]


def find_ci(root: str, rel: str) -> str | None:
    """root/rel matched case-insensitively component by component."""
    path = root
    for part in rel.split("/"):
        if not part:
            continue
        try:
            names = os.listdir(path)
        except OSError:
            return None
        match = [n for n in names if n.lower() == part.lower()]
        if not match:
            return None
        path = os.path.join(path, match[0])
    return path


@dataclass
class ResolvedResource:
    name: str
    rtype: int
    data: bytes
    source: str  # 'override' or 'key:<bif name>'
    source_path: str | None
    locator: int | None

    @property
    def is_override(self) -> bool:
        return self.source == "override"


class GameData:
    """Read-only access to an IWD2 install's CHITIN.KEY + Override."""

    def __init__(self, game_dir: str):
        self.game_dir = os.path.abspath(game_dir)
        key_path = find_ci(self.game_dir, "chitin.key")
        if not key_path:
            raise IEError(f"no CHITIN.KEY under {self.game_dir}")
        with open(key_path, "rb") as f:
            self.key_bytes = f.read()
        self.bifs, self.resources = parse_key(self.key_bytes)
        self.bif_names = bif_names(self.key_bytes, self.bifs)
        self._biff_cache: dict[int, Biff] = {}

    def _bif_dir(self) -> str | None:
        return find_ci(self.game_dir, "override")

    def _archive_path(self, rel: str) -> str:
        found = find_ci(self.game_dir, rel)
        if found:
            return found
        for entry in sorted(os.listdir(self.game_dir)):
            if entry.lower().startswith("cd"):
                sub = os.path.join(self.game_dir, entry)
                if os.path.isdir(sub):
                    found = find_ci(sub, rel)
                    if found:
                        return found
        raise IEError(f"archive {rel} not found under {self.game_dir}")

    def biff(self, bif_index: int) -> Biff:
        if bif_index not in self._biff_cache:
            rel = self.bif_names[bif_index]
            path = self._archive_path(rel)
            with open(path, "rb") as f:
                self._biff_cache[bif_index] = Biff.load(f.read())
        return self._biff_cache[bif_index]

    def load(self, filename: str, override_first: bool = True) -> ResolvedResource:
        stem, _, ext = filename.upper().rpartition(".")
        if ext not in TYPE_BY_EXT:
            raise IEError(f"unknown resource type: {filename}")
        rtype = TYPE_BY_EXT[ext]
        if override_first:
            ov = find_ci(self.game_dir, "override/" + filename)
            if ov and os.path.isfile(ov):
                with open(ov, "rb") as f:
                    return ResolvedResource(stem, rtype, f.read(), "override", ov, None)
        kr = self.resources.get((stem, rtype))
        if kr is None:
            raise IEError(f"{filename} is not in CHITIN.KEY")
        data = self.biff(kr.bif_index).read(kr.locator)
        return ResolvedResource(
            stem, rtype, data, f"key:{self.bif_names[kr.bif_index]}",
            self._archive_path(self.bif_names[kr.bif_index]), kr.locator,
        )

    def tileset(self, filename: str) -> tuple[bytes, int, int, int]:
        """(raw, number, tile_size, offset) for a fixed tileset resource (TIS)."""
        stem = filename.upper().split(".")[0]
        kr = self.resources.get((stem, TYPE_TIS))
        if kr is None:
            raise IEError(f"{filename} TIS is not in CHITIN.KEY")
        biff = self.biff(kr.bif_index)
        idx = kr.fixed_index
        if idx == 0 or idx > len(biff.fixed_entries):
            raise IEError(f"{filename} has no fixed tileset entry")
        e = biff.fixed_entries[idx - 1]
        return biff.data, e.number, e.size, e.offset
