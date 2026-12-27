#!/usr/bin/env python3
"""The interface's HD art iwd2r loads (Program Options/HD Pack=<folder>, <folder>/ui).

    python3 pipeline/pack_ui.py extract --game GAME --out DIR
    python3 pipeline/pack_ui.py pack    --game GAME --art DIR4X --out PACK/ui

extract writes the interface art as PNGs, to be upscaled: panels and screens
(the game's MOS, cut into 64x64 tiles there) as whole pictures, NAME.png, and
buttons and icons (BAM) one picture a frame, NAME-000.png. The same picture is
written once, whatever uses it. Folders 1-world ... 8-rest are in the order of
how much a player sees; ui.csv lists every picture in that order, with its size
and the screens it is on. RGBA files are the ones with holes: their alpha is
wanted back, as smooth as you like (the colour under a hole is the nearest
one's, so upscaling does not draw a dark edge). RGB files are full rectangles.

pack takes the same files back at exactly 4x, from any folder below --art, and
writes what the game reads. A picture that is not there keeps the game's art,
one by one, so a pack can grow. Wrong sizes are refused, all named at once.

Keep the light and colours: the game darkens, greys and tints this art itself,
and shows an old piece beside a new one. pack names the pictures whose average
differs most from the original when shrunk back.

Files, little endian: NAME.HDM for NAME.MOS and NAME.HDB for NAME.BAM.

    0   4s   "HDU1"
    4   u16  pieces: the MOS' tiles or the BAM's frames, all, in its order
    6   u16  scale (4)
    8   u32  zero
    12  per piece: u16 width, u16 height (the game's), u32 check, u32 offset,
        u32 size; size 0: no picture. Two pieces may share one.

check is the CRC-32 of the piece as the game has it (BGRA, holes all zero, a
MOS' pure green being one, alpha 255 elsewhere): a mod's other picture of the same name is not covered up.
A picture is one zlib stream: a byte 3 or 4 (bytes a pixel), then its rows at
4x, blue first, each but the first as the difference to the row above.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import struct
import sys
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from ie.bam import parse_bamc_or_bam  # noqa: E402
from ie.key import GameData  # noqa: E402

SCALE = 4
HEADER = struct.Struct("<4sHHI")
RECORD = struct.Struct("<HHIII")
CHU, ITM, SPL, BAM, MOS = 0x3EA, 0x3ED, 0x3EE, 0x3E8, 0x3EC
KIND = {MOS: "MOS", BAM: "BAM"}
SUFFIX = {MOS: ".HDM", BAM: ".HDB"}

TIERS = ("1-world", "2-screens", "3-start", "4-items", "5-spells", "6-maps", "7-loading", "8-rest")
WORLD, SCREENS, START, ITEMS, SPELLS, MAPS, LOADING, REST = range(len(TIERS))

# The panel files (CHU) the game opens in a single player game. The others are
# left over from the games before, or for playing together.
SCREENS_OF = {
    "GUIW10": WORLD, "GUIW08": WORLD,
    "GUIINV": SCREENS, "GUIREC": SCREENS, "GUISPL": SCREENS, "GUIMAP": SCREENS, "GUIJRNL": SCREENS,
    "GUIOPT": SCREENS, "GUISTORE": SCREENS, "GUIWMAP": SCREENS,
    "START": START, "GUICONN": START, "GUISP": START, "GUICG": START, "GUILOAD": START, "GUISAVE": START,
    "GUIMOVIE": START, "GUIKEYS": START, "GUICHAP": START,
}

# Art the game's program names itself, in no panel file.
NAMED = {
    WORLD: r"STON10[LRTB]|CURSORS|CURSARW|TOOLTIP|HIGHLGHT|STORTIN[T234]|NUMBER[23]?|FORM[0-9AB]|CONT(ALTR|BARL|BODY|BOOK|CHST|CRAT|DRWR|GRND"
           r"|SACK|SHLF|TABL)|STON(FORM|ITEM|QUIV|SONG|SPEC|SPEL|WEAP)|SPIN\d+|GUIBTACT|GUIBTBUT|GUIPFC|STATES2?|NUMFONT",
    SCREENS: r"COLGRAD|STON(AMUL|ARM|BELT|BOOT|CLOK|GLET|HELM|RING|SHIL)|FLAG1|WMDAG|(ABJUR|ALTER|CONJU|DIVIN|ENCHA|ILLUS|INVOC|NECRO)CG|MAPICONS",
    START: r"STARTN|MMTRCHB",
    LOADING: r"LOAD\d{4}|GTR[A-Z0-9]+|GPROGBAR|SKULANIM",
    MAPS: r"AR\d{4}|WMAP\d",
}


@dataclass
class Picture:
    """One picture and every (type, name, index) that shows it."""
    argb: np.ndarray  # height x width, uint32
    uses: list[tuple[int, str, int]] = field(default_factory=list)
    tier: int = REST
    screens: set[str] = field(default_factory=set)
    file: str = ""

    @property
    def size(self) -> tuple[int, int]:
        return self.argb.shape[1], self.argb.shape[0]

    @property
    def holes(self) -> bool:
        return bool((self.argb >> 24 == 0).any())


def text8(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("latin-1").upper().strip()


class Game:
    """The archives' own files; Override is a mod's or a player's."""

    def __init__(self, path: str):
        self.data = GameData(os.path.expanduser(path))

    def names(self, kind: int) -> list[str]:
        return sorted(n for n, t in self.data.resources if t == kind)

    def read(self, name: str, kind: int) -> bytes | None:
        r = self.data.resources.get((name, kind))
        return self.data.biff(r.bif_index).read(r.locator) if r else None


def references(game: Game) -> dict[tuple[int, str], set[str]]:
    """What the panel files, items and spells name: {(type, name): users}."""
    out: dict[tuple[int, str], set[str]] = defaultdict(set)
    for chu in game.names(CHU):
        d = game.read(chu, CHU)
        panels, controls, table = struct.unpack_from("<III", d, 8)
        if chu == "WORLD":  # a stub, not a panel file
            continue
        for p in range(panels):
            at = table + 28 * p
            count, first = struct.unpack_from("<H8xH", d, at + 14)
            out[MOS, text8(d[at + 16:at + 24])].add(chu)
            for c in range(first, first + count):
                if controls + 8 * c + 8 > len(d):
                    break
                o = struct.unpack_from("<I", d, controls + 8 * c)[0]
                wanted = {0: [(BAM, 14)], 2: [(MOS, 14), (BAM, 22)], 3: [(MOS, 14), (MOS, 22), (MOS, 30), (BAM, 38)], 7: [(BAM, 14)]}
                for kind, where in wanted.get(d[o + 12], ()):
                    out[kind, text8(d[o + where:o + where + 8])].add(chu)
    for kind, fixed, ability in ((ITM, (0x3A, 0x44), 56), (SPL, (0x3A,), 40)):
        for name in game.names(kind):
            d = game.read(name, kind)
            count, at = struct.unpack_from("<H", d, 0x68)[0], struct.unpack_from("<I", d, 0x64)[0]
            for o in [*fixed, *(at + ability * a + 4 for a in range(count))]:
                out[BAM, text8(d[o:o + 8])].add("items" if kind == ITM else "spells")
    return out


def tier_of(kind: int, name: str, users: set[str]) -> int:
    tiers = [t for t, names in NAMED.items() if re.fullmatch(names, name)]
    tiers += [SCREENS_OF[u] for u in users if u in SCREENS_OF]
    if "items" in users:
        tiers.append(ITEMS)
    if "spells" in users:
        tiers.append(SPELLS)
    return min(tiers, default=REST)


def mos_tiles(raw: bytes):
    """(width, height, tile size, the tiles as ARGB arrays) of a MOS or MOSC."""
    if raw[:4] == b"MOSC":
        raw = zlib.decompress(raw[12:])
    width, height, across, down, size, at = struct.unpack_from("<4H2I", raw, 8)
    count = across * down
    palettes = np.frombuffer(raw, "<u4", count * 256, at).reshape(count, 256) & 0xFFFFFF | 0xFF000000
    palettes[palettes == 0xFF00FF00] = 0  # pure green is not drawn
    offsets = np.frombuffer(raw, "<u4", count, at + count * 1024)
    pixels = at + count * 1028
    tiles = []
    for i in range(count):
        w = min(size, width - i % across * size)
        h = min(size, height - i // across * size)
        tiles.append(palettes[i][np.frombuffer(raw, np.uint8, w * h, pixels + int(offsets[i])).reshape(h, w)])
    return width, height, size, tiles


def bam_frames(raw: bytes) -> list[np.ndarray]:
    """The frames as ARGB arrays, holes zero."""
    bam = parse_bamc_or_bam(raw)
    palette = np.frombuffer(bam.palette, "<u4", 256) & 0xFFFFFF | 0xFF000000
    palette[bam.transparent_index] = 0
    return [palette[np.frombuffer(p, np.uint8).reshape(f.height, f.width)] for f, p in zip(bam.frames, bam.indices)]


def check(argb: np.ndarray) -> int:
    return zlib.crc32(np.ascontiguousarray(argb, "<u4").tobytes())


def weight(p: Picture) -> float:
    """On how many screens it is, about."""
    if p.file.startswith("STON10"):
        return len(SCREENS_OF)  # the borders round every one that does not fill the window
    # GUIW10 has the world's panels for a frame 1024 wide; the wide ones use GUIW08.
    return max(sum(0.5 if s == "GUIW10" else 1 for s in p.screens if s in SCREENS_OF), 0.5)


def pictures(game: Game) -> list[Picture]:
    """The interface's art, without doubles, what a player sees most first."""
    refs = references(game)
    for kind in (MOS, BAM):
        for name in game.names(kind):
            if kind == MOS or any(re.fullmatch(n, name) for n in NAMED.values()):
                refs[kind, name] |= set()
    found: dict[tuple[tuple[int, ...], bytes], Picture] = {}
    for (kind, name), users in sorted(refs.items(), key=lambda r: (tier_of(*r[0], r[1]), -r[0][0], r[0][1])):
        raw = game.read(name, kind) if name else None
        if raw is None:
            continue
        if kind == MOS:
            width, height, size, tiles = mos_tiles(raw)
            across = (width + size - 1) // size
            whole = np.zeros((height, width), np.uint32)
            for i, t in enumerate(tiles):
                y, x = i // across * size, i % across * size
                whole[y:y + t.shape[0], x:x + t.shape[1]] = t
            art = [whole]
        else:
            art = bam_frames(raw)
        for index, argb in enumerate(art):
            if argb.size == 0 or not argb.any():
                continue  # nothing to see
            p = found.setdefault((argb.shape, argb.tobytes()), Picture(argb, file=name if kind == MOS else f"{name}-{index:03}"))
            p.uses.append((kind, name, index))
            p.tier = min(p.tier, tier_of(kind, name, users))
            p.screens |= users
    return sorted(found.values(), key=lambda p: (p.tier, -weight(p) * p.argb.size, p.file))


def filled(argb: np.ndarray) -> np.ndarray:
    """RGBA, the colour of a hole being that of the nearest pixels round it."""
    rgba = np.stack([argb >> 16 & 255, argb >> 8 & 255, argb & 255, argb >> 24], -1).astype(np.uint8)
    known = rgba[..., 3] != 0
    colour = rgba[..., :3].astype(np.float32)
    while not known.all():
        total = np.zeros_like(colour)
        count = np.zeros(known.shape, np.float32)
        for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            near = np.roll(known, step, axis)
            values = np.roll(colour, step, axis)
            edge = [slice(None)] * 2
            edge[axis] = 0 if step == 1 else -1
            near[tuple(edge)] = False
            total += values * near[..., None]
            count += near
        new = ~known & (count > 0)
        colour[new] = total[new] / count[new][:, None]
        known |= new
    rgba[..., :3] = np.rint(colour)
    return rgba


def users_text(p: Picture) -> str:
    return " ".join(sorted(p.screens)) or "program"


def extract(game: Game, out: Path) -> int:
    all_ = pictures(game)
    rows, pixels, count = [], defaultdict(int), defaultdict(int)
    for rank, p in enumerate(all_, 1):
        folder = out / TIERS[p.tier]
        folder.mkdir(parents=True, exist_ok=True)
        rgba = filled(p.argb) if p.holes else np.stack([p.argb >> 16 & 255, p.argb >> 8 & 255, p.argb & 255], -1).astype(np.uint8)
        Image.fromarray(rgba).save(folder / f"{p.file}.png")
        others = " ".join(f"{n}.{KIND[k]}" + (f":{i}" if k == BAM else "") for k, n, i in p.uses)
        rows.append((rank, f"{TIERS[p.tier]}/{p.file}.png", p.size[0], p.size[1], p.size[0] * SCALE, p.size[1] * SCALE, "yes" if p.holes else "no", users_text(p), others))
        pixels[p.tier] += p.argb.size
        count[p.tier] += 1
    with open(out / "ui.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(("rank", "file", "width", "height", "width4x", "height4x", "holes", "screens", "used_by"))
        w.writerows(rows)
    for t, name in enumerate(TIERS):
        print(f"{name:10} {count[t]:5} pictures {pixels[t] / 1e6:6.2f} megapixels")
    print(f"{'all':10} {sum(count.values()):5} pictures {sum(pixels.values()) / 1e6:6.2f} megapixels, {sum(pixels.values()) * SCALE * SCALE / 1e6:.0f} at {SCALE}x")
    return 0


def load(path: Path, p: Picture) -> np.ndarray | str:
    """The 4x picture as ARGB, or what is wrong with it."""
    with Image.open(path) as im:
        want = (p.size[0] * SCALE, p.size[1] * SCALE)
        if im.size != want:
            return f"{path}: {im.size[0]}x{im.size[1]}, must be {want[0]}x{want[1]}"
        if p.holes and "A" not in im.getbands() and "transparency" not in im.info:
            return f"{path}: no alpha, but the original has holes"
        rgba = np.asarray(im.convert("RGBA")).astype(np.uint32)
    alpha = rgba[..., 3] if p.holes else np.full(rgba.shape[:2], 255, np.uint32)
    return alpha << 24 | rgba[..., 0] << 16 | rgba[..., 1] << 8 | rgba[..., 2]


def difference(big: np.ndarray, small: np.ndarray) -> float:
    """Mean difference per channel (0-255) shrunk back to 1x, over black."""
    h, w = small.shape
    total = 0.0
    alpha = (big >> 24).astype(np.float32) / 255
    for shift in (16, 8, 0):
        part = ((big >> shift & 255) * alpha).reshape(h, SCALE, w, SCALE).mean((1, 3))
        total += float(np.abs(part - np.where(small >> 24, small >> shift & 255, 0)).sum())
    return total / (h * w * 3)


def blob(argb: np.ndarray) -> bytes:
    """A picture as the file holds it."""
    each = 3 if (argb >> 24 == 255).all() else 4
    rows = np.ascontiguousarray(argb, "<u4").view(np.uint8).reshape(*argb.shape, 4)[..., :each].reshape(argb.shape[0], -1)
    up = rows.copy()
    up[1:] -= rows[:-1]
    return zlib.compress(bytes([each]) + up.tobytes(), 9)


def build(pieces: list[tuple[int, int, int]], blobs: dict[int, bytes]) -> bytes:
    """The file: pieces are (width, height, check), blobs by piece."""
    at, where, records, body = HEADER.size + RECORD.size * len(pieces), {}, [], []
    for i, (w, h, crc) in enumerate(pieces):
        b = blobs.get(i, b"")
        if b and b not in where:
            where[b] = at
            at += len(b)
            body.append(b)
        records.append(RECORD.pack(w, h, crc, where.get(b, 0), len(b)))
    return b"".join([HEADER.pack(b"HDU1", len(pieces), SCALE, 0), *records, *body])


def pack(game: Game, art: Path, out: Path, jobs: int) -> int:
    files: dict[str, Path] = {}
    for f in sorted(art.rglob("*")):
        if f.suffix.lower() == ".png":
            files.setdefault(f.stem.upper(), f)
    known = pictures(game)
    unknown = sorted(set(files) - {p.file for p in known})
    todo = [p for p in known if p.file in files]
    if not todo:
        raise SystemExit(f"{art}: none of the interface's pictures (extract names them)")
    out.mkdir(parents=True, exist_ok=True)

    wrong: list[str] = []
    off: list[tuple[float, str]] = []
    made: dict[tuple[int, str], dict[int, bytes]] = defaultdict(dict)

    def one(p: Picture):
        big = load(files[p.file], p)
        if isinstance(big, str):
            return p, big, None, None
        cut = [None] if any(k == BAM for k, _, _ in p.uses) else []
        whole = blob(big) if cut else None
        tiles = None
        if any(k == MOS for k, _, _ in p.uses):
            n = 64 * SCALE
            tiles = [blob(big[y:y + n, x:x + n]) for y in range(0, big.shape[0], n) for x in range(0, big.shape[1], n)]
        return p, difference(big, p.argb), whole, tiles

    with ThreadPoolExecutor(jobs) as pool:
        for p, said, whole, tiles in pool.map(one, todo):
            if isinstance(said, str):
                wrong.append(said)
                continue
            off.append((said, p.file))
            for kind, name, index in p.uses:
                if kind == MOS:
                    made[kind, name] = dict(enumerate(tiles))
                else:
                    made[kind, name][index] = whole
    if wrong:
        raise SystemExit("\n".join(wrong) + "\nnothing written")

    total = 0
    for (kind, name), blobs in sorted(made.items()):
        raw = game.read(name, kind)
        if kind == MOS:
            size, parts = mos_tiles(raw)[2:]
            if size != 64:
                print(f"{name}.MOS: tiles of {size}, left out")
                continue
        else:
            parts = bam_frames(raw)
        data = build([(p.shape[1], p.shape[0], check(p)) for p in parts], blobs)
        path = out / (name + SUFFIX[kind])
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        total += len(data)
    print(f"{out}: {len(todo)} of {len(known)} pictures in {len(made)} files, {total / 1e6:.0f} MB")
    if unknown:
        print(f"not the interface's, left out: {' '.join(unknown[:10])}{' ...' if len(unknown) > 10 else ''} ({len(unknown)})")
    print("least like the original at 1x: " + ", ".join(f"{n} {d:.1f}" for d, n in sorted(off, reverse=True)[:5]) + " (levels of 255)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("extract", "pack"))
    ap.add_argument("--game", default="~/.local/share/iwd2r/game")
    ap.add_argument("--art", help="pack: the folder with the 4x PNGs")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args(argv)
    game, out = Game(a.game), Path(a.out).expanduser()
    if a.what == "extract":
        return extract(game, out)
    if not a.art:
        ap.error("pack needs --art")
    return pack(game, Path(a.art).expanduser(), out, a.jobs)


if __name__ == "__main__":
    raise SystemExit(main())
