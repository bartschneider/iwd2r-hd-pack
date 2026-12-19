# HD-pack pilot part 2 — SeedVR2 arm (research §6.2 arm 3)

**Date:** 2026-12-19 (UTC) · **Machine:** Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3 (26C62)
**Status:** ran end to end as specified. Native ComfyUI + SeedVR2 7B INT8 works on MPS here; no fallback needed (3B INT8 was also downloaded and smoke-tested).

## Verdict

- **MPS + ComfyUI native SeedVR2 7B INT8 is trustworthy on this Mac for this workload.** 79 batch inferences
  (plus smoke/variant/reproducibility runs) produced valid, finite, non-blank images; zero crashes, zero NaN,
  zero black frames; bit-identical output on a repeat run; peak sampled process footprint 13–14 GB of 128 GB.
  No custom nodes, no flash-attention hacks, no NaN workarounds were needed.
- **Quality is class-dependent, as the research predicted.** Excellent on portrait, area crop and spell frames;
  good on area-animation frames over the x4 area; weak on exact UI chrome (1 px border geometry moves) and on
  the 3–5 px axe sprite (key-palette colour ramps are reshaped; standalone axe is not usable). The 27–33 px
  character body survives structurally but is smoothed from hard key-palette blocks into gradients.
- **Colour correction:** PST-style `true_colours` low-frequency correction beat both `none` and ComfyUI `LAB`
  on all three comparison subsets (MAE −6.5 % to −34.7 % vs `none`). Recommend `pst` as the default; `LAB`
  helps the portrait but hurts UI and the key-palette sprite.
- **Recommendation:** use SeedVR2 7B INT8 as the quality challenger for portraits, whole-area crops and
  spell/area-animation frames; keep nearest/xBRZ for exact UI chrome (or hand-fix chrome); do not ship raw
  SeedVR2 RGB for runtime-remapped character/equipment art (use the index/material + detail sidecar route or
  conservative x2). Whole-game throughput is the real cost (see extrapolation below).

## Against the pack README: visual target and prior art

The repo README sets the bar as **Pillars of Eternity II: Deadfire's look, not just a sharper original**:
upscaled art, **depth and normal maps** for area art and sprites (so iwd2r lighting — torches, spells,
day/night, shadows — reaches the scene; characters stay 2D lit through normal maps), and **animated overlays**
where scenery should move (water, foliage, fog). This pilot arm measures only the first item — the upscaled RGB
stage. Where it stands against the README's references and target:

- **SeedVR 7B** (the model named in Prior art): used here as the 7B INT8 checkpoint
  (`seedvr2_7b_int8_convrot.safetensors`, SHA-256 in `hashes.md`), run natively through ComfyUI on MPS. The
  generated detail confirms the README's point that this is reconstruction-plus-invention, not a faithful
  render of a sharper original.
- **PST:EE Forever** (the README points at its compare page and frame-by-frame raw sprite files as the same BAM
  problem): the arm copies its recipe (one still per call, fixed seed, euler/simple 1 step, lanczos x4,
  VAE 512/128, separate matte, PST `true_colours` low-frequency correction, crop-and-abut intent). Our review
  sheets mirror its frame-by-frame sprite/effect comparison for FIREBAX, 1000MS1 and the body+axe cycle. We did
  not produce a web-style vanilla-vs-mod page or a motion compare loop; those remain review additions.
- **BG2 HD Visual Project** (4× maps, animated scenery, reworked sprites): our area crop is the x4 map
  comparison and the x2 BOX sprite masters test its "x2 can beat x4 for sprites" finding — x2 looked less
  plastic on the 27–33 px body, as BG2HD found. Animated scenery (overlays) is not produced by this arm.
- **Where the sample results stand vs the PoE II bar:** the RGB upscale gets portrait, spell and area
  crop/animation noticeably closer to a painted look (with invented cracks/filigree/grain and a `pst` colour
  pass), but it is still "a sharper original" in the target's terms. It does **not** reach the README bar on
  its own: UI chrome and the 3 px axe/remapped character art are below bar as-is, and this arm produces **no
  depth maps, no normal maps and no animated overlays** (and no hand retouch). It is the upscaler ablation
  stage of the pipeline, not a pack deliverable.
- **What the pipeline must add beyond upscaling to hit the README target:** depth + normal estimation for
  area art and sprites (AI depth/normal pass, temporally consistent across character frames and atlases, with
  alpha/shadow separated, hand-touched-up) so iwd2r's lighting works; animated overlays for water, foliage
  and fog (SeedVR2 area frames and 1000MS1-style animations are inputs/context for these, not the overlays
  themselves); the index/material + detail sidecar route (spike b2/Q3M) for runtime-remapped character and
  equipment art so palettes survive; the future `override/hd/` pack contract with depth/normal/overlay
  payloads; and human identity/invention review plus looping motion review (APNG/GIF) before acceptance.
  SeedVR2's RGB output is a strong detail layer for portraits, areas, spells and area animation to feed those
  later stages; depth/normal and overlay generation were out of scope for this pilot (research §8).

## Runtime installed

Everything lives under `~/hd-exp/seedvr2/`; outputs under `~/hd-exp/out/seedvr2/`.

| Component | Version / location |
|---|---|
| ComfyUI | native upstream clone `~/hd-exp/seedvr2/ComfyUI`, version **0.49.0**, commit `3345662d7ab15b79fad722a618152b8d3d4dc7a7` (no custom nodes added) |
| Python env | `~/hd-exp/seedvr2/venv` (uv, Python 3.12.13) |
| PyTorch | 2.16.0 (MPS built + available), torchvision 0.29.2 |
| Key packages | transformers 5.27.1, safetensors 0.8.0, numpy 2.5.5, Pillow 13.0.0, scipy 1.18.1, scikit-image 0.26.0, comfy-kitchen 0.2.44, comfy-aimdo 0.6.2, comfyui-frontend-package 1.62.3, comfyui-workflow-templates 0.11.142 |
| Device / attention | MPS, ComfyUI default attention (`Using sub quadratic optimization for attention`); comfy-kitchen eager backend; log: `Detected mixed precision quantization`, INT8 convrot ops run through the emulated path; `model weight dtype torch.bfloat16, manual cast: torch.bfloat16`; VAE fp16; `comfy-aimdo unsupported operating system: Darwin` (not fatal) |
| Server command | `cd ~/hd-exp/seedvr2/ComfyUI && ../venv/bin/python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch` (log `~/hd-exp/seedvr2/comfyui.log`) |

### Models fetched (Hugging Face `Comfy-Org/SeedVR2`, Apache-2.0 per Comfy docs)

| File | Bytes | SHA-256 |
|---|---:|---|
| `diffusion_models/seedvr2_7b_int8_convrot.safetensors` | 8,334,897,976 | `5aa0d25fc9d35e449b659d0c9a5dcb22e2a4fa04032101b95a39da42b32c1be6` |
| `diffusion_models/seedvr2_3b_int8_convrot.safetensors` (fallback, smoke-tested only) | 3,458,259,704 | `c3dec8bcc5916843a8a858572970597462e1f2dc598d6dfd818f6cd40f53a157` |
| `vae/seedvr2_ema_vae_fp16.safetensors` | 501,324,814 | `20678548f420d98d26f11442d3528f8b8c94e57ee046ef93dbb7633da8612ca1` |

(Also in `~/hd-exp/seedvr2/model-hashes.txt`; versions in `versions.txt`.) Weights were not committed anywhere.

## Recipe (identical to the stock 7B INT8 template / PST:EE Forever `tools/hires/upscale.py`)

ComfyUI graph submitted over the HTTP API (`~/hd-exp/seedvr2/seedvr_client.py`, batch driver `run_batch.py`):

`LoadImage → ResizeImageMaskNode(lanczos, x4) → SeedVR2Preprocess → VAEEncodeTiled → SeedVR2Conditioning → KSampler → VAEDecodeTiled → SeedVR2PostProcessing → SaveImage`

- Model `seedvr2_7b_int8_convrot.safetensors`, `weight_dtype=default`; VAE `seedvr2_ema_vae_fp16.safetensors`
- Pre-resize **lanczos x4** (so the model refines a x4 lanczos target at x4 resolution); scale 4
- **Seed 959948902156062** (fixed), **steps 1, cfg 1.0, sampler euler, scheduler simple, denoise 1.0**
- VAE encode/decode tiled, **tile 512 / overlap 128** (temporal 4096/8 defaults for a single frame)
- One still image per call (each frame independent; no temporal/video latent), `color_correction_method` = `none` for masters, variants below

### Input preparation (game-specific, important)

- The sample PNGs store transparent pixels as the green key colour `(0,255,0)`. RGB was never fed straight in.
- Sprites/UI/animation/portrait: transparent pixels filled from the **nearest opaque colour** (Euclidean distance
  transform on the mask). FIREBAX (additive-style fire on black): filled **black** per research §4.4.
- `CDMB1G11` has active shadow (palette entry 1 is the only black palette entry): opaque pure-black pixels were
  taken as shadow, removed from inference by filling from the nearest non-transparent, non-shadow neighbour,
  and reconstructed afterwards as a nearest-x4 mask (`out/seedvr2/masks/CDMB1G11/*__shadow_x4.png`).
- Alpha at x4 is reconstructed separately: source hard coverage upscaled **nearest x4**; on the x4 master
  shadow pixels are written opaque black to match source semantics (same as w19a's PNGs). On every sprite
  bundle, alpha after x4→1x BOX comparison is exact (`alpha_mae_1x = 0.0000`).
- x2 is BOX downsample of the x4 master (`Pillow Image.BOX`; alpha mask boundaries sit on 4×4 blocks so BOX to
  x2 mixes nothing across the mask).
- Blank/placeholder frames: `FIREBAX/frame_029` (300×244, 0 opaque px, not referenced by the 28-entry cycle)
  and `frame_028` (2 opaque px, also unreferenced) are effectively blank; inference ran, alpha is empty/2 px.
  `1000MS1/frame_015` (4×4, 0 opaque px) was not sent to the model; an empty transparent master is written.
  These are the only QA flags; all real frames passed the finite/non-blank checks.

## What ran, timings, memory

Batch wall time **196 s** of inference for 79 images (excluding variants/smoke). Model load into MPS: ~5–8 s
(7,947 MB weights + 478 MB VAE per ComfyUI log); warm per-image API wall time below. `peak footprint` is the
sampled macOS `phys_footprint` of the ComfyUI server process (≈10 GB resident with 7B+VAE loaded; 13–14 GB
sampled peak). `ps` RSS is misleading on MPS (wired unified memory), so `footprint` is reported.

| Bundle | Files | Mean wall | Max wall | Mean 1x MAE | Mean 1x PSNR | Mean 1x SSIM |
|---|---:|---:|---:|---:|---:|---:|
| GBTNSTD UI 117×25 | 12 | 1.65 s | 3.08 s | 6.09 | 30.14 | 0.896 |
| HMF_L portrait 210×330 | 1 | 6.60 s | 6.60 s | 2.05 | 37.84 | 0.970 |
| CDMB1G11 body cycle 0 | 10 | 2.09 s | 3.05 s | 14.56 | 20.13 | 0.933 |
| WQLAXG1 axe cycle 0 | 10 | 1.83 s | 3.04 s | 45.30 | 12.90 | 0.630 |
| FIREBAX spell | 30 (28 real) | 2.34 s | 8.13 s (300×244) | 6.23 | 30.00 | 0.969 |
| 1000MS1 area animation | 16 (15 infer + 1 blank) | 2.24 s | 3.06 s | 2.43 | 36.65 | 0.989 |
| AR1000 area crop 512×512 | 1 | **26.65 s** | — | 6.25 | 28.86 | 0.873 |

- Metrics: x4 master BOX-downsampled to 1x, compared against source (MAE/PSNR over source-opaque pixels; SSIM
  on the 1x composite over black). They find regression targets, not quality verdicts — the portrait/area
  metrics reward photometric consistency while the model's value is added detail.
- Per-small-sprite runs are dominated by fixed cost (~1.5–2.5 s/frame for 25–120 px sources, output ≤1280 px).
- Area crop 512×512 → 2048×2048 took **26.65 s** (≈9.8 k source px/s, ≈157 k output px/s).
- **Rough whole-install extrapolation** (not a production estimate): 2.66 Gpx BAM+TIS+MOS at the area-crop
  rate ≈ 75 h of inference (~3.1 days) on one MPS process; ~802k unique BAM frames at the 1.5–2.5 s per-frame
  rate ≈ 330–560 h if run one frame per call. Packed atlases/batching and overlapping area tiles are needed
  before extrapolating further; only the 512² single-tile crop was measured, not a 1024² crop with 128 px
  overlap or a full 3200×2304 area.
- Reproducibility: re-running `GBTNSTD/frame_001` with the same seed gave **bit-identical pixels** (max abs
  diff 0).
- 3B INT8 fallback smoke on a 128×128 portrait crop: valid output, 3.57 s warm; fidelity vs source
  MAE 3.55 / PSNR 32.9 / SSIM 0.913 vs 7B on the same crop MAE 2.30 / PSNR 36.0 / SSIM 0.969. 7B was kept.

## Colour-correction comparison (portrait + one UI frame + one character frame)

All three use the same SeedVR2 x4 raw output geometry; `pst` = PST:EE Forever `true_colours` (Gaussian
σ = 2.0 source px low-frequency difference added back) applied post hoc to the `none` raw output; `lab` =
ComfyUI `SeedVR2PostProcessing color_correction_method=lab`. Compare at 1x (BOX downsample) vs source:

| Subset | Variant | MAE 1x | PSNR 1x | SSIM 1x |
|---|---|---:|---:|---:|
| HMF_L portrait | none | 2.046 | 37.84 | 0.9702 |
| | LAB | 1.45 | 40.15 | 0.9778 |
| | **PST low-freq** | **1.337** | **40.76** | **0.9800** |
| GBTNSTD frame_000 (UI) | none | 8.859 | 26.09 | 0.8811 |
| | LAB | 9.27 | 25.31 | 0.8505 |
| | **PST low-freq** | **7.699** | **27.13** | **0.8997** |
| CDMB1G11 frame_043 (character) | none | 14.387 | 20.35 | 0.9446 |
| | LAB | 16.89 | 19.87 | 0.9158 |
| | **PST low-freq** | **13.458** | **20.81** | **0.9489** |

Visual check (`pack/review/pilot-1/seedvr2/sheets/portrait_HMF_L_variants_*.png`,
`ui_GBTNSTD_variants.png`, `character_frame043_variants.png`): differences are subtle in the portrait and UI (PST is closest to source
tone without washing out the red scarf); LAB shifts the key-palette sprite's colours more. **PST wins on all
three; use it as the default.** For runtime-remapped sprites this only matters for the RGB detail layer —
palette identity must not come from SeedVR2 RGB at all.

## Quality notes per class (review sheets in `pack/review/pilot-1/seedvr2/sheets/`)

- **UI — GBTNSTD (12 frames 117×25).** Fills get convincing stone/leather texture at x4 and look sharp at x2.
  However the 1 px outer border is altered: the bright outer border on rows 0–1 / columns 0 and last is lost or
  shifted (row-wise mean |diff| at 1x: row 0 = 28.2, row 1 = 46.1 vs 11–20 interior; MAE 6.09 overall), corners
  become rounded and the gap between outer frame and panel changes. `nearest` remains the safe choice for exact
  UI chrome; if SeedVR2 is used, hand-fix/overlay the original border or restrict inference to interior fill.
- **Portrait — HMF_L.BMP 210×330.** Best result. Eyes, beard, red scarf, pauldron, strap read crisply; identity
  is preserved (same face, pose, expression). The model does add detail not in the source — pauldron
  engraving/filigree, leather grain, extra hair strands, specular glints. Treat as generative, not recovered
  detail; needs a human identity/invention check per portrait. Face enhancer was not used.
- **Character + axe — CDMB1G11 + WQLAXG1 cycle 0 (10+10 frames, 33×45 composite canvas).**
  - Body (27–33×39–45): silhouette, limb placement and shadow mask preserved; hard key-palette blocks become
    smooth shaded gradients. x2 BOX looks better than x4 at logical size (less plastic), matching BG2HD.
  - Axe (2–5×14–18, i.e. 3 px-wide shafts/blades): SeedVR2 does not recover this; key-palette ramps are
    replaced by metallic-looking gradients and standalone frames degrade (MAE 45.3, SSIM 0.630). It is too few
    source pixels for the model — exclude or keep nearest/xBRZ.
  - Composite at original centres (`x4/composite offsets = meta offsets × 4`) aligns exactly, no offset drift;
    body and axe share the recipe. Colour is not palette-preserving: raw RGB frames from this arm are not
    acceptable for runtime-remapped character art; the spike's b2/Q3M index+detail route (AI detail layer +
    deterministic index zones) remains the path for this class. Temporal shimmer across the walk cycle was not
    judged in motion (static frames only); review loops before any character acceptance.
- **Spell — FIREBAX (28-cycle frames 0–27 + 2 unreferenced/blank).** Very good: orb/fire body, hot cores and
  edges are preserved with cleaner gradients; no dark filler halos, no black/NaN; SSIM 0.969 at 1x. Black fill
  was used for additive-style input. Loop wrap was not reviewed in motion; frames are independent (no video
  latent), so expect minor per-frame variation rather than smearing.
- **Area animation + context — 1000MS1 over AR1000 512×512 crop.** Strong: x4 area crop is a clear improvement
  (stone courses, snow, roof planks, boat) with geometry intact; 1000MS1 frames land exactly at the original
  animation placement scaled ×4 (verified overlay, `pack/review/pilot-1/seedvr2/sheets/area_anim_1000MS1_compare.png`,
  `overlays/AR1000_1000MS1_frame_XXX_sv2_x4.png`); the smoke/steam puff stays coherent. Slight invented
  masonry cracks/patina possible — human review. Forecast: viable area route, but tiled big-area benchmarking
  (1024² crops, 128 px overlap, seams) is still unmeasured.

## Outputs

- `~/hd-exp/out/seedvr2/x4/<bundle>/…png` — 90 RGBA x4 masters (portrait, 12 UI, 10 body, 10 axe, 10 composites,
  30 spell, 16 area-animation incl. blank frame_015, AR1000 crop)
- `~/hd-exp/out/seedvr2/x2/<bundle>/…png` — 90 BOX-downsampled x2 (same set + composites)
- `~/hd-exp/out/seedvr2/variants/` — 9 colour-correction masters (portrait, GBTNSTD frame_000, CDMB1G11 frame_043 × none/lab/pst)
- `~/hd-exp/out/seedvr2/masks/CDMB1G11/` — 10 shadow masks x4
- `~/hd-exp/out/seedvr2/sheets/` — 15 contact sheets (UI compare/variants; portrait compare/detail/variants full+detail;
  character composite/body/axe/variants; spell overview src+sv2 and detail; area crop compare; area-animation compare)
- `~/hd-exp/out/seedvr2/overlays/` — 6 full x4 area-crop+animation overlays
- `~/hd-exp/out/seedvr2/metrics.json` — recipe, per-run timings/memory/QA/sha256/compare metrics
- Scripts: `~/hd-exp/seedvr2/{seedvr_client.py,run_batch.py,postproc.py,sheets.py}`; inputs/raw intermediates in
  `~/hd-exp/work/seedvr2/`.

### In the repository (this PR, `pipeline/seedvr2/`)

Committed (text + review sheets only; no model weights, no game-art masters/inputs):

- `pipeline/experiments/seedvr2.md` — this report
- `pipeline/seedvr2/seedvr_client.py`, `run_batch.py` — ComfyUI API client/workflow and batch driver
- `pipeline/seedvr2/postproc.py`, `sheets.py` — QA/metrics/colour-correction helpers and contact-sheet builder
- `pack/review/pilot-1/seedvr2/sheets/` — the 15 review contact sheets (copies of `~/hd-exp/out/seedvr2/sheets/`)
- `pipeline/seedvr2/hashes.md` — model SHA-256/sizes, runtime versions, recipe and seed
- `pipeline/seedvr2/metrics.json` — per-run recipe, timings, memory, QA and output SHA-256

The scripts resolve `~/hd-exp` by default and honour `HD_EXP` / `HD_SAMPLES` / `HD_SEEDVR2_OUT` /
`HD_SEEDVR2_WORK` / `COMFY_ROOT` / `COMFY_PIDFILE`. The x4/x2 masters, variants, masks, overlays and
per-run inputs/raw outputs stay in `~/hd-exp/` and are not committed.

## Licence / handling notes

- SeedVR2 code/weights: Apache-2.0 per Comfy docs; weights fetched from `Comfy-Org/SeedVR2` with recorded
  hashes; not bundled in any pack artefact.
- All outputs are derived from IWD2 game art (fan-work, non-commercial, player must own the game); the sample
  PNGs are derived game art kept out of git. The model is generative: added cracks, filigree, grain and
  gradients are synthetic, not recovered original detail.

## Measured wall

None. ComfyUI native SeedVR2 7B INT8 ran on MPS on the first attempt; no errors or workarounds were needed.
(Only noted quirks: `comfy-aimdo` logs unsupported on Darwin and the INT8 ops run through comfy-kitchen's eager
emulation; first load took ~5–8 s, warm runs 1.5–3 s.)
