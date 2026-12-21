"""SeedVR2 sequence (video-latent) vs frame-by-frame runner for BAM animation cycles.

The installed stock ComfyUI 0.49.0 build ships SeedVR2 video nodes
(`comfy_extras/nodes_seedvr.py`): `SeedVR2Preprocess` takes a 4-D IMAGE batch
(frames,H,W,C), pads it to 4n+1 frames, and `VAEEncodeTiled`/`VAEDecodeTiled`
run the causal SeedVR2 VAE over the clip as one 5-D latent. `KSampler` then
samples the whole video latent in one pass. No custom nodes are needed.

Frames are handed to ComfyUI as a lossless animated PNG in one LoadImage call
(the LoadImage video path returns all frames as one IMAGE batch). All frames of
a sequence must share one canvas; align/pad by BAM centre before calling.

Recipe is identical to run_batch.py / seedvr2/hashes.md except that the whole
frame sequence goes through the model together:
  LoadImage(APNG) -> ResizeImageMaskNode(lanczos x4) -> SeedVR2Preprocess ->
  VAEEncodeTiled(512/128, temporal 64/8) -> SeedVR2Conditioning -> KSampler
  (euler/simple, 1 step, cfg 1, denoise 1, fixed seed) -> VAEDecodeTiled ->
  SeedVR2PostProcessing(none) -> SaveImage
and the comparison arm `--mode frame` sends each prepared RGB frame as its own
LoadImage still (the pilot-1 frame-by-frame path).
"""
import argparse
import json
import os
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).parent))
import seedvr_client as sc

HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))


def prepare_rgb(rgba, shadow_mask=None, fill="nearest"):
    """RGB for inference + hard alpha + shadow mask.

    Transparent pixels (alpha<=127) and shadow pixels are masked out of loss;
    fill is 'nearest' (distance transform from valid neighbours) or 'black'.
    """
    rgb = rgba[..., :3].copy()
    alpha = rgba[..., 3] > 127 if rgba.shape[-1] == 4 else np.ones(rgba.shape[:2], bool)
    if shadow_mask is not None:
        shadow = shadow_mask & alpha
    else:
        shadow = alpha & (rgb.max(-1) == 0)
    mask = (~alpha) | shadow
    if fill == "black":
        rgb[mask] = 0
    else:
        valid = ~mask
        if valid.any() and mask.any():
            idx = ndi.distance_transform_edt(mask, return_distances=False, return_indices=True)
            rgb[mask] = rgb[idx[0][mask], idx[1][mask]]
        elif mask.all():
            rgb[:] = 0
    return rgb, alpha, shadow


def up_nearest(mask_bool, k=4):
    im = Image.fromarray(mask_bool.astype(np.uint8) * 255, "L")
    return np.asarray(im.resize((im.width * k, im.height * k), Image.NEAREST)) > 127


def write_apng(rgb_frames, path):
    """Write same-size RGB arrays as a lossless APNG frame sequence."""
    ims = [Image.fromarray(f, "RGB") for f in rgb_frames]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ims[0].save(path, save_all=True, append_images=ims[1:], duration=100, loop=0,
                disposal=0, blend=0)
    return path


def workflow_sequence(image_name, model="7b", scale=4, color_correction="none", seed=sc.SEED,
                      prefix="seedvr2_seq", tile=512, overlap=128, temporal_size=64,
                      temporal_overlap=8, steps=1, cfg=1.0, denoise=1.0, sampler="euler",
                      scheduler="simple", resize="lanczos", weight_dtype="default"):
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "3": {"class_type": "ResizeImageMaskNode", "inputs": {
            "input": ["1", 0], "resize_type": "scale by multiplier",
            "resize_type.multiplier": scale, "scale_method": resize}},
        "4": {"class_type": "SeedVR2Preprocess", "inputs": {"resized_images": ["3", 0]}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": sc.VAE}},
        "6": {"class_type": "UNETLoader", "inputs": {"unet_name": sc.MODELS[model], "weight_dtype": weight_dtype}},
        "7": {"class_type": "VAEEncodeTiled", "inputs": {"tile_size": tile, "overlap": overlap,
              "temporal_size": temporal_size, "temporal_overlap": temporal_overlap,
              "pixels": ["4", 0], "vae": ["5", 0]}},
        "8": {"class_type": "SeedVR2Conditioning", "inputs": {"model": ["6", 0], "vae_conditioning": ["7", 0]}},
        "9": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": steps, "cfg": cfg,
              "sampler_name": sampler, "scheduler": scheduler, "denoise": denoise,
              "model": ["6", 0], "positive": ["8", 0], "negative": ["8", 1], "latent_image": ["7", 0]}},
        "10": {"class_type": "VAEDecodeTiled", "inputs": {"tile_size": tile, "overlap": overlap,
               "temporal_size": temporal_size, "temporal_overlap": temporal_overlap,
               "samples": ["9", 0], "vae": ["5", 0]}},
        "11": {"class_type": "SeedVR2PostProcessing", "inputs": {"color_correction_method": color_correction,
               "images": ["10", 0], "original_resized_images": ["3", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["11", 0]}},
    }


class _PeakMem:
    """Sample ComfyUI process RSS + macOS phys_footprint while one prompt runs."""
    def __init__(self):
        self.pid = sc._server_pid()
        self.rss = 0.0
        self.fp = 0.0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._poll, daemon=True)

    def _poll(self):
        while not self._stop.is_set():
            if self.pid:
                self.rss = max(self.rss, sc._rss_gb(self.pid))
                cur, pk = sc._footprint_gb(self.pid)
                self.fp = max(self.fp, cur, pk)
            time.sleep(0.4)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(timeout=1)


def run_sequence(rgb_frames, out_dir, model="7b", scale=4, color_correction="none", seed=sc.SEED,
                 tile=512, overlap=128, temporal_size=64, temporal_overlap=8, timeout=7200):
    """Upscale a full frame sequence through the SeedVR2 video latent path.

    Returns dict with output paths, elapsed seconds and sampled peak memory.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    h, w = rgb_frames[0].shape[:2]
    assert all(f.shape == (h, w, 3) for f in rgb_frames), "all frames must share one canvas"
    tmp = out_dir / f"_seq_{uuid.uuid4().hex[:8]}.png"
    write_apng(rgb_frames, tmp)
    name = f"sv2seq_{uuid.uuid4().hex[:10]}_{len(rgb_frames)}f.png"
    shutil.copyfile(tmp, sc.COMFY_ROOT / "input" / name)
    tmp.unlink()
    prefix = f"sv2seq/{out_dir.name}_{uuid.uuid4().hex[:8]}"
    wf = workflow_sequence(name, model=model, scale=scale, color_correction=color_correction,
                           seed=seed, prefix=prefix, tile=tile, overlap=overlap,
                           temporal_size=temporal_size, temporal_overlap=temporal_overlap)
    with _PeakMem() as mem:
        t0 = time.time()
        resp = sc._req("/prompt", {"prompt": wf, "client_id": "seedvr2-sequence"})
        prompt_id = resp["prompt_id"]
        while True:
            if time.time() - t0 > timeout:
                raise TimeoutError(f"ComfyUI prompt {prompt_id} timed out after {timeout}s")
            hist = sc._req(f"/history/{prompt_id}")
            if prompt_id in hist:
                entry = hist[prompt_id]
                st = entry.get("status", {})
                if st.get("status_str") == "error":
                    raise RuntimeError(f"ComfyUI error: {json.dumps(st)[:2000]}")
                outs = entry.get("outputs", {}).get("12", {}).get("images", [])
                if outs:
                    elapsed = time.time() - t0
                    break
            time.sleep(0.5)
    paths = []
    for i, o in enumerate(outs):
        src = sc.COMFY_ROOT / "output" / o["subfolder"] / o["filename"]
        dst = out_dir / f"frame_{i:03d}.png"
        shutil.copyfile(src, dst)
        paths.append(str(dst))
    return {"mode": "sequence", "n_frames": len(rgb_frames), "input_size": [w, h],
            "output_size": list(Image.open(paths[0]).size) if paths else None,
            "n_outputs": len(paths), "elapsed_s": round(elapsed, 2),
            "peak_rss_gb": round(mem.rss, 2), "peak_footprint_gb": round(mem.fp, 2),
            "model": model, "seed": seed, "scale": scale, "tile": tile, "overlap": overlap,
            "temporal_size": temporal_size, "temporal_overlap": temporal_overlap,
            "prompt_id": prompt_id, "frames": paths}


def run_frame_by_frame(rgb_frames, out_dir, model="7b", scale=4, color_correction="none",
                       seed=sc.SEED, tile=512, overlap=128, timeout=1800):
    """Pilot-1 frame-by-frame arm: one still image per ComfyUI call, same seed."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths, per_frame, t_all = [], [], time.time()
    peak_fp = peak_rss = 0.0
    for i, rgb in enumerate(rgb_frames):
        tmp = out_dir / f"_in_{uuid.uuid4().hex[:8]}.png"
        Image.fromarray(rgb, "RGB").save(tmp)
        dst = out_dir / f"frame_{i:03d}.png"
        info = sc.run_image(tmp, dst, model=model, color_correction=color_correction,
                            seed=seed, scale=scale, tile=tile, overlap=overlap, timeout=timeout)
        tmp.unlink(missing_ok=True)
        paths.append(str(dst))
        per_frame.append(info["elapsed_s"])
        peak_fp = max(peak_fp, info.get("peak_footprint_gb") or 0.0)
        peak_rss = max(peak_rss, info.get("peak_rss_gb") or 0.0)
    h, w = rgb_frames[0].shape[:2]
    return {"mode": "frame", "n_frames": len(rgb_frames), "input_size": [w, h],
            "output_size": list(Image.open(paths[0]).size) if paths else None,
            "n_outputs": len(paths), "elapsed_s": round(time.time() - t_all, 2),
            "inference_sum_s": round(sum(per_frame), 2), "per_frame_s": per_frame,
            "peak_rss_gb": round(peak_rss, 2), "peak_footprint_gb": round(peak_fp, 2),
            "model": model, "seed": seed, "scale": scale, "tile": tile, "overlap": overlap,
            "frames": paths}


def load_sequence_from_dir(frames_dir, shadow_dir=None, fill="nearest"):
    """Load frame_*.png (+ optional shadow_*.png) sorted, return rgb_frames, alpha, shadow."""
    files = sorted(Path(frames_dir).glob("frame_*.png"))
    rgbs, alphas, shadows = [], [], []
    for p in files:
        rgba = np.asarray(Image.open(p).convert("RGBA"))
        sm = None
        if shadow_dir is not None:
            sp = Path(shadow_dir) / p.name.replace("frame_", "shadow_")
            if sp.exists():
                sm = np.asarray(Image.open(sp).convert("L")) > 127
        rgb, alpha, shadow = prepare_rgb(rgba, shadow_mask=sm, fill=fill)
        rgbs.append(rgb); alphas.append(alpha); shadows.append(shadow)
    return rgbs, alphas, shadows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("frames_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--mode", choices=["sequence", "frame"], default="sequence")
    ap.add_argument("--shadow-dir", default=None, help="dir of shadow_NN.png masks matching frame_NN.png")
    ap.add_argument("--fill", choices=["nearest", "black"], default="nearest")
    ap.add_argument("--model", default="7b", choices=["7b", "3b"])
    ap.add_argument("--cc", default="none")
    ap.add_argument("--tile", type=int, default=512)
    ap.add_argument("--overlap", type=int, default=128)
    a = ap.parse_args()
    rgbs, _, _ = load_sequence_from_dir(a.frames_dir, a.shadow_dir, fill=a.fill)
    fn = run_sequence if a.mode == "sequence" else run_frame_by_frame
    res = fn(rgbs, a.out_dir, model=a.model, color_correction=a.cc, tile=a.tile, overlap=a.overlap)
    res["frames"] = [str(Path(p).name) for p in res["frames"]]
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
