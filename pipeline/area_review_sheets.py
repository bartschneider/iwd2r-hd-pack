#!/usr/bin/env python3
"""Old-vs-new review sheets for an upscaled area map.

    python3 pipeline/area_review_sheets.py \\
        --in ~/hd-exp/areas/ar1000/in --out4x ~/hd-exp/areas/ar1000/out4x \\
        --sheets pack/review/area/ar1000 --area AR1000

Reads the 1x export (`AREA.png`, optional `AREA-alt.png`) and the 4x maps, and
writes small PNGs showing old next to new at the display sizes the issue asks
for: 1x (source pixels as the game draws them vs the 4x map BOX-shrunk back to
1x) and 2x (nearest pixel-doubling vs the 4x map BOX-shrunk to 2x), plus a 4x
detail at 100 % and a whole-map compare. Spots are picked deterministically:
an alternate-tile cell when the area has one (primary plus alternate), the
map centre, and a crop-overlap seam when the 1024 px grid has more than one
crop. No tint or fog is added; the export has neither.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE / "seedvr2"))
from area_upscale_seedvr2 import grid_positions  # noqa: E402
from postproc import contact_sheet  # noqa: E402

Image.MAX_IMAGE_PIXELS = None


def pair_1x2x(old: Image.Image, new4: Image.Image, box, title: str, extra_old=None, extra_new=None):
    """Old next to new at 1x and 2x for source-pixel box (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    o1 = old.crop(box)
    n1 = new4.crop((x0 * 4, y0 * 4, x1 * 4, y1 * 4)).resize((w, h), Image.BOX)
    o2 = o1.resize((w * 2, h * 2), Image.NEAREST)
    n2 = new4.crop((x0 * 4, y0 * 4, x1 * 4, y1 * 4)).resize((w * 2, h * 2), Image.BOX)
    items = [(f"old 1x ({w}x{h})", o1), (f"new 1x (4x BOX->1x)", n1),
             (f"old 2x (nearest)", o2), (f"new 2x (4x BOX->2x)", n2)]
    if extra_old is not None:
        items += [(f"old alt 2x (nearest)", extra_old.resize((w * 2, h * 2), Image.NEAREST)),
                  (f"new alt 2x (4x BOX->2x)", extra_new)]
    return contact_sheet(items, cols=2, title=title)


def clamp_box(x0: int, y0: int, bw: int, bh: int, w: int, h: int):
    bw, bh = min(bw, w), min(bh, h)
    x0 = max(0, min(x0, w - bw))
    y0 = max(0, min(y0, h - bh))
    return (x0, y0, x0 + bw, y0 + bh)


def first_diff_cell(old: Image.Image, alt: Image.Image):
    """Top-left cell (64 px) whose pixels differ between base and alt, or None."""
    if old.size != alt.size:
        return None
    w, h = old.size
    n = 64
    for y in range(0, h, n):
        for x in range(0, w, n):
            if old.crop((x, y, x + n, y + n)).tobytes() != alt.crop((x, y, x + n, y + n)).tobytes():
                return x // n, y // n
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="indir", required=True)
    ap.add_argument("--out4x", required=True)
    ap.add_argument("--sheets", required=True)
    ap.add_argument("--area", default="AR1000")
    a = ap.parse_args(argv)
    indir, out4x, sheets = Path(a.indir), Path(a.out4x), Path(a.sheets)
    sheets.mkdir(parents=True, exist_ok=True)
    tag = a.area.lower()
    old = Image.open(indir / f"{a.area}.png").convert("RGB")
    alt_path = indir / f"{a.area}-alt.png"
    old_alt = Image.open(alt_path).convert("RGB") if alt_path.exists() else None
    new = Image.open(out4x / f"{a.area}.png").convert("RGB")
    new_alt = None
    if old_alt is not None:
        new_alt = Image.open(out4x / f"{a.area}-alt.png").convert("RGB")
        assert new_alt.size == (old_alt.width * 4, old_alt.height * 4)
    assert new.size == (old.width * 4, old.height * 4)
    w, h = old.size
    gx = grid_positions(w, 1024, 128)
    gy = grid_positions(h, 1024, 128)

    # 1. Whole map old vs new, shown at most ~800 px wide.
    scale = min(1.0, 800.0 / w, 576.0 / h)
    small = (max(1, round(w * scale)), max(1, round(h * scale)))
    contact_sheet([(f"old map (1x, shown {scale:.2f}x)", old.resize(small, Image.BOX)),
                   (f"new map (4x, BOX to {scale:.2f}x)", new.resize(small, Image.BOX))], cols=2,
                  title=f"{a.area} full map ({w}x{h} -> {w*4}x{h*4}): old vs new"
                  ).save(sheets / f"{tag}_full_compare.png")

    # 2. Spot 1x/2x: an alternate-tile cell when there is one, otherwise the map centre.
    cell = first_diff_cell(old, old_alt) if old_alt is not None else None
    if cell is not None:
        cx, cy = cell
        box = clamp_box(cx * 64 - 88, cy * 64 - 48, 240, 160, w, h)
        x0, y0, x1, y1 = box
        bw, bh = x1 - x0, y1 - y0
        alt_panel = new_alt.crop((x0 * 4, y0 * 4, x1 * 4, y1 * 4)).resize((bw * 2, bh * 2), Image.BOX)
        pair_1x2x(old, new, box,
                  f"{a.area} — alt-tile cell ({cx},{cy}), box ({x0},{y0})-({x1},{y1}): primary old vs new, plus alt 2x",
                  extra_old=old_alt.crop(box), extra_new=alt_panel
                  ).save(sheets / f"{tag}_alt_1x2x.png")
        spot = box
    else:
        box = clamp_box(w // 2 - 120, h // 2 - 80, 240, 160, w, h)
        pair_1x2x(old, new, box,
                  f"{a.area} — centre, box ({box[0]},{box[1]})-({box[2]},{box[3]}): old vs SeedVR2 4x (PST), 1x and 2x"
                  ).save(sheets / f"{tag}_center_1x2x.png")
        spot = box

    # 3. Crop seam: box around a crop-overlap centre (when the grid has a seam).
    seam_x = seam_y = None
    if len(gx) > 1:
        seam_x = round((gx[1] + gx[0] + 1024) / 2)
    if len(gy) > 1:
        seam_y = round((gy[1] + gy[0] + 1024) / 2)
    if seam_x is not None or seam_y is not None:
        cx = seam_x if seam_x is not None else w // 2
        cy = seam_y if seam_y is not None else h // 2
        box = clamp_box(cx - 100, cy - 80, 200, 160, w, h)
        where = ", ".join(s for s in (f"x={seam_x}" if seam_x is not None else "",
                                      f"y={seam_y}" if seam_y is not None else "") if s)
        pair_1x2x(old, new, box,
                  f"{a.area} — crop seam, box ({box[0]},{box[1]})-({box[2]},{box[3]}) crosses {where}: old vs new"
                  ).save(sheets / f"{tag}_seam_1x2x.png")
    else:
        box = spot

    # 4. 4x detail at 100 %: 160x112 source px around the chosen spot.
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    db = clamp_box(cx - 80, cy - 56, 160, 112, w, h)
    dw, dh = db[2] - db[0], db[3] - db[1]
    d_old = old.crop(db).resize((dw * 4, dh * 4), Image.NEAREST)
    d_new = new.crop((db[0] * 4, db[1] * 4, db[2] * 4, db[3] * 4))
    contact_sheet([("old x4 (nearest)", d_old), ("new x4 SeedVR2 + PST (100%)", d_new)], cols=2,
                  title=f"{a.area} 4x detail, box ({db[0]},{db[1]})-({db[2]},{db[3]}): old nearest x4 vs new 100%"
                  ).save(sheets / f"{tag}_detail_4x.png")

    for p in sorted(sheets.glob(f"{tag}_*.png")):
        print(f"{p} {p.stat().st_size/1e3:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
