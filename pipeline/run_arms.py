"""Run arms 1-2 (controls + Real-ESRGAN general x4) on the pilot samples.

    python run_arms.py --samples ~/hd-exp/samples --out ~/hd-exp/out \
        --weights ~/hd-exp/models/RealESRGAN_x4plus.pth

Produces x4 RGBA masters in <out>/masters/<arm>/<bundle>/ and BOX-downsampled
x2 copies in <out>/x2/<arm>/<bundle>/.  Records provenance, runtime,
timings and memory in <out>/run_info.json.  Heavy outputs stay outside git.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import resource
import sys
import time
from datetime import datetime, timezone

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

import controls
from models.realesrgan import (PeakMemorySampler, load_model, upscale_rgb_tiled)

ARMS = ["nearest", "xbrz", "scale2x", "real-esrgan"]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def save_png(arr: np.ndarray, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "RGBA" if arr.ndim == 3 and arr.shape[2] == 4 else "RGB"
    tmp = path + ".tmp"
    Image.fromarray(arr, mode).save(tmp, format="PNG")
    os.replace(tmp, path)


def build_inference_rgb(rgba: np.ndarray, shadow_active: bool):
    """Nearest-opaque RGB fill for model input; shadow pixels excluded."""
    alpha = rgba[..., 3] > 0
    if shadow_active:
        shadow = alpha & (rgba[..., :3].max(axis=-1) == 0)
    else:
        shadow = np.zeros_like(alpha)
    visible = alpha & ~shadow
    if not visible.any():
        return np.zeros(rgba.shape[:2] + (3,), dtype=np.uint8), visible, shadow
    idx = distance_transform_edt(~visible, return_distances=False, return_indices=True)
    filled = rgba[..., :3][idx[0], idx[1]].copy()
    return filled.astype(np.uint8), visible, shadow


def lanczos_upscale_mask(mask: np.ndarray, factor: int) -> np.ndarray:
    import cv2

    h, w = mask.shape
    up = cv2.resize(mask.astype(np.float32), (w * factor, h * factor),
                    interpolation=cv2.INTER_LANCZOS4)
    return np.clip(up, 0.0, 1.0)


def compose_realesrgan_rgba(src_rgba: np.ndarray, model_rgb4: np.ndarray,
                            shadow_active: bool, factor: int = 4) -> np.ndarray:
    """RGB from model; alpha + shadow reconstructed separately from masks."""
    alpha = src_rgba[..., 3] > 0
    if shadow_active:
        shadow = alpha & (src_rgba[..., :3].max(axis=-1) == 0)
    else:
        shadow = np.zeros_like(alpha)
    visible = alpha & ~shadow
    a_vis = lanczos_upscale_mask(visible, factor)
    a_sh = lanczos_upscale_mask(shadow, factor) if shadow.any() else np.zeros_like(a_vis)
    a_out = np.clip(a_vis + a_sh * (1.0 - a_vis), 0.0, 1.0)
    rgb = model_rgb4.astype(np.float32) * (1.0 - a_sh[..., None])
    out = np.empty(model_rgb4.shape[:2] + (4,), dtype=np.uint8)
    out[..., :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(np.round(a_out * 255.0), 0, 255).astype(np.uint8)
    return out


def collect_tasks(samples: str, meta: dict) -> list[dict]:
    tasks = []
    b = meta["bundles"]
    # UI
    for fr in b["ui"]["frames"]:
        if "png" in fr:
            tasks.append({"bundle": "ui", "name": f"frame_{fr['entry']:03d}",
                          "src": os.path.join(samples, fr["png"]),
                          "shadow_active": b["ui"]["shadow"]["active_here"]})
    # Portrait
    tasks.append({"bundle": "portrait", "name": "HMF_L",
                  "src": os.path.join(samples, b["portrait"]["png"]),
                  "shadow_active": False})
    # Character body + axe (cycle 0)
    for key, bundle_name in (("character", "character_body"), ("equipment", "character_axe")):
        for fr in b[key]["frames"]:
            if "png" in fr:
                tasks.append({"bundle": bundle_name, "name": f"frame_{fr['entry']:03d}",
                              "src": os.path.join(samples, fr["png"]),
                              "shadow_active": b[key]["shadow"]["active_here"]})
    # Spell all frame entries
    for fr in b["spell"]["frames"]:
        if "png" in fr:
            tasks.append({"bundle": "spell", "name": f"frame_{fr['entry']:03d}",
                          "src": os.path.join(samples, fr["png"]),
                          "shadow_active": False})
    # Area animation
    for fr in b["area_animation"]["frames"]:
        if "png" in fr:
            tasks.append({"bundle": "area_animation", "name": f"frame_{fr['entry']:03d}",
                          "src": os.path.join(samples, fr["png"]),
                          "shadow_active": False})
    # Area crop (RGB)
    tasks.append({"bundle": "area_crop", "name": "area_crop",
                  "src": os.path.join(samples, b["area"]["crop_png"]),
                  "shadow_active": False})
    return tasks


def load_rgba(path: str) -> np.ndarray:
    return np.array(Image.open(path).convert("RGBA"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", default=os.path.expanduser("~/hd-exp/samples"))
    ap.add_argument("--out", default=os.path.expanduser("~/hd-exp/out"))
    ap.add_argument("--weights", default=os.path.expanduser("~/hd-exp/models/RealESRGAN_x4plus.pth"))
    ap.add_argument("--tile", type=int, default=256)
    ap.add_argument("--overlap", type=int, default=16)
    ap.add_argument("--device", default="mps")
    ap.add_argument("--arms", default=",".join(ARMS))
    args = ap.parse_args(argv)
    arms = [a for a in args.arms.split(",") if a]
    samples = os.path.abspath(args.samples)
    out = os.path.abspath(args.out)
    with open(os.path.join(samples, "meta.json")) as f:
        meta = json.load(f)
    tasks = collect_tasks(samples, meta)
    print(f"tasks: {len(tasks)} images, arms: {arms}", flush=True)

    run_info: dict = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "samples_dir": samples,
        "samples_meta_sha256": sha256_file(os.path.join(samples, "meta.json")),
        "arms": {},
        "tasks": len(tasks),
    }
    env = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
    }
    if arms:
        import torch
        env["torch"] = torch.__version__
        env["torch_mps_available"] = bool(torch.backends.mps.is_available())
        env["mps_built"] = bool(torch.backends.mps.is_built())
    import PIL
    import cv2
    import scipy
    env["pillow"] = PIL.__version__
    env["numpy"] = np.__version__
    env["opencv"] = cv2.__version__
    env["scipy"] = scipy.__version__
    run_info["environment"] = env

    model = None
    if "real-esrgan" in arms:
        wpath = os.path.abspath(os.path.expanduser(args.weights))
        run_info["model"] = {
            "name": "RealESRGAN_x4plus",
            "architecture": "RRDBNet 23 blocks, 64 features, 32 grow channels, x4",
            "weights_path": wpath,
            "weights_sha256": sha256_file(wpath),
            "weights_url": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth",
            "code_licence": "BSD-3-Clause (Real-ESRGAN/BasicSR); weight grant not separately explicit upstream",
            "no_face_enhance": True,
            "input": "RGB (transparent pixels filled from nearest opaque; shadow excluded)",
            "dtype": "float32",
            "device": args.device,
            "seed": None,
            "deterministic": True,
            "tile": args.tile,
            "overlap": args.overlap,
            "pad_multiple": 16,
            "scale": 4,
        }
        t0 = time.time()
        model = load_model(wpath, args.device)
        run_info["model"]["load_elapsed_s"] = round(time.time() - t0, 3)
        if args.device.startswith("mps"):
            import torch
            torch.mps.empty_cache()

    arm_info: dict = {}
    for arm in arms:
        print(f"== arm {arm}", flush=True)
        t_arm = time.time()
        records = []
        if arm == "real-esrgan":
            with PeakMemorySampler(args.device) as pm:
                for task in tasks:
                    src = load_rgba(task["src"])
                    rgb_in, _vis, shadow = build_inference_rgb(src, task["shadow_active"])
                    if task["bundle"] == "area_crop":
                        # crop is opaque: keep RGB path identical (alpha 255)
                        pass
                    if not (_vis.any()):
                        master = np.zeros((src.shape[0] * 4, src.shape[1] * 4, 4), dtype=np.uint8)
                        info = {"tiles": 0, "elapsed_s": 0.0, "empty": True}
                    else:
                        mrgb, info = upscale_rgb_tiled(model, rgb_in, tile=args.tile,
                                                       overlap=args.overlap, device=args.device)
                        master = compose_realesrgan_rgba(src, mrgb, task["shadow_active"], 4)
                    save_png(master, os.path.join(out, "masters", arm, task["bundle"], task["name"] + ".png"))
                    x2 = controls.box_downsample(master, 2)
                    save_png(x2, os.path.join(out, "x2", arm, task["bundle"], task["name"] + ".png"))
                    records.append({"bundle": task["bundle"], "name": task["name"],
                                    "elapsed_s": info.get("elapsed_s"), "tiles": info.get("tiles"),
                                    "shadow_px": int(shadow.sum()), "empty": info.get("empty", False)})
            arm_info[arm] = {"records": records, "peak_driver_memory_mb": round(pm.peak_driver / 1e6, 1),
                             "peak_allocated_memory_mb": round(pm.peak_allocated / 1e6, 1)}
        else:
            for task in tasks:
                src = load_rgba(task["src"])
                t0 = time.time()
                if arm == "nearest":
                    master = controls.nearest_upscale(src, 4)
                elif arm == "xbrz":
                    master = controls.xbrz_upscale(src, 4)
                elif arm == "scale2x":
                    master = controls.scale2x_upscale(src, 4)
                else:
                    raise ValueError(arm)
                dt = time.time() - t0
                save_png(master, os.path.join(out, "masters", arm, task["bundle"], task["name"] + ".png"))
                x2 = controls.box_downsample(master, 2)
                save_png(x2, os.path.join(out, "x2", arm, task["bundle"], task["name"] + ".png"))
                records.append({"bundle": task["bundle"], "name": task["name"],
                                "elapsed_s": round(dt, 4)})
            arm_info[arm] = {"records": records}
        arm_info[arm]["total_elapsed_s"] = round(time.time() - t_arm, 2)
        run_info["arms"][arm] = arm_info[arm]
        print(f"   done in {arm_info[arm]['total_elapsed_s']}s", flush=True)

    run_info["controls"] = {
        "nearest": "numpy integer replication",
        "xbrz": {"binary": controls.DEFAULT_XBRZ_BIN,
                 "path": "built from T1T4N/xBRZ-cli commit 8e1220d (xBRZ, GPL-3.0 external process)",
                 "binary_sha256": sha256_file(controls.DEFAULT_XBRZ_BIN) if os.path.exists(controls.DEFAULT_XBRZ_BIN) else None},
        "scale2x": {"binary": controls.DEFAULT_SCALEX_BIN,
                    "path": "brew scale2x 4.0 scalex (GPL-2.0 external process)",
                    "binary_sha256": sha256_file(controls.DEFAULT_SCALEX_BIN) if os.path.exists(controls.DEFAULT_SCALEX_BIN) else None,
                    "version": controls.tool_version(controls.DEFAULT_SCALEX_BIN)},
    }
    run_info["process_maxrss_bytes"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    run_info["total_elapsed_s"] = round(sum(a.get("total_elapsed_s", 0) for a in arm_info.values()), 2)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "run_info.json"), "w") as f:
        json.dump(run_info, f, indent=1)
    print("wrote", os.path.join(out, "run_info.json"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
