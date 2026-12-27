#!/usr/bin/env python3
"""Build the IWD2 portrait HD pack (all 83 portraits) — issue #31.

Order of preference per portrait:
  1. beamdog  — IWD:EE 420x660 BMPs (59: 53 IWD1-inherited + 6 IWD2 additions),
     from ineth's community collection (Beamdog forum thread 62178).
  2. artist   — 10 accepted artist files (Justin Sweet site/old gallery, GOG
     IWD2 Artworks bonus, press.icewinddale.com), cropped/scaled to 420x660.
     The 11th proposed artist file (2MHUM4, justinsweet.com) is a different
     version of the painting (two extra helmets, different crop/tone) and is
     rejected; it falls through to step 3.
  3. seedvr2  — 14 upscales (13 unresolved + 2MHUM4 fall-through):
     mirror-pad 210x330 by 16 px all sides -> SeedVR2 7B INT8 x4
     (seed 959948902156062, pilot recipe) -> PST true_colours
     (sigma=2.0 source px) -> crop the 16 px padded border (x4) -> BOX x2
     -> 420x660.  (The mirror padding removes the SeedVR2 border artefact on
     the last 2 right columns / last 1-2 bottom rows — issue #43.)

Deliverables written under pack/portraits/ (keyed by original resource names):
    <ID>_L.BMP   420x660 24-bit uncompressed BMP
    <ID>_S.BMP   42x42 24-bit BMP — original IWD2 sidebar crop, carried
                 unchanged (the L and S crops differ; 42x42 is already
                 native, so there is no higher-res S to derive)
    manifest.json, README.md, CREDITS.md
Review sheets go to pack/review/portraits/ (never under pipeline/).
Scratch lives in ~/hd-exp/portraits/ (sources, SeedVR2 work, per-run metrics).

Usage:
    python3 pipeline/portrait_pack.py upscale [--only ID,...] [--force]
    python3 pipeline/portrait_pack.py build
    python3 pipeline/portrait_pack.py sheets
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter
from skimage.metrics import structural_similarity as ssim

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent
sys.path.insert(0, str(_HERE))

from ie.key import GameData  # noqa: E402
from ie.bmp import decode_bmp  # noqa: E402

DEFAULT_GAME = "~/.local/share/iwd2r/game"
DEFAULT_HD = "~/hd-exp"
LEDGER = _REPO / "pipeline" / "experiments" / "portraits.json"

# --- source metadata -------------------------------------------------------
ACCESSED = "2026-12-26"
BEAMDOG_THREAD = "https://forums.beamdog.com/discussion/62178/original-portraits-from-icewind-dale-2"
COMMUNITY_DRIVE = "https://yadi.sk/d/gX6aN2iWy7ak8"

URLS = {
    "beamdog": BEAMDOG_THREAD,
    "justin_sweet_site": "http://justinsweet.com/?page_id=515",
    "justin_sweet_old_gallery": "http://www.justinsweet.com/GALLERY/",
    "gog_artworks": "GOG Icewind Dale II Artworks bonus download (gog.com)",
    "press_icewinddale": "http://press.icewinddale.com/",
    "seedvr2": "local IWD2 original (ARTport.bif); SeedVR2 recipe pipeline/experiments/seedvr2.md",
}

CREDITS = {
    "beamdog": "Beamdog — Icewind Dale: Enhanced Edition portrait (420x660)",
    "justin_sweet_site": "Justin Sweet — artist's higher-resolution artwork (justinsweet.com)",
    "justin_sweet_old_gallery": "Justin Sweet — artist's higher-resolution artwork (justinsweet.com old gallery)",
    "gog_artworks": "GOG.com — Icewind Dale II Artworks bonus (IWD:EE-resolution artwork)",
    "press_icewinddale": "Beamdog press.icewinddale.com — super high-resolution press artwork",
    "seedvr2": "IWD2 original upscaled with SeedVR2 7B INT8 + PST colour correction (derived game art)",
}

# Accepted artist sources and their exact resample transform.  The transform is
# a uniform scale + translation mapping source pixels to the 420x660 output:
#     x_out = s * x_src + tx,  y_out = s * y_src + ty
# (equivalent source crop box is recorded in the manifest).  Values were fitted
# by SIFT init + Nelder-Mead normalised-correlation alignment against the game's
# 210x330 original, then verified by downsampling the output with BOX.
ARTIST = {
    "2FDEF1": dict(group="justin_sweet_site", file="from_justinsweet.com/2FDEF1_and_2MDEF1.jpg",
                   s=0.689471, tx=-481.814, ty=-13.430,
                   note="right half of the combined artist sheet; the artist file is slightly contrastier/redder than the game cut"),
    "2MDEF1": dict(group="justin_sweet_site", file="from_justinsweet.com/2FDEF1_and_2MDEF1.jpg",
                   s=0.686694, tx=-26.323, ty=-11.248,
                   note="left half of the combined artist sheet; slightly contrastier than the game cut"),
    "2MDEF2": dict(group="justin_sweet_site", file="from_justinsweet.com/2MDEF2.jpg",
                   s=0.786423, tx=-60.107, ty=-125.979, note=""),
    "2MDWF1": dict(group="justin_sweet_site", file="from_justinsweet.com/2MDWF1.jpg",
                   s=0.695804, tx=-0.263, ty=-15.580, note=""),
    "2FELF3": dict(group="justin_sweet_old_gallery", file="from_old_justinsweet.com/2FELF3_L.jpg",
                   s=1.138194, tx=-9.715, ty=0.000,
                   note="old-gallery source is 386x580; Lanczos upscaled 1.138x to 420x660"),
    "2MDWF2": dict(group="justin_sweet_old_gallery", file="from_old_justinsweet.com/2MDWF2_L.jpg",
                   s=1.138211, tx=-9.416, ty=0.255,
                   note="old-gallery source is 386x580; Lanczos upscaled 1.138x to 420x660"),
    "2FELF1": dict(group="gog_artworks", file="from_gog.com/2FELF1_L.jpg",
                   s=1.000104, tx=-0.068, ty=0.052, note=""),
    "2FELF2": dict(group="gog_artworks", file="from_gog.com/2FELF2_L.jpg",
                   s=1.345072, tx=-43.653, ty=-42.992,
                   note="GOG source is 400x600; its crop needs a 1.345x Lanczos scale to the game's 210x330 framing"),
    "2MGNM1": dict(group="gog_artworks", file="from_gog.com/2MGNM1_L.jpg",
                   s=1.100066, tx=-19.949, ty=0.062,
                   note="GOG source is 400x600; 1.100x Lanczos scale to target"),
    "2MPAL1": dict(group="press_icewinddale", file="from_press.icewinddale.com/2MPAL1_L.png",
                   s=0.144273, tx=-29.733, ty=-32.355,
                   note="press PNG is 3200x4800; downscaled to 420x660"),
}

# Proposed artist sources that failed verification and fall through to step 3.
REJECTED_ARTIST = {
    "2MHUM4": dict(
        group="justin_sweet_site",
        file="from_justinsweet.com/2MHUM4.jpg",
        reason=("different version of the painting: two extra helmets (top-left hanging helmet, "
                "bottom-right golden helmet) absent from the game portrait, different crop and "
                "strongly different tone/contrast; SIFT/template correlation 0.84-0.91 vs >0.99 "
                "for the accepted artist files, SSIM 0.512 (0.595 after a per-channel colour fit)"),
        s=0.707771, tx=-24.684, ty=-21.216,
    ),
}

# 13 portraits with no higher-res source in the community inventory.
UNRESOLVED = ["2FGNM1", "2FHUM1", "2FHUM2", "2FHUM3", "2FTIF1", "2MAAS1",
              "2MELF1", "2MHAF1", "2MHUM2", "2MHUM3", "2MHUM5", "2MHUM6", "2MHUM7"]

L_SIZE = (420, 660)
S_SIZE = (42, 42)
SEEDVR2_SEED = 959948902156062
ORIGINAL_L_SIZE = (210, 330)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_ledger() -> dict:
    return json.loads(LEDGER.read_text())


def source_for(pid: str, category: str) -> str:
    if category in ("inherited_iwd1", "iwd2_additions"):
        return "beamdog"
    if pid in ARTIST:
        return "artist"
    return "seedvr2"


def seedvr2_ids(ledger: dict) -> list[str]:
    ids = []
    for p in ledger["portraits"]:
        if source_for(p["id"], p["source_category"]) == "seedvr2":
            ids.append(p["id"])
    return sorted(ids)


def read_game_rgb(gd: GameData, name: str) -> np.ndarray:
    return decode_bmp(gd.load(name).data).pixels[..., :3].copy()


def bmp_bytes(rgb: np.ndarray) -> bytes:
    """24-bit uncompressed bottom-up BMP, matching the game portrait resources."""
    im = Image.fromarray(rgb.astype(np.uint8), "RGB")
    buf = io.BytesIO()
    im.save(buf, format="BMP")
    return buf.getvalue()


def verify_bytes_bmp(data: bytes, size: tuple[int, int]) -> dict:
    bmp = decode_bmp(data)
    assert (bmp.width, bmp.height, bmp.bit_count) == (size[0], size[1], 24), (
        bmp.width, bmp.height, bmp.bit_count)
    return {"width": bmp.width, "height": bmp.height, "bit_count": bmp.bit_count}


# --- metrics ---------------------------------------------------------------
def compare_metrics(out420: np.ndarray, game_rgb: np.ndarray) -> dict:
    """Downsample a 420x660 deliverable with 2x BOX and compare with the 210x330 game original."""
    d = np.asarray(Image.fromarray(out420, "RGB").resize(ORIGINAL_L_SIZE, Image.BOX), dtype=np.float32)
    g = game_rgb.astype(np.float32)
    diff = np.abs(d - g)
    mae = float(diff.mean())
    mse = float((diff ** 2).mean())
    psnr = float(10 * np.log10(255.0 ** 2 / mse)) if mse > 0 else 99.0
    s = float(ssim(game_rgb, d.astype(np.uint8), channel_axis=2, data_range=255, win_size=7))
    corr = float(np.corrcoef(g.ravel(), d.ravel())[0, 1])
    dm = d.reshape(-1, 3).mean(0)
    gm = g.reshape(-1, 3).mean(0)
    return {
        "mae": round(mae, 3), "psnr": round(psnr, 2), "ssim": round(s, 4),
        "corr": round(corr, 4),
        "mean_rgb_out": [round(float(x), 2) for x in dm],
        "mean_rgb_game": [round(float(x), 2) for x in gm],
        "mean_abs_rgb_delta": round(float(np.abs(dm - gm).mean()), 2),
    }


def sift_alignment(src_rgb: np.ndarray, game_rgb: np.ndarray) -> dict:
    """Estimate similarity src(420x660) -> game(420x660 upscaled) and report inliers."""
    import cv2
    sift = cv2.SIFT_create(nfeatures=4000)
    bf = cv2.BFMatcher()
    gup = cv2.resize(cv2.cvtColor(game_rgb, cv2.COLOR_RGB2GRAY), (420, 660), interpolation=cv2.INTER_CUBIC)
    kp1, d1 = sift.detectAndCompute(gup, None)
    kp2, d2 = sift.detectAndCompute(cv2.cvtColor(src_rgb, cv2.COLOR_RGB2GRAY), None)
    if d1 is None or d2 is None:
        return {"inliers": 0}
    m = bf.knnMatch(d2, d1, k=2)
    good = [a for a, b in m if a.distance < 0.75 * b.distance]
    if len(good) < 4:
        return {"inliers": 0, "good": len(good)}
    sp = np.float32([kp2[x.queryIdx].pt for x in good]).reshape(-1, 1, 2)
    dp = np.float32([kp1[x.trainIdx].pt for x in good]).reshape(-1, 1, 2)
    M, mask = cv2.estimateAffinePartial2D(sp, dp, method=cv2.RANSAC, ransacReprojThreshold=8, maxIters=5000)
    if M is None:
        return {"inliers": 0, "good": len(good)}
    scale = float(np.hypot(M[0, 0], M[0, 1]))
    return {
        "good": len(good), "inliers": int(mask.sum()),
        "scale": round(scale, 5),
        "tx": round(float(M[0, 2]), 2), "ty": round(float(M[1, 2]), 2),
        "rotation_deg": round(float(np.degrees(np.arctan2(M[1, 0], M[0, 0]))), 3),
    }


# --- artist render ---------------------------------------------------------
_ARTIST_PAD = 32


def _padded_edge(im: Image.Image, pad: int) -> Image.Image:
    arr = np.asarray(im.convert("RGB"))
    p = np.pad(arr, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    return Image.fromarray(p, "RGB")


def artist_box(meta: dict, out_size=(420, 660)) -> tuple[float, float, float, float]:
    s, tx, ty = meta["s"], meta["tx"], meta["ty"]
    x0, y0 = -tx / s, -ty / s
    return (x0, y0, x0 + out_size[0] / s, y0 + out_size[1] / s)


def render_artist(src_path: Path, meta: dict, out_size=(420, 660)) -> Image.Image:
    im = Image.open(src_path).convert("RGB")
    x0, y0, x1, y1 = artist_box(meta, out_size)
    padded = _padded_edge(im, _ARTIST_PAD)
    box = (x0 + _ARTIST_PAD, y0 + _ARTIST_PAD, x1 + _ARTIST_PAD, y1 + _ARTIST_PAD)
    return padded.resize(out_size, Image.LANCZOS, box=box)


# --- step 3: SeedVR2 -------------------------------------------------------
# SeedVR2's 4x output has a boundary artefact in the last source pixel (the last
# 2 columns / 1-2 rows of the 420x660 deliverable: a dark off-by-one row/column
# plus a bright line next to it).  Mirror-pad the 210x330 original before the
# upscale, then crop the padded part off after PST -> BOX, so the model sees a
# mirrored continuation at the picture border (thierbig, issue #43).
SEEDVR2_MIRROR_PAD = 16


def mirror_pad(rgb: np.ndarray, pad: int) -> np.ndarray:
    """Mirror-pad an HxWx3 uint8 array by `pad` pixels on all sides."""
    return np.pad(rgb, ((pad, pad), (pad, pad), (0, 0)), mode="reflect")


def cmd_upscale(args) -> int:
    """Extract the IWD2 originals and run SeedVR2 -> PST -> 420x660 for fall-throughs."""
    game_dir = os.path.expanduser(args.game)
    hd = Path(os.path.expanduser(args.hd))
    work = Path(os.path.expanduser(args.work))
    pad = args.pad
    (work / "inputs").mkdir(parents=True, exist_ok=True)
    (work / "seedvr2" / "x4_raw").mkdir(parents=True, exist_ok=True)
    (work / "seedvr2" / "x4_pst").mkdir(parents=True, exist_ok=True)
    (work / "seedvr2" / "x2").mkdir(parents=True, exist_ok=True)
    metrics_path = work / "seedvr2" / "metrics.json"
    metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    ledger = load_ledger()
    ids = seedvr2_ids(ledger)
    if args.only:
        only = {x.strip().upper() for x in args.only.split(",") if x.strip()}
        ids = [x for x in ids if x in only]
    gd = GameData(game_dir)
    # import the pilot's client/colour-correction
    sys.path.insert(0, str(_HERE / "seedvr2"))
    import seedvr_client
    import postproc

    rc = 0
    for pid in ids:
        final_path = work / "seedvr2" / "x2" / f"{pid}_L.png"
        if final_path.exists() and not args.force:
            print(f"[upscale] {pid}: exists, skipped (use --force)", flush=True)
            continue
        orig = read_game_rgb(gd, pid + "_L.BMP")
        assert orig.shape[:2] == (330, 210), orig.shape
        padded = mirror_pad(orig, pad)
        assert padded.shape[:2] == (330 + 2 * pad, 210 + 2 * pad), padded.shape
        src_png = work / "inputs" / f"{pid}_L.png"
        Image.fromarray(padded, "RGB").save(src_png)
        raw_path = work / "seedvr2" / "x4_raw" / f"{pid}.png"
        t0 = time.time()
        try:
            info = seedvr_client.run_image(
                src_png, raw_path, model="7b", color_correction="none",
                seed=SEEDVR2_SEED, scale=4, timeout=args.timeout,
                prefix=f"portraits/{pid}",
            )
        except Exception as exc:
            print(f"[upscale] {pid}: FAILED {exc}", flush=True)
            rc = 1
            continue
        raw = Image.open(raw_path)
        want_raw = ((210 + 2 * pad) * 4, (330 + 2 * pad) * 4)
        if raw.size != want_raw:
            print(f"[upscale] {pid}: unexpected raw size {raw.size} (want {want_raw})", flush=True)
            rc = 1
            continue
        up_rgb = np.asarray(raw.convert("RGB"))
        pst_padded = postproc.true_colours(up_rgb, padded, sigma=2.0)
        cp = pad * 4
        pst = pst_padded[cp:cp + 330 * 4, cp:cp + 210 * 4]
        assert pst.shape[:2] == (330 * 4, 210 * 4), pst.shape
        Image.fromarray(pst, "RGB").save(work / "seedvr2" / "x4_pst" / f"{pid}.png")
        final_im = Image.fromarray(pst, "RGB").resize(L_SIZE, Image.BOX)
        final_im.save(final_path)
        out_rgb = np.asarray(final_im)
        cm = compare_metrics(out_rgb, orig)
        entry = {
            "id": pid,
            "input": str(src_png), "raw": str(raw_path),
            "x4_pst": str(work / "seedvr2" / "x4_pst" / f"{pid}.png"),
            "final_420x660": str(final_path),
            "seed": SEEDVR2_SEED,
            "mirror_pad_px": pad,
            "padded_input_size": [210 + 2 * pad, 330 + 2 * pad],
            "recipe": (f"mirror-pad original 210x330 by {pad} px all sides -> SeedVR2 7B INT8, scale 4, "
                       "lanczos pre-resize, euler/simple 1 step, cfg 1.0, denoise 1.0, tile 512/128, "
                       f"color_correction=none -> PST true_colours sigma=2.0 source px on the padded pair -> "
                       f"crop the {pad * 4} px padded border (x4) -> 2x BOX downsample to 420x660"),
            "raw_size": list(raw.size), "raw_mode": raw.mode,
            "run": info, "wall_s": round(time.time() - t0, 2),
            "sha256_final_png": sha256_file(final_path),
            "metrics_vs_game_L": cm,
        }
        metrics[pid] = entry
        metrics_path.write_text(json.dumps(metrics, indent=1))
        print(f"[upscale] {pid}: {info['elapsed_s']}s raw {raw.size} {raw.mode} "
              f"MAE {cm['mae']} PSNR {cm['psnr']} SSIM {cm['ssim']}", flush=True)
    return rc


# --- build pack ------------------------------------------------------------
def _write_readme_and_credits(pack_dir: Path, manifest: dict, ledger: dict) -> None:
    summ = manifest["summary"]
    lines = []
    lines.append("# IWD2 portrait pack — all 83 portraits\n")
    lines.append("Derived from Icewind Dale II's own portrait art (fan work, non-commercial, free, "
                 "not for sale; only useful with your own copy of the game).\n")
    lines.append("## Layout\n")
    lines.append("- `<ID>_L.BMP` — 420x660, 24-bit uncompressed BMP (large / character-record portrait).")
    lines.append("- `<ID>_S.BMP` — 42x42, 24-bit uncompressed BMP (side-bar portrait). "
                 "The original IWD2 `_S` crop is carried unchanged: the IWD2 L and S crops differ, "
                 "42x42 is already native, and no higher-resolution side-bar source exists; the "
                 "ledger procedure says to keep the original S when no candidate improves readability.")
    lines.append("- Keys are the original `ARTport.bif` resource names (`<ID>_L`, `<ID>_S`), so the files "
                 "can replace the game resources one-for-one.\n")
    lines.append(f"## Summary\n")
    lines.append(f"- Total: **{summ['total']}** portraits (`_L` + `_S` pairs) = 166 BMP files.")
    lines.append(f"- Beamdog / IWD:EE 420x660: **{summ['by_source']['beamdog']}**")
    lines.append(f"- Artist higher-resolution sources (cropped/scaled to 420x660): **{summ['by_source']['artist']}**")
    lines.append(f"- SeedVR2 7B INT8 + PST upscales (420x660): **{summ['by_source']['seedvr2']}** "
                 f"(13 with no hi-res source + 1 fall-through `2MHUM4`)")
    lines.append("- Not done: the 6 Will Scarlett Ohara new-character extras (optional later; they would be "
                 "new characters beside the originals, never replacements).\n")
    lines.append("## Credits\n")
    lines.append("| source | portraits | credit | source URL |")
    lines.append("|---|---:|---|---|")
    counts = summ["by_group"]
    for group, credit in [
        ("beamdog", CREDITS["beamdog"]),
        ("justin_sweet_site", CREDITS["justin_sweet_site"]),
        ("justin_sweet_old_gallery", CREDITS["justin_sweet_old_gallery"]),
        ("gog_artworks", CREDITS["gog_artworks"]),
        ("press_icewinddale", CREDITS["press_icewinddale"]),
        ("seedvr2", CREDITS["seedvr2"]),
    ]:
        lines.append(f"| {group} | {counts.get(group, 0)} | {credit} | {URLS[group]} |")
    lines.append("")
    lines.append("All 83 were obtained on 2026-12-26 from ineth's public community collection linked in the "
                 "Beamdog forum thread (" + COMMUNITY_DRIVE + "), which mirrors the original sources above. "
                 "The original sites were checked: justinsweet.com/?page_id=515 no longer hosts the "
                 "gallery images, www.justinsweet.com/GALLERY/ is 404, press.icewinddale.com does not "
                 "resolve, and the GOG Artworks bonus requires a GOG purchase; the community mirror "
                 "was used for all source files. Per-file URL, source file, transform and SHA-256 are "
                 "in `manifest.json`.\n")
    lines.append("SeedVR2 outputs are derived from IWD2 game art with an Apache-2.0 model "
                 "(see `pipeline/experiments/seedvr2.md`); they are generative (added fine detail is "
                 "invented, not recovered) and were reviewed against the originals in "
                 "`pack/review/portraits/`.\n")
    (pack_dir / "README.md").write_text("\n".join(lines) + "\n")

    cred = ["# Portrait pack credits\n"]
    cred.append("| source | count | credit | original source |")
    cred.append("|---|---:|---|---|")
    for group, credit in [
        ("beamdog", CREDITS["beamdog"]),
        ("justin_sweet_site", CREDITS["justin_sweet_site"]),
        ("justin_sweet_old_gallery", CREDITS["justin_sweet_old_gallery"]),
        ("gog_artworks", CREDITS["gog_artworks"]),
        ("press_icewinddale", CREDITS["press_icewinddale"]),
        ("seedvr2", CREDITS["seedvr2"]),
    ]:
        cred.append(f"| {group} | {counts.get(group, 0)} | {credit} | {URLS[group]} |")
    cred.append("")
    cred.append("Community collection mirror: " + BEAMDOG_THREAD + " — " + COMMUNITY_DRIVE)
    cred.append("")
    cred.append("`_S.BMP` (42x42) files are the original IWD2 sidebar portraits, unchanged.")
    (pack_dir / "CREDITS.md").write_text("\n".join(cred) + "\n")


def cmd_build(args) -> int:
    game_dir = os.path.expanduser(args.game)
    hd = Path(os.path.expanduser(args.hd))
    sources = Path(os.path.expanduser(args.sources)) if args.sources else hd / "portraits" / "sources" / "higher_resolution"
    work = Path(os.path.expanduser(args.work)) if args.work else hd / "portraits"
    pack_dir = Path(args.pack).expanduser() if args.pack else _REPO / "pack" / "portraits"
    review_dir = Path(args.review).expanduser() if args.review else _REPO / "pack" / "review" / "portraits"
    metrics_path = Path(args.metrics).expanduser() if args.metrics else _REPO / "pipeline" / "experiments" / "portraits-pack-metrics.json"
    archive_zip = Path(os.path.expanduser(args.archive_zip)) if args.archive_zip else hd / "portraits" / "sources" / "higher_resolution.zip"
    archive_sha = sha256_file(archive_zip) if archive_zip.exists() else "not present in build environment"
    pack_dir.mkdir(parents=True, exist_ok=True)
    review_dir.mkdir(parents=True, exist_ok=True)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    gd = GameData(game_dir)
    ledger = load_ledger()
    by_id = {p["id"]: p for p in ledger["portraits"]}
    seed_metrics = {}
    sp = work / "seedvr2" / "metrics.json"
    if sp.exists():
        seed_metrics = json.loads(sp.read_text())

    entries = []
    by_group = {}
    by_source = {"beamdog": 0, "artist": 0, "seedvr2": 0}
    detail_metrics = {"generated_by": "pipeline/portrait_pack.py", "date": ACCESSED,
                      "sources_dir": str(sources), "portraits": {}}

    for pid in sorted(by_id):
        led = by_id[pid]
        category = led["source_category"]
        src_kind = source_for(pid, category)
        game_l = read_game_rgb(gd, pid + "_L.BMP")
        game_s_bytes = gd.load(pid + "_S.BMP").data
        # validate original S
        assert decode_bmp(game_s_bytes).width == 42
        # package S: original crop, byte-identical
        s_path = pack_dir / f"{pid}_S.BMP"
        s_path.write_bytes(game_s_bytes)
        l_path = pack_dir / f"{pid}_L.BMP"

        if src_kind == "beamdog":
            src_path = sources / "from_iwdee" / f"{pid}_L.BMP"
            src_bytes = src_path.read_bytes()
            info = verify_bytes_bmp(src_bytes, L_SIZE)
            out_rgb = decode_bmp(src_bytes).pixels[..., :3].copy()
            l_path.write_bytes(src_bytes)
            transform = {
                "type": "identity",
                "detail": "native 420x660 24-bit BMP from IWD:EE copied byte-for-byte (no resampling)",
                "scale_out_per_source_px": 1.0, "translate_out_px": [0.0, 0.0],
                "source_crop_box_px": [0.0, 0.0, 420.0, 660.0],
            }
            source_file = str(src_path.relative_to(sources))
            source_sha = sha256_bytes(src_bytes)
            source_url = URLS["beamdog"] + " (community mirror: " + COMMUNITY_DRIVE + ")"
            credit = CREDITS["beamdog"]
            extra = {
                "sift_alignment_vs_game_L": sift_alignment(out_rgb, game_l),
            }
            group = "beamdog"
        elif src_kind == "artist":
            meta = ARTIST[pid]
            src_path = sources / meta["file"]
            out_im = render_artist(src_path, meta, L_SIZE)
            out_rgb = np.asarray(out_im)
            l_bytes = bmp_bytes(out_rgb)
            verify_bytes_bmp(l_bytes, L_SIZE)
            l_path.write_bytes(l_bytes)
            x0, y0, x1, y1 = artist_box(meta, L_SIZE)
            transform = {
                "type": "affine_uniform_crop_scale",
                "detail": ("Pillow Lanczos resize of the source crop box to 420x660; "
                           "x_out = s*x_src + tx, y_out = s*y_src + ty"),
                "scale_out_per_source_px": meta["s"],
                "translate_out_px": [meta["tx"], meta["ty"]],
                "source_crop_box_px": [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)],
            }
            source_file = meta["file"]
            source_sha = sha256_file(src_path)
            group = meta["group"]
            source_url = URLS[group] + " (community mirror: " + COMMUNITY_DRIVE + ")"
            credit = CREDITS[group]
            extra = {"note": meta.get("note", "")}
        else:  # seedvr2
            src_path = work / "seedvr2" / "x2" / f"{pid}_L.png"
            if not src_path.exists():
                raise SystemExit(f"missing SeedVR2 output for {pid}: {src_path} (run `upscale` first)")
            out_im = Image.open(src_path).convert("RGB")
            assert out_im.size == L_SIZE, (pid, out_im.size)
            out_rgb = np.asarray(out_im)
            l_bytes = bmp_bytes(out_rgb)
            verify_bytes_bmp(l_bytes, L_SIZE)
            l_path.write_bytes(l_bytes)
            sm = seed_metrics.get(pid, {})
            pad = int(sm.get("mirror_pad_px", SEEDVR2_MIRROR_PAD))
            transform = {
                "type": "seedvr2_mirrorpad_pst_box",
                "detail": (f"mirror-pad the 210x330 original by {pad} px on all sides (edge fix for issue #43) "
                           "-> SeedVR2 7B INT8 x4 raw (lanczos x4 pre-resize, seed 959948902156062, "
                           "euler/simple 1 step, cfg 1.0, denoise 1.0, tile 512/128, "
                           "color_correction=none) -> PST true_colours low-frequency correction "
                           f"(sigma=2.0 source px, on the padded pair) -> crop the {pad * 4} px padded "
                           "border at x4 -> 2x BOX downsample to 420x660"),
                "scale_out_per_source_px": 2.0,
                "translate_out_px": [0.0, 0.0],
                "source_crop_box_px": [0.0, 0.0, 210.0, 330.0],
                "mirror_pad_px": pad,
            }
            source_file = f"local game ARTport.bif {pid}_L (210x330)"
            source_sha = led["resources"]["L"]["sha256"]
            group = "seedvr2"
            source_url = URLS["seedvr2"]
            credit = CREDITS["seedvr2"]
            extra = {"seedvr2_metrics": sm.get("metrics_vs_game_L", {})}
        cm = compare_metrics(out_rgb, game_l)
        l_sha = sha256_file(l_path)
        s_sha = sha256_file(s_path)
        by_group[group] = by_group.get(group, 0) + 1
        by_source[src_kind] += 1
        entry = {
            "id": pid,
            "source": src_kind,
            "source_group": group,
            "category": category,
            "credit": credit,
            "url": source_url,
            "original_source": URLS[group],
            "source_file": source_file,
            "source_sha256": source_sha,
            "transform": transform,
            "sha256": l_sha,
            "files": {
                "L": {"file": f"{pid}_L.BMP", "width": 420, "height": 660, "bit_count": 24,
                      "bytes": l_path.stat().st_size, "sha256": l_sha},
                "S": {"file": f"{pid}_S.BMP", "width": 42, "height": 42, "bit_count": 24,
                      "bytes": s_path.stat().st_size, "sha256": s_sha,
                      "note": "original IWD2 sidebar crop, byte-identical (unchanged)"},
            },
            "verification": {
                "metrics_vs_game_L_1x_box": cm,
                **extra,
            },
        }
        entries.append(entry)
        detail_metrics["portraits"][pid] = {
            "source": src_kind, "source_group": group,
            "transform": transform,
            "metrics_vs_game_L_1x_box": cm,
            "verification_extra": extra,
            "sha256_L": l_sha, "sha256_S": s_sha,
        }
        print(f"[build] {pid:7s} {src_kind:8s} {group:24s} MAE {cm['mae']:6.2f} SSIM {cm['ssim']:.4f} "
              f"sha {l_sha[:12]}", flush=True)

    manifest = {
        "schema_version": 1,
        "generated_by": "pipeline/portrait_pack.py",
        "date": ACCESSED,
        "issue": "thierbig/iwd2r-hd-pack#31",
        "game": {
            "path_relative": "~/.local/share/iwd2r/game",
            "chitin_key_sha256": "4e157c811ffe059f65a2d1135a5c85b550796b3e98c6b848c49107c87d5ed531",
            "original_L": "210x330 24-bit BMP; original_S: 42x42 24-bit BMP",
        },
        "pack": {
            "dir": "pack/portraits",
            "keys": "original ARTport.bif resource names <ID>_L, <ID>_S",
            "L": "420x660 24-bit uncompressed BMP",
            "S": "42x42 24-bit uncompressed BMP (original IWD2 sidebar crop carried unchanged)",
        },
        "summary": {
            "total": len(entries),
            "L_files": len(entries), "S_files": len(entries),
            "by_source": by_source,
            "by_group": dict(sorted(by_group.items())),
            "fallthroughs_to_seedvr2": sorted(REJECTED_ARTIST.keys()),
            "not_done": {
                "will_scarlett_ohara_extras": {"count": 6, "status": "not done",
                                               "note": "optional later: six new-character portraits by Will Scarlett Ohara (permission with credit); add beside originals, never replace; the 83 come first"},
            },
        },
        "sources": {
            "accessed": ACCESSED,
            "community_thread": BEAMDOG_THREAD,
            "community_mirror": COMMUNITY_DRIVE,
            "note": ("Original sites checked 2026-12-26: justinsweet.com/?page_id=515 no longer hosts the "
                     "gallery images; www.justinsweet.com/GALLERY/ 404; press.icewinddale.com does not "
                     "resolve; GOG Artworks bonus requires a GOG purchase. Files were obtained from "
                     "ineth's public community collection (Yandex Disk mirror linked in the Beamdog "
                     "thread, archive higher_resolution.zip, 64,484,340 B; sha256 "
                     + archive_sha + ")."),
            "groups": {
                "beamdog": {"credit": CREDITS["beamdog"], "url": URLS["beamdog"],
                            "source_dir": "from_iwdee", "format": "420x660 24-bit BMP, unchanged"},
                "justin_sweet_site": {"credit": CREDITS["justin_sweet_site"], "url": URLS["justin_sweet_site"]},
                "justin_sweet_old_gallery": {"credit": CREDITS["justin_sweet_old_gallery"], "url": URLS["justin_sweet_old_gallery"]},
                "gog_artworks": {"credit": CREDITS["gog_artworks"], "url": URLS["gog_artworks"]},
                "press_icewinddale": {"credit": CREDITS["press_icewinddale"], "url": URLS["press_icewinddale"]},
                "seedvr2": {"credit": CREDITS["seedvr2"], "url": URLS["seedvr2"],
                            "recipe": "pipeline/experiments/seedvr2.md",
                            "seed": SEEDVR2_SEED, "colour_correction": "pst true_colours sigma=2.0",
                            "target": "420x660", "model": "seedvr2_7b_int8_convrot.safetensors"},
            },
        },
        "rejected_sources": [
            {"id": pid, "group": m["group"], "file": m["file"], "url": URLS[m["group"]],
             "reason": m["reason"], "fit_scale": m["s"], "fit_tx": m["tx"], "fit_ty": m["ty"]}
            for pid, m in REJECTED_ARTIST.items()
        ],
        "portraits": entries,
    }
    (pack_dir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    _write_readme_and_credits(pack_dir, manifest, ledger)
    detail_metrics["summary"] = manifest["summary"]
    detail_metrics["rejected_sources"] = manifest["rejected_sources"]
    metrics_path.write_text(json.dumps(detail_metrics, indent=1) + "\n")
    print(f"[build] wrote {len(entries)} portraits to {pack_dir}", flush=True)
    print(f"[build] manifest {pack_dir / 'manifest.json'} metrics {metrics_path}", flush=True)
    return 0


# --- review sheets ---------------------------------------------------------
def _font(size: int, bold: bool = False):
    paths = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _pair_sheet(items, cols: int, title: str, scale_new_to: tuple[int, int] = (210, 330), pad: int = 12):
    """items: list of (label, orig RGB PIL, new RGB PIL) -> pair contact sheet."""
    ow, oh = orig_size = (210, 330)
    cw = ow * 2 + 8
    ch = oh
    label_h = 18
    pad = 12
    title_h = 34
    rows = (len(items) + cols - 1) // cols
    W = cols * (cw + pad) + pad
    H = title_h + rows * (ch + label_h + pad) + pad
    sheet = Image.new("RGB", (W, H), (22, 22, 26))
    d = ImageDraw.Draw(sheet)
    ftitle = _font(18, True)
    flabel = _font(13)
    if title:
        d.text((pad, 7), title, fill=(238, 238, 242), font=ftitle)
    for i, (label, orig, new) in enumerate(items):
        r, c = divmod(i, cols)
        x = pad + c * (cw + pad)
        y = title_h + r * (ch + label_h + pad)
        d.text((x, y), label, fill=(215, 215, 222), font=flabel)
        sheet.paste(orig.resize((ow, oh), Image.LANCZOS), (x, y + label_h))
        sheet.paste(new.resize(scale_new_to, Image.LANCZOS), (x + ow + 8, y + label_h))
    return sheet


def cmd_sheets(args) -> int:
    game_dir = os.path.expanduser(args.game)
    pack_dir = Path(args.pack).expanduser() if args.pack else _REPO / "pack" / "portraits"
    review_dir = Path(args.review).expanduser() if args.review else _REPO / "pack" / "review" / "portraits"
    review_dir.mkdir(parents=True, exist_ok=True)
    gd = GameData(game_dir)
    manifest = json.loads((pack_dir / "manifest.json").read_text())
    by_group: dict[str, list] = {}
    orig_cache = {}
    for e in manifest["portraits"]:
        pid = e["id"]
        if pid not in orig_cache:
            orig_cache[pid] = Image.fromarray(read_game_rgb(gd, pid + "_L.BMP"), "RGB")
        new_im = Image.fromarray(decode_bmp((pack_dir / f"{pid}_L.BMP").read_bytes()).pixels[..., :3], "RGB")
        by_group.setdefault(e["source_group"], []).append((e, orig_cache[pid], new_im))

    def make_group_sheets(group: str, prefix: str, title_fmt: str, chunk: int = 20, cols: int = 4):
        items = by_group.get(group, [])
        for n in range(0, len(items), chunk):
            part = items[n:n + chunk]
            pno = n // chunk + 1
            total = (len(items) + chunk - 1) // chunk
            title = title_fmt.format(part=pno, total=total, count=len(part),
                                     first=part[0][0]["id"], last=part[-1][0]["id"])
            items_sheet = [(f"{e['id']}  (orig 210x330 | new 420x660 shown 1x)", o, nn) for e, o, nn in part]
            im = _pair_sheet(items_sheet, cols=cols, title=title)
            suffix = f"_{pno}" if total > 1 else ""
            out = review_dir / f"{prefix}{suffix}.png"
            im.save(out)
            print(f"[sheets] {out.name} {im.size} {out.stat().st_size/1e6:.2f} MB", flush=True)

    only = {x.strip() for x in (args.only or "").split(",") if x.strip()}
    want = lambda key: not only or key in only
    if want("step1"):
        make_group_sheets("beamdog", "step1_beamdog", "Step 1 — Beamdog / IWD:EE 420x660 ({part}/{total}: {count} portraits, {first}..{last})",
                          chunk=20, cols=4)
    if want("step2"):
        make_group_sheets("justin_sweet_site", "step2a_justin_sweet_site", "Step 2a — Justin Sweet site ({count} portraits)",
                          chunk=20, cols=4)
        make_group_sheets("justin_sweet_old_gallery", "step2b_justin_sweet_old_gallery", "Step 2b — Justin Sweet old gallery ({count} portraits)",
                          chunk=20, cols=4)
        make_group_sheets("gog_artworks", "step2c_gog_artworks", "Step 2c — GOG IWD2 Artworks bonus ({count} portraits)",
                          chunk=20, cols=4)
        make_group_sheets("press_icewinddale", "step2d_press_icewinddale", "Step 2d — press.icewinddale.com ({count} portraits)",
                          chunk=20, cols=4)
    if want("step3"):
        make_group_sheets("seedvr2", "step3_seedvr2", "Step 3 — SeedVR2 7B INT8 + PST upscales ({part}/{total}: {count} portraits, {first}..{last})",
                          chunk=16, cols=4)

    # Combined all-83 overview: original next to new at 105x165, 8 columns
    all_items = []
    for e in manifest["portraits"]:
        pid = e["id"]
        orig = orig_cache[pid]
        new_im = Image.fromarray(decode_bmp((pack_dir / f"{pid}_L.BMP").read_bytes()).pixels[..., :3], "RGB")
        all_items.append((e["source"], orig.resize((105, 165), Image.LANCZOS), new_im.resize((105, 165), Image.LANCZOS)))
    if want("all83"):
        cols = 8
        pad = 10; tw, th = 105, 165; cw = tw * 2 + 4; lh = 16
        rows = (len(all_items) + cols - 1) // cols
        W = cols * (cw + pad) + pad; H = 34 + rows * (th + lh + pad) + pad
        sheet = Image.new("RGB", (W, H), (22, 22, 26)); d = ImageDraw.Draw(sheet)
        d.text((pad, 7), "All 83 portraits — original IWD2 210x330 next to new 420x660 (both shown at 105x165)", fill=(238, 238, 242), font=_font(18, True))
        for i, (src, o, n) in enumerate(all_items):
            r, c = divmod(i, cols)
            x = pad + c * (cw + pad); y = 34 + r * (th + lh + pad)
            pid = manifest["portraits"][i]["id"]
            d.text((x, y), f"{pid} ({src})", fill=(210, 210, 216), font=_font(11))
            sheet.paste(o, (x, y + lh)); sheet.paste(n, (x + tw + 4, y + lh))
        out = review_dir / "all83_original_next_to_new.png"
        sheet.save(out)
        print(f"[sheets] {out.name} {sheet.size} {out.stat().st_size/1e6:.2f} MB", flush=True)

    # Step 3 detail: original 210x330 shown nearest x2 (420x660) next to new 420x660, face/torso crop
    # (full-size pair in 2 columns; 14 pairs -> 2 sheets of 7)
    items = by_group.get("seedvr2", []) if want("step3") else []
    for chunk_no in range(0, len(items), 7):
        part = items[chunk_no:chunk_no + 7]
        cols = 2; cw = 420 * 2 + 8; ch = 660; lh = 18; pad = 12; title_h = 34
        rows = (len(part) + cols - 1) // cols
        W = cols * (cw + pad) + pad; H = title_h + rows * (ch + lh + pad) + pad
        sh = Image.new("RGB", (W, H), (22, 22, 26)); dr = ImageDraw.Draw(sh)
        pno = chunk_no // 7 + 1; total = (len(items) + 6) // 7
        dr.text((pad, 7), f"Step 3 SeedVR2 details {pno}/{total} — original 210x330 nearest x2 | new 420x660 (native pixels)",
                fill=(238, 238, 242), font=_font(17, True))
        for j, (e, o, nn) in enumerate(part):
            r, c = divmod(j, cols)
            x = pad + c * (cw + pad); y = title_h + r * (ch + lh + pad)
            dr.text((x, y), f"{e['id']}  (left: original nearest x2; right: SeedVR2+PST 420x660)", fill=(215, 215, 222), font=_font(13))
            sh.paste(o.resize((420, 660), Image.NEAREST), (x, y + lh))
            sh.paste(nn, (x + 428, y + lh))
        out = review_dir / f"step3_seedvr2_details_{pno}.png"
        sh.save(out)
        print(f"[sheets] {out.name} {sh.size} {out.stat().st_size/1e6:.2f} MB", flush=True)

    # Sidebar S sheet (original kept) — 83 originals at 4x nearest, 10 columns
    # (included so the unchanged S choice is visible in the review directory)
    if want("s"):
        s_items = []
        for e in manifest["portraits"]:
            pid = e["id"]
            s_im = Image.fromarray(decode_bmp((pack_dir / f"{pid}_S.BMP").read_bytes()).pixels[..., :3], "RGB")
            s_items.append((pid, s_im))
        cols = 10; cell = 42 * 3 + 8; pad = 8; lh = 14; title_h = 32
        rows = (len(s_items) + cols - 1) // cols
        W = cols * (cell + pad) + pad; H = title_h + rows * (42 * 3 + lh + pad) + pad
        sh = Image.new("RGB", (W, H), (22, 22, 26)); dr = ImageDraw.Draw(sh)
        dr.text((pad, 7), "Sidebar _S 42x42 — original IWD2 crop kept unchanged (all 83, shown 3x nearest)", fill=(238, 238, 242), font=_font(17, True))
        for i, (pid, s_im) in enumerate(s_items):
            r, c = divmod(i, cols)
            x = pad + c * (cell + pad); y = title_h + r * (42 * 3 + lh + pad)
            dr.text((x, y), pid, fill=(210, 210, 216), font=_font(11))
            sh.paste(s_im.resize((42 * 3, 42 * 3), Image.NEAREST), (x, y + lh))
        out = review_dir / "s_original_kept.png"
        sh.save(out)
        print(f"[sheets] {out.name} {sh.size} {out.stat().st_size/1e6:.2f} MB", flush=True)

    # Rejected artist source detail (2MHUM4) so the fall-through is visible.
    sources = Path(args.sources).expanduser() if args.sources else Path(os.path.expanduser(args.hd)) / "portraits" / "sources" / "higher_resolution"
    rejected_items = REJECTED_ARTIST.items() if want("step2") else []
    for pid, meta in rejected_items:
        src_path = sources / meta["file"]
        if not src_path.exists():
            continue
        orig = orig_cache[pid]
        rej = render_artist(src_path, meta, L_SIZE).resize((210, 330), Image.LANCZOS)
        full = Image.open(src_path).convert("RGB")
        full.thumbnail((330, 330), Image.LANCZOS)
        new_im = Image.fromarray(decode_bmp((pack_dir / f"{pid}_L.BMP").read_bytes()).pixels[..., :3], "RGB")
        cells = [("game original 210x330", orig), ("rejected justinsweet.com crop (fit)", rej),
                 ("rejected source (full painting)", full), ("delivered SeedVR2+PST (1x)", new_im.resize((210, 330), Image.LANCZOS))]
        W = sum(im.width for _, im in cells) + 12 * (len(cells) + 1)
        H = 330 + 60
        sh = Image.new("RGB", (W, H), (22, 22, 26)); dr = ImageDraw.Draw(sh)
        dr.text((12, 8), f"{pid} — artist source rejected (different version: two extra helmets, different crop/tone); fell through to step 3", fill=(238, 238, 242), font=_font(15, True))
        x = 12
        for label, im in cells:
            dr.text((x, 36), label, fill=(210, 210, 216), font=_font(11))
            sh.paste(im, (x, 52))
            x += im.width + 12
        out = review_dir / f"step2_rejected_{pid}.png"
        sh.save(out)
        print(f"[sheets] {out.name} {sh.size} {out.stat().st_size/1e6:.2f} MB", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game", default=DEFAULT_GAME)
    ap.add_argument("--hd", default=DEFAULT_HD)
    sub = ap.add_subparsers(dest="cmd", required=True)

    up = sub.add_parser("upscale", help="run SeedVR2 + PST for fall-through portraits")
    up.add_argument("--only", default="")
    up.add_argument("--force", action="store_true")
    up.add_argument("--work", default=str(Path(os.path.expanduser(DEFAULT_HD)) / "portraits"))
    up.add_argument("--pad", type=int, default=SEEDVR2_MIRROR_PAD,
                    help="mirror padding (source px, all sides) applied before SeedVR2 and cropped after")
    up.add_argument("--timeout", type=int, default=7200)
    up.set_defaults(func=cmd_upscale)

    bd = sub.add_parser("build", help="verify sources, write pack/portraits + manifest + metrics")
    bd.add_argument("--sources", default="")
    bd.add_argument("--work", default="")
    bd.add_argument("--pack", default="")
    bd.add_argument("--review", default="")
    bd.add_argument("--metrics", default="")
    bd.add_argument("--archive-zip", default="")
    bd.set_defaults(func=cmd_build)

    sh = sub.add_parser("sheets", help="write review sheets to pack/review/portraits")
    sh.add_argument("--pack", default="")
    sh.add_argument("--review", default="")
    sh.add_argument("--sources", default="")
    sh.add_argument("--only", default="",
                    help="comma list of sheet groups to write: step1,step2,step3,all83,s (default: all)")
    sh.set_defaults(func=cmd_sheets)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
