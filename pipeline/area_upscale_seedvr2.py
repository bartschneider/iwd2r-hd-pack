#!/usr/bin/env python3
"""Upscale an assembled area map (pack_areas.py export output) 4x with SeedVR2 7B INT8.

    python3 pipeline/area_upscale_seedvr2.py \\
        --in ~/hd-exp/areas/ar1000/in --out ~/hd-exp/areas/ar1000/out4x \\
        --work ~/hd-exp/areas/ar1000/work --area AR1000

Takes AR1000.png and AR1000-alt.png (3200x2304, 8-bit RGB) and writes the same
names at exactly 4x (12800x9216, 8-bit RGB). The assembly is cut into
overlapping crops on one fixed grid (default 1024x1024 source px, 128 px
overlap); each crop goes through the pilot SeedVR2 7B INT8 recipe (`none`
colour correction), crops are feather-blended back into the full map, and the
PST:EE `true_colours` low-frequency colour correction (postproc.true_colours,
sigma 2.0 source px) is applied to the assembled 4x map. Same seed and same
crop grid for both maps; crops whose source pixels are identical (the alt map
only differs in the cells that have an alternate tile) reuse the cached
inference, and cells without an alternate tile are copied from AR1000.png so
the two files are byte-identical there.

Raw inference outputs are cached under --work/raw keyed by a hash of the crop
RGB + recipe, so an interrupted run resumes. Per-crop and total timings,
recipe, hashes and 1x fidelity numbers go to <out>/metrics.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE / "seedvr2"))

import pack_areas  # noqa: E402
import seedvr_client as sc  # noqa: E402
from postproc import true_colours  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
SCALE = 4


def grid_positions(size: int, crop: int, overlap: int) -> list[int]:
    """Evenly spaced crop starts covering 0..size with >= overlap px shared."""
    if size <= crop:
        return [0]
    n = math.ceil((size - crop) / (crop - overlap)) + 1
    return [round(i * (size - crop) / (n - 1)) for i in range(n)]


def crop_weight(ch: int, cw: int, overlap: int) -> np.ndarray:
    """Linear feather: 1 in the interior, ramping to 1/overlap at the crop edge."""
    ys = np.minimum(np.arange(ch) + 1, ch - np.arange(ch)).astype(np.float32)
    xs = np.minimum(np.arange(cw) + 1, cw - np.arange(cw)).astype(np.float32)
    d = np.minimum(ys[:, None], xs[None, :])
    return np.clip(d / float(overlap), 1e-3, 1.0)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def qa_map(arr: np.ndarray) -> dict:
    """qa_stats on a 118 MP map: chunked float64 means (float32 mean over >2^27
    elements loses accuracy in numpy's pairwise sum)."""
    n = arr.shape[0] * arr.shape[1]
    s = np.zeros(3, np.float64)
    s2 = np.zeros(3, np.float64)
    near_black = white = 0
    for y in range(0, arr.shape[0], 256):
        c = arr[y:y + 256].astype(np.float64)
        s += c.sum((0, 1))
        s2 += (c * c).sum((0, 1))
        near_black += int((arr[y:y + 256].max(-1) <= 2).sum())
        white += int((arr[y:y + 256].min(-1) >= 253).sum())
    mean = s / n
    var = float(s2.sum() / (3 * n) - (s.sum() / (3 * n)) ** 2)
    out = {"finite": True, "mean": [round(float(x), 2) for x in mean], "std": round(float(math.sqrt(max(var, 0.0))), 2),
           "pct_near_black": round(near_black / n * 100, 2), "pct_white": round(white / n * 100, 2)}
    out["ok"] = out["finite"] and out["std"] > 2.0 and out["pct_near_black"] < 99.0
    return out


def run_or_cache(crop_rgb: np.ndarray, run_key: str, raw_dir: Path, input_dir: Path,
                 args, runs: dict) -> tuple[np.ndarray, dict, bool]:
    h, w = crop_rgb.shape[:2]
    raw_path = raw_dir / f"{run_key}.png"
    if raw_path.exists():
        if run_key not in runs:
            runs[run_key] = {"cached_from_disk": True}
        return np.asarray(Image.open(raw_path).convert("RGB")), runs[run_key], True
    in_path = input_dir / f"{run_key}.png"
    Image.fromarray(crop_rgb, "RGB").save(in_path)
    info = sc.run_image(in_path, raw_path, model=args.model, color_correction="none", seed=args.seed,
                        scale=SCALE, tile=args.vae_tile, overlap=args.vae_overlap,
                        prefix=f"areas/{args.area}_{run_key[:12]}")
    raw = np.asarray(Image.open(raw_path).convert("RGB"))
    assert raw.shape == (h * SCALE, w * SCALE, 3), f"unexpected raw shape {raw.shape}"
    info = {"elapsed_s": info["elapsed_s"], "peak_footprint_gb": info["peak_footprint_gb"],
            "prompt_id": info["prompt_id"], "raw_sha256": sha256_file(raw_path)}
    runs[run_key] = info
    return raw, info, False


def upscale_map(name: str, src: np.ndarray, args, runs: dict, log: list):
    """Upscale one assembled map: overlapping crops -> feather blend -> PST."""
    h, w = src.shape[:2]
    H, W = h * SCALE, w * SCALE
    xs = grid_positions(w, args.crop, args.overlap)
    ys = grid_positions(h, args.crop, args.overlap)
    raw_dir = Path(args.work) / "raw"
    input_dir = Path(args.work) / "inputs"
    raw_dir.mkdir(parents=True, exist_ok=True)
    input_dir.mkdir(parents=True, exist_ok=True)
    acc = np.zeros((H, W, 3), np.float32)
    wsum = np.zeros((H, W), np.float32)
    grid = []
    for y0 in ys:
        for x0 in xs:
            ch = min(args.crop, h - y0)
            cw = min(args.crop, w - x0)
            crop = np.ascontiguousarray(src[y0:y0 + ch, x0:x0 + cw])
            key = hashlib.sha256(crop.tobytes() + f"|{ch}x{cw}|{args.model}|seed{args.seed}|s{SCALE}|"
                                 f"t{args.vae_tile}/{args.vae_overlap}".encode()).hexdigest()[:20]
            raw, info, cached = run_or_cache(crop, key, raw_dir, input_dir, args, runs)
            wt = np.repeat(np.repeat(crop_weight(ch, cw, args.overlap), SCALE, 0), SCALE, 1)
            r0, c0 = y0 * SCALE, x0 * SCALE
            acc[r0:r0 + ch * SCALE, c0:c0 + cw * SCALE] += raw.astype(np.float32) * wt[..., None]
            wsum[r0:r0 + ch * SCALE, c0:c0 + cw * SCALE] += wt
            rec = {"map": name, "x": x0, "y": y0, "size": [cw, ch], "key": key, "cached": cached,
                   "elapsed_s": info.get("elapsed_s"), "peak_footprint_gb": info.get("peak_footprint_gb")}
            grid.append(rec)
            log.append(rec)
            print(f"[{name}] crop ({x0},{y0}) {cw}x{ch} key={key} cached={cached} "
                  f"elapsed={info.get('elapsed_s')}s", flush=True)
    if not (wsum > 0).all():
        raise RuntimeError("grid left pixels uncovered")
    out = np.clip(np.round(acc / wsum[..., None]), 0, 255).astype(np.uint8)
    del acc, wsum
    t0 = time.time()
    if args.sigma > 0:
        out = true_colours(out, src, sigma=args.sigma)
    log.append({"map": name, "pst_s": round(time.time() - t0, 2)})
    print(f"[{name}] assembled {out.shape[1]}x{out.shape[0]}, PST {time.time()-t0:.1f}s", flush=True)
    return out, grid


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="indir", required=True, help="folder with <AREA>.png / <AREA>-alt.png (1x)")
    ap.add_argument("--out", required=True, help="output folder for the 4x maps")
    ap.add_argument("--work", required=True, help="scratch folder (raw crops, cache, metrics)")
    ap.add_argument("--area", default="AR1000")
    ap.add_argument("--crop", type=int, default=1024, help="source px per crop side")
    ap.add_argument("--overlap", type=int, default=128, help="source px shared by neighbouring crops")
    ap.add_argument("--model", default="7b", choices=("7b", "3b"))
    ap.add_argument("--seed", type=int, default=sc.SEED)
    ap.add_argument("--vae-tile", type=int, default=512)
    ap.add_argument("--vae-overlap", type=int, default=128)
    ap.add_argument("--sigma", type=float, default=2.0, help="PST true_colours sigma in source px (0 = off)")
    ap.add_argument("--game", default="~/.local/share/iwd2r/game", help="for the alternate-cell list")
    ap.add_argument("--jobs", type=int, default=8, help="argument forwarded to pack_areas.pack")
    a = ap.parse_args(argv)
    t_start = time.time()
    indir, outdir, work = Path(a.indir), Path(a.out), Path(a.work)
    outdir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    runs_path = work / "runs.json"
    runs = json.loads(runs_path.read_text()) if runs_path.exists() else {}
    log: list = []

    base_path = indir / f"{a.area}.png"
    alt_path = indir / f"{a.area}-alt.png"
    base = np.asarray(Image.open(base_path).convert("RGB"))
    alt = np.asarray(Image.open(alt_path).convert("RGB")) if alt_path.exists() else None
    if alt is not None and alt.shape != base.shape:
        raise SystemExit(f"{alt_path}: {alt.shape} does not match {base_path}: {base.shape}")

    # Exact alternate-cell set from the game's WED layer (same walk as pack_areas.py).
    alt_cells: set[tuple[int, int]] = set()
    if alt is not None:
        game = pack_areas.GameData(os.path.expanduser(a.game))
        layer, _ = pack_areas.area(game, a.area.upper())
        alt_cells = {(r, c) for r, c, _ in pack_areas.cells(layer, True)}
        print(f"{a.area}: {len(alt_cells)} cells with an alternate tile", flush=True)

    t_map = time.time()
    base4, grid0 = upscale_map(f"{a.area}.png", base, a, runs, log)
    runs_path.write_text(json.dumps(runs, indent=1))
    out_base = outdir / f"{a.area}.png"
    Image.fromarray(base4, "RGB").save(out_base)
    print(f"saved {out_base} ({time.time()-t_map:.1f}s)", flush=True)

    alt4 = None
    grid1 = []
    out_alt = outdir / f"{a.area}-alt.png"
    if alt is not None:
        t_alt = time.time()
        alt4, grid1 = upscale_map(f"{a.area}-alt.png", alt, a, runs, log)
        runs_path.write_text(json.dumps(runs, indent=1))
        # Cells without an alternate tile: take AR1000.png's 4x pixels verbatim.
        nh = base.shape[0] // pack_areas.TILE_SIZE
        nw = base.shape[1] // pack_areas.TILE_SIZE
        n = pack_areas.TILE_SIZE * SCALE
        copied = 0
        for r in range(nh):
            for c in range(nw):
                if (r, c) not in alt_cells:
                    alt4[r * n:(r + 1) * n, c * n:(c + 1) * n] = base4[r * n:(r + 1) * n, c * n:(c + 1) * n]
                    copied += 1
        Image.fromarray(alt4, "RGB").save(out_alt)
        print(f"saved {out_alt} ({time.time()-t_alt:.1f}s), {copied} non-alt cells copied from base", flush=True)

    # QA + fidelity at 1x
    def diff_vs_src(hd, src1):
        return round(pack_areas.difference(hd, src1), 3)

    qa = {"base": qa_map(base4),
          "base_diff_1x_mean_abs": diff_vs_src(base4, base),
          "base_1x_box_mae": round(float(np.abs(base4.reshape(base.shape[0], SCALE, base.shape[1], SCALE, 3)
                                                 .mean((1, 3), dtype=np.float32) - base).mean()), 3)}
    if alt4 is not None:
        nonalt_same = True
        for r in range(base.shape[0] // pack_areas.TILE_SIZE):
            for c in range(base.shape[1] // pack_areas.TILE_SIZE):
                if (r, c) not in alt_cells:
                    n = pack_areas.TILE_SIZE * SCALE
                    if not np.array_equal(alt4[r * n:(r + 1) * n, c * n:(c + 1) * n],
                                          base4[r * n:(r + 1) * n, c * n:(c + 1) * n]):
                        nonalt_same = False
        qa.update({"alt": qa_map(alt4),
                   "alt_diff_1x_mean_abs": diff_vs_src(alt4, alt),
                   "alt_1x_box_mae": round(float(np.abs(alt4.reshape(alt.shape[0], SCALE, alt.shape[1], SCALE, 3)
                                                          .mean((1, 3), dtype=np.float32) - alt).mean()), 3),
                   "alt_cells": len(alt_cells), "alt_nonalt_cells_identical_to_base": nonalt_same,
                   "alt_cells_changed_1x": int(sum(1 for r in range(base.shape[0] // pack_areas.TILE_SIZE)
                                                   for c in range(base.shape[1] // pack_areas.TILE_SIZE)
                                                   if (r, c) in alt_cells and
                                                   not np.array_equal(base[r*64:(r+1)*64, c*64:(c+1)*64],
                                                                      alt[r*64:(r+1)*64, c*64:(c+1)*64]))) })
    total_wall = time.time() - t_start
    fresh = [r for r in log if "elapsed_s" in r and not r.get("cached")]
    metrics = {
        "area": a.area, "input": str(indir), "output": str(outdir), "work": str(work),
        "recipe": {"model": sc.MODELS[a.model], "vae": sc.VAE, "scale": SCALE, "seed": a.seed,
                   "steps": 1, "cfg": 1.0, "sampler": "euler", "scheduler": "simple", "denoise": 1.0,
                   "pre_resize": "lanczos x4", "vae_tile": a.vae_tile, "vae_overlap": a.vae_overlap,
                   "color_correction": f"pst true_colours sigma={a.sigma}" if a.sigma > 0 else "none",
                   "sigma": a.sigma, "weight_dtype": "default (INT8 convrot, bf16 manual cast)", "device": "mps"},
        "grid": {"crop": a.crop, "overlap": a.overlap, "xs": grid_positions(base.shape[1], a.crop, a.overlap),
                 "ys": grid_positions(base.shape[0], a.crop, a.overlap), "crops_per_map": len(grid0),
                 "unique_crops_run": len(fresh)},
        "timing": {"total_wall_s": round(total_wall, 1),
                   "inference_fresh_s": round(sum(r["elapsed_s"] for r in fresh), 1),
                   "inference_fresh_n": len(fresh),
                   "mean_crop_s": round(float(np.mean([r["elapsed_s"] for r in fresh])), 1) if fresh else None,
                   "median_crop_s": round(float(np.median([r["elapsed_s"] for r in fresh])), 1) if fresh else None,
                   "source_px_per_s": round(len(fresh) * a.crop * a.crop / sum(r["elapsed_s"] for r in fresh), 0)
                   if fresh else None},
        "grid_runs": grid0 + grid1, "log": log,
        "qa": qa,
        "outputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256_file(p)} for p in (out_base, out_alt) if p.exists()},
        "inputs": {p.name: {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
                   for p in (base_path, alt_path) if p.exists()},
    }
    (outdir / "metrics.json").write_text(json.dumps(metrics, indent=1))
    (work / "runs.json").write_text(json.dumps(runs, indent=1))
    print(json.dumps({k: metrics[k] for k in ("grid", "timing", "qa")}, indent=1), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
