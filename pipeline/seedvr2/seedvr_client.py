"""Submit a SeedVR2 upscale workflow to a running native ComfyUI and fetch the result.

Recipe = native ComfyUI SeedVR2 7B/3B INT8 (stock 7B INT8 image template / PST:EE Forever):
lanczos pre-resize x4 -> SeedVR2Preprocess -> VAEEncodeTiled 512/128 -> SeedVR2Conditioning ->
KSampler euler/simple 1 step cfg 1 denoise 1, fixed seed -> VAEDecodeTiled 512/128 ->
SeedVR2PostProcessing (none | lab | wavelet | adain) -> SaveImage.
"""
import json, os, shutil, threading, time, urllib.request, uuid, subprocess, sys
from pathlib import Path
from PIL import Image

SERVER = os.environ.get("COMFY_SERVER", "http://127.0.0.1:8188")
HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))
COMFY_ROOT = Path(os.environ.get("COMFY_ROOT", str(HD_EXP / "seedvr2" / "ComfyUI")))
SEED = 959948902156062
MODELS = {"7b": "seedvr2_7b_int8_convrot.safetensors", "3b": "seedvr2_3b_int8_convrot.safetensors"}
VAE = "seedvr2_ema_vae_fp16.safetensors"


def _req(path, data=None, timeout=30):
    url = SERVER + path
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"} if body else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def workflow(image_name, model="7b", scale=4, color_correction="none", seed=SEED, prefix="seedvr2_test",
             tile=512, overlap=128, steps=1, cfg=1.0, denoise=1.0, sampler="euler", scheduler="simple",
             resize="lanczos", weight_dtype="default"):
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "3": {"class_type": "ResizeImageMaskNode", "inputs": {
            "input": ["1", 0], "resize_type": "scale by multiplier",
            "resize_type.multiplier": scale, "scale_method": resize}},
        "4": {"class_type": "SeedVR2Preprocess", "inputs": {"resized_images": ["3", 0]}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "6": {"class_type": "UNETLoader", "inputs": {"unet_name": MODELS[model], "weight_dtype": weight_dtype}},
        "7": {"class_type": "VAEEncodeTiled", "inputs": {"tile_size": tile, "overlap": overlap, "temporal_size": 4096,
              "temporal_overlap": 8, "pixels": ["4", 0], "vae": ["5", 0]}},
        "8": {"class_type": "SeedVR2Conditioning", "inputs": {"model": ["6", 0], "vae_conditioning": ["7", 0]}},
        "9": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler,
              "scheduler": scheduler, "denoise": denoise, "model": ["6", 0], "positive": ["8", 0],
              "negative": ["8", 1], "latent_image": ["7", 0]}},
        "10": {"class_type": "VAEDecodeTiled", "inputs": {"tile_size": tile, "overlap": overlap, "temporal_size": 4096,
               "temporal_overlap": 8, "samples": ["9", 0], "vae": ["5", 0]}},
        "11": {"class_type": "SeedVR2PostProcessing", "inputs": {"color_correction_method": color_correction,
               "images": ["10", 0], "original_resized_images": ["3", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["11", 0]}},
    }


def _server_pid():
    try:
        return int(Path(os.environ.get("COMFY_PIDFILE", str(HD_EXP / "seedvr2" / "comfyui.pid"))).read_text().strip())
    except Exception:
        return None


def _rss_gb(pid):
    try:
        out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)]).decode().strip()
        return int(out) / 1024 / 1024 if out else 0.0
    except Exception:
        return 0.0


def _footprint_gb(pid):
    """(current, peak) phys_footprint of the server process in GB, via macOS `footprint`."""
    try:
        out = subprocess.check_output(["footprint", "-p", str(pid)], stderr=subprocess.DEVNULL).decode()
        cur = peak = 0.0
        for line in out.splitlines():
            s = line.strip()
            if s.startswith("phys_footprint:"):
                cur = _parse_size_gb(s.split(":")[1].strip())
            elif s.startswith("phys_footprint_peak:"):
                peak = _parse_size_gb(s.split(":")[1].strip())
        return cur, peak
    except Exception:
        return 0.0, 0.0


def _parse_size_gb(tok):
    parts = tok.split()
    try:
        v = float(parts[0])
    except Exception:
        return 0.0
    unit = parts[1].upper() if len(parts) > 1 else "GB"
    if unit == "MB":
        return v / 1024.0
    if unit == "KB":
        return v / 1024.0 / 1024.0
    if unit == "BYTES":
        return v / 1024.0 ** 3
    return v


def run_image(src_path, dst_path, model="7b", color_correction="none", seed=SEED, scale=4,
              tile=512, overlap=128, prefix=None, timeout=43200):
    """Queue one image through ComfyUI, wait, copy result to dst_path. Returns timing/memory dict."""
    src_path = Path(src_path); dst_path = Path(dst_path)
    name = f"sv2_{uuid.uuid4().hex[:10]}_{src_path.name}"
    shutil.copyfile(src_path, COMFY_ROOT / "input" / name)
    prefix = prefix or f"sv2/{src_path.stem}_{uuid.uuid4().hex[:8]}"
    wf = workflow(name, model=model, scale=scale, color_correction=color_correction, seed=seed,
                  prefix=prefix, tile=tile, overlap=overlap)
    pid = _server_pid()
    peak = [0.0, 0.0]; stop = threading.Event()
    def poll():
        while not stop.is_set():
            if pid:
                peak[0] = max(peak[0], _rss_gb(pid))
                cur, pk = _footprint_gb(pid)
                peak[1] = max(peak[1], cur, pk)
            time.sleep(0.4)
    t = threading.Thread(target=poll, daemon=True); t.start()
    t0 = time.time()
    resp = _req("/prompt", {"prompt": wf, "client_id": "seedvr2-pilot"})
    pid_prompt = resp["prompt_id"]
    while True:
        if time.time() - t0 > timeout:
            stop.set(); raise TimeoutError(f"ComfyUI prompt {pid_prompt} timed out after {timeout}s")
        h = _req(f"/history/{pid_prompt}")
        if pid_prompt in h:
            entry = h[pid_prompt]
            st = entry.get("status", {})
            if st.get("status_str") == "error" or st.get("completed") is False and not st.get("success"):
                stop.set()
                raise RuntimeError(f"ComfyUI error: {json.dumps(st)[:2000]}")
            outs = entry.get("outputs", {}).get("12", {}).get("images", [])
            if outs:
                elapsed = time.time() - t0
                stop.set(); t.join(timeout=1)
                out_file = COMFY_ROOT / "output" / outs[0]["subfolder"] / outs[0]["filename"]
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(out_file, dst_path)
                im = Image.open(dst_path)
                return {"file": str(dst_path), "elapsed_s": round(elapsed, 2), "peak_rss_gb": round(peak[0], 2),
                        "peak_footprint_gb": round(peak[1], 2),
                        "size": list(im.size), "mode": im.mode, "model": model, "color_correction": color_correction,
                        "seed": seed, "scale": scale, "tile": tile, "overlap": overlap,
                        "prompt_id": pid_prompt}
        time.sleep(0.5)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("dst")
    ap.add_argument("--model", default="7b"); ap.add_argument("--cc", default="none")
    ap.add_argument("--tile", type=int, default=512); ap.add_argument("--overlap", type=int, default=128)
    ap.add_argument("--prefix", default=None)
    a = ap.parse_args()
    print(json.dumps(run_image(a.src, a.dst, model=a.model, color_correction=a.cc, tile=a.tile, overlap=a.overlap, prefix=a.prefix), indent=1))
