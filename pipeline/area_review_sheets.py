#!/usr/bin/env python3
"""Old-vs-new review sheets for an upscaled area map (AR1000 Targos docks).

    python3 pipeline/area_review_sheets.py \\
        --in ~/hd-exp/areas/ar1000/in --out4x ~/hd-exp/areas/ar1000/out4x \\
        --sheets pack/review/area/ar1000 --area AR1000

Reads the 1x export (`AR1000.png`, `AR1000-alt.png`) and the 4x maps, and writes
small PNGs showing old next to new at the display sizes the issue asks for:
1x (source pixels as the game draws them vs the 4x map BOX-shrunk back to 1x)
and 2x (nearest pixel-doubling vs the 4x map BOX-shrunk to 2x), for the ship
and docks, a door cell (primary and alternate), a wall edge, and a seam where
two 1024 px crops overlap (crosses the x=1451 and y=640 crop boundaries).
No tint or fog is added; the export has neither.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "seedvr2"))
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="indir", required=True)
    ap.add_argument("--out4x", required=True)
    ap.add_argument("--sheets", required=True)
    ap.add_argument("--area", default="AR1000")
    a = ap.parse_args(argv)
    indir, out4x, sheets = Path(a.indir), Path(a.out4x), Path(a.sheets)
    sheets.mkdir(parents=True, exist_ok=True)
    old = Image.open(indir / f"{a.area}.png").convert("RGB")
    old_alt = Image.open(indir / f"{a.area}-alt.png").convert("RGB")
    new = Image.open(out4x / f"{a.area}.png").convert("RGB")
    new_alt = Image.open(out4x / f"{a.area}-alt.png").convert("RGB")
    assert new.size == (old.width * 4, old.height * 4)

    # 1. Ship and docks: middle pier, ship bow, boats (1x and 2x).
    pair_1x2x(old, new, (1728, 944, 1968, 1104),
              "AR1000 Targos docks — ship and docks, box (1728,944)-(1968,1104): old vs SeedVR2 4x (PST), 1x and 2x"
              ).save(sheets / "ar1000_ship_1x2x.png")

    # 2. Door cells: primary then alternate (cells (7,14)-(8,15) have alternates).
    box = (832, 416, 1088, 576)
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    alt_panel = new_alt.crop((x0 * 4, y0 * 4, x1 * 4, y1 * 4)).resize((w * 2, h * 2), Image.BOX)
    pair_1x2x(old, new, box,
              "AR1000 Targos docks — door cells (7,14)-(8,15), box (832,416)-(1088,576): primary map old vs new",
              extra_old=old_alt.crop(box), extra_new=alt_panel
              ).save(sheets / "ar1000_door_alt_1x2x.png")

    # 3. Wall edge: front wall / snow line of the large upper-left building.
    pair_1x2x(old, new, (544, 40, 784, 200),
              "AR1000 Targos docks — wall edge, box (544,40)-(784,200): old vs SeedVR2 4x (PST), 1x and 2x"
              ).save(sheets / "ar1000_wall_edge_1x2x.png")

    # 4. Crop seam: box crosses crop x-boundaries 725/1451 and y-boundary 640.
    pair_1x2x(old, new, (1360, 560, 1560, 720),
              "AR1000 Targos docks — crop seam, box (1360,560)-(1560,720) crosses x=1451, y=640 crop joins: old vs new"
              ).save(sheets / "ar1000_seam_1x2x.png")

    # 5. 4x detail (100% pixels) of the ship.
    db = (1808, 992, 1968, 1104)  # 160x112 source px -> 640x448 at 4x
    d_old = old.crop(db).resize((640, 448), Image.NEAREST)
    d_new = new.crop((db[0] * 4, db[1] * 4, db[2] * 4, db[3] * 4))
    contact_sheet([("old x4 (nearest)", d_old), ("new x4 SeedVR2 + PST (100%)", d_new)], cols=2,
                  title="AR1000 ship 4x detail, box (1808,992)-(1968,1104): old nearest x4 vs new 100%"
                  ).save(sheets / "ar1000_ship_4x_detail.png")

    # 6. Whole map old vs new at 1/4 size.
    small = (800, 576)
    o = old.resize(small, Image.BOX)
    n = new.resize(small, Image.BOX)
    contact_sheet([("old map (1x, shown 0.25x)", o), ("new map (4x, BOX to 0.25x)", n)], cols=2,
                  title="AR1000 Targos docks full map (3200x2304 -> 12800x9216): old vs new"
                  ).save(sheets / "ar1000_full_compare.png")
    for p in sorted(sheets.glob("ar1000_*.png")):
        print(f"{p} {p.stat().st_size/1e3:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
