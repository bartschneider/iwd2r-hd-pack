"""Run SeedVR2 7B INT8 (native ComfyUI, MPS) over the w19a sample bundles.

Outputs under ~/hd-exp/out/seedvr2:
  x4/<bundle>/<stem>.png        RGBA x4 master (SeedVR2 RGB + reconstructed nearest alpha; shadow black+mask)
  x2/<bundle>/<stem>.png        BOX-downsampled x2
  masks/<bundle>/..._shadow_x4.png
  variants/<name>_cc-<none|lab|pst>_x4.png   colour-correction comparison
  sheets/*.png                  review contact sheets
  metrics.json                  per-run recipe, timing, memory, QA
"""
import hashlib, json, os, sys, time
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import seedvr_client as sc
from postproc import true_colours, qa_stats, compare_to_source, downscale_box, checker_bg, compose_on, contact_sheet

HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))
SAMPLES = Path(os.environ.get("HD_SAMPLES", str(HD_EXP / "samples")))
OUT = Path(os.environ.get("HD_SEEDVR2_OUT", str(HD_EXP / "out" / "seedvr2")))
WORK = Path(os.environ.get("HD_SEEDVR2_WORK", str(HD_EXP / "work" / "seedvr2")))
INPUTS = WORK / "inputs"
RAW = WORK / "raw"
for d in [OUT / "x4", OUT / "x2", OUT / "masks", OUT / "variants", OUT / "sheets", INPUTS, RAW]:
    d.mkdir(parents=True, exist_ok=True)
META = json.loads((SAMPLES / "meta.json").read_text())
METRICS_PATH = OUT / "metrics.json"
RECIPES = {
    "model": "seedvr2_7b_int8_convrot.safetensors",
    "model_sha256": "5aa0d25fc9d35e449b659d0c9a5dcb22e2a4fa04032101b95a39da42b32c1be6",
    "vae": "seedvr2_ema_vae_fp16.safetensors",
    "vae_sha256": "20678548f420d98d26f11442d3528f8b8c94e57ee046ef93dbb7633da8612ca1",
    "scale": 4, "seed": sc.SEED, "steps": 1, "cfg": 1.0, "sampler": "euler", "scheduler": "simple",
    "denoise": 1.0, "pre_resize": "lanczos x4", "tile": 512, "overlap": 128,
    "weight_dtype": "default (INT8 convrot, bf16 manual cast)", "device": "mps",
}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_metrics():
    if METRICS_PATH.exists():
        return json.loads(METRICS_PATH.read_text())
    return {"recipe": RECIPES, "runs": {}}


def save_metrics(m):
    tmp = METRICS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, indent=1))
    os.replace(tmp, METRICS_PATH)


def up_nearest(mask_bool, k=4):
    im = Image.fromarray(mask_bool.astype(np.uint8) * 255, "L")
    return np.asarray(im.resize((im.width * k, im.height * k), Image.NEAREST)) > 127


def make_input_rgb(src_rgba, fill="nearest", shadow_active=False):
    """RGB for inference, hard coverage mask, shadow mask."""
    rgb = src_rgba[..., :3].copy()
    alpha = src_rgba[..., 3] > 127
    shadow = alpha & (rgb.max(-1) == 0) if shadow_active else np.zeros(alpha.shape, bool)
    fill_mask = (~alpha) | shadow
    if fill == "black":
        rgb[fill_mask] = 0
    else:
        valid = ~fill_mask
        if valid.any() and fill_mask.any():
            from scipy import ndimage as ndi
            idx = ndi.distance_transform_edt(fill_mask, return_distances=False, return_indices=True)
            rgb[fill_mask] = rgb[idx[0][fill_mask], idx[1][fill_mask]]
        elif fill_mask.all():
            rgb[:] = 0
    return rgb, alpha, shadow


def comfy_run(bundle, stem, in_rgb, cc, metrics):
    """Run one inference (cached by input+cc), return (raw_rgb_uint8, run_info)."""
    rec_key = f"{bundle}/{stem}" if cc == "none" else f"inference|{bundle}/{stem}|{cc}"
    raw_dir = RAW / bundle
    raw_dir.mkdir(parents=True, exist_ok=True)
    in_path = INPUTS / f"{bundle}__{stem}.png"
    Image.fromarray(in_rgb, "RGB").save(in_path)
    raw_path = raw_dir / f"{stem}__cc-{cc}.png"
    cached = rec_key in metrics["runs"] and raw_path.exists()
    if cached:
        return np.asarray(Image.open(raw_path).convert("RGB")), metrics["runs"][rec_key], True
    info = sc.run_image(in_path, raw_path, model="7b", color_correction=cc, scale=4, tile=512, overlap=128,
                        prefix=f"sv2/{bundle}_{stem}_{cc}")
    raw = np.asarray(Image.open(raw_path).convert("RGB"))
    h, w = in_rgb.shape[:2]
    assert raw.shape[:2] == (h * 4, w * 4), f"unexpected size {raw.shape} for {in_rgb.shape}"
    info.update({"bundle": bundle, "stem": stem, "input_rgb_sha256": hashlib.sha256(in_rgb.tobytes()).hexdigest(),
                 "raw_output_sha256": sha256_file(raw_path), "input_size": [w, h], "output_size": [w * 4, h * 4]})
    if cc != "none":
        metrics["runs"][rec_key] = dict(info)
    return raw, info, False


def finish_master(bundle, stem, raw_rgb, src_rgba, alpha, shadow, metrics, base_info, extra=None):
    k = 4
    a4 = up_nearest(alpha, k)
    rgb4 = raw_rgb.copy()
    if shadow is not None and shadow.any():
        sh4 = up_nearest(shadow, k)
        rgb4[sh4] = 0
        mpath = OUT / "masks" / bundle / f"{stem}__shadow_x4.png"
        mpath.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(sh4.astype(np.uint8) * 255, "L").save(mpath)
    master = np.dstack([rgb4, a4.astype(np.uint8) * 255])
    x4_dir = OUT / "x4" / bundle
    x2_dir = OUT / "x2" / bundle
    x4_dir.mkdir(parents=True, exist_ok=True)
    x2_dir.mkdir(parents=True, exist_ok=True)
    x4_path = x4_dir / f"{stem}.png"
    Image.fromarray(master, "RGBA").save(x4_path)
    x2 = np.asarray(downscale_box(Image.fromarray(master, "RGBA"), 2))
    x2_path = x2_dir / f"{stem}.png"
    Image.fromarray(x2, "RGBA").save(x2_path)
    qa_raw = qa_stats(raw_rgb)
    qa_master = qa_stats(master)
    cmp = compare_to_source(src_rgba, master, k)
    rec = {"bundle": bundle, "stem": stem, "master": str(x4_path.relative_to(OUT)), "x2": str(x2_path.relative_to(OUT)),
           "master_sha256": sha256_file(x4_path), "qa_raw": qa_raw, "qa_master": qa_master, "compare_1x": cmp,
           "elapsed_s": base_info.get("elapsed_s"), "peak_rss_gb": base_info.get("peak_rss_gb"),
           "peak_footprint_gb": base_info.get("peak_footprint_gb"), "raw_output_sha256": base_info.get("raw_output_sha256")}
    if extra:
        rec.update(extra)
    return rec, master, x2


def run_item(bundle, stem, src_file, fill="nearest", shadow_active=False, metrics=None, variants=False):
    src = Image.open(SAMPLES / src_file)
    src_rgba = np.array(src.convert("RGBA"), copy=True)
    if src.mode == "RGB":
        src_rgba[..., 3] = 255
    in_rgb, alpha, shadow = make_input_rgb(src_rgba, fill=fill, shadow_active=shadow_active)
    key = f"{bundle}/{stem}"
    raw, info, was_cached = comfy_run(bundle, stem, in_rgb, "none", metrics)
    rec, master, x2 = finish_master(bundle, stem, raw, src_rgba, alpha, shadow, metrics, info)
    rec["fill"] = fill
    rec["shadow_active"] = shadow_active
    rec["cached"] = was_cached
    metrics["runs"][key] = rec
    save_metrics(metrics)
    print(f"[{key}] elapsed={rec['elapsed_s']}s fp={rec['peak_footprint_gb']}GB qa_ok={rec['qa_master']['ok']} "
          f"mae={rec['compare_1x']['mae_1x']} psnr={rec['compare_1x']['psnr_1x']} ssim={rec['compare_1x']['ssim_1x']} cached={was_cached}", flush=True)
    if variants:
        run_variants(bundle, stem, src_rgba, in_rgb, alpha, shadow, raw, metrics, key)
    return rec, master, x2, src_rgba


def run_variants(bundle, stem, src_rgba, in_rgb, alpha, shadow, base_raw, metrics, key):
    # LAB via ComfyUI SeedVR2PostProcessing color_correction_method=lab
    lab_raw, lab_info, cached_lab = comfy_run(bundle, stem, in_rgb, "lab", metrics)
    save_metrics(metrics)
    # PST-style low-frequency correction applied post hoc to the "none" raw output
    pst_raw = true_colours(base_raw, in_rgb, sigma=2.0)
    k = 4
    a4 = up_nearest(alpha, k)
    out = {}
    for cc, rgb4, info in [("none", base_raw, metrics["runs"][key]), ("lab", lab_raw, lab_info), ("pst", pst_raw, None)]:
        rgb = rgb4.copy()
        if shadow is not None and shadow.any():
            sh4 = up_nearest(shadow, k)
            rgb[sh4] = 0
        master = np.dstack([rgb, a4.astype(np.uint8) * 255])
        vpath = OUT / "variants" / f"{bundle.replace('/', '_')}__{stem}_cc-{cc}_x4.png"
        Image.fromarray(master, "RGBA").save(vpath)
        v = {"cc": cc, "path": str(vpath.relative_to(OUT)), "sha256": sha256_file(vpath),
             "qa": qa_stats(master), "compare_1x": compare_to_source(src_rgba, master, k)}
        if info:
            v["elapsed_s"] = info.get("elapsed_s"); v["peak_footprint_gb"] = info.get("peak_footprint_gb")
        else:
            v["method"] = "post-hoc PST true_colours(sigma=2.0) applied to cc=none raw output"
        out[cc] = v
        print(f"  variant {cc}: mae={v['compare_1x']['mae_1x']} psnr={v['compare_1x']['psnr_1x']} ssim={v['compare_1x']['ssim_1x']}", flush=True)
    metrics["runs"][f"variants|{bundle}/{stem}"] = {"none": out["none"], "lab": out["lab"], "pst": out["pst"]}
    save_metrics(metrics)


def main():
    metrics = load_metrics()
    t0 = time.time()
    # 1. portrait: base + colour variants
    run_item("portrait", "HMF_L", "HMF_L.png", fill="nearest", metrics=metrics, variants=True)
    # 2. UI: 12 frames; variants on frame_000
    for i in range(12):
        run_item("GBTNSTD", f"frame_{i:03d}", f"GBTNSTD/frame_{i:03d}.png", fill="nearest", metrics=metrics,
                 variants=(i == 0))
    # 3. character body cycle 0 (shadow active) + variants on frame_043
    for i, e in enumerate(META["bundles"]["character"]["cycles"][0]):
        run_item("CDMB1G11", f"frame_{e:03d}", f"CDMB1G11/frame_{e:03d}.png", fill="nearest", shadow_active=True,
                 metrics=metrics, variants=(i == 0))
    # 4. equipment (axe) cycle 0
    for e in META["bundles"]["equipment"]["cycles"][0]:
        run_item("WQLAXG1", f"frame_{e:03d}", f"WQLAXG1/frame_{e:03d}.png", fill="nearest", metrics=metrics)
    # 5. spell 30 frames, black fill (additive-style effect)
    for i in range(30):
        run_item("FIREBAX", f"frame_{i:03d}", f"FIREBAX/frame_{i:03d}.png", fill="black", metrics=metrics)
    # 6. area animation 16 frames; frame 15 is 4x4 all-transparent (write empty master)
    for i in range(15):
        run_item("1000MS1", f"frame_{i:03d}", f"1000MS1/frame_{i:03d}.png", fill="nearest", metrics=metrics)
    src15 = np.asarray(Image.open(SAMPLES / "1000MS1/frame_015.png").convert("RGBA"))
    empty = np.zeros((16, 16, 4), np.uint8)
    for sub, k in [("x4", 4), ("x2", 2)]:
        p = OUT / sub / "1000MS1" / "frame_015.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.zeros((4 * k, 4 * k, 4), np.uint8), "RGBA").save(p)
    metrics["runs"]["1000MS1/frame_015"] = {"bundle": "1000MS1", "stem": "frame_015", "note": "4x4 fully transparent frame; inference skipped, empty master written",
                                            "compare_1x": compare_to_source(src15, empty, 4)}
    save_metrics(metrics)
    # 7. area crop 512x512
    rec, master, x2, src = run_item("AR1000", "area_crop", "AR1000/area_crop.png", fill="nearest", metrics=metrics)
    print(f"batch done in {time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
