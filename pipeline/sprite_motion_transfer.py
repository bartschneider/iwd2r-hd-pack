#!/usr/bin/env python3
"""HD-pack sprite pilot — video motion-transfer arm (Wan-Animate-2, self-hosted).

Owner request (issue #6): test whether a video model built for motion transfer
keeps one character identity across a whole clip better than per-frame FLUX 3
image generation.  One hi-res character reference image + a driving animation
video -> full animation with the same face/body painted onto the driving motion.

Arms (pilot scope: human_fighter_axe, walk + attack, dir0 S + dir4 W):
  arm1  reference = PR #17 canonical whole-figure hi-res per facing;
        driving = the PR #21 source sprite composites (body + weapon at the
        shared anchor, runtime hmf_l, x12 nearest on white, fixed crop).
  arm2  same reference; driving = the Blender v3 512^2 RGBA renders
        ({walk,attack}_dir{0,4}_f*.png) composited on white, fixed crop.
  arm3  hosted motion-control model (Kling / Runway) — only if API keys exist,
        never invented.

Model: Comfy-Org/Wan-Animate-2 (Wan2.2-Animate-2-14B) native ComfyUI
WanAnimate2ToVideo graph: int8_convrot diffusion checkpoint + lightx2v 4-step
distill LoRA, umt5_xxl_fp8_scaled text encoder, clip_vision_h, Wan2.1 VAE,
6 steps lcm/simple, ModelSamplingSD3 shift 5, WanAnimate2Cache (pose branch
cached).  Runs headless against the local ComfyUI HTTP API on MPS.

Pack pass: identical to the per-frame arms — per-frame foreground key, PR #20
composite_area_box scale normalisation against the source composite silhouette,
PR #18 g_1x_mode downscale (palette-first semantic block quantise -> modal
runtime palette index per logical 1x pixel -> NEAREST x4), runtime hmf_l
palette, exact palette/SetRange verification (asserts 0 violations).

Metrics: silhouette IoU / centroid / bbox trajectory / area rel std (scale
flicker) / consecutive silhouette IoU / axe-swing vs the source composite
non-shadow silhouette; face/identity stability + body consistency from
sprite_face metrics; wall-clock + $ (0 local) + model download sizes.

Text/code + review sheets only in git; generated hi-res frames, inputs,
driving videos and scratch assets stay under ~/hd-exp/sprite-pilot/
motion-transfer/.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_anim_mitigation as mit
import sprite_anim_regen as ar
import sprite_anim_study as st
import sprite_downscale_style as ds
import sprite_face as sf
import sprite_gen_anim as ga
import sprite_gen_head as gh
import sprite_gen_head_flux3 as g3
import sprite_head_canon as sh
import sprite_palette as sp

CREATURE = sh.CREATURE
ACTIONS = ('walk', 'attack')
COMPASS = {0: 'S', 1: 'SSW', 2: 'SW', 3: 'SWW', 4: 'W', 5: 'NWW', 6: 'NW', 7: 'NNW', 8: 'N'}
BG = ga.BG
DRIVE_BG = (255, 255, 255)
DEFAULT_FRAME_H = 0.82        # driving/reference figure height fraction of canvas
COMFY_ROOT = Path(os.environ.get('COMFY_ROOT', str(Path.home() / 'hd-exp' / 'seedvr2' / 'ComfyUI')))
COMFY_SERVER = os.environ.get('COMFY_SERVER', 'http://127.0.0.1:8188')
MODEL_REPO = 'Comfy-Org/Wan-Animate-2'
UNET = 'wan_animate_2_int8_convrot.safetensors'
LORA = 'lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors'
CLIP = 'umt5_xxl_fp8_e4m3fn_scaled.safetensors'
CLIP_VISION = 'clip_vision_h.safetensors'
VAE = 'Wan2_1_VAE_bf16.safetensors'
MODEL_FILES = {
    'diffusion_models/' + UNET: 16.65e9,
    'loras/' + LORA: 0.74e9,
    'text_encoders/' + CLIP: 6.74e9,
    'clip_vision/' + CLIP_VISION: 1.26e9,
    'vae/' + VAE: 0.25e9,
}

POS_PROMPT = (
    "Character Description: A gaunt middle-aged male human fighter with pale weathered skin, deep-set dark eyes "
    "under heavy dark eyebrows, strong nose, dark brown wavy hair, full dark brown beard and moustache, wearing "
    "dark iron plate armour with silver pauldrons, a dark tattered tunic, brown leather trousers and boots, "
    "carrying a large battle axe with a broad crescent blade. Full body, entire warrior visible from head to toe, "
    "stylized heroic fantasy RPG character sprite painting with a noticeably large head, stocky compact torso, "
    "short sturdy legs and chunky limbs, painterly oil brushwork, crisp dark outline.\n"
    "Background description: flat solid pure white background, no ground shadow, no scenery, no text, full figure centred."
)
NEG_PROMPT = (
    "blurry, low quality, distorted, deformed limbs, extra fingers, bad anatomy, text, watermark, scenery, "
    "ground shadow, flickering identity, changing face, colour shift, cropped head, cropped feet"
)
POSE_PROMPT = {
    'walk': "A full-body warrior walking in place, legs striding, arms swinging, holding the battle axe, camera static.",
    'attack': "A full-body warrior performing an axe-toss attack: tossing the battle axe up into the air, catching it and striking forward, then recovering to guard, camera static.",
}


# ------------------------------------------------------------ background key

def segment_generated(path, tol=40.0, erode_px=1, min_comp_frac=0.0005):
    """Key a flat studio background from a generated frame (border median
    colour, border-connected + enclosed background components), strip the
    antialiased background-halo rim with a 1 px binary opening (otherwise the
    white halo quantises to bright steel/skin specks at 1x), drop tiny
    foreground specks.  Returns (rgb uint8, fg bool, bg_rgb)."""
    im = np.asarray(Image.open(path).convert('RGB'), np.float32)
    H, W, _ = im.shape
    border = np.concatenate([
        im[:4].reshape(-1, 3), im[-4:].reshape(-1, 3),
        im[:, :4].reshape(-1, 3), im[:, -4:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    dist = np.max(np.abs(im - bg), axis=-1)
    cand = dist < tol
    lab, n = ndimage.label(cand)
    bgmask = cand.copy()
    if n:
        sizes = np.bincount(lab.ravel())[1:]
        border_ids = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
        keep = np.zeros(n + 1, bool)
        keep[list(border_ids)] = True
        for i in range(1, n + 1):
            if i not in border_ids and sizes[i - 1] >= 30:
                keep[i] = True
        bgmask = keep[lab]
    fg = ~bgmask
    if erode_px:
        fg = ndimage.binary_opening(fg, structure=np.ones((3, 3), bool), iterations=erode_px)
    lab2, n2 = ndimage.label(fg, structure=np.ones((3, 3), bool))
    if n2:
        sizes2 = np.bincount(lab2.ravel())[1:]
        keep2 = np.zeros(n2 + 1, bool)
        keep2[1:][sizes2 >= max(30, int(min_comp_frac * H * W))] = True
        fg = keep2[lab2]
    return np.clip(im, 0, 255).astype(np.uint8), fg, [float(v) for v in bg]


# ------------------------------------------------------------ input prep

def _resize_rgba_premult(rgba, nw, nh):
    a = rgba[..., 3].astype(np.float32) / 255.0
    prem = rgba[..., :3].astype(np.float32) * a[..., None]
    ar_ = np.asarray(Image.fromarray(a, 'F').resize((nw, nh), Image.LANCZOS), np.float32)
    pr = np.stack([np.asarray(Image.fromarray(prem[..., c], 'F').resize((nw, nh), Image.LANCZOS), np.float32)
                   for c in range(3)], axis=-1)
    rgb = np.where(ar_[..., None] > 1e-6, pr / np.maximum(ar_[..., None], 1e-6), 0.0)
    return np.clip(rgb, 0, 255).astype(np.float32), ar_


def make_reference(hi_path, res, out_path):
    """Key the PR #17 hi-res magenta-bg whole figure and place it on a flat
    white `res x res` canvas (figure height = DEFAULT_FRAME_H * res)."""
    rgb, fg = g3.segment_figure(hi_path)
    ys, xs = np.where(fg)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    fig = rgb[y0:y1, x0:x1]
    fgm = fg[y0:y1, x0:x1].astype(np.float32)
    H, W = y1 - y0, x1 - x0
    th = int(round(DEFAULT_FRAME_H * res))
    tw = max(1, int(round(W * th / H)))
    if tw > res - 8:
        tw = res - 8
        th = max(1, int(round(H * tw / W)))
    prem = fig.astype(np.float32) * fgm[..., None]
    ar_ = np.asarray(Image.fromarray(fgm, 'F').resize((tw, th), Image.LANCZOS), np.float32)
    pr = np.stack([np.asarray(Image.fromarray(prem[..., c], 'F').resize((tw, th), Image.LANCZOS), np.float32)
                   for c in range(3)], axis=-1)
    frgb = np.where(ar_[..., None] > 1e-6, pr / np.maximum(ar_[..., None], 1e-6), 0.0)
    canvas = np.full((res, res, 3), DRIVE_BG, np.float32)
    ox = (res - tw) // 2
    oy = int(round(0.92 * res)) - th
    oy = max(0, min(res - th, oy))
    a = np.clip(ar_[..., None], 0, 1)
    canvas[oy:oy + th, ox:ox + tw] = frgb * a + canvas[oy:oy + th, ox:ox + tw] * (1 - a)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), 'RGB').save(out_path)
    return {'hi_input': str(hi_path), 'out': str(out_path), 'res': res,
            'hi_bbox': [x0, y0, x1, y1], 'placed_bbox': [ox, oy, ox + tw, oy + th]}


def make_arm1_driving(seq, src_comps, res, out_dir):
    """Driving frames = PR #21 source body+weapon composite rendered in runtime
    hmf_l on white, fixed union bbox per clip, NEAREST upscale to 82 % height."""
    frames = []
    for t in range(seq.N):
        c = src_comps[t]
        rgb = np.full((seq.H, seq.W, 3), 0, np.uint8)
        m = c['full']
        rgb[m] = RTH[c['idx'][m]].astype(np.uint8)
        frames.append((rgb, m))
    ys, xs = np.where(np.any([m for _, m in frames], axis=0))
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    H, W = y1 - y0, x1 - x0
    th = int(round(DEFAULT_FRAME_H * res))
    tw = max(1, int(round(W * th / H)))
    if tw > res - 8:
        tw = res - 8
        th = max(1, int(round(H * tw / W)))
    ox, oy = (res - tw) // 2, max(0, min(res - th, int(round(0.92 * res)) - th))
    out_dir.mkdir(parents=True, exist_ok=True)
    for t, (rgb, m) in enumerate(frames):
        crop = rgb[y0:y1, x0:x1].copy()
        mc = m[y0:y1, x0:x1]
        crop[~mc] = DRIVE_BG
        im = Image.fromarray(crop, 'RGB').resize((tw, th), Image.NEAREST)
        canvas = Image.new('RGB', (res, res), DRIVE_BG)
        canvas.paste(im, (ox, oy))
        canvas.save(out_dir / f'f{t:02d}.png')
    return {'driver': 'arm1_source_sprite_composites', 'res': res,
            'union_bbox_1x': [x0, y0, x1, y1], 'placed_bbox': [ox, oy, ox + tw, oy + th],
            'scale': 'NEAREST', 'n_frames': seq.N}


def make_arm2_driving(seq, renders_dir, res, out_dir):
    """Driving frames = Blender v3 512^2 RGBA renders composited on white,
    fixed union alpha bbox per clip, LANCZOS resize to 82 % height."""
    files = [renders_dir / f'{seq.action}_dir{seq.d}_f{t:02d}.png' for t in range(seq.N)]
    frames = []
    for p in files:
        if not p.exists():
            raise SystemExit(f'missing Blender render: {p}')
        frames.append(np.asarray(Image.open(p).convert('RGBA')))
    fg = np.any([f[..., 3] > 127 for f in frames], axis=0)
    ys, xs = np.where(fg)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    H, W = y1 - y0, x1 - x0
    th = int(round(DEFAULT_FRAME_H * res))
    tw = max(1, int(round(W * th / H)))
    if tw > res - 8:
        tw = res - 8
        th = max(1, int(round(H * tw / W)))
    ox, oy = (res - tw) // 2, max(0, min(res - th, int(round(0.92 * res)) - th))
    out_dir.mkdir(parents=True, exist_ok=True)
    for t, fr in enumerate(frames):
        crop = fr[y0:y1, x0:x1]
        rgb, a = _resize_rgba_premult(crop, tw, th)
        canvas = np.full((res, res, 3), DRIVE_BG, np.float32)
        a3 = np.clip(a[..., None], 0, 1)
        canvas[oy:oy + th, ox:ox + tw] = rgb * a3 + canvas[oy:oy + th, ox:ox + tw] * (1 - a3)
        Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), 'RGB').save(out_dir / f'f{t:02d}.png')
    return {'driver': 'arm2_blender_v3_renders', 'res': res,
            'union_bbox_render': [x0, y0, x1, y1], 'placed_bbox': [ox, oy, ox + tw, oy + th],
            'scale': 'LANCZOS (premultiplied alpha)', 'n_frames': seq.N}


# ------------------------------------------------------------ ComfyUI client

def _req(path, data=None, timeout=30):
    url = COMFY_SERVER + path
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"} if body else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')
        raise RuntimeError(f'ComfyUI HTTP {e.code} on {path}: {detail[:4000]}')

def _server_pid():
    try:
        return int(Path(os.environ.get('COMFY_PIDFILE', str(Path.home() / 'hd-exp' / 'seedvr2' / 'comfyui.pid'))).read_text().strip())
    except Exception:
        try:
            out = subprocess.check_output(['lsof', '-nP', '-iTCP:8188', '-sTCP:LISTEN'], stderr=subprocess.DEVNULL).decode()
            for line in out.splitlines()[1:]:
                return int(line.split()[1])
        except Exception:
            return None

def _rss_gb(pid):
    try:
        out = subprocess.check_output(['ps', '-o', 'rss=', '-p', str(pid)]).decode().strip()
        return int(out) / 1024.0 / 1024.0 if out else 0.0
    except Exception:
        return 0.0


def build_workflow(ref_name, drive_names, res, length, seed, steps=6, shift=5.0,
                   use_cache=True, unet=UNET, lora=LORA, cfg=1.0, pose_prompt=None,
                   pos_prompt=POS_PROMPT, neg_prompt=NEG_PROMPT, prefix='mt'):
    wf = {}
    wf['1'] = {'class_type': 'UNETLoader', 'inputs': {'unet_name': unet, 'weight_dtype': 'default'}}
    wf['2'] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {'model': ['1', 0], 'lora_name': lora, 'strength_model': 1.0}}
    last_model = ['2', 0]
    if use_cache:
        wf['3'] = {'class_type': 'WanAnimate2Cache', 'inputs': {'model': last_model, 'device': 'cpu', 'dtype': 'default'}}
        last_model = ['3', 0]
    wf['4'] = {'class_type': 'ModelSamplingSD3', 'inputs': {'model': last_model, 'shift': shift}}
    wf['5'] = {'class_type': 'CLIPLoader', 'inputs': {'clip_name': CLIP, 'type': 'wan', 'device': 'default'}}
    wf['6'] = {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['5', 0], 'text': pos_prompt}}
    wf['7'] = {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['5', 0], 'text': neg_prompt}}
    wf['8'] = {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['5', 0], 'text': pose_prompt or ''}}
    wf['9'] = {'class_type': 'CLIPVisionLoader', 'inputs': {'clip_name': CLIP_VISION}}
    wf['10'] = {'class_type': 'VAELoader', 'inputs': {'vae_name': VAE}}
    wf['11'] = {'class_type': 'LoadImage', 'inputs': {'image': ref_name}}
    wf['12'] = {'class_type': 'CLIPVisionEncode', 'inputs': {'clip_vision': ['9', 0], 'image': ['11', 0], 'crop': 'none'}}
    # driving frames -> ImageBatch chain
    prev = None
    first = None
    nid = 20
    for k, name in enumerate(drive_names):
        cur = str(nid); nid += 1
        wf[cur] = {'class_type': 'LoadImage', 'inputs': {'image': name}}
        if first is None:
            first = [cur, 0]
            prev = [cur, 0]
        else:
            b = str(nid); nid += 1
            wf[b] = {'class_type': 'ImageBatch', 'inputs': {'image1': prev, 'image2': [cur, 0]}}
            prev = [b, 0]
    wf['13'] = {'class_type': 'CLIPVisionEncode', 'inputs': {'clip_vision': ['9', 0], 'image': first, 'crop': 'none'}}
    wf['14'] = {'class_type': 'WanAnimate2ToVideo', 'inputs': {
        'positive': ['6', 0], 'negative': ['7', 0], 'vae': ['10', 0],
        'width': res, 'height': res, 'length': length, 'batch_size': 1,
        'reference_image': ['11', 0], 'pose_video': prev,
        'clip_vision_output': ['12', 0], 'positive_pose': ['8', 0],
        'clip_vision_output_pose': ['13', 0],
        'video_frame_offset': 0, 'pose_strength': 1.0,
        'pose_start_percent': 0.0, 'pose_end_percent': 1.0, 'reference_image_strength': 1.0}}
    wf['15'] = {'class_type': 'BasicScheduler', 'inputs': {'model': ['4', 0], 'scheduler': 'simple', 'steps': steps, 'denoise': 1.0}}
    wf['16'] = {'class_type': 'KSamplerSelect', 'inputs': {'sampler_name': 'lcm'}}
    wf['17'] = {'class_type': 'SamplerCustom', 'inputs': {
        'model': ['4', 0], 'positive': ['14', 0], 'negative': ['14', 1],
        'sampler': ['16', 0], 'sigmas': ['15', 0], 'latent_image': ['14', 2],
        'add_noise': True, 'noise_seed': seed, 'cfg': cfg}}
    wf['18'] = {'class_type': 'TrimVideoLatent', 'inputs': {'samples': ['17', 0], 'trim_amount': ['14', 3]}}
    wf['19'] = {'class_type': 'VAEDecode', 'inputs': {'samples': ['18', 0], 'vae': ['10', 0]}}
    wf['99'] = {'class_type': 'SaveImage', 'inputs': {'images': ['19', 0], 'filename_prefix': prefix}}
    return wf


def run_clip(arm, a, d, frames_dir, ref_path, res, seed, steps, out_raw, log_path, timeout=7200,
             use_cache=True, poll_s=0.5):
    """Upload inputs, submit the Wan-Animate-2 workflow, wait, save output frames."""
    seq_n = len(sorted(frames_dir.glob('f*.png')))
    length = int(4 * np.ceil((seq_n - 1) / 4.0) + 1) if seq_n > 1 else 1
    tag = f'{arm}_{a}_dir{d}_{uuid.uuid4().hex[:8]}'
    in_sub = COMFY_ROOT / 'input' / 'mt' / tag
    in_sub.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ref_path, in_sub / 'ref.png')
    drive_names = [f'mt/{tag}/ref.png']
    for k in range(seq_n):
        p = frames_dir / f'f{k:02d}.png'
        shutil.copyfile(p, in_sub / f'f{k:02d}.png')
        drive_names.append(f'mt/{tag}/f{k:02d}.png')
    wf = build_workflow('mt/' + tag + '/ref.png', drive_names[1:], res, length, seed,
                        steps=steps, use_cache=use_cache, pose_prompt=POSE_PROMPT[a],
                        prefix='mt/' + tag)
    pid = _server_pid()
    peak_rss = [0.0]
    import threading
    stop = threading.Event()
    def poll():
        while not stop.is_set():
            if pid:
                peak_rss[0] = max(peak_rss[0], _rss_gb(pid))
            time.sleep(0.5)
    th = threading.Thread(target=poll, daemon=True); th.start()
    t0 = time.time()
    resp = _req('/prompt', {'prompt': wf, 'client_id': 'mt-pilot'})
    prompt_id = resp['prompt_id']
    err = None
    outs = []
    while True:
        if time.time() - t0 > timeout:
            stop.set(); th.join(timeout=1)
            raise TimeoutError(f'ComfyUI prompt {prompt_id} timed out after {timeout}s')
        h = _req(f'/history/{prompt_id}')
        if prompt_id in h:
            entry = h[prompt_id]
            st_ = entry.get('status', {})
            if st_.get('status_str') == 'error' or (st_.get('completed') is False and not st_.get('success')):
                stop.set(); th.join(timeout=1)
                raise RuntimeError(f'ComfyUI error: {json.dumps(st_)[:4000]}')
            outs = entry.get('outputs', {}).get('99', {}).get('images', [])
            if outs:
                break
        time.sleep(poll_s)
    elapsed = time.time() - t0
    stop.set(); th.join(timeout=1)
    out_raw.mkdir(parents=True, exist_ok=True)
    # files saved in output/mt/<tag>/<tag>_00001_.png ... sorted by filename
    saved = sorted(outs, key=lambda o: o['filename'])
    for k, o in enumerate(saved[:seq_n]):
        src = COMFY_ROOT / 'output' / o.get('subfolder', '') / o['filename']
        shutil.copyfile(src, out_raw / f'frame_{k:02d}.png')
    rec = {
        'arm': arm, 'action': a, 'dir': d, 'clip': f'{a}_dir{d}',
        'frames_driving': seq_n, 'length_padded': length, 'res': res,
        'steps': steps, 'seed': seed, 'cache': use_cache,
        'elapsed_s': round(elapsed, 2), 'peak_server_rss_gb': round(peak_rss[0], 2),
        'prompt_id': prompt_id, 'outputs_saved': len(saved),
        'out_raw': str(out_raw),
        'prompts': {'positive': POS_PROMPT, 'negative': NEG_PROMPT, 'positive_pose': POSE_PROMPT[a]},
    }
    logs = json.loads(log_path.read_text()) if log_path.exists() else []
    logs = [r for r in logs if not (r['arm'] == arm and r['clip'] == f'{a}_dir{d}')]
    logs.append(rec)
    log_path.write_text(json.dumps(logs, indent=1))
    print(f'[run] {arm} {a} dir{d}: {elapsed:.1f}s peak_rss {peak_rss[0]:.1f} GB -> {out_raw}', flush=True)
    return rec




class _DummySeq:
    def canonical_index(self):
        return 0


def generated_head_metrics(q1_list, rec4_list):
    """Supplementary identity-stability metric on the pack-pass x4 frames,
    aligned by the GENERATED head centroid (hair 76-87 | skin 40-51 | fixed
    >=88) instead of the source head centroid.  The source-head-aligned
    sprite_face metric penalises any spatial offset of the generated head
    from the source head, which is not what motion-transfer stability asks."""
    crops, masks = [], []
    for q1, rec4 in zip(q1_list, rec4_list):
        core, region, info = sf.head_from_idx(q1)
        if core is None or int(core.sum()) < 2:
            continue
        cx, cy = info['centroid']
        sy = int(round(4 * cy + 1.5 - sf.CH / 2))
        sx = int(round(4 * cx + 1.5 - sf.CW / 2))
        crops.append(sf.crop_pad(rec4, sy, sx))
        masks.append(sf.crop_pad(sf.up4(core), sy, sx))
    if len(crops) < 2:
        return {'n_frames': len(crops)}
    v = sf.face_metrics(_DummySeq(), np.stack(crops), np.stack(masks))
    v['aligned_by'] = 'generated head-core centroid (hair 76-87 | skin 40-51 | fixed >=88), 80x80 x4 window'
    return v

# ------------------------------------------------------------ pack pass

def build_frame_asset(seq, i, rgb_hi, fg_hi, rq, rth, src_comp):
    gi = g3.figure_info(rgb_hi, fg_hi)
    x0, y0, x1, y1 = gi['x0'], gi['y0'], gi['x1'], gi['y1']
    fig = rgb_hi[y0:y1, x0:x1].astype(np.uint8)
    fgm = fg_hi[y0:y1, x0:x1]
    box = ar.box_for_frame(seq, i, gi, fg_hi, src_comp, 'composite_area_box')
    ox, oy, nw, nh = box['ox'], box['oy'], box['nw'], box['nh']
    q_hi = ds.hires_palette_index(fig, fgm, rq, rth)
    q1, m1 = ds.pool_mode_indices(q_hi, fgm, nw, nh)
    q1[~m1] = 0
    qc, mc, clipped = mit._place_patch(q1, m1, seq, ox, oy)
    q4 = ds.repeat_x4(qc, 4)
    mask4 = ds.repeat_x4(mc, 4)
    bmap4 = sp.human_block_ids(q4)
    raw4 = rth[q4].astype(np.float32) * mask4[..., None]
    rec4 = raw4.copy()
    asset = {'q4': q4, 'mask4': mask4, 'bmap4': bmap4, 'raw4': raw4, 'rec4': rec4,
             'q1': qc, 'mask1': mc, 'clipped_logical_px': clipped,
             'clipped_x4_px': clipped * 16, 'unique_indexed_colours': int(len(np.unique(q4[mask4]))),
             'meta': {'hi_figure_bbox': [int(x0), int(y0), int(x1), int(y1)],
                      'hi_figure_height': int(gi['H']), 'hi_figure_width': int(x1 - x0),
                      'placement': {'ox': ox, 'oy': oy, 'nw': nw, 'nh': nh},
                      'scale_norm': box}}
    asset['style_stats'] = ga.summarize_style(asset)
    return asset


# ------------------------------------------------------------ main

RTH = None


def main():
    global RTH
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--out-dir', default=None, help='scratch dir (default ROOT/motion-transfer)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'motion-transfer-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'motion-transfer' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--poses', default='walk:0,attack:0,walk:4,attack:4')
    ap.add_argument('--arms', default='arm1,arm2')
    ap.add_argument('--res', type=int, default=384)
    ap.add_argument('--steps', type=int, default=6)
    ap.add_argument('--seed', type=int, default=12345)
    ap.add_argument('--timeout', type=int, default=7200)
    ap.add_argument('--no-cache', action='store_true')
    ap.add_argument('--stage', default='all', choices=['prep', 'run', 'post', 'all'])
    ap.add_argument('--force', action='store_true', help='re-run cached clips')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'))
    args = ap.parse_args()

    t_start = time.time()
    root = Path(args.root)
    work = Path(args.out_dir) if args.out_dir else root / 'motion-transfer'
    inputs = work / 'inputs'
    raw = work / 'raw'
    assets_dir = work / 'assets'
    sheets_dir = Path(args.review_dir)
    log_path = work / 'run-log.json'
    poses = []
    for tok in args.poses.split(','):
        a, d = tok.split(':')
        poses.append((a.strip(), int(d)))
    arms = [x.strip() for x in args.arms.split(',') if x.strip()]

    samples = root / 'samples' / CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    RTH, rt_values, rt_info = gh.load_runtime_palette(palette, Path(args.game))

    seqs = {}
    for a in ACTIONS:
        for d in range(9):
            seqs[(a, d)] = sf.Seq(a, d, root, samples, meta)
    comp_cache = {}
    src_comps = {}
    for (a, d) in poses:
        seq = seqs[(a, d)]
        src_comps[(a, d)] = [ar.source_composite_seq(seq, comp_cache, d, i, root) for i in range(seq.N)]

    # ---- prep
    prep_meta = {}
    if args.stage in ('prep', 'all'):
        prep_meta_path = work / 'prep.json'
        prep_meta = json.loads(prep_meta_path.read_text()) if prep_meta_path.exists() else {}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            clip = f'{a}_dir{d}'
            ref_out = inputs / 'ref' / f'{clip}.png'
            hi = root / 'gen-head-flux3' / 'hi' / f'{clip}.png'
            pm = {'ref': make_reference(hi, args.res, ref_out)}
            if 'arm1' in arms:
                pm['arm1'] = make_arm1_driving(seq, src_comps[(a, d)], args.res, inputs / 'arm1' / clip)
            if 'arm2' in arms:
                pm['arm2'] = make_arm2_driving(seq, root / 'blender-3d-v3' / 'renders', args.res, inputs / 'arm2' / clip)
            prep_meta[clip] = pm
            print(f'[prep] {clip}: ref + {len(arms)} driving clips at {args.res}px', flush=True)
        work.mkdir(parents=True, exist_ok=True)
        (work / 'prep.json').write_text(json.dumps(prep_meta, indent=1))
    else:
        p = work / 'prep.json'
        if p.exists():
            prep_meta = json.loads(p.read_text())

    # ---- run
    run_records = {}
    if args.stage in ('run', 'all'):
        logs = json.loads(log_path.read_text()) if log_path.exists() else []
        cached = {(r['arm'], r['clip'], r.get('res'), r.get('steps'), r.get('seed')): r for r in logs}
        for arm in arms:
            for (a, d) in poses:
                clip = f'{a}_dir{d}'
                key = (arm, clip, args.res, args.steps, args.seed)
                out_raw = raw / arm / clip
                if key in cached and not args.force and out_raw.exists() and len(list(out_raw.glob('frame_*.png'))) >= seqs[(a, d)].N:
                    run_records[(arm, clip)] = cached[key]
                    print(f'[run] {arm} {clip}: cached ({cached[key]["elapsed_s"]}s)', flush=True)
                    continue
                ref_path = inputs / 'ref' / f'{clip}.png'
                frames_dir = inputs / arm / clip
                if not ref_path.exists() or not frames_dir.exists():
                    raise SystemExit(f'missing prep inputs for {arm} {clip} — run --stage prep first')
                rec = run_clip(arm, a, d, frames_dir, ref_path, args.res, args.seed, args.steps,
                               out_raw, log_path, timeout=args.timeout, use_cache=not args.no_cache)
                run_records[(arm, clip)] = rec
    else:
        logs = json.loads(log_path.read_text()) if log_path.exists() else []
        for arm in arms:
            for (a, d) in poses:
                clip = f'{a}_dir{d}'
                for r in logs:
                    if r['arm'] == arm and r['clip'] == clip:
                        run_records[(arm, clip)] = r

    if args.stage == 'prep':
        print(json.dumps({'stage': 'prep', 'res': args.res, 'clips': list(prep_meta)}, indent=1))
        return

    # ---- post pass + scoring
    rq = g3.RuntimeBlockQuantizer(RTH)
    results = {}
    eval_rows = {}
    for arm in arms:
        pal_total = g3.new_palette_totals()
        arm_res = {'label': arm, 'per_pose': {}}
        per_pose_rgb = {}
        per_pose_mask = {}
        for (a, d) in poses:
            seq = seqs[(a, d)]
            clip = f'{a}_dir{d}'
            raw_dir = raw / arm / clip
            rgbs, masks, q1s, frecs = [], [], [], []
            for i in range(seq.N):
                p = raw_dir / f'frame_{i:02d}.png'
                if not p.exists():
                    raise SystemExit(f'missing generated frame: {p}')
                rgb_hi, fg_hi, bg_est = segment_generated(p)
                asset = build_frame_asset(seq, i, rgb_hi, fg_hi, rq, RTH, src_comps[(a, d)][i])
                g3.verify_frame(pal_total, asset['q4'], asset['bmap4'], asset['mask4'])
                rgbs.append(asset['rec4'])
                masks.append(asset['mask4'])
                q1s.append(asset['q1'].copy())
                assets_dir.mkdir(parents=True, exist_ok=True)
                Image.fromarray(ds.rgba_u8(asset['rec4'], asset['mask4']), 'RGBA').save(
                    assets_dir / f'{arm}_{clip}_f{i:02d}.png', optimize=True)
                frecs.append({
                    'frame': i, 'raw_file': str(p), 'bg_estimate_rgb': [round(v, 1) for v in bg_est],
                    'hi_figure_bbox': asset['meta']['hi_figure_bbox'],
                    'hi_figure_height': asset['meta']['hi_figure_height'],
                    'placement_1x': asset['meta']['placement'],
                    'scale_norm': asset['meta']['scale_norm'],
                    'clipping_x4_px': asset['clipped_x4_px'],
                    'unique_indexed_colours': asset['unique_indexed_colours'],
                    'style_stats': asset['style_stats'],
                })
            per_pose_rgb[(a, d)] = rgbs
            per_pose_mask[(a, d)] = masks
            motion = ar.composite_motion_metrics(seq, [c['full'] for c in src_comps[(a, d)]], masks)
            for j, fr in enumerate(frecs):
                if j < len(motion['frames']):
                    fr['motion'] = motion['frames'][j]
            fbm = ar.eval_pose(seq, rgbs)
            gh_m = generated_head_metrics(q1s, rgbs)
            arm_res['per_pose'][f'{CREATURE}/{a}/dir{d}'] = {
                'clip': clip, 'n_frames': seq.N,
                'run': {k: v for k, v in run_records.get((arm, clip), {}).items() if k not in ('prompts',)},
                'prompts': (run_records.get((arm, clip), {}) or {}).get('prompts'),
                'frames': frecs,
                'motion': motion['summary'],
                'face_body_metrics': fbm,
                'generated_head_metrics': gh_m,
                'clipping_x4_total': int(sum(r['clipping_x4_px'] for r in frecs)),
                'clipping_x4_max_frame': int(max(r['clipping_x4_px'] for r in frecs)),
            }
        pv = pal_total
        viol = (pv['membership_violations'] + pv['transparent_violations'] + pv['shadow_violations']
                + pv['setrange_changed_outside'] + pv['setrange_missed'])
        if viol != 0:
            raise RuntimeError(f'{arm}: palette/SetRange contract violated ({viol} violations)')
        arm_res['palette_validation'] = {k: pv[k] for k in
                                         ('frames', 'px_x4', 'membership_violations', 'transparent_violations',
                                          'shadow_violations', 'setrange_changed_outside', 'setrange_missed')}
        results[arm] = arm_res
        eval_rows[arm] = (per_pose_rgb, per_pose_mask)
        print(f'[post] {arm}: palette viol 0; built {sum(len(per_pose_rgb[p]) for p in poses)} frames', flush=True)

    # ---- costs
    costs = {}
    for arm in arms:
        recs = [run_records[(arm, f'{a}_dir{d}')] for (a, d) in poses if (arm, f'{a}_dir{d}') in run_records]
        times = [r['elapsed_s'] for r in recs]
        costs[arm] = {
            'model_repo': MODEL_REPO,
            'model_files': MODEL_FILES,
            'download_gb_total': round(sum(MODEL_FILES.values()) / 1e9, 2),
            'clips': len(recs),
            'wall_clock_s': {r['clip']: r['elapsed_s'] for r in recs},
            'total_s': round(float(np.sum(times)), 2) if times else None,
            'mean_s': round(float(np.mean(times)), 2) if times else None,
            'usd_per_clip': 0.0, 'usd_total': 0.0,
            'note': 'self-hosted local inference on Apple M5 Max (MPS), no API cost; model download is a one-off ~25 GB',
        }

    out = {
        'meta': {
            'creature': CREATURE,
            'actions': {'walk': 10, 'attack': 14},
            'poses_tested': [f'{a}:{d}' for a, d in poses],
            'arms': arms,
            'pilot': 'video motion transfer (Wan-Animate-2 self-hosted on ComfyUI/MPS) for human_fighter_axe walk + attack, dir0 S + dir4 W',
            'model': {
                'family': 'Wan2.2-Animate-2-14B',
                'repo': MODEL_REPO,
                'comfy_checkpoint': UNET,
                'lora': LORA,
                'text_encoder': CLIP, 'clip_vision': CLIP_VISION, 'vae': VAE,
                'graph': 'WanAnimate2ToVideo + WanAnimate2Cache (cpu) + ModelSamplingSD3 shift 5 + BasicScheduler simple 6 steps + KSamplerSelect lcm + SamplerCustom cfg 1 + TrimVideoLatent + VAEDecode; driving frames passed as ImageBatch of LoadImage PNGs (no video container); length padded to 4k+1 with the last driving frame',
                'prompts': {'positive': POS_PROMPT, 'negative': NEG_PROMPT, 'positive_pose': POSE_PROMPT},
                'resolution': args.res, 'steps': args.steps, 'seed': args.seed,
                'cache': not args.no_cache,
            },
            'arm_definitions': {
                'arm1': 'reference = PR #17 canonical whole-figure hi-res per facing; driving = PR #21 source sprite composites (body+weapon, runtime hmf_l) on white, fixed crop, NEAREST upscale',
                'arm2': 'same reference; driving = Blender v3 512^2 RGBA renders on white, fixed crop, LANCZOS',
                'arm3': 'dropped: no hosted motion-control API keys in environment (env | grep -i kling|runway|pika|luma empty)',
            },
            'pack_pass': 'per-frame foreground key (border-median flat background + border/enclosed component keying) -> PR #20 composite_area_box scale normalisation vs source composite silhouette -> PR #18 g_1x_mode (palette-first semantic block quantise at hi-res -> modal runtime palette index per 1x logical pixel -> NEAREST x4) -> runtime hmf_l palette -> exact palette/SetRange verification',
            'box_mode': 'composite_area_box',
            'palette': str(palette_path), 'palette_sha256': sp.sha256_file(palette_path),
            'runtime_palette': rt_info,
            'fidelity_caveat': 'whole figure is generative repaint of the character driven by the reference image (disclosed under pipeline/fidelity.md); not source pixels.',
        },
        'prep': prep_meta,
        'cost': costs,
        'arms': results,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (work / 'motion-transfer-metrics.json').write_text(json.dumps(out, indent=1))
    print(f'[post] wrote {out_path}', flush=True)

    # ---- review sheets
    if not args.no_review:
        rdirs = [sheets_dir]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
        for (a, d) in poses:
            seq = seqs[(a, d)]
            clip = f'{a}_dir{d}'
            src_rgb, src_mask = [], []
            for t in range(seq.N):
                idx4 = sf.up4(src_comps[(a, d)][t]['idx'])
                m4 = idx4 != 0
                src_rgb.append(RTH[idx4].astype(np.float32) * m4[..., None])
                src_mask.append(m4)
            rows_x4 = [('source composite x4', [ga._img_from_rgb(src_rgb[t]) for t in range(seq.N)])]
            rows_dm = [('source composite', src_rgb, src_mask)]
            face_rows = [('source head crop', seq.src_o4)]
            anim_rows = [('source composite', src_rgb, src_mask)]
            labels = {'arm1': 'arm1 source-driven (motion transfer)',
                      'arm2': 'arm2 Blender-driven (motion transfer)'}
            for arm in arms:
                rgbs, masks = eval_rows[arm]
                rows_x4.append((labels.get(arm, arm), [ga._img_from_rgb(rgbs[(a, d)][t]) for t in range(seq.N)]))
                rows_dm.append((labels.get(arm, arm), rgbs[(a, d)], masks[(a, d)]))
                face_rows.append((labels.get(arm, arm), rgbs[(a, d)]))
                anim_rows.append((labels.get(arm, arm), rgbs[(a, d)], masks[(a, d)]))
            ga.strip_sheet(rows_x4, rdirs[0] / f'strip_{a}_dir{d}_x4.png',
                           f'{a} dir{d} ({COMPASS[d]}): all frames x4 asset view (runtime hmf_l) - source composite | motion-transfer arms',
                           'x4', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1x.png',
                           f'{a} dir{d} ({COMPASS[d]}): all frames 1x delivery zoom - source composite | motion-transfer arms',
                           '1x', seq)
            ga.strip_sheet(rows_dm, rdirs[0] / f'strip_{a}_dir{d}_1p5x.png',
                           f'{a} dir{d} ({COMPASS[d]}): all frames 1.5x delivery zoom - source composite | motion-transfer arms',
                           '1p5x', seq)
            ga.face_strip_sheet(seq, face_rows, rdirs[0] / f'face_strip_{a}_dir{d}.png',
                                f'{a} dir{d} ({COMPASS[d]}): source-head-centroid-aligned 80x80 x4 window (x2 nearest) - source | motion-transfer arms')
            mit.animation_files_multi(seq, anim_rows, rdirs[0], a, d)
        if len(rdirs) > 1:
            for p in rdirs[0].glob('*'):
                if p.is_file():
                    shutil.copy2(p, rdirs[1] / p.name)
        print(f'[post] wrote review sheets to {", ".join(str(r) for r in rdirs)}', flush=True)

    # ---- console summary
    summary = {}
    for arm in arms:
        summary[arm] = {}
        for key, rec in results[arm]['per_pose'].items():
            fb = rec['face_body_metrics']
            mo = rec['motion']
            summary[arm][key] = {
                'iou_composite_mean': mo['iou_vs_source_composite_mean'],
                'iou_composite_min': mo['iou_vs_source_composite_min'],
                'centroid_err': mo['centroid_err_vs_source_composite_1x_px'],
                'area_rel_std_gen': mo['gen_area_rel_std'],
                'area_rel_std_src': mo['source_composite_area_rel_std'],
                'face_corr_allpairs': fb.get('face_corr_allpairs'),
                'face_mad_allpairs_pct': fb.get('face_mad_allpairs_pct'),
                'face_corr_consec': fb.get('face_corr_consec'),
                'face_mad_consec_pct': fb.get('face_mad_consec_pct'),
                'face_ssim_allpairs': fb.get('face_ssim_allpairs'),
                'body_mad_consec_pct': fb.get('body_mad_consec_pct'),
                'clipping_x4_total': rec['clipping_x4_total'],
                'elapsed_s': rec['run'].get('elapsed_s'),
            }
    print(json.dumps({'out': str(out_path), 'elapsed_s': round(time.time() - t_start, 2),
                      'summary': summary}, indent=1))


if __name__ == '__main__':
    main()
