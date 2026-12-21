#!/usr/bin/env python3
"""Sprite-pilot review sheets: upscaled area + sprite animation at engine zoom 1x / 1.5x / 2x.

Composes the SeedVR2 sequence-mode x4 sprite masters (s28b) over the SeedVR2 x4
AR1000 area crop (pilot 1) using the per-direction union-canvas origins from
the s28a frame extraction, then renders the same scene window at zoom 1x, 1.5x
and 2x. The whole stack (background + sprite) is scaled together at each zoom
(bilinear, to approximate the engine's linear texture magnification).

Inputs (game-derived, scratch, never committed):
  ~/hd-exp/out/seedvr2/x4/AR1000/area_crop.png        2048x2048 x4 area (SeedVR2 7B INT8)
  ~/hd-exp/samples/AR1000/area_crop.png               512x512   1x area (baseline)
  ~/hd-exp/sprite-pilot/seqvsframe/masters/<cre>/<action>/dir<d>/{sequence,frame}/frame_NNN.png
  ~/hd-exp/sprite-pilot/seqvsframe/frames/meta.json   per-dir canvas + anchor origin
  ~/hd-exp/sprite-pilot/seqvsframe/frames/<cre>/<action>/dir<d>/frame_NN.png  1x source composite

Outputs: PNG sheets under pack/review/sprite-pilot-1/review-sheets/ (derived game
art, fan-work area only). Usage:
  ~/hd-exp/venv/bin/python pipeline/sprite_review_sheets.py [--out DIR]
"""
import argparse
import json
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))
AREA_X4 = HD_EXP / "out" / "seedvr2" / "x4" / "AR1000" / "area_crop.png"
AREA_X1 = HD_EXP / "samples" / "AR1000" / "area_crop.png"
SEQ_ROOT = HD_EXP / "sprite-pilot" / "seqvsframe"
MASTERS = SEQ_ROOT / "masters"
SRC_FRAMES = SEQ_ROOT / "frames"
META = json.loads((SRC_FRAMES / "meta.json").read_text())

# Anchor in the x4 AR1000 crop: a clear snow patch left of the tower. Must be
# a multiple of 4 so the same point is integral in the 1x source crop.
ANCHOR = (340, 1800)
# Scene window relative to the anchor, in x4 (zoom-1x) pixels:
# 440x440 stack px = 110x110 logical px. Covers every sprite extent in the
# sheets (humanoid attack W reaches 304 px above and 200 px left of the anchor).
WIN = (-220, -328, 220, 112)
ZOOMS = (1.0, 1.5, 2.0)
BILINEAR = Image.BILINEAR

BG = (18, 20, 24)
FG = (232, 234, 238)
MUTED = (150, 156, 166)
ACCENT = (245, 196, 84)

COMPASS = {"human_fighter_axe": ["S", "SSW", "SW", "SWW", "W", "NWW", "NW", "NNW", "N"],
           "beetle": ["S", "SW", "W", "NW", "N"]}
SHORT = {"human_fighter_axe": "human fighter + axe", "beetle": "beetle"}
TILE_SHORT = {"human_fighter_axe": "human fighter", "beetle": "beetle"}


def font(size, bold=False):
    cands = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for c in cands:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except OSError:
                pass
    return ImageFont.load_default()


def seq_key(cre, action, d):
    return f"{cre}/{action}/dir{d}"


def window_box(anchor=ANCHOR, win=WIN):
    ax, ay = anchor
    l, t, r, b = win
    return (ax + l, ay + t, ax + r, ay + b)


def x4_scene(cre, action, d, frame, mirror=False, arm="sequence"):
    """Composite one x4 stack crop: AR1000 x4 window + sprite master at its anchor."""
    seq = META["sequences"][seq_key(cre, action, d)]
    W, H = seq["canvas"]
    ox, oy = seq["origin"]
    sp = Image.open(MASTERS / cre / action / f"dir{d}" / arm / f"frame_{frame:03d}.png").convert("RGBA")
    if mirror:
        sp = sp.transpose(Image.FLIP_LEFT_RIGHT)
        ox = W - ox
    box = window_box()
    bg = Image.open(AREA_X4).convert("RGB")
    # crop first, then paste at window-relative position (cheap)
    wx, wy = box[0], box[1]
    canvas = bg.crop(box).convert("RGBA")
    dest = (ANCHOR[0] - ox * 4 - wx, ANCHOR[1] - oy * 4 - wy)
    canvas.alpha_composite(sp, dest=dest)
    return canvas.convert("RGB")


def x1_baseline_scene(cre, action, d, frame, mirror=False):
    """Original 1x sprite over the original 1x AR1000 crop, same scene window, shown 4x nearest."""
    seq = META["sequences"][seq_key(cre, action, d)]
    W, H = seq["canvas"]
    ox, oy = seq["origin"]
    sp = Image.open(SRC_FRAMES / cre / action / f"dir{d}" / f"frame_{frame:02d}.png").convert("RGBA")
    if mirror:
        sp = sp.transpose(Image.FLIP_LEFT_RIGHT)
        ox = W - ox
    ax, ay = ANCHOR[0] // 4, ANCHOR[1] // 4
    bg = Image.open(AREA_X1).convert("RGB")
    canvas = bg.convert("RGBA")
    canvas.alpha_composite(sp, dest=(ax - ox, ay - oy))
    box = window_box()
    lbox = (box[0] // 4, box[1] // 4, box[2] // 4, box[3] // 4)
    crop = canvas.convert("RGB").crop(lbox)
    return crop.resize((crop.width * 4, crop.height * 4), Image.NEAREST)


def zoom_tile(scene, zoom):
    if zoom == 1.0:
        return scene
    w, h = scene.size
    return scene.resize((round(w * zoom), round(h * zoom)), BILINEAR)


def dir_label(cre, d, mirror):
    c = COMPASS[cre][d]
    if mirror:
        if cre == "human_fighter_axe":
            c = {4: "E", 2: "SE", 6: "NE"}.get(d, c + " (mirror)")
        else:
            c = {2: "E", 1: "SE", 3: "NE"}.get(d, c + " (mirror)")
        return f"dir {d} {COMPASS[cre][d]}→{c} (mirrored)"
    return f"dir {d} {c}"


def caption(cre, action, d, mirror, frame, zoom):
    return (f"{TILE_SHORT[cre]} · {action} · {dir_label(cre, d, mirror)} · "
            f"frame {frame:02d} · zoom {zoom:g}×")


def _wrap(draw, text, fnt, max_w):
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        cand = (cur + " " + wd).strip()
        if draw.textlength(cand, font=fnt) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def title_layout(title, subtitle, w):
    """Return (title_font, title_lines, subtitle_font, subtitle_lines, height)."""
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    size = 30
    while size > 16:
        tf = font(size, bold=True)
        tl = _wrap(probe, title, tf, w)
        if len(tl) == 1:
            break
        size -= 2
    sf = font(15)
    sl = _wrap(probe, subtitle, sf, w)
    h = len(tl) * (size + 8) + len(sl) * 21 + 10
    return tf, tl, sf, sl, h


def title_block(draw, x, y, title, subtitle, w):
    tf, tl, sf, sl, h = title_layout(title, subtitle, w)
    cy = y
    for line in tl:
        draw.text((x, cy), line, font=tf, fill=FG)
        cy += tf.size + 8 if hasattr(tf, "size") else 38
    cy += 4
    for line in sl:
        draw.text((x, cy), line, font=sf, fill=MUTED)
        cy += 21
    return y + h


def build_zoom_sheet(out_path, title, subtitle, rows):
    """rows: list of (cre, action, d, mirror, frame). Columns: ZOOMS."""
    pad = 16
    cap_h = 34
    header_h = 34
    tiles = [[zoom_tile(x4_scene(cre, action, d, frame, mirror), z) for z in ZOOMS]
             for (cre, action, d, mirror, frame) in rows]
    col_w = [max(tiles[r][c].width for r in range(len(rows))) for c in range(len(ZOOMS))]
    row_h = [max(tiles[r][c].height for c in range(len(ZOOMS))) for r in range(len(rows))]
    W = pad + sum(col_w) + pad * (len(ZOOMS) - 1) + pad * 2
    title_h = title_layout(title, subtitle, W)[4] + pad
    H = title_h + header_h + sum(row_h) + len(rows) * cap_h + pad * len(rows) + pad
    sheet = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(sheet)
    title_block(draw, pad, pad, title, subtitle, W)
    x0 = [pad]
    for c in range(1, len(ZOOMS)):
        x0.append(x0[-1] + col_w[c - 1] + pad)
    y = title_h
    zoom_desc = {1.0: "zoom 1× — native x4 HD pixels (110×110 logical px window)",
                 1.5: "zoom 1.5× — whole stack ×1.5 (bilinear)",
                 2.0: "zoom 2× — whole stack ×2 (bilinear)"}
    for c, z in enumerate(ZOOMS):
        draw.text((x0[c], y + 4), zoom_desc[z], font=font(18, bold=True), fill=ACCENT)
    y += header_h
    for r, (cre, action, d, mirror, frame) in enumerate(rows):
        for c, z in enumerate(ZOOMS):
            t = tiles[r][c]
            sheet.paste(t, (x0[c], y))
            draw.text((x0[c], y + t.height + 6),
                      caption(cre, action, d, mirror, frame, z), font=font(13), fill=FG)
        y += row_h[r] + cap_h + pad
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"wrote {out_path} {sheet.size} {out_path.stat().st_size / 1024:.0f} KB")


def build_frame_strip(out_path, title, subtitle, rows):
    """rows: list of (cre, action, d, mirror, [frames]) — all tiles at zoom 1x."""
    pad = 12
    cap_h = 28
    tiles = []
    for cre, action, d, mirror, frames in rows:
        tiles.append([x4_scene(cre, action, d, f, mirror) for f in frames])
    ncols = max(len(r) for r in tiles)
    tile_w, tile_h = tiles[0][0].size  # 440x440 window; narrower labels wrap not needed
    tile_w = max(t.width for row in tiles for t in row)
    tile_h = max(t.height for row in tiles for t in row)
    W = pad + ncols * tile_w + (ncols - 1) * pad + pad
    title_h = title_layout(title, subtitle, W)[4] + pad
    H = title_h + len(rows) * (tile_h + cap_h + pad) + pad
    sheet = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(sheet)
    title_block(draw, pad, pad, title, subtitle, W)
    y = title_h
    for r, (cre, action, d, mirror, frames) in enumerate(rows):
        for c, f in enumerate(frames):
            x = pad + c * (tile_w + pad)
            sheet.paste(tiles[r][c], (x, y))
            draw.text((x, y + tile_h + 5),
                      f"{TILE_SHORT[cre]} · {action} · {dir_label(cre, d, mirror)} · frame {f:02d}",
                      font=font(13), fill=FG)
        y += tile_h + cap_h + pad
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"wrote {out_path} {sheet.size} {out_path.stat().st_size / 1024:.0f} KB")


def build_contact_sheet(out_path, title, subtitle, rows):
    """Small thumbnail grid naming creature/action/direction/zoom for every tile."""
    pad = 8
    thumb = 170
    cap_h = 38
    cols = len(ZOOMS)
    W = pad + cols * thumb + (cols - 1) * pad + pad
    title_h = title_layout(title, subtitle, W)[4] + pad
    H = title_h + len(rows) * (thumb + cap_h + pad) + pad
    sheet = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(sheet)
    title_block(draw, pad, pad, title, subtitle, W)
    y = title_h
    for cre, action, d, mirror, frame in rows:
        scene = x4_scene(cre, action, d, frame, mirror)
        for c, z in enumerate(ZOOMS):
            t = zoom_tile(scene, z).resize((thumb, thumb), Image.LANCZOS)
            x = pad + c * (thumb + pad)
            sheet.paste(t, (x, y))
            draw.text((x, y + thumb + 2), f"{TILE_SHORT[cre]} · {action}", font=font(10), fill=FG)
            draw.text((x, y + thumb + 15), dir_label(cre, d, mirror), font=font(10), fill=MUTED)
            draw.text((x + thumb - 78, y + 4), f"zoom {z:g}×", font=font(14, bold=True), fill=ACCENT)
        y += thumb + cap_h + pad
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"wrote {out_path} {sheet.size} {out_path.stat().st_size / 1024:.0f} KB")


def build_baseline_sheet(out_path, title, subtitle, rows):
    """Original 1x sprite over 1x area (nearest x4) next to the x4 HD stack at zoom 1x."""
    pad = 16
    cap_h = 36
    scenes = [(x4_scene(cre, action, d, f, mir), x1_baseline_scene(cre, action, d, f, mir))
              for cre, action, d, mir, f in rows]
    tw, th = scenes[0][0].size
    col_w = [tw, tw]
    W = pad + sum(col_w) + pad + 2 * pad
    title_h = title_layout(title, subtitle, W)[4] + pad
    H = title_h + 30 + len(rows) * (th + cap_h + pad) + pad
    sheet = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(sheet)
    title_block(draw, pad, pad, title, subtitle, W)
    y = title_h
    draw.text((pad, y), "original 1× sprite + 1× area (nearest ×4 display)",
              font=font(18, bold=True), fill=ACCENT)
    draw.text((pad + tw + pad, y), "HD x4 sprite + x4 area (zoom 1×)",
              font=font(18, bold=True), fill=ACCENT)
    y += 30
    for (cre, action, d, mir, f), (hi, lo) in zip(rows, scenes):
        sheet.paste(lo, (pad, y))
        sheet.paste(hi, (pad + tw + pad, y))
        lab = f"{SHORT[cre]} · {action} · {dir_label(cre, d, mir)} · frame {f:02d}"
        draw.text((pad, y + th + 6), lab + " · original 1×", font=font(16), fill=FG)
        draw.text((pad + tw + pad, y + th + 6), lab + " · HD x4, zoom 1×", font=font(16), fill=FG)
        y += th + cap_h + pad
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"wrote {out_path} {sheet.size} {out_path.stat().st_size / 1024:.0f} KB")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent /
                                         "pack" / "review" / "sprite-pilot-1" / "review-sheets"))
    args = ap.parse_args()
    out = Path(args.out)

    # rows: (creature, action, dir, mirror, frame)
    human_walk_rows = [
        ("human_fighter_axe", "walk", 0, False, 4),
        ("human_fighter_axe", "walk", 2, False, 4),
        ("human_fighter_axe", "walk", 4, False, 4),
        ("human_fighter_axe", "walk", 4, True, 4),
    ]
    human_attack_rows = [
        ("human_fighter_axe", "attack", 0, False, 7),
        ("human_fighter_axe", "attack", 2, False, 7),
        ("human_fighter_axe", "attack", 4, False, 7),
        ("human_fighter_axe", "attack", 4, True, 7),
    ]
    beetle_rows = [
        ("beetle", "walk", 0, False, 8),
        ("beetle", "walk", 2, False, 8),
        ("beetle", "walk", 2, True, 8),
        ("beetle", "attack", 1, False, 6),
    ]
    stack_note = ("stack: SeedVR2 7B INT8 x4 AR1000 crop 512²→2048² (cc none) + sequence-mode x4 sprite master"
                  " on its union-canvas anchor; sprite shown in raw key palette, not runtime colours")
    zoom_sub = ("same 110×110 logical scene window at engine zoom 1× / 1.5× / 2×; whole stack scaled together"
                " (bilinear). " + stack_note)

    build_zoom_sheet(out / "zoom_human_walk.png",
                     "Sprite pilot — human fighter walk over upscaled AR1000, zoom 1× / 1.5× / 2×",
                     zoom_sub, human_walk_rows)
    build_zoom_sheet(out / "zoom_human_attack.png",
                     "Sprite pilot — human fighter attack_slash over upscaled AR1000, zoom 1× / 1.5× / 2×",
                     zoom_sub, human_attack_rows)
    build_zoom_sheet(out / "zoom_beetle.png",
                     "Sprite pilot — beetle walk/attack over upscaled AR1000, zoom 1× / 1.5× / 2×",
                     zoom_sub, beetle_rows)

    strip_sub = ("every tile is the zoom-1× HD stack (110×110 logical px window); " + stack_note)
    build_frame_strip(out / "strip_human_walk.png",
                      "Sprite pilot — human fighter walk frame strip at zoom 1×",
                      strip_sub,
                      [("human_fighter_axe", "walk", 0, False, [0, 2, 4, 6, 8]),
                       ("human_fighter_axe", "walk", 2, False, [0, 2, 4, 6, 8])])
    build_frame_strip(out / "strip_human_attack.png",
                      "Sprite pilot — human fighter attack_slash frame strip at zoom 1×",
                      strip_sub,
                      [("human_fighter_axe", "attack", 4, False, [0, 2, 5, 7, 9, 12]),
                       ("human_fighter_axe", "attack", 4, True, [0, 2, 5, 7, 9, 12])])
    build_frame_strip(out / "strip_beetle.png",
                      "Sprite pilot — beetle walk/attack frame strip at zoom 1×",
                      strip_sub,
                      [("beetle", "walk", 0, False, [0, 2, 4, 6, 8]),
                       ("beetle", "walk", 2, False, [0, 2, 4, 6, 8]),
                       ("beetle", "attack", 1, False, [0, 2, 4, 6, 8, 10])])

    all_rows = human_walk_rows + human_attack_rows + beetle_rows
    build_contact_sheet(out / "contact_sheet.png",
                        "Sprite pilot — review-sheet contact summary (creature · action · direction · zoom)",
                        "thumbnails of every zoom-sheet tile; each tile is labelled with creature, action, direction and zoom",
                        all_rows)

    build_baseline_sheet(out / "baseline_original_vs_hd.png",
                         "Sprite pilot — original 1× sprite over 1× AR1000 vs HD x4 stack, zoom 1×",
                         "left: original 1× BAM composite over original 1× area crop, shown nearest ×4; right: same scene from the x4 HD stack at zoom 1×",
                         [("human_fighter_axe", "walk", 0, False, 4),
                          ("human_fighter_axe", "attack", 4, False, 7),
                          ("beetle", "walk", 2, False, 8)])


if __name__ == "__main__":
    main()
