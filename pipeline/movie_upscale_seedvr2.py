"""SeedVR2 7B INT8 video upscale for the intro-movie sample (issue #38).

One clip -> one ComfyUI prompt through the native SeedVR2 video path:
  LoadImage(lossless APNG, all frames) -> ResizeImageMaskNode(lanczos, scale width)
  -> SeedVR2Preprocess -> VAEEncodeTiled(512/128, temporal 64/8)
  -> [SeedVR2TemporalChunk ->] SeedVR2Conditioning -> KSampler (euler/simple, 1 step, cfg 1,
     denoise 1, fixed seed) -> [SeedVR2TemporalMerge ->] VAEDecodeTiled
  -> SeedVR2PostProcessing(none) -> SaveImage
then PST `true_colours` low-frequency colour correction per frame (postproc.py,
generalised to non-integer scale), and an h264/yuv420p mp4 (no audio, 29.97 fps).

Frames stay temporally coupled in one video latent; the optional temporal chunk/merge
nodes only split an over-long latent for memory with a crossfaded overlap.

Edge fix (issue #38, thierbig): the model needs dimensions it accepts (16-multiples);
padding black leaves the last columns/rows nearly black after the upscale. With
`--edge-pad-to 864x496` the 853x480 clip is edge-replicated (smear) to 864x496 before
the resize/upscale, then the upscaled 853x480 region is cut back out and scaled to the
final output size (1920x1080) before PST.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).parent / "seedvr2"))
import seedvr_client as sc
from postproc import true_colours

HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))
MOVIES = HD_EXP / "movies" / "intro"


def decode_clip(clip_path, width=None, height=None):
    """Decode a video clip to uint8 RGB frames (native or resized size) via ffmpeg."""
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height,r_frame_rate,nb_frames", "-of", "json", str(clip_path)]))
    st = probe["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    vf = []
    if width and height:
        vf = ["-vf", f"scale={width}:{height}:flags=lanczos"]
    elif width:
        vf = ["-vf", f"scale={width}:-2:flags=lanczos"]
    cmd = ["ffmpeg", "-v", "error", "-i", str(clip_path)] + vf + [
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.check_output(cmd)
    if width and not height:
        # ask ffprobe what the scaled height is
        out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                       "-show_entries", "stream=width,height", "-of", "json",
                                       "-f", "lavfi", f"movie={clip_path},scale={width}:-2"])
        s = json.loads(out)["streams"][0]
        w, h = int(s["width"]), int(s["height"])
    elif width and height:
        w, h = width, height
    n = len(raw) // (w * h * 3)
    arr = np.frombuffer(raw, np.uint8).reshape(n, h, w, 3)
    return arr, w, h, st.get("r_frame_rate", "2997/100")


def write_apng(frames, path):
    # No `duration`: Pillow >=13 merges identical consecutive APNG frames into one with a
    # summed duration when a duration is present, and ComfyUI's video loader then sees
    # fewer frames than the clip (e.g. black/static frames -> 121 instead of 150).
    ims = [Image.fromarray(f, "RGB") for f in frames]
    ims[0].save(path, save_all=True, append_images=ims[1:], loop=0,
                disposal=0, blend=0)


def build_workflow(image_name, resize_width, prefix, model="7b", seed=sc.SEED,
                   tile=512, overlap=128, temporal_size=64, temporal_overlap=8,
                   chunk_frames=None, chunk_overlap=0, color_correction="none"):
    wf = {
        "1": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "3": {"class_type": "ResizeImageMaskNode", "inputs": {
            "input": ["1", 0], "resize_type": "scale width",
            "resize_type.width": resize_width, "scale_method": "lanczos"}},
        "4": {"class_type": "SeedVR2Preprocess", "inputs": {"resized_images": ["3", 0]}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": sc.VAE}},
        "6": {"class_type": "UNETLoader", "inputs": {"unet_name": sc.MODELS[model],
                                                     "weight_dtype": "default"}},
        "7": {"class_type": "VAEEncodeTiled", "inputs": {
            "tile_size": tile, "overlap": overlap, "temporal_size": temporal_size,
            "temporal_overlap": temporal_overlap, "pixels": ["4", 0], "vae": ["5", 0]}},
    }
    latent_src, merge_overlap = ["7", 0], None
    if chunk_frames:
        wf["13"] = {"class_type": "SeedVR2TemporalChunk", "inputs": {
            "latent": ["7", 0], "temporal_overlap": chunk_overlap,
            "chunking_mode": "manual", "chunking_mode.frames_per_chunk": chunk_frames}}
        latent_src = ["13", 0]
        merge_overlap = ["13", 1]
    wf["8"] = {"class_type": "SeedVR2Conditioning", "inputs": {
        "model": ["6", 0], "vae_conditioning": latent_src}}
    wf["9"] = {"class_type": "KSampler", "inputs": {
        "seed": seed, "steps": 1, "cfg": 1.0, "sampler_name": "euler",
        "scheduler": "simple", "denoise": 1.0, "model": ["6", 0],
        "positive": ["8", 0], "negative": ["8", 1], "latent_image": latent_src}}
    if merge_overlap:
        wf["14"] = {"class_type": "SeedVR2TemporalMerge", "inputs": {
            "latents": ["9", 0], "temporal_overlap": merge_overlap}}
        decoded_src = ["14", 0]
    else:
        decoded_src = ["9", 0]
    wf["10"] = {"class_type": "VAEDecodeTiled", "inputs": {
        "tile_size": tile, "overlap": overlap, "temporal_size": temporal_size,
        "temporal_overlap": temporal_overlap, "samples": decoded_src, "vae": ["5", 0]}}
    wf["11"] = {"class_type": "SeedVR2PostProcessing", "inputs": {
        "color_correction_method": color_correction, "images": ["10", 0],
        "original_resized_images": ["3", 0]}}
    wf["12"] = {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix,
                                                     "images": ["11", 0]}}
    return wf


class PeakMem:
    def __init__(self, interval=2.0):
        self.pid = sc._server_pid()
        self.rss = self.fp = 0.0
        self.interval = interval
        self._stop = None
        self._t = None

    def _poll(self):
        while not self._stop.is_set():
            if self.pid:
                self.rss = max(self.rss, sc._rss_gb(self.pid))
                cur, pk = sc._footprint_gb(self.pid)
                self.fp = max(self.fp, cur, pk)
            self._stop.wait(self.interval)

    def __enter__(self):
        import threading
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._poll, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        self._t.join(timeout=2)


def edge_pad_frames(frames, pad_to):
    """Replicate edge pixels on the right/bottom so width/height reach pad_to (>= source)."""
    pw, ph = pad_to
    n, sh, sw = frames.shape[:3]
    assert pw >= sw and ph >= sh, f"pad_to {(pw, ph)} smaller than source {(sw, sh)}"
    if pw == sw and ph == sh:
        return frames
    return np.pad(frames, ((0, 0), (0, ph - sh), (0, pw - sw), (0, 0)), mode="edge")


def run_clip(clip, out_dir, resize_width, chunk_frames=None, chunk_overlap=0,
             timeout=72000, model="7b", pad_to=None, cleanup_intermediate=False):
    out_dir = Path(out_dir)
    raw_dir, final_dir = out_dir / "raw", out_dir / "final"
    raw_dir.mkdir(parents=True, exist_ok=True)
    final_dir.mkdir(parents=True, exist_ok=True)
    run_json = out_dir / "run.json"
    if run_json.exists():
        prev = json.loads(run_json.read_text())
        if prev.get("complete"):
            print(f"{clip}: already complete ({run_json})")
            return prev
    frames, sw, sh, fps = decode_clip(clip)
    n = len(frames)
    if pad_to:
        pw, ph = pad_to
        feed = edge_pad_frames(frames, pad_to)
        out_w, out_h = resize_width, int(round(sh * resize_width / sw))
    else:
        pw, ph = sw, sh
        feed = frames
        out_w = out_h = None
    print(f"{clip}: {n} frames {sw}x{sh} fps={fps} -> width {resize_width}"
          + (f" (edge-padded to {pw}x{ph}, cropped back + scaled to {out_w}x{out_h})"
             if pad_to else ""), flush=True)
    tmp_png = out_dir / f"_seq_{uuid.uuid4().hex[:8]}.png"
    write_apng(feed, tmp_png)
    name = f"sv2movie_{uuid.uuid4().hex[:10]}_{n}f.png"
    shutil.copyfile(tmp_png, sc.COMFY_ROOT / "input" / name)
    tmp_png.unlink()
    prefix = f"sv2movie/{out_dir.name}_{uuid.uuid4().hex[:8]}"
    wf = build_workflow(name, resize_width, prefix, model=model,
                        chunk_frames=chunk_frames, chunk_overlap=chunk_overlap)
    with PeakMem() as mem:
        t0 = time.time()
        resp = sc._req("/prompt", {"prompt": wf, "client_id": "seedvr2-movie"})
        prompt_id = resp["prompt_id"]
        print(f"  queued {prompt_id}", flush=True)
        while True:
            if time.time() - t0 > timeout:
                raise TimeoutError(f"ComfyUI prompt {prompt_id} timed out")
            hist = sc._req(f"/history/{prompt_id}")
            if prompt_id in hist:
                entry = hist[prompt_id]
                st = entry.get("status", {})
                if st.get("status_str") == "error":
                    raise RuntimeError(f"ComfyUI error: {json.dumps(st)[:3000]}")
                outs = entry.get("outputs", {}).get("12", {}).get("images", [])
                if outs:
                    elapsed = time.time() - t0
                    break
            time.sleep(1.0)
    try:
        (sc.COMFY_ROOT / "input" / name).unlink()
    except Exception:
        pass
    info = {"clip": str(clip), "n_in_frames": n, "n_out_frames": len(outs),
            "src_size": [sw, sh], "width": resize_width, "fps": fps,
            "pad_to": list(pad_to) if pad_to else None,
            "elapsed_s": round(elapsed, 2), "peak_rss_gb": round(mem.rss, 2),
            "peak_footprint_gb": round(mem.fp, 2), "model": model,
            "seed": sc.SEED, "chunk_frames": chunk_frames,
            "chunk_overlap": chunk_overlap, "prompt_id": prompt_id,
            "complete": False}
    (out_dir / "run.json").write_text(json.dumps(info, indent=1))
    assert len(outs) == n, f"frame count mismatch: {len(outs)} vs {n}"
    raw_paths = []
    for i, o in enumerate(outs):
        src = sc.COMFY_ROOT / "output" / o["subfolder"] / o["filename"]
        dst = raw_dir / f"frame_{i:03d}.png"
        shutil.copyfile(src, dst)
        if cleanup_intermediate:
            try:
                src.unlink()
            except OSError:
                pass
        raw_paths.append(str(dst))
    raw_w, raw_h = Image.open(raw_paths[0]).size
    info["raw_size"] = [raw_w, raw_h]
    info["n_out_frames"] = len(outs)
    print(f"  inference done in {elapsed:.1f}s, {info['raw_size']}, peak fp {mem.fp:.1f} GB",
          flush=True)
    # PST true_colours: low-frequency colour correction against the source clip frame.
    t_pst = time.time()
    for i, rp in enumerate(raw_paths):
        up = np.asarray(Image.open(rp).convert("RGB"))
        src_frame = frames[i]
        if pad_to:
            crop_w = int(round(raw_w * sw / pw))
            crop_h = int(round(raw_h * sh / ph))
            info["crop_size"] = [crop_w, crop_h]
            info["out_size"] = [out_w, out_h]
            up = np.asarray(Image.fromarray(up[:crop_h, :crop_w], "RGB").resize(
                (out_w, out_h), Image.LANCZOS))
        if up.shape[:2] != src_frame.shape[:2]:
            # generalise true_colours to non-integer scale via float BOX downscale
            h, w = src_frame.shape[:2]
            g = lambda v: ndi.gaussian_filter(v.astype(np.float32), (2.0, 2.0, 0))
            down = np.stack([np.asarray(Image.fromarray(up[..., c], "L").resize(
                (w, h), Image.BOX), dtype=np.float32) for c in range(3)], -1)
            d = g(src_frame) - g(down)
            big = np.stack([np.asarray(Image.fromarray(d[..., c]).resize(
                (up.shape[1], up.shape[0]), Image.BILINEAR)) for c in range(3)], -1)
            corr = np.clip(np.round(up.astype(np.float32) + big), 0, 255).astype(np.uint8)
        else:
            corr = true_colours(up, src_frame)
        Image.fromarray(corr, "RGB").save(final_dir / f"frame_{i:03d}.png")
    pst_s = time.time() - t_pst
    info["pst_s"] = round(pst_s, 2)
    info["complete"] = True
    (out_dir / "run.json").write_text(json.dumps(info, indent=1))
    print(f"  PST {pst_s:.1f}s; total {info['elapsed_s'] + pst_s:.1f}s", flush=True)
    return info


def encode_mp4(frames_dir, fps, out_mp4, crf=14):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-framerate", fps, "-i", str(Path(frames_dir) / "frame_%03d.png"),
           "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "slow",
           "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", fps, "-an",
           "-movflags", "+faststart", str(out_mp4)]
    subprocess.check_call(cmd)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clip")
    ap.add_argument("out_dir")
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--chunk-frames", type=int, default=None,
                    help="4n+1 pixel frames per temporal chunk (omit = one pass)")
    ap.add_argument("--chunk-overlap", type=int, default=0)
    ap.add_argument("--model", default="7b", choices=["7b", "3b"])
    ap.add_argument("--edge-pad-to", default=None, metavar="WxH",
                    help="edge-replicate the clip up to WxH before the upscale, then crop "
                         "the original region back out and scale it to --width (e.g. 864x496)")
    ap.add_argument("--cleanup-intermediate", action="store_true",
                    help="delete ComfyUI output PNGs after copying them to out_dir/raw")
    ap.add_argument("--mp4", default=None, help="encode final/frame_*.png to this mp4")
    ap.add_argument("--timeout", type=int, default=72000)
    a = ap.parse_args()
    pad_to = None
    if a.edge_pad_to:
        pw, ph = a.edge_pad_to.lower().split("x")
        pad_to = (int(pw), int(ph))
    info = run_clip(a.clip, a.out_dir, a.width, a.chunk_frames, a.chunk_overlap,
                    timeout=a.timeout, model=a.model, pad_to=pad_to,
                    cleanup_intermediate=a.cleanup_intermediate)
    if a.mp4:
        encode_mp4(Path(a.out_dir) / "final", info["fps"], a.mp4)
        info["mp4"] = a.mp4
        (Path(a.out_dir) / "run.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
