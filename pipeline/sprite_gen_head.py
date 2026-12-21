"""Generative canonical head pilot: hi-res image-gen face -> scale DOWN to the
x4 sprite head cell -> palette blocks -> canonical-head paste.

The deterministic canonical-head arm (pipeline/sprite_head_canon.py) exposed
that the 1x source head is ~8-10 px wide with no facial anatomy: upscaling it
only yields smooth blobs (lanczos) or AI-hallucinated clown faces (SeedVR2).
This arm follows the owner's proposal instead: generate a hi-res painted face
from the game's art direction (guided by the character portrait's identity and
the 1x sprite head pixel blocks), then scale it DOWN to the sprite's x4 head
cell and paste it through the canonical-head stage.

Stages
------
1. `gen`  : submit a FLUX.1-schnell GGUF text-to-image (optionally img2img)
            workflow to the local headless ComfyUI and save the hi-res PNG.
2. `build`: for each facing, crop/align the generated head, downscale it to
            the x4 head-core bounding box (the 1x head cell x4), palette-map
            every pixel inside its source colour-range block (so SetRange
            recolouring stays exact), and run the canonical-head paste into
            the sequence masters (head centroid aligned, weapon preserved).
3. `eval` : face-arm metrics (sprite_face.py), palette/SetRange verification
            (sprite_palette.py), and review sheets.

Text/code only in git; game-derived data and generated images live in
scratch (~/hd-exp/sprite-pilot/gen-head/); review sheets go to --review-dir
(optionally also --pack-review-dir).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprite_face as sf
import sprite_head_canon as sh
import sprite_palette as sp

SERVER = os.environ.get("COMFY_SERVER", "http://127.0.0.1:8188")
HD_EXP = Path(os.environ.get("HD_EXP", str(Path.home() / "hd-exp")))
COMFY_ROOT = Path(os.environ.get("COMFY_ROOT", str(HD_EXP / "seedvr2" / "ComfyUI")))
COMFY_PIDFILE = Path(os.environ.get("COMFY_PIDFILE", str(HD_EXP / "seedvr2" / "comfyui.pid")))
MODEL_ID = "FLUX.1-schnell (Q4_K_S GGUF, city96/FLUX.1-schnell-gguf)"
UNET = "flux1-schnell-Q4_K_S.gguf"
CLIP_L = "clip_l.safetensors"
T5 = "t5xxl_fp16.safetensors"
VAE = "ae.safetensors"

COMPASS = {0: 'S', 1: 'SSW', 2: 'SW', 3: 'SWW', 4: 'W', 5: 'NWW', 6: 'NW', 7: 'NNW', 8: 'N'}


# ------------------------------------------------------------------ ComfyUI

def _req(path, data=None, timeout=60):
    url = SERVER + path
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"} if body else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _server_pid():
    try:
        return int(COMFY_PIDFILE.read_text().strip())
    except Exception:
        return None


def _rss_gb(pid):
    try:
        out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)]).decode().strip()
        return int(out) / 1024 / 1024 if out else 0.0
    except Exception:
        return 0.0


def _footprint_gb(pid):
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


def flux_workflow(prompt, seed=1, width=768, height=768, steps=4, guidance=3.5,
                  init_image=None, denoise=1.0, prefix="genhead"):
    """FLUX.1-schnell txt2img (or img2img when init_image is given) graph."""
    wf = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": UNET}},
        "2": {"class_type": "DualCLIPLoader", "inputs": {
            "clip_name1": CLIP_L, "clip_name2": T5, "type": "flux", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "4": {"class_type": "CLIPTextEncodeFlux", "inputs": {
            "clip": ["2", 0], "clip_l": prompt, "t5xxl": prompt, "guidance": guidance}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": steps, "cfg": 1.0, "sampler_name": "euler",
            "scheduler": "simple", "denoise": denoise,
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0]}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["3", 0]}},
        "8": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["7", 0]}},
    }
    if init_image is None:
        wf["9"] = {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}}
        wf["6"]["inputs"]["latent_image"] = ["9", 0]
    else:
        wf["10"] = {"class_type": "LoadImage", "inputs": {"image": init_image}}
        wf["11"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["10", 0], "vae": ["3", 0]}}
        wf["6"]["inputs"]["latent_image"] = ["11", 0]
    return wf


def run_flux(src_init=None, dst_path=None, prompt="", seed=1, width=768, height=768,
             steps=4, guidance=3.5, denoise=1.0, timeout=3600):
    """Queue one FLUX workflow, wait, copy result to dst_path; timing + memory."""
    dst_path = Path(dst_path)
    init_name = None
    if src_init is not None:
        src_init = Path(src_init)
        init_name = f"gh_{uuid.uuid4().hex[:10]}_{src_init.name}"
        shutil.copyfile(src_init, COMFY_ROOT / "input" / init_name)
    prefix = f"genhead/{dst_path.stem}_{uuid.uuid4().hex[:8]}"
    wf = flux_workflow(prompt, seed=seed, width=width, height=height, steps=steps,
                       guidance=guidance, init_image=init_name, denoise=denoise, prefix=prefix)
    pid = _server_pid()
    peak = [0.0, 0.0]
    stop = threading.Event()

    def poll():
        while not stop.is_set():
            if pid:
                peak[0] = max(peak[0], _rss_gb(pid))
                cur, pk = _footprint_gb(pid)
                peak[1] = max(peak[1], cur, pk)
            time.sleep(0.5)

    t = threading.Thread(target=poll, daemon=True)
    t.start()
    t0 = time.time()
    resp = _req("/prompt", {"prompt": wf, "client_id": "genhead-pilot"})
    pid_prompt = resp["prompt_id"]
    while True:
        if time.time() - t0 > timeout:
            stop.set()
            raise TimeoutError(f"ComfyUI prompt {pid_prompt} timed out after {timeout}s")
        h = _req(f"/history/{pid_prompt}")
        if pid_prompt in h:
            entry = h[pid_prompt]
            st = entry.get("status", {})
            if st.get("status_str") == "error" or (st.get("completed") is False and not st.get("success")):
                stop.set()
                raise RuntimeError(f"ComfyUI error: {json.dumps(st)[:2000]}")
            outs = entry.get("outputs", {}).get("8", {}).get("images", [])
            if outs:
                elapsed = time.time() - t0
                stop.set(); t.join(timeout=1)
                out_file = COMFY_ROOT / "output" / outs[0]["subfolder"] / outs[0]["filename"]
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(out_file, dst_path)
                im = Image.open(dst_path)
                return {"file": str(dst_path), "elapsed_s": round(elapsed, 2),
                        "peak_rss_gb": round(peak[0], 2), "peak_footprint_gb": round(peak[1], 2),
                        "size": list(im.size), "mode": im.mode, "model": MODEL_ID,
                        "seed": seed, "steps": steps, "guidance": guidance,
                        "denoise": denoise, "prompt": prompt, "prompt_id": pid_prompt}
        time.sleep(0.5)


# --------------------------------------------------------------- prompts

STYLE = ("Dark fantasy RPG character portrait painted in the style of a classic Black Isle / "
         "Icewind Dale II character portrait")
IDENTITY = ("a gaunt middle-aged male human fighter, pale weathered skin with gaunt cheekbones, "
            "deep-set dark eyes under heavy dark eyebrows, strong nose, dark brown receding wavy hair, "
            "full dark brown beard and moustache, a red cloth scarf wrapped around his neck, "
            "steel plate armour on his shoulders")
TAIL = ("Painterly oil brushwork, realistic proportions, dramatic moody cold lighting, muted "
        "desaturated palette, dark moody background, centered composition, head and shoulders "
        "fill the frame, plain flat dark grey background")

VIEWS = {
    0: "front view, facing directly toward the viewer",
    1: "three-quarter front view, face turned slightly to the viewer's left",
    2: "three-quarter front view, face turned to the viewer's left",
    3: "sharp three-quarter view, face turned far to the viewer's left",
    4: "left profile view, facing the viewer's left",
    5: "rear three-quarter view seen from behind and slightly to the left, back of the head and dark hair visible, no face visible, looking away",
    6: "back view seen from behind, back of the head and dark hair visible, red scarf and steel armoured shoulders, no face visible",
    7: "rear three-quarter back view seen from behind, back of the head with dark hair, red scarf, armoured shoulders, no face visible, only the left ear visible",
    8: "full back view seen directly from behind, back of the head with dark hair, red scarf, steel armoured shoulders, no face visible",
}
BACK_TAIL = ("Painterly oil brushwork, realistic proportions, dramatic moody cold lighting, muted "
             "desaturated palette, dark moody background, centered composition, plain flat dark grey background")


def prompt_for(d):
    tail = TAIL if d <= 4 else BACK_TAIL
    return f"{STYLE}: {IDENTITY}, {VIEWS[d]}. {tail}"


# Hand-set head boxes (hi-res coords, 768x768) around hair top .. beard/chin
# bottom, left hair .. right hair; used as the cover-fit source for the x4
# head-core cell.  Final generated hi-res files per facing.
HEAD_CROPS = {
    0: [170, 30, 600, 560],
    1: [165, 30, 605, 560],
    2: [165, 30, 605, 560],
    3: [165, 30, 605, 560],
    4: [140, 45, 590, 505],
    5: [180, 60, 530, 440],
    6: [200, 40, 560, 350],
    7: [260, 50, 600, 380],
    8: [210, 45, 570, 350],
}
GEN_FILES = {
    0: 'dir0_S_s202.png', 1: 'dir1_SSW_s202.png', 2: 'dir2_SW_s202.png',
    3: 'dir3_SWW_s202.png', 4: 'dir4_W_s202.png', 5: 'dir5_NWW_s202_v2.png',
    6: 'dir6_NW_s202_v2.png', 7: 'dir7_NNW_s202_v3_0.png', 8: 'dir8_N_s202_v2.png',
}
GEN_SEED = 202


# ------------------------------------------------------ generated -> cell

def downscale_to_cell(im, head_crop, mcore):
    """Scale the generated head DOWN to the x4 sprite head cell (the head-core
    bbox of the aligned 80x80 window), aspect-preserving cover, LANCZOS."""
    im = im.convert('RGB')
    W, H = im.size
    ys, xs = np.where(mcore)
    by0, by1, bx0, bx1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    bw, bh = bx1 - bx0 + 1, by1 - by0 + 1
    hx0, hy0, hx1, hy1 = head_crop
    sc = max(bw / (hx1 - hx0), bh / (hy1 - hy0))
    sw, shh = max(1, int(round(W * sc))), max(1, int(round(H * sc)))
    small = np.asarray(im.resize((sw, shh), Image.LANCZOS), np.float32)
    # map generated head-crop centre onto the x4 core-bbox centre
    dst_cx = (bx0 + bx1 + 1) / 2.0
    dst_cy = (by0 + by1 + 1) / 2.0
    src_cx = (hx0 + hx1) / 2.0 * sc
    src_cy = (hy0 + hy1) / 2.0 * sc
    ox = int(round(dst_cx - src_cx))
    oy = int(round(dst_cy - src_cy))
    patch = np.zeros((sh.CH, sh.CW, 3), np.float32)
    y0 = max(0, oy); y1 = min(sh.CH, oy + shh)
    x0 = max(0, ox); x1 = min(sh.CW, ox + sw)
    if y1 > y0 and x1 > x0:
        patch[y0:y1, x0:x1] = small[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    return patch


def semantic_block_idx4(patch, mcore, src_idx4):
    """Assign each generated head-core pixel a semantic colour-range block:
    skin (40-51, runtime skin ramp) for warm pale face pixels, hair (76-87,
    runtime hair ramp) for dark/mid hair and beard, fixed (>=88) for red cloth,
    bright metal/white and other details.  Outside the head core the source
    block map is kept unchanged so the body/armour ranges are untouched."""
    idx4 = src_idx4.copy()
    r, g, b = patch[..., 0], patch[..., 1], patch[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    red_cloth = (r > 1.7 * g) & (r > 1.5 * b) & (r > 85) & (sat > 0.35)
    skin = (mx > 120) & ((r - b) > 16) & ((r - g) > 4) & (luma > 100) & (~red_cloth) & (sat < 0.62)
    hair = (~skin) & (~red_cloth) & (luma < 145)
    fixed = ~(skin | hair | red_cloth)
    out = idx4.copy()
    out[mcore & skin] = 40
    out[mcore & hair] = 76
    out[mcore & fixed] = 208
    out[mcore & red_cloth] = 208
    return out


def build_gen_asset(seq, k, patch, palette, quantizer, source_meta, block_mode='semantic'):
    sy, sx = seq.crop_box[k]
    mcore = sf.crop_pad(sf.up4(seq.heads[k]), sy, sx, sh.CH, sh.CW).astype(bool)
    mreg = sf.crop_pad(sf.up4(seq.regions[k]), sy, sx, sh.CH, sh.CW).astype(bool)
    idx_body = sh.composite_idx(seq, k, roles=('body',))
    idx4 = sf.crop_pad(sf.up4(idx_body), sy, sx, sh.CH, sh.CW).astype(np.uint8)
    if block_mode == 'semantic':
        idx4 = semantic_block_idx4(patch, mcore, idx4)
    bmap = sp.human_block_ids(idx4)
    q4 = quantizer.quantize(idx4, mcore.astype(np.uint8) * 255, patch, method='nearest')
    rec_idx = palette[np.where(mcore, q4, 0)].astype(np.float32)
    mem_viol = int((sp.human_block_ids(q4[mcore]) != bmap[mcore]).sum())
    blocks = {}
    for bid, name in [(5, 'skin'), (8, 'hair'), (9, 'fixed')]:
        blocks[name] = int(((bmap == bid) & mcore).sum())
    return {
        'action': seq.action, 'dir': seq.d, 'k': int(k), 'variant': 'genhead',
        'patch': patch, 'mcore': mcore, 'mreg': mreg, 'idx4': idx4, 'bmap': bmap,
        'q4': q4, 'rec_idx': rec_idx, 'crop_box': [int(sy), int(sx)],
        'centroid': [float(x) for x in seq.infos[k]['centroid']],
        'block_px_core_x4': blocks, 'membership_violations': mem_viol,
        'index_quality_core': sh._quant_quality(patch, rec_idx, mcore, palette),
        'source_meta': source_meta,
    }


# ------------------------------------------------------------- review sheets

def _font(size=12):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _fit(im, size, bg=(24, 24, 24)):
    im = im.convert('RGB')
    im.thumbnail((size, size), Image.LANCZOS)
    out = Image.new('RGB', (size, size), bg)
    out.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    return out


def cells_sheet(dirs, his, assets, palette, out_path, rth=None):
    """Per-facing: generated hi-res | downscaled x4 cell RGB | key-indexed | runtime hmf_l."""
    font = _font(12)
    cell = 168; pad = 6; lab_w = 128
    W = lab_w + len(dirs) * (cell + pad) + pad
    rows = ['generated hi-res', 'downscaled x4 RGB', 'downscaled x4 key idx']
    if rth is not None:
        rows.append('downscaled x4 runtime')
    H = 28 + len(rows) * (cell + pad)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), 'generated hi-res -> downscaled to x4 sprite head cell (dirs 0..8)', fill=(255, 255, 255), font=font)
    for ci, d in enumerate(dirs):
        x = lab_w + pad + ci * (cell + pad)
        dr.text((x, 18), f'dir{d} {COMPASS[d]}', fill=(255, 255, 255), font=_font(11))
    for ri, lab in enumerate(rows):
        y = 28 + ri * (cell + pad)
        dr.text((4, y + 4), lab, fill=(220, 220, 220), font=font)
        for ci, d in enumerate(dirs):
            x = lab_w + pad + ci * (cell + pad)
            a = assets[('walk', d)]
            if ri == 0:
                im = _fit(his[d], cell)
            elif ri == 1:
                p = a['patch'].copy(); p[~a['mcore']] = [40, 40, 40]
                im = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8)).resize((cell, cell), Image.NEAREST)
            elif ri == 2:
                p = a['rec_idx'].copy(); p[~a['mcore']] = [40, 40, 40]
                im = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8)).resize((cell, cell), Image.NEAREST)
            else:
                p = rth[a['q4']].astype(np.float32); p[~a['mcore']] = [40, 40, 40]
                im = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8)).resize((cell, cell), Image.NEAREST)
            img.paste(im, (x, y))
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def compare_sheet(seqs, assets, ref_assets, hi_imgs, portrait, out_path):
    """portrait | generated hi-res | downscaled | PR14 lanczos | PR14 seedvr2 + in-frame."""
    font = _font(12)
    cell = 120; pad = 6; lab_w = 112
    order = [('walk', 0), ('walk', 2), ('walk', 4), ('walk', 8)]
    rows = ['portrait HMF_L', 'generated hi-res', 'downscaled cell RGB', 'canonical lanczos',
            'canonical seedvr2', 'in-frame walk x4', 'in-frame attack x4']
    W = lab_w + len(order) * (cell + pad) + pad
    H = 26 + len(rows) * (cell + pad)
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), 'portrait | generated hi-res | downscaled x4 cell | PR #14 heads | in-frame (x4)', fill=(255, 255, 255), font=font)
    for ci, (a, d) in enumerate(order):
        x = lab_w + pad + ci * (cell + pad)
        dr.text((x, 18), f'{a} dir{d} {COMPASS[d]}', fill=(255, 255, 255), font=_font(11))
    for ri, lab in enumerate(rows):
        y = 26 + ri * (cell + pad)
        dr.text((4, y + 4), lab, fill=(220, 220, 220), font=font)
        for ci, (act, d) in enumerate(order):
            x = lab_w + pad + ci * (cell + pad)
            seq = seqs[(act, d)]
            ass = assets[(act, d)]
            if ri == 0:
                im = _fit(portrait.crop((80, 0, 160, 90)), cell)
            elif ri == 1:
                im = _fit(hi_imgs[d], cell)
            elif ri == 2:
                p = ass['patch'].copy(); p[~ass['mcore']] = [40, 40, 40]
                im = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8)).resize((cell, cell), Image.NEAREST)
            elif ri in (3, 4):
                ref = ref_assets[('lanczos' if ri == 3 else 'seedvr2', 'walk', d)]
                p = ref['patch'].copy(); p[~ref['mcore']] = [40, 40, 40]
                im = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8)).resize((cell, cell), Image.NEAREST)
            else:
                k = ass['k']
                rgb4 = sh.apply_canonical_one(seq, ass, k, 'core', True)
                # crop around the sprite body (head + torso)
                h4, w4 = rgb4.shape[:2]
                cy, cx = seq.infos[k]['centroid']
                cy4, cx4 = int(round(cy * 4)), int(round(cx * 4))
                half = cell // 2 * 2
                y0 = max(0, min(h4 - 2 * half, cy4 - half)); x0 = max(0, min(w4 - 2 * half, cx4 - half))
                crop = rgb4[y0:y0 + 2 * half, x0:x0 + 2 * half]
                im = Image.fromarray(np.clip(crop, 0, 255).astype(np.uint8)).resize((cell, cell), Image.NEAREST)
            img.paste(im, (x, y))
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def zoom_sheet(seqs, assets, out_path, dirs=(0, 2, 4, 8), scales=(1.0, 1.5, 2.0), title=None,
               frame_fn=None):
    """In-frame delivery zoom grid: rows = dirs, cols = 1x / 1.5x / 2x canvas zoom."""
    font = _font(12)
    pad = 8; lab_w = 96; head_h = 30
    cell_w = [int(round(max(seqs[('walk', d)].W for d in dirs) * s)) + pad for s in scales]
    cell_h = [int(round(max(seqs[('walk', d)].H for d in dirs) * s)) + pad for s in scales]
    W = lab_w + sum(cell_w) + 8
    H = head_h + sum(cell_h) + 4
    img = Image.new('RGB', (W, H), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 4), title or 'in-frame walk canonical frame at delivery zoom (head + body)', fill=(255, 255, 255), font=font)
    x = lab_w
    w0, h0 = seqs[('walk', 0)].W, seqs[('walk', 0)].H
    for s, cw in zip(scales, cell_w):
        dr.text((x, 16), f'{s:g}x ({int(round(w0 * s))}x{int(round(h0 * s))})',
                fill=(255, 255, 255), font=_font(11))
        x += cw
    y0 = head_h
    for d in dirs:
        seq = seqs[('walk', d)]
        ass = assets[('walk', d)]
        rgb4 = frame_fn(seq, ass, d) if frame_fn else sh.apply_canonical_one(seq, ass, ass['k'], 'core', True)
        im0 = Image.fromarray(np.clip(rgb4, 0, 255).astype(np.uint8))
        dr.text((4, y0 + 4), f'dir{d}', fill=(220, 220, 220), font=font)
        x = lab_w
        for s, (cw, chh) in zip(scales, zip(cell_w, cell_h)):
            tw, th = max(1, int(round(seq.W * s))), max(1, int(round(seq.H * s)))
            im = im0.resize((tw, th), Image.NEAREST if s >= 2 else Image.LANCZOS)
            img.paste(im, (x + (cw - pad - tw) // 2, y0 + (chh - pad - th) // 2))
            x += cw
        y0 += cell_h[0]
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# ------------------------------------------------- runtime-palette (w34a)

def calculate_subranges(palette):
    """CVidPalette::CalculateSubRanges (CVidPalette.cpp:617): entries 88..255
    are pairwise averages of runtime range columns (not fixed art)."""
    p = np.asarray(palette, dtype=np.int32).copy()
    d = 88
    for v1 in range(6):
        for v2 in range(v1, 6):
            for j in range(8):
                a = p[6 + 12 * v1 + j]
                b = p[6 + 12 * (v2 + 1) + j]
                p[d, 0] = (int(a[0]) + int(b[0])) // 2
                p[d, 1] = (int(a[1]) + int(b[1])) // 2
                p[d, 2] = (int(a[2]) + int(b[2])) // 2
                d += 1
    assert d == 256
    return p.astype(np.uint8)


def load_runtime_palette(key_palette, game_dir):
    """Runtime hmf_l palette (HMF_L portrait row + CScreenCreateChar defaults)
    from the read-only game install, as derived by w34a
    (pipeline/sprite_head_reassessment.py).  Returns (rth, values, info)."""
    from ie.bmp import decode_bmp
    from ie.key import GameData
    game = GameData(str(game_dir))
    master_res = game.load("MPALETTE.BMP")
    master = decode_bmp(master_res.data).pixels[:, :, :3]
    kr = game.resources.get(("PORTCOLR", 1012))
    raw = game.biff(kr.bif_index).read(kr.locator)
    lines = raw.decode("latin-1").splitlines()
    columns = [c.strip() for c in lines[2].split("\t") if c.strip()]
    rows = {}
    for line in lines[3:]:
        parts = [c.strip() for c in line.split("\t")]
        if not parts or not parts[0]:
            continue
        vals_raw = [c for c in parts[1:] if c != ""]
        if len(vals_raw) < len(columns):
            continue
        rows[parts[0].upper()] = {columns[i]: int(vals_raw[i]) for i in range(len(columns))}
    row = rows["HMF_L"]
    values = [30, row["MINOR"], row["MAJOR"], row["SKIN"], 23, 30, row["HAIR"]]
    p = np.asarray(key_palette, dtype=np.int32).copy()
    for r, v in enumerate(values):
        p[4 + 12 * r:16 + 12 * r] = master[int(v), :12]
    rth = calculate_subranges(p)
    import hashlib
    return rth, values, {'values': values, 'portcolr_hmf_l': row,
                         'master_resource_sha256': hashlib.sha256(master_res.data).hexdigest()}


def runtime_recolour_sheet(asset, rth, out_path):
    """Runtime hmf_l indexed asset + SetRange emulation: replace one range by
    a synthetic ramp and recalculate the derived sub-ranges."""
    font = _font(12)
    sc = 3
    cols = 1 + 7
    cw = sh.CW * sc + 6; chh = sh.CH * sc + 6
    img = Image.new('RGB', (110 + cols * cw, 40 + chh), (24, 24, 24))
    dr = ImageDraw.Draw(img)
    dr.text((4, 3), 'genhead indexed in runtime hmf_l; SetRange emulation (one range replaced, sub-ranges recalculated)',
            fill=(255, 255, 255), font=font)
    labels = ['hmf_l base'] + list(sp.RANGE_NAMES)
    for ci, lab in enumerate(labels):
        p = rth.copy()
        if ci > 0:
            p[4 + 12 * (ci - 1):16 + 12 * (ci - 1)] = sp.synthetic_ramp(ci - 1)
            p = calculate_subranges(p)
        rec = p[asset['q4']].astype(np.float32)
        rec[~asset['mcore']] = [32, 32, 32]
        im = Image.fromarray(np.clip(rec, 0, 255).astype(np.uint8)).resize((sh.CW * sc, sh.CH * sc), Image.NEAREST)
        img.paste(im, (110 + ci * cw, 40))
        dr.text((110 + ci * cw + 2, 24), lab, fill=(255, 255, 255), font=_font(10))
    out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


# --------------------------------------------------------------- portrait sim

def portrait_similarity(asset, portrait_crop):
    """Rough identity anchor: luma correlation + RGB MAE of the downscaled
    generated head cell vs the portrait head crop (48x48, masked)."""
    ys, xs = np.where(asset['mcore'])
    p = asset['patch'][ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    m = asset['mcore'][ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    ph, pw = p.shape[:2]; side = max(ph, pw)
    canvas = np.zeros((side, side, 3), np.float32); mask = np.zeros((side, side), bool)
    oy = (side - ph) // 2; ox = (side - pw) // 2
    canvas[oy:oy + ph, ox:ox + pw] = p; mask[oy:oy + ph, ox:ox + pw] = m
    a = np.asarray(Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8)).resize((48, 48), Image.LANCZOS), np.float32)
    am = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).resize((48, 48), Image.BILINEAR), np.float32) > 127
    b = np.asarray(portrait_crop.convert('RGB').resize((48, 48), Image.LANCZOS), np.float32)
    corr = sf._corr(sf.luma(a), sf.luma(b), am) if am.sum() > 4 else None
    mae = float(np.abs(a[am] - b[am]).mean() / 255.0 * 100.0) if am.sum() > 0 else None
    return {'luma_corr_48': None if corr is None else round(float(corr), 4),
            'rgb_mae_pct_48': None if mae is None else round(mae, 3)}


MODEL_INFO = {
    'family': 'FLUX.1-schnell',
    'repo': 'https://huggingface.co/black-forest-labs/FLUX.1-schnell',
    'licence': 'Apache-2.0',
    'note': 'distilled 12B rectified-flow model, 4 steps, cfg 1.0; Q4_K_S GGUF quantisation',
    'files': {
        'unet': {'name': UNET, 'source': 'city96/FLUX.1-schnell-gguf', 'bytes': 6783943712,
                 'sha256': '4fd16477b3a5296d0cf722c4b92a9fd7f30d09ac7495826e4465d8de9c9fd973'},
        'clip_l': {'name': CLIP_L, 'source': 'comfyanonymous/flux_text_encoders', 'bytes': 246144152,
                   'sha256': '660c6f5b1abae9dc498ac2d21e1347d2abdb0cf6c0c0c8576cd796491d9a6cdd'},
        't5xxl': {'name': T5, 'source': 'comfyanonymous/flux_text_encoders', 'bytes': 9787841024,
                  'sha256': '6e480b09fae049a72d2a8c5fbccb8d3e92febeb233bbe9dfe7256958a9167635'},
        'vae': {'name': VAE, 'source': 'ffxvs/vae-flux (FLUX ae.safetensors mirror)', 'bytes': 335304388,
                'sha256': 'afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38'},
    },
}


# --------------------------------------------------------------------- main

def core_mask(seq, k):
    sy, sx = seq.crop_box[k]
    return sf.crop_pad(sf.up4(seq.heads[k]), sy, sx, sh.CH, sh.CW).astype(bool)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=str(Path.home() / 'hd-exp' / 'sprite-pilot'))
    ap.add_argument('--gen-dir', default=None, help='scratch dir for generated hi-res + assets (default ROOT/gen-head)')
    ap.add_argument('--out', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'gen-head-metrics.json'))
    ap.add_argument('--review-dir', default=str(Path.home() / 'hd-exp' / 'sprite-pilot' / 'gen-head' / 'sheets'))
    ap.add_argument('--pack-review-dir', default=None)
    ap.add_argument('--dirs', default='0,1,2,3,4,5,6,7,8')
    ap.add_argument('--force', action='store_true', help='regenerate hi-res even if present')
    ap.add_argument('--no-gen', action='store_true', help='reuse existing hi-res files only')
    ap.add_argument('--no-review', action='store_true')
    ap.add_argument('--game', default=str(Path.home() / '.local' / 'share' / 'iwd2r' / 'game'),
                    help='read-only game install (for the runtime hmf_l palette preview)')
    args = ap.parse_args()
    root = Path(args.root)
    gen_dir = Path(args.gen_dir) if args.gen_dir else root / 'gen-head'
    hi_dir = gen_dir / 'hi'
    dirs = [int(x) for x in args.dirs.split(',') if x.strip() != '']
    samples = root / 'samples' / sh.CREATURE
    meta = json.loads((root / 'seqvsframe' / 'frames' / 'meta.json').read_text())
    palette_path = samples / 'palettes' / 'CDMB1G11.pal'
    palette = sp.load_palette(palette_path)
    quantizer = sp.BlockQuantizer(sp.HUMAN, palette)

    # ---- stage 1: generate hi-res heads (FLUX.1-schnell via headless ComfyUI)
    gen_log_path = gen_dir / 'gen-log.json'
    gen_log = {}
    if gen_log_path.exists():
        try:
            for r in json.loads(gen_log_path.read_text()):
                gen_log[int(Path(r['file']).name.split('_')[0].replace('dir', '')) if Path(r['file']).name.startswith('dir') else Path(r['file']).name] = r
        except Exception:
            gen_log = {}
    if not args.no_gen:
        hi_dir.mkdir(parents=True, exist_ok=True)
        new_log = []
        for d in dirs:
            p = hi_dir / GEN_FILES[d]
            if p.exists() and not args.force:
                print('gen skip (exists)', p.name, flush=True)
                continue
            r = run_flux(dst_path=p, prompt=prompt_for(d), seed=GEN_SEED, width=768, height=768,
                         steps=4, guidance=3.5)
            print('gen', d, p.name, r['elapsed_s'], 's', flush=True)
            r['dir'] = d
            new_log.append(r)
        existing = []
        if gen_log_path.exists():
            try:
                existing = json.loads(gen_log_path.read_text())
            except Exception:
                existing = []
        by_dir = {r.get('dir', r.get('file')): r for r in existing}
        for r in new_log:
            by_dir[r['dir']] = r
        gen_log_path.write_text(json.dumps(list(by_dir.values()), indent=1))
    gen_records = {}
    if gen_log_path.exists():
        for r in json.loads(gen_log_path.read_text()):
            gen_records[r.get('dir')] = r
    for d in dirs:
        if d not in gen_records:
            # single-file log fallback (e.g. custom runs)
            p = hi_dir / GEN_FILES[d]
            gen_records[d] = {'file': str(p), 'seed': GEN_SEED, 'steps': 4, 'guidance': 3.5,
                              'width': 768, 'height': 768, 'prompt': prompt_for(d)}

    # ---- load sequences + source face stacks
    seqs = {}
    src_data = {}
    for a, _ in sh.ACTIONS:
        for d in sh.DIRS:
            s = sf.Seq(a, d, root, samples, meta)
            seqs[(a, d)] = s
            src_data[(a, d)] = s.source_face_stack()

    # ---- stage 2: canonical frames (same medoid selection as PR #14) + build assets
    k_walk = {}
    for d in sh.DIRS:
        k_walk[d], _ = sh.choose_canonical(seqs[('walk', d)])
    his = {}
    assets = {}
    for d in dirs:
        seq = seqs[('walk', d)]
        k = k_walk[d]
        his[d] = Image.open(hi_dir / GEN_FILES[d]).convert('RGB')
        mc = core_mask(seq, k)
        patch = downscale_to_cell(his[d], HEAD_CROPS[d], mc)
        ass = build_gen_asset(seq, k, patch, palette, quantizer,
                              {'file': GEN_FILES[d], 'head_crop': HEAD_CROPS[d],
                               'seed': gen_records.get(d, {}).get('seed', GEN_SEED)})
        assets[('walk', d)] = ass
        assets[('attack', d)] = ass
        # scratch asset PNGs (RGB + indexed)
        adir = gen_dir / 'assets'; adir.mkdir(parents=True, exist_ok=True)
        tag = f'genhead_dir{d}_k{k}'
        rgba = np.zeros((sh.CH, sh.CW, 4), np.uint8)
        rgba[..., :3] = np.clip(ass['patch'], 0, 255).astype(np.uint8)
        rgba[..., 3] = np.where(ass['mcore'], 255, 0).astype(np.uint8)
        Image.fromarray(rgba, 'RGBA').save(adir / f'{tag}.png')
        rgba_i = rgba.copy(); rgba_i[..., :3] = np.clip(ass['rec_idx'], 0, 255).astype(np.uint8)
        Image.fromarray(rgba_i, 'RGBA').save(adir / f'{tag}_indexed.png')

    # ---- reference PR #14 canonical-head assets (for compare sheet)
    ref_assets = {}
    for d in sh.DIRS:
        for v in ('lanczos', 'seedvr2'):
            a = sh.build_asset(seqs[('walk', d)], k_walk[d], v, palette, quantizer, root, assets_dir=None)
            if a is not None:
                ref_assets[(v, 'walk', d)] = a
    for d in sh.DIRS:
        for a in ('attack',):
            kk, _ = sh.choose_canonical(seqs[(a, d)])
            ref_assets[('lanczos', a, d)] = sh.build_asset(seqs[(a, d)], kk, 'lanczos', palette, quantizer, root, assets_dir=None)

    # ---- stage 3: evaluation
    evaluation = sh.evaluate_variant(seqs, assets, src_data,
                                     'generated hi-res head (FLUX.1-schnell, portrait/style prompt, seed 202) '
                                     'downscaled to x4 sprite head cell, per facing, quantised in source blocks, '
                                     'head core pasted per frame, weapon preserved')
    paste_core = sh.paste_stats_and_core_consistency(seqs, assets)
    indexing, idx_frames = sh.index_and_setrange(seqs, assets, quantizer, palette, 'core', True)
    print('evaluated genhead_per_facing_core', flush=True)

    # runtime hmf_l palette (best-effort: needs the read-only game install)
    rth = None; rt_info = None
    try:
        if Path(args.game).exists():
            rth, rt_values, rt_info = load_runtime_palette(palette, args.game)
            # runtime asset stats: HSV saturation/value over the head cores
            core_rgb = np.concatenate([rth[assets[('walk', d)]['q4']][assets[('walk', d)]['mcore']]
                                       for d in dirs]).astype(np.float32) / 255.0
            mx = core_rgb.max(axis=1); mn = core_rgb.min(axis=1)
            sat = (mx - mn) / np.maximum(mx, 1e-6)
            rt_info['neon_colour_stats_genhead_cores'] = {
                'px_x4': int(len(core_rgb)),
                'neon_frac_sat_ge_0_6_val_ge_0_5': round(float(((sat >= 0.6) & (mx >= 0.5)).mean()), 4),
                'mean_sat': round(float(sat.mean()), 3), 'mean_val': round(float(mx.mean()), 3),
            }
    except Exception as e:
        print('runtime palette unavailable:', repr(e), flush=True)
        rth = None; rt_info = None

    portrait = Image.open(Path.home() / 'hd-exp' / 'samples' / 'HMF_L.png').convert('RGB')
    portrait_crop = portrait.crop((75, 0, 155, 80))
    asset_index = {}
    for d in dirs:
        ass = assets[('walk', d)]
        ps = portrait_similarity(ass, portrait_crop)
        asset_index[f'walk/dir{d}'] = {
            'canonical_frame': ass['k'],
            'generated_file': GEN_FILES[d],
            'head_crop_hi_res': HEAD_CROPS[d],
            'block_px_core_x4': ass['block_px_core_x4'],
            'membership_violations': ass['membership_violations'],
            'index_quality_core': ass['index_quality_core'],
            'portrait_similarity_rough': ps,
        }

    reference = {}
    hc = root / 'head-canon-metrics.json'
    if hc.exists():
        hcm = json.loads(hc.read_text())
        keep_v = ['nearest_per_facing_core', 'lanczos_per_facing_core', 'lanczos_per_action_core',
                  'seedvr2_per_facing_core', 'seedvr2_per_action_core', 'lanczos_per_facing_region']
        keys = ['face_corr_allpairs', 'face_mad_allpairs_pct', 'face_src_corr', 'face_src_mad_pct',
                'face_canon_delta_corr', 'face_canon_delta_mad_ratio', 'face_detail_temporal_std_pct',
                'body_mad_consec_pct']
        reference['canonical_head_pr14_action_means'] = {
            v: {a: {k: hcm['variants'][v]['by_action'][a].get(k) for k in keys} for a in ('walk', 'attack')}
            for v in keep_v if v in hcm.get('variants', {})}

    # ---- costs
    timings = [gen_records[d].get('elapsed_s') for d in dirs if gen_records.get(d, {}).get('elapsed_s')]
    peaks = [gen_records[d].get('peak_footprint_gb') for d in dirs if gen_records.get(d, {}).get('peak_footprint_gb')]
    cost = {
        'model': MODEL_INFO,
        'gen_seconds_per_head': {'n': len(timings),
                                 'mean': round(float(np.mean(timings)), 2) if timings else None,
                                 'min': round(float(np.min(timings)), 2) if timings else None,
                                 'max': round(float(np.max(timings)), 2) if timings else None,
                                 'total': round(float(np.sum(timings)), 2) if timings else None},
        'peak_footprint_gb_max': round(float(np.max(peaks)), 2) if peaks else None,
        'gen_log': gen_records,
    }

    out = {
        'meta': {
            'creature': sh.CREATURE,
            'actions': {'walk': 10, 'attack_slash': 14},
            'dirs': 9,
            'pilot': 'generative hi-res head scaled DOWN to the x4 sprite head cell',
            'model': MODEL_ID,
            'generation': {'width': 768, 'height': 768, 'steps': 4, 'cfg': 1.0, 'guidance': 3.5,
                           'sampler': 'euler/simple', 'seed': GEN_SEED,
                           'prompt_template': f'{STYLE}: {IDENTITY}, <view>. <tail>',
                           'views': VIEWS, 'style': STYLE, 'identity': IDENTITY, 'tail': TAIL,
                           'back_tail': BACK_TAIL,
                           'prompts': {str(d): prompt_for(d) for d in dirs}},
            'downscale': 'generated head cropped to HEAD_CROPS (hi-res head box), cover-scaled LANCZOS '
                         'to the x4 head-core bbox of the aligned 80x80 window, placed centred; '
                         'head core mask from the 1x source idx (hair 76-87 | skin 40-51 | fixed >=88)',
            'head_crops_hi_res_768': {str(d): HEAD_CROPS[d] for d in dirs},
            'palette_mapping': 'semantic block map inside the head core (skin 40-51 for warm pale face pixels, hair '
                               '76-87 for dark hair/beard, fixed >=88 for red cloth/bright/detail pixels; body blocks '
                               'unchanged), then nearest-within-block CIE Lab KD-tree (sprite_palette.BlockQuantizer); '
                               'block membership / SetRange exact against that block map',
            'paste_mask': 'canonical head core intersected with target source alpha, target weapon-layer pixels '
                          'preserved; source alpha unchanged (sprite_head_canon.apply_canonical)',
            'alignment': 'head-core centroid x4 crop_box (same as sprite_face/sprite_head_canon)',
            'palette': str(palette_path),
            'palette_sha256': sp.sha256_file(palette_path),
            'portrait_reference': str(Path.home() / 'hd-exp' / 'samples' / 'HMF_L.png'),
            'fidelity_caveat': 'the 1x source head is ~8-10 px with no facial anatomy; fidelity to the source face '
                               'is not the goal (the generated head deliberately replaces it). Source fidelity '
                               'numbers are kept only for comparability with the PR #14 canonical-head table.',
            'face_arm_metrics_note': 'sprite_face.face_metrics on the pasted sequence masters (all-pairs face '
                                     'correlation/MAD, source fidelity, canonical delta, detail flicker, body control)',
        },
        'cost': cost,
        'runtime_palette_preview': rt_info,
        'assets': asset_index,
        'evaluation': {'genhead_per_facing_core': evaluation},
        'paste_and_core_consistency': paste_core,
        'indexing': {'genhead_per_facing_core': indexing, 'asset_block_membership': asset_index},
        'reference': reference,
    }
    out_path = Path(args.out); out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1))
    (root / 'gen-head-metrics.json').write_text(json.dumps(out, indent=1))

    # ---- review sheets
    if not args.no_review:
        rdirs = [Path(args.review_dir)]
        if args.pack_review_dir:
            rdirs.append(Path(args.pack_review_dir))
        walk_sub = [seqs[('walk', d)] for d in (0, 2, 4, 7)]
        attack_sub = [seqs[('attack', d)] for d in (0, 2, 4, 8)]
        rows = [
            ('source x4', lambda s: s.src_o4),
            ('sequence base', lambda s: [sf.over_black(x) for x in s.masters['sequence']]),
            ('canonical lanczos', lambda s: sh.apply_canonical(s, ref_assets[('lanczos', s.action, s.d)], 'core', True)),
            ('genhead', lambda s: sh.apply_canonical(s, assets[(s.action, s.d)], 'core', True)),
        ]
        walk_dirs = [d for d in dirs]
        jobs = [
            ('genhead_cells.png', lambda p: cells_sheet(walk_dirs, his, assets, palette, p, rth=rth)),
            ('genhead_zoom.png', lambda p: zoom_sheet(seqs, assets, p, dirs=(0, 2, 4, 8),
                                                      title='in-frame walk canonical frame at delivery zoom (RGB head + body, genhead pasted)')),
            ('genhead_contact_walk.png', lambda p: sh.contact_sheet(walk_sub, rows, p)),
            ('genhead_contact_attack.png', lambda p: sh.contact_sheet(attack_sub, rows, p)),
            ('genhead_recolour.png', lambda p: sh.recolour_sheet(
                {('walk', 0): assets[('walk', 0)], ('attack', 0): assets[('attack', 0)]}, palette, p)),
        ]
        if all(('seedvr2', 'walk', d) in ref_assets for d in (0, 2, 4, 8)):
            jobs.insert(1, ('genhead_compare.png', lambda p: compare_sheet(
                seqs, assets, ref_assets, his, portrait, p)))
        if rth is not None:
            def _rt_frame(seq, ass, d):
                q = idx_frames[('walk', d)][ass['k']]
                rgb = rth[q].astype(np.float32)
                alpha = seq.masters['sequence'][ass['k']][..., 3] > 127
                rgb[~alpha] = 0
                return rgb
            jobs += [
                ('genhead_runtime_recolour.png',
                 lambda p: runtime_recolour_sheet(assets[('walk', 0)], rth, p)),
                ('genhead_runtime_zoom.png',
                 lambda p: zoom_sheet(seqs, assets, p, dirs=(0, 2, 4, 8), frame_fn=_rt_frame,
                                      title='in-frame walk canonical frame at delivery zoom (palette-indexed + runtime hmf_l, genhead pasted)')),
            ]
        for rdir in rdirs:
            rdir.mkdir(parents=True, exist_ok=True)
            for fname, fn in jobs:
                fn(rdir / fname)
            print('wrote review sheets to', rdir)

    summary = {}
    for a in ('walk', 'attack'):
        summary[a] = {k: evaluation['by_action'][a].get(k) for k in [
            'face_corr_allpairs', 'face_mad_allpairs_pct', 'face_src_corr', 'face_src_mad_pct',
            'face_canon_delta_corr', 'face_canon_delta_mad_ratio', 'face_detail_temporal_std_pct',
            'body_mad_consec_pct']}
    print(json.dumps({'out': str(out_path), 'summary': summary,
                      'paste': paste_core['paste'], 'core_only': paste_core['core_only'],
                      'indexing': {k: indexing[k] for k in [
                          'frames', 'px_x4', 'membership_violations', 'transparent_violations',
                          'shadow_violations', 'setrange_changed_outside', 'setrange_missed']},
                      'cost': {k: cost[k] for k in ['gen_seconds_per_head', 'peak_footprint_gb_max']},
                      'asset_index': asset_index}, indent=1))


if __name__ == '__main__':
    main()
