"""Whole-movie SeedVR2 7B INT8 upscale (issue #38): source movie -> 1920x1080 mp4.

Pipeline:
  1. Extract the source to a lossless 853x480 ffv1 clip (yuv444p: 853 is odd and yuv420p
     ffv1 zeroes the last column) with area scaling.
  2. Split the clip into overlapping chunks (~150 frames, ~6-frame overlaps, spread
     evenly so every seam is a crossfade). Each chunk goes through the edge-padded
     SeedVR2 7B INT8 video recipe from movie_upscale_seedvr2.py:
     edge-replicate 853x480 -> 864x496, upscale, crop back + scale to 1920x1080, PST
     true_colours, h264 CRF 14.
  3. Resume: completed chunks (run.json complete) are skipped.
  4. Assemble all frames in order, linearly crossfading each pair's overlap, straight
     into a single h264/yuv420p CRF 14 mp4 (29.97 fps, no audio, +faststart).
  5. Verify frame count / fps / dimensions against the source and print timings.

Usage:
  ~/hd-exp/seedvr2/venv/bin/python pipeline/movie_full_seedvr2.py \
      ~/hd-exp/movies/intro/fixed/IWINTRO.wbm \
      ~/hd-exp/movies/intro/full/intro_1920x1080_seedvr2.mp4 \
      --scratch ~/hd-exp/movies/intro/full \
      --expected-sha256 7f6890267db758b3a602aef967f9dcaac5b30da5d4e98d56d728583591c64ad6 \
      --expected-size 241447128 --expected-frames 5579
"""
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from movie_upscale_seedvr2 import decode_clip, run_clip  # noqa: E402

FPS = "2997/100"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def probe(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
        "-show_entries", "stream=width,height,r_frame_rate,nb_read_frames,codec_name,pix_fmt:format=duration,size",
        "-of", "json", str(path)])
    j = json.loads(out)
    st = j["streams"][0]
    st["duration"] = float(j["format"].get("duration", 0))
    st["format_size"] = int(j["format"].get("size", 0))
    return st


def plan_chunks(n_frames, chunk_len, overlap):
    """Evenly spaced chunk starts, each chunk_len frames, adjacent overlaps >= overlap."""
    assert n_frames >= chunk_len
    n = math.ceil((n_frames - overlap) / (chunk_len - overlap))
    if n == 1:
        return [0]
    starts = [int(round(k * (n_frames - chunk_len) / (n - 1))) for k in range(n)]
    starts[-1] = n_frames - chunk_len
    assert all(b > a for a, b in zip(starts, starts[1:])), starts
    return starts


def extract_full_clip(source, clip_path, width=853, height=480, expected_frames=None):
    """Source -> lossless 853x480 ffv1 (yuv444p, no audio), frame-accurate."""
    if clip_path.exists():
        st = probe(clip_path)
        if (abs(float(eval(st["r_frame_rate"])) - 29.97) < 0.01
                and int(st["width"]) == width and int(st["height"]) == height
                and (expected_frames is None or int(st["nb_read_frames"]) == expected_frames)):
            print(f"reuse full clip {clip_path} ({st['nb_read_frames']} frames)", flush=True)
            return
    clip_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
           "-map", "0:v:0", "-vf", f"scale={width}:{height}:flags=area",
           "-c:v", "ffv1", "-pix_fmt", "yuv444p", "-an", str(clip_path)]
    print("extract:", " ".join(cmd), flush=True)
    subprocess.check_call(cmd)
    st = probe(clip_path)
    print(f"  full clip: {st['nb_read_frames']} frames {st['width']}x{st['height']} "
          f"fps={st['r_frame_rate']} pix_fmt={st['pix_fmt']}", flush=True)
    if expected_frames is not None:
        assert int(st["nb_read_frames"]) == expected_frames, (
            f"extracted {st['nb_read_frames']} frames, expected {expected_frames}")


def slice_chunk(full_clip, start, end, path):
    if path.exists():
        st = probe(path)
        if int(st["nb_read_frames"]) == end - start:
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.mkv")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(full_clip),
           "-map", "0:v:0", "-vf", f"trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS",
           "-r", FPS, "-c:v", "ffv1", "-pix_fmt", "yuv444p", "-an", str(tmp)]
    subprocess.check_call(cmd)
    os.replace(tmp, path)
    st = probe(path)
    assert int(st["nb_read_frames"]) == end - start, f"{path}: {st['nb_read_frames']} != {end - start}"
    assert int(st["width"]) == 853 and int(st["height"]) == 480


def assemble(chunk_dirs, starts, n_frames, chunk_len, width, height, out_mp4, crf=14):
    """Stream all chunk final PNGs to one mp4, crossfading overlaps, then verify."""
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_suffix(".tmp.mp4")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
           "-r", FPS, "-i", "-",
           "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "slow",
           "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", FPS, "-an",
           "-movflags", "+faststart", str(tmp)]
    t0 = time.time()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def load(k, g):
        local = g - starts[k]
        p = Path(chunk_dirs[k]) / "final" / f"frame_{local:03d}.png"
        a = np.asarray(Image.open(p).convert("RGB"))
        assert a.shape == (height, width, 3), f"{p}: {a.shape}"
        return a

    n_blend = 0
    for g in range(n_frames):
        # active chunk = last chunk whose start <= g
        k = 0
        for i, s in enumerate(starts):
            if s <= g:
                k = i
            else:
                break
        a = load(k, g)
        if k + 1 < len(starts) and g >= starts[k + 1]:
            # overlapping frame: crossfade chunk k -> chunk k+1
            o = starts[k] + chunk_len - starts[k + 1]
            w = (g - starts[k + 1] + 1) / (o + 1)
            b = load(k + 1, g)
            a = np.clip(np.round((1.0 - w) * a.astype(np.float32) + w * b.astype(np.float32)), 0, 255).astype(np.uint8)
            n_blend += 1
        proc.stdin.write(a.tobytes())
        if g % 500 == 0:
            print(f"  assemble {g}/{n_frames}", flush=True)
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg encode failed (rc={rc})")
    os.replace(tmp, out_mp4)
    return time.time() - t0, n_blend


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source")
    ap.add_argument("out_mp4")
    ap.add_argument("--scratch", required=True)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--src-width", type=int, default=853)
    ap.add_argument("--src-height", type=int, default=480)
    ap.add_argument("--chunk-frames", type=int, default=150)
    ap.add_argument("--overlap", type=int, default=6)
    ap.add_argument("--temporal-chunk-frames", type=int, default=81)
    ap.add_argument("--temporal-chunk-overlap", type=int, default=2)
    ap.add_argument("--edge-pad-to", default="864x496")
    ap.add_argument("--crf", type=int, default=14)
    ap.add_argument("--model", default="7b", choices=["7b", "3b"])
    ap.add_argument("--expected-sha256", default=None)
    ap.add_argument("--expected-size", type=int, default=None)
    ap.add_argument("--expected-frames", type=int, default=None)
    ap.add_argument("--keep-raw", action="store_true")
    ap.add_argument("--prepare-only", action="store_true")
    ap.add_argument("--assemble-only", action="store_true")
    a = ap.parse_args()

    scratch = Path(a.scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    source = Path(a.source)
    t_wall = time.time()

    if a.expected_size is not None:
        got = source.stat().st_size
        assert got == a.expected_size, f"source size {got} != {a.expected_size}"
        print(f"source size OK: {got} B", flush=True)
    if a.expected_sha256:
        got = sha256(source)
        assert got == a.expected_sha256, f"source sha256 {got} != {a.expected_sha256}"
        print(f"source sha256 OK: {got}", flush=True)

    full_clip = scratch / "clips" / "full_853x480.mkv"
    extract_full_clip(source, full_clip, a.src_width, a.src_height, a.expected_frames)
    st_full = probe(full_clip)
    n_frames = int(st_full["nb_read_frames"])
    if a.expected_frames is not None:
        assert n_frames == a.expected_frames
    starts = plan_chunks(n_frames, a.chunk_frames, a.overlap)
    overlaps = [starts[k] + a.chunk_frames - starts[k + 1] for k in range(len(starts) - 1)]
    print(f"movie: {n_frames} frames, {len(starts)} chunks x {a.chunk_frames} frames "
          f"(overlaps {min(overlaps) if overlaps else 0}-{max(overlaps) if overlaps else 0}), "
          f"total processed {len(starts) * a.chunk_frames} frames "
          f"(+{len(starts) * a.chunk_frames - n_frames} overlap)", flush=True)

    pad_to = None
    if a.edge_pad_to:
        pw, ph = a.edge_pad_to.lower().split("x")
        pad_to = (int(pw), int(ph))

    chunk_root = scratch / "chunks"
    chunk_dirs, chunk_clips = [], []
    for k, s in enumerate(starts):
        cdir = chunk_root / f"chunk_{k:03d}"
        cclip = scratch / "clips" / f"chunk_{k:03d}_{s:04d}-{s + a.chunk_frames:04d}.mkv"
        chunk_dirs.append(cdir)
        chunk_clips.append(cclip)
    manifest = {"source": str(source), "n_frames": n_frames, "chunk_frames": a.chunk_frames,
                "starts": starts, "overlaps": overlaps, "edge_pad_to": a.edge_pad_to,
                "width": a.width, "height": a.height,
                "chunks": [{"k": k, "start": s, "end": s + a.chunk_frames,
                            "clip": str(c), "out_dir": str(d)}
                           for k, (s, c, d) in enumerate(zip(starts, chunk_clips, chunk_dirs))]}
    (scratch / "full_run_manifest.json").write_text(json.dumps(manifest, indent=1))
    if a.prepare_only:
        print(json.dumps(manifest, indent=1))
        return

    inf_msgs = [] if not a.assemble_only else []
    for k in range(len(starts)):
        if a.assemble_only:
            rj = chunk_dirs[k] / "run.json"
            if not rj.exists() or not json.loads(rj.read_text()).get("complete"):
                raise RuntimeError(f"chunk {k} not complete: {rj}")
            continue
        slice_chunk(full_clip, starts[k], starts[k] + a.chunk_frames, chunk_clips[k])
        t0 = time.time()
        info = run_clip(chunk_clips[k], chunk_dirs[k], a.width,
                        chunk_frames=a.temporal_chunk_frames,
                        chunk_overlap=a.temporal_chunk_overlap,
                        model=a.model, pad_to=pad_to, cleanup_intermediate=True)
        print(f"chunk {k + 1}/{len(starts)} [{starts[k]}..{starts[k] + a.chunk_frames}) "
              f"done in {time.time() - t0:.0f}s (inference {info['elapsed_s']}s + PST {info.get('pst_s')}s)",
              flush=True)
        if not a.keep_raw:
            raw = chunk_dirs[k] / "raw"
            if raw.exists():
                for p in raw.glob("frame_*.png"):
                    p.unlink()
                raw.rmdir()
        inf_msgs.append(info)

    print(f"all {len(starts)} chunks complete; assembling {n_frames} frames", flush=True)
    asm_s, n_blend = assemble(chunk_dirs, starts, n_frames, a.chunk_frames,
                              a.width, a.height, a.out_mp4, a.crf)
    # timings and checks
    runs = []
    for k in range(len(starts)):
        rj = chunk_dirs[k] / "run.json"
        if rj.exists():
            runs.append(json.loads(rj.read_text()))
    inference_s = sum(float(r.get("elapsed_s", 0)) for r in runs)
    pst_s = sum(float(r.get("pst_s", 0)) for r in runs)
    out_st = probe(a.out_mp4)
    report = {
        "source": str(source), "out_mp4": str(a.out_mp4),
        "n_frames_source": n_frames, "n_frames_output": int(out_st["nb_read_frames"]),
        "source_fps": st_full["r_frame_rate"], "out_fps": out_st["r_frame_rate"],
        "out_size": [int(out_st["width"]), int(out_st["height"])],
        "out_pix_fmt": out_st["pix_fmt"], "out_codec": out_st["codec_name"],
        "out_bytes": out_st["format_size"], "out_duration_s": out_st["duration"],
        "out_sha256": sha256(a.out_mp4),
        "n_chunks": len(starts), "chunk_frames": a.chunk_frames, "overlaps": overlaps,
        "blended_frames": n_blend,
        "inference_s": round(inference_s, 1), "pst_s": round(pst_s, 1),
        "assemble_s": round(asm_s, 1),
        "chunks_total_s": round(inference_s + pst_s, 1),
        "wall_s_incl_extract_assemble": round(time.time() - t_wall, 1),
        "peak_footprint_gb_max": max((float(r.get("peak_footprint_gb") or 0) for r in runs), default=0),
    }
    (scratch / "full_run_summary.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1), flush=True)
    assert report["n_frames_output"] == n_frames, "output frame count mismatch"
    assert report["out_size"] == [a.width, a.height]
    assert report["out_fps"] == FPS, report["out_fps"]


if __name__ == "__main__":
    main()
