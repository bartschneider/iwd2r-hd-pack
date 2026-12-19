"""Build review contact sheets for the SeedVR2 arm (reads samples + ~/hd-exp/out/seedvr2)."""
import json, os, sys
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from postproc import checker_bg, compose_on, contact_sheet

HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))
SAMPLES = Path(os.environ.get("HD_SAMPLES", str(HD_EXP / "samples")))
OUT = Path(os.environ.get("HD_SEEDVR2_OUT", str(HD_EXP / "out" / "seedvr2")))
SHEETS = OUT / "sheets"
SHEETS.mkdir(parents=True, exist_ok=True)
META = json.loads((SAMPLES / "meta.json").read_text())
NEAR = Image.NEAREST
LANC = Image.LANCZOS


def rgba(p):
    im = Image.open(p)
    return im.convert("RGBA")


def nearest4(im):
    return im.resize((im.width * 4, im.height * 4), NEAR)


def on_bg(im_rgba, bg="checker", dark=False):
    arr = np.asarray(im_rgba)
    if dark or bg == "dark":
        b = np.full(arr.shape[:2] + (3,), (16, 16, 20), np.uint8)
    elif bg == "checker":
        b = checker_bg(arr.shape[1], arr.shape[0], cell=12)
    else:
        b = np.full(arr.shape[:2] + (3,), 110, np.uint8)
    return Image.fromarray(compose_on(arr, b), "RGB")


def fit(im, max_w, max_h):
    s = min(max_w / im.width, max_h / im.height)
    return im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), LANC)


def sv(bundle, stem, sub="x4"):
    return rgba(OUT / sub / bundle / f"{stem}.png")


# ---------------- UI ----------------
items = []
for i in range(12):
    s = rgba(SAMPLES / "GBTNSTD" / f"frame_{i:03d}.png")
    s4 = nearest4(s).convert("RGB")
    m4 = on_bg(sv("GBTNSTD", f"frame_{i:03d}"), bg=None)
    m2 = sv("GBTNSTD", f"frame_{i:03d}", "x2").resize((s.width * 4, s.height * 4), NEAR).convert("RGB")
    items += [(f"frame_{i:03d} source nearest x4", s4),
              (f"frame_{i:03d} SeedVR2 7B x4", m4),
              (f"frame_{i:03d} SeedVR2 x2 (shown 2x)", m2)]
contact_sheet(items, cols=3, title="GBTNSTD.BAM UI button 117x25: source nearest x4 | SeedVR2 7B INT8 x4 | x2 BOX (shown 2x)",
              ).save(SHEETS / "ui_GBTNSTD_compare.png")

s = nearest4(rgba(SAMPLES / "GBTNSTD/frame_000.png")).convert("RGB")
items = [("source nearest x4", s)]
for cc, lab in [("none", "SeedVR2 x4, colour correction none"), ("lab", "SeedVR2 x4, LAB correction"),
                ("pst", "SeedVR2 x4, PST true_colours")]:
    v = rgba(OUT / "variants" / f"GBTNSTD__frame_000_cc-{cc}_x4.png")
    items.append((lab, on_bg(v, bg=None)))
contact_sheet(items, cols=1, title="GBTNSTD frame_000 colour-correction variants").save(
    SHEETS / "ui_GBTNSTD_variants.png")

# ---------------- Portrait ----------------
src = rgba(SAMPLES / "HMF_L.png").convert("RGB")
m4 = sv("portrait", "HMF_L").convert("RGB")
s4 = src.resize((src.width * 4, src.height * 4), NEAR)
sheet_items = [("source 210x330 (nearest, shown 0.5x)", fit(s4, 420, 660)),
               ("SeedVR2 7B x4 840x1320 (shown 0.5x)", fit(m4, 420, 660))]
contact_sheet(sheet_items, cols=2, title="HMF_L.BMP portrait: source vs SeedVR2 7B INT8 x4").save(
    SHEETS / "portrait_HMF_L_compare.png")
box = (55, 25, 185, 155)
s_crop = src.crop(box).resize((520, 520), NEAR)
m_crop = m4.crop((box[0] * 4, box[1] * 4, box[2] * 4, box[3] * 4))
contact_sheet([(f"source 130x130 @ {box} (nearest x4)", s_crop), ("SeedVR2 x4 same region 100%", m_crop)],
              cols=2, title="HMF_L portrait detail 100%").save(SHEETS / "portrait_HMF_L_detail.png")

full = [("source (nearest x4, 0.5x shown)", fit(s4, 420, 660))]
det = [(f"source detail {box} (nearest x4)", s_crop)]
for cc, lab in [("none", "none"), ("lab", "LAB"), ("pst", "PST low-freq")]:
    v = rgba(OUT / "variants" / f"portrait__HMF_L_cc-{cc}_x4.png").convert("RGB")
    full.append((f"SeedVR2 x4, cc={lab} (0.5x shown)", fit(v, 420, 660)))
    det.append((f"cc={lab} detail 100%", v.crop((box[0] * 4, box[1] * 4, box[2] * 4, box[3] * 4))))
contact_sheet(full, cols=4, title="HMF_L portrait colour-correction variants (full)").save(
    SHEETS / "portrait_HMF_L_variants_full.png")
contact_sheet(det, cols=4, title="HMF_L portrait colour-correction variants (detail 100%)").save(
    SHEETS / "portrait_HMF_L_variants_detail.png")

# ---------------- Character + axe ----------------
comp = META["bundles"]["character_axe_composite"]
rows = []
for i in range(10):
    s = nearest4(rgba(SAMPLES / "CDMB1G11_WQLAXG1" / f"composite_{i:02d}.png"))
    # composite of SeedVR2 x4 body + axe at the exact x4-scaled offsets
    canvas = Image.new("RGBA", (comp["canvas_width"] * 4, comp["canvas_height"] * 4), (0, 0, 0, 0))
    be = comp["body_frames"][i]; ae = comp["equipment_frames"][i]
    fr = comp["frames"][i]
    body = sv("CDMB1G11", f"frame_{be:03d}"); axe = sv("WQLAXG1", f"frame_{ae:03d}")
    canvas.alpha_composite(body, dest=(fr["body_offset"][0] * 4, fr["body_offset"][1] * 4))
    canvas.alpha_composite(axe, dest=(fr["axe_offset"][0] * 4, fr["axe_offset"][1] * 4))
    p = OUT / "x4" / "CDMB1G11_WQLAXG1" / f"composite_{i:02d}.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(p)
    x2c = canvas.resize((canvas.width // 2, canvas.height // 2), Image.BOX)
    p2 = OUT / "x2" / "CDMB1G11_WQLAXG1" / f"composite_{i:02d}.png"
    p2.parent.mkdir(parents=True, exist_ok=True)
    x2c.save(p2)
    rows += [(f"comp_{i:02d} src x4", on_bg(s)),
             (f"comp_{i:02d} sv2 x4", on_bg(canvas)),
             (f"comp_{i:02d} x2@2x", on_bg(x2c.resize((x2c.width * 2, x2c.height * 2), NEAR)))]
contact_sheet(rows, cols=3, title="CDMB1G11 body + WQLAXG1 axe cycle 0, x4 composite at original centres (33x45 -> 132x180). cols: src nearest x4 | SeedVR2 x4 | x2 BOX shown 2x", min_cw=110).save(
    SHEETS / "character_composite_compare.png")

for bundle, label, cell_title in [("CDMB1G11", "character", "CDMB1G11.BAM cycle 0 body frames"), ("WQLAXG1", "equipment", "WQLAXG1.BAM cycle 0 axe frames")]:
    ents = META["bundles"][label]["cycles"][0]
    rows = []
    for e in ents:
        s = nearest4(rgba(SAMPLES / bundle / f"frame_{e:03d}.png"))
        m = sv(bundle, f"frame_{e:03d}")
        rows += [(f"f{e:03d} src x4", on_bg(s)), (f"f{e:03d} sv2 x4", on_bg(m))]
    contact_sheet(rows, cols=2, title=cell_title + " (cols: source nearest x4 | SeedVR2 7B x4; checker bg)", min_cw=110).save(SHEETS / f"character_{label}_compare.png")

items = [("source nearest x4", on_bg(nearest4(rgba(SAMPLES / "CDMB1G11/frame_043.png"))))]
for cc, lab in [("none", "none"), ("lab", "LAB"), ("pst", "PST low-freq")]:
    items.append((f"cc={lab}", on_bg(rgba(OUT / "variants" / f"CDMB1G11__frame_043_cc-{cc}_x4.png"))))
contact_sheet(items, cols=4, title="CDMB1G11 frame_043 (shadow filled, mask separate) colour-correction variants, x4", min_cw=140).save(
    SHEETS / "character_frame043_variants.png")

# ---------------- Spell ----------------
def black_bg(rgba_im):
    return on_bg(rgba_im, dark=True)

ov_src, ov_sv2 = [], []
for i in range(30):
    s = nearest4(rgba(SAMPLES / "FIREBAX" / f"frame_{i:03d}.png"))
    m = sv("FIREBAX", f"frame_{i:03d}")
    ov_src.append((f"frame_{i:03d} source x4 on black", fit(black_bg(s), 200, 170)))
    ov_sv2.append((f"frame_{i:03d} SeedVR2 x4 on black", fit(black_bg(m), 200, 170)))
contact_sheet(ov_src, cols=6, title="FIREBAX.BAM 30 frames: source nearest x4 on black (fitted thumbnails)").save(
    SHEETS / "spell_FIREBAX_overview_src.png")
contact_sheet(ov_sv2, cols=6, title="FIREBAX.BAM 30 frames: SeedVR2 7B x4 on black (fitted thumbnails)").save(
    SHEETS / "spell_FIREBAX_overview_sv2.png")
rows = []
for i in [0, 4, 8, 12, 18, 24, 27]:
    s = black_bg(nearest4(rgba(SAMPLES / "FIREBAX" / f"frame_{i:03d}.png")))
    m = black_bg(sv("FIREBAX", f"frame_{i:03d}"))
    rows += [(f"frame_{i:03d} source nearest x4 (black fill)", fit(s, 340, 300)),
             (f"frame_{i:03d} SeedVR2 7B x4 (black fill)", fit(m, 340, 300))]
contact_sheet(rows, cols=2, title="FIREBAX.BAM selected frames: source nearest x4 vs SeedVR2 x4 (on black)").save(
    SHEETS / "spell_FIREBAX_detail_compare.png")

# ---------------- Area crop AR1000 ----------------
src_area = Image.open(SAMPLES / "AR1000/area_crop.png").convert("RGB")
sv_area = Image.open(OUT / "x4/AR1000/area_crop.png").convert("RGB")
sv_area_x2 = Image.open(OUT / "x2/AR1000/area_crop.png").convert("RGB")
box = (192, 192, 320, 320)  # 128x128 region for 100% detail
rows = [
    ("source 512x512 (1:1 display)", src_area),
    ("SeedVR2 x4 2048x2048 (shown at 0.25x = 512)", sv_area.resize((512, 512), LANC)),
    (f"source region {box} (nearest x4, 512)", src_area.crop(box).resize((512, 512), NEAR)),
    ("SeedVR2 x4 same region 100%", sv_area.crop((box[0] * 4, box[1] * 4, box[2] * 4, box[3] * 4))),
]
contact_sheet(rows, cols=2, title="AR1000 area_crop.png 512x512: source vs SeedVR2 7B INT8 x4").save(
    SHEETS / "area_AR1000_crop_compare.png")

# ---------------- Area animation 1000MS1 overlaid on AR1000 crop ----------------
crop_x, crop_y, crop_w, crop_h = META["bundles"]["area"]["crop_rect"]
px, py = META["bundles"]["area"]["animation"]["placement_xy"]
base_src = Image.open(SAMPLES / "AR1000/area_crop.png").convert("RGBA").resize((crop_w * 4, crop_h * 4), NEAR)
base_sv2 = sv_area.convert("RGBA")
frames = META["bundles"]["area_animation"]["frames"]
ph = {}
for f in frames:
    e = f["entry"]
    tx = (px - f["center_x"] - crop_x) * 4
    ty = (py - f["center_y"] - crop_y) * 4
    ph[e] = (tx, ty)
# placement bbox check
for e, (tx, ty) in ph.items():
    f = frames[e]
    assert 0 <= tx and tx + f["width"] * 4 <= crop_w * 4, (e, tx)
    assert 0 <= ty and ty + f["height"] * 4 <= crop_h * 4, (e, ty)
region = (110 * 4, 170 * 4, 460 * 4, 430 * 4)  # 1400x1040 at x4
rows = []
for e in [0, 2, 5, 8, 11, 14]:
    tx, ty = ph[e]
    a = base_src.copy()
    a.alpha_composite(nearest4(rgba(SAMPLES / "1000MS1" / f"frame_{e:03d}.png")), dest=(tx, ty))
    b = base_sv2.copy()
    b.alpha_composite(sv("1000MS1", f"frame_{e:03d}"), dest=(tx, ty))
    ca = a.convert("RGB").crop(region).resize((700, 520), LANC)
    cb = b.convert("RGB").crop(region).resize((700, 520), LANC)
    rows += [(f"1000MS1 frame_{e:03d}: source area crop (nearest x4) + source frame", ca),
             (f"frame_{e:03d}: SeedVR2 area crop x4 + SeedVR2 frame x4", cb)]
    # save full overlay x4 for the frame
    ov = OUT / "overlays"
    ov.mkdir(exist_ok=True)
    b.convert("RGB").save(ov / f"AR1000_1000MS1_frame_{e:03d}_sv2_x4.png")
contact_sheet(rows, cols=2, title="1000MS1.BAM area animation placed on AR1000 512x512 crop (placement 2583,1953; crop origin 2327,1697)").save(
    SHEETS / "area_anim_1000MS1_compare.png")

print("sheets written:", sorted(p.name for p in SHEETS.glob("*.png")))
