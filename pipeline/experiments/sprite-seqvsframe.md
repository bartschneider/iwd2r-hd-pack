# HD-pack sprite pilot — part 2: SeedVR2 sequence (video) vs frame-by-frame

**Date:** 2026-12-21 · **Machine:** Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3 (26C62)
**Branch / PR:** `sprite/pilot-seqvsframe` → thierbig/iwd2r-hd-pack main
**Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** `pipeline/fidelity.md` (creature/equipment animation row)
**Outputs (scratch, not committed):** `~/hd-exp/sprite-pilot/seqvsframe/` (`metrics.json`, `inference.json`, `frames/`, `raw/`, `masters/`, `sheets/`, `loops/`); this report is also copied to `~/hd-exp/sprite-pilot/seqvsframe.md`.

## Verdict

- **Sequence/video mode IS supported by the installed stock build.** ComfyUI 0.49.0 (`~/hd-exp/seedvr2/ComfyUI`, commit `3345662d7ab15b79fad722a618152b8d3d4dc7a7`) ships built-in SeedVR2 video nodes in `comfy_extras/nodes_seedvr.py` (no custom nodes): `SeedVR2Preprocess` takes a 4-D `IMAGE` batch `(T,H,W,C)` and pads it to `4n+1` frames; `VAEEncodeTiled`/`VAEDecodeTiled` carry a 5-D `(B,C,T,H,W)` latent; `SeedVR2Conditioning` rejects anything that is not a 5-D SeedVR2 latent; the stock blueprint `blueprints/Upscale Video (SeedVR2 3B Int8).json` wires the same path (`LoadVideo → … → SeedVR2Preprocess → VAEEncodeTiled → … → VAEDecodeTiled → …`). In this arm a lossless APNG in one `LoadImage` call supplied the 4-D sequence; outputs came back with exactly the original frame count (Post-Processing trims the `4n+1` padding frames).
- **Sequence mode is 9.2× faster overall** on 28 sequences / 361 frames across both `s28a` creatures: **79.2 s vs 724.9 s** (0.22 s/frame vs 2.01 s/frame; per-sequence 5.8–11.8×). Peak ComfyUI `phys_footprint` is **14.0 GB in both modes** (the 7B INT8 model dominates and stays resident; `ps` RSS reads ~1 GB on MPS and is not the real number).
- **Shimmer is only modestly reduced, and not universally.** Against a static-source flicker metric (source pixels opaque and identical in both consecutive frames, measure mean abs RGB change at x4 master), sequence mode lowers the action mean by **25% (human walk)**, **14% (human attack)** and **22% (beetle walk)**, but is **13% worse on beetle attack**. At 1× delivery sampling the effect flips sign on both attacks (human attack +14% worse, beetle attack +15% worse). Absolute static-source flicker stays **5–8%** of full scale on humanoid sprites and **1–2%** on beetle in both modes — far above the policy's proposed `>1%` alarm, and palette quantisation was not run.
- **Sequence mode costs detail and source fidelity.** Delivery-scale (1× BOX) SSIM against source: human walk **0.955 → 0.867**, human attack **0.985 → 0.962**, beetle walk **0.943 → 0.941** (tie), beetle attack **0.946 → 0.921**; x4 high-pass sharpness (luma, σ=2) drops to **0.86× / 0.82× / 0.88× / 0.97×** of frame-by-frame. Visually the sequence output is smoother/softer on fast-moving humanoid frames; lower consecutive-frame MAD (0.68–0.97× source) is therefore partly temporal smoothing, not purely less noise. This is the key trade-off against the pilot-1 frame-by-frame default.
- **Recommendation for issue #6:** use the native video/sequence path as the **throughput default** (9× cheaper, one sequence per cycle × direction, identical memory), but do **not** treat it as a shimmer fix or a quality upgrade on its own. It needs the palette-indexed output stage and normal-map/temporal review before acceptance, and its detail loss on fast humanoid walk/attack should be weighed against frame-by-frame x2 or a temporal-consistency pass. Loop wrap is also imperfect on beetle attack (sequence last→first MAD 2.5–3.6× source).

## What was run

Inputs are the `s28a` official sample bundles (`~/hd-exp/sprite-pilot/samples/`, READY marker; `frames.md` / manifests):

| Creature | Action (game sequence) | Directions | Frames/dir | Frames total | Layers composited |
|---|---|---|---:|---:|---|
| `human_fighter_axe` (palette-remapped humanoid) | `walk` (SEQ_WALK 10) | 9 (S, SSW, SW, SWW, W, NWW, NW, NNW, N) | 10 | 90 | `CDMB1G11` body + `WQLAXG1` axe |
| `human_fighter_axe` | `attack_slash` (A1 pair) | 9 | 14 | 126 | `CDMB1A1` body + `WQLAXA1` axe |
| `beetle` (fixed-palette monster) | `walk` | 5 (S, SW, W, NW, N; mirror covers other half) | 16 | 80 | `MBETWK` body |
| `beetle` | `attack` | 5 | 13 | 65 | `MBETA1` body |

- **Frame preparation:** per animation × direction, body (and axe for the humanoid) are composited at their shared engine anchor onto one fixed union canvas (`origin = -min(-centre)`; frame top-left = `origin - centre`), the same canvas convention for RGB, alpha and shadow. Shadow pixels come from raw `.idx == 1`, excluded from RGB inference (filled from nearest non-shadow opaque neighbour), and reconstructed as a separate mask. All-transparent 1×1 weapon placeholders (human attack cycles 6/7/8) are treated as blank. 28 sequences total.
- **Two arms, same recipe otherwise:** model **SeedVR2 7B INT8** (`seedvr2_7b_int8_convrot.safetensors`, SHA-256 in `pipeline/seedvr2/hashes.md`) + `seedvr2_ema_vae_fp16.safetensors`; `lanczos x4` pre-resize; `tile 512 / overlap 128`; `KSampler` euler/simple, **1 step, cfg 1.0, denoise 1.0, seed 959948902156062**; `color_correction=none`; MPS.
  - **sequence:** one `LoadImage` of the aligned APNG → `ResizeImageMaskNode` → `SeedVR2Preprocess` → `VAEEncodeTiled` (temporal 64/8, the stock blueprint defaults) → `SeedVR2Conditioning` → `KSampler` → `VAEDecodeTiled` → `SeedVR2PostProcessing` → `SaveImage` (1 ComfyUI call per sequence).
  - **frame:** the pilot-1 path — each prepared RGB frame sent as its own still `LoadImage` call with the same seed/recipe (n calls per sequence).
  - Output masters are x4 RGB with nearest-x4 alpha and shadow pixels restored as opaque black (same master convention as `pipeline/seedvr2/run_batch.py`).
- **Not run (out of scope per brief):** normal-map arm, palette-indexing finalisation, runtime-palette recolouring, review over assembled AR1000 tiles. Humanoid frames are still the raw key palette, not in-game colours.

## Runtime and memory per sequence

All times are warm ComfyUI prompt wall time from the API (`/history`), excluding model load (~5–8 s once at server start, shared by both arms). `peak fp` is sampled macOS `phys_footprint` of the ComfyUI server process.

| creature | action | dir | frames | 1x canvas | x4 out | frame s | seq s | speedup | peak fp GB (frame/seq) |
|---|---|---|---:|---|---|---:|---:|---:|---|
| human_fighter_axe | walk | dir0 S | 10 | 33x45 | 132x180 | 16.98 | 1.61 | 10.5x | 14.0/14.0 |
| human_fighter_axe | walk | dir1 SSW | 10 | 38x45 | 152x180 | 18.25 | 1.69 | 10.8x | 14.0/14.0 |
| human_fighter_axe | walk | dir2 SW | 10 | 45x46 | 180x184 | 18.43 | 1.68 | 11.0x | 14.0/14.0 |
| human_fighter_axe | walk | dir3 SWW | 10 | 48x48 | 192x192 | 18.64 | 2.21 | 8.4x | 14.0/14.0 |
| human_fighter_axe | walk | dir4 W | 10 | 48x47 | 192x188 | 20.43 | 2.10 | 9.7x | 14.0/14.0 |
| human_fighter_axe | walk | dir5 NWW | 10 | 44x51 | 176x204 | 21.05 | 2.26 | 9.3x | 14.0/14.0 |
| human_fighter_axe | walk | dir6 NW | 10 | 34x55 | 136x220 | 18.62 | 2.17 | 8.6x | 14.0/14.0 |
| human_fighter_axe | walk | dir7 NNW | 10 | 35x52 | 140x208 | 19.19 | 2.16 | 8.9x | 14.0/14.0 |
| human_fighter_axe | walk | dir8 N | 10 | 33x57 | 132x228 | 20.20 | 2.17 | 9.3x | 14.0/14.0 |
| human_fighter_axe | attack | dir0 S | 14 | 52x96 | 208x384 | 29.25 | 3.23 | 9.1x | 14.0/14.0 |
| human_fighter_axe | attack | dir1 SSW | 14 | 45x97 | 180x388 | 28.84 | 2.75 | 10.5x | 14.0/14.0 |
| human_fighter_axe | attack | dir2 SW | 14 | 60x95 | 240x380 | 29.01 | 3.82 | 7.6x | 14.0/14.0 |
| human_fighter_axe | attack | dir3 SWW | 14 | 81x95 | 324x380 | 28.89 | 4.38 | 6.6x | 14.0/14.0 |
| human_fighter_axe | attack | dir4 W | 14 | 89x90 | 356x360 | 28.86 | 4.94 | 5.8x | 14.0/14.0 |
| human_fighter_axe | attack | dir5 NWW | 14 | 85x84 | 340x336 | 28.90 | 4.23 | 6.8x | 14.0/14.0 |
| human_fighter_axe | attack | dir6 NW | 14 | 73x78 | 292x312 | 28.47 | 3.84 | 7.4x | 14.0/14.0 |
| human_fighter_axe | attack | dir7 NNW | 14 | 56x76 | 224x304 | 28.43 | 2.79 | 10.2x | 14.0/14.0 |
| human_fighter_axe | attack | dir8 N | 14 | 51x75 | 204x300 | 27.52 | 2.75 | 10.0x | 14.0/14.0 |
| beetle | walk | dir0 S | 16 | 63x61 | 252x244 | 30.56 | 2.82 | 10.8x | 14.0/14.0 |
| beetle | walk | dir1 SW | 16 | 82x61 | 328x244 | 35.42 | 3.49 | 10.1x | 14.0/14.0 |
| beetle | walk | dir2 W | 16 | 86x47 | 344x188 | 30.63 | 2.92 | 10.5x | 14.0/14.0 |
| beetle | walk | dir3 NW | 16 | 82x63 | 328x252 | 34.11 | 3.00 | 11.4x | 14.0/14.0 |
| beetle | walk | dir4 N | 16 | 66x67 | 264x268 | 30.49 | 2.81 | 10.9x | 14.0/14.0 |
| beetle | attack | dir0 S | 13 | 62x62 | 248x248 | 25.08 | 2.52 | 10.0x | 14.0/14.0 |
| beetle | attack | dir1 SW | 13 | 81x55 | 324x220 | 27.08 | 2.74 | 9.9x | 14.0/14.0 |
| beetle | attack | dir2 W | 13 | 87x52 | 348x208 | 26.25 | 2.22 | 11.8x | 14.0/14.0 |
| beetle | attack | dir3 NW | 13 | 78x81 | 312x324 | 29.01 | 2.95 | 9.8x | 14.0/14.0 |
| beetle | attack | dir4 N | 13 | 63x86 | 252x344 | 26.33 | 2.93 | 9.0x | 14.0/14.0 |
| **total** | | | **361** | | | **724.9** | **79.2** | **9.2x** | **14.0 / 14.0** |

**Cost extrapolation.** 361 frames is 25.26 Mpx of x4 output. Sequence: **3.13 s/Mpx4** (≈1.4–1.7 s fixed per sequence plus size-dependent time); frame-by-frame: **28.7 s/Mpx4** (≈1.8 s/call + 2.5 s/Mpx4). At this average frame size 10,000 frames (~700 Mpx4) ≈ **37 min sequence vs 5.6 h frame-by-frame**, with constant 14 GB footprint and one model load; larger canvases (human attack dir3–5, beetle walk dir1–3) are the expensive end at 2.8–4.9 s/sequence. Add ~5–8 s server/model startup once.

## Temporal metrics per direction

Conventions:
- **MAD%** = mean absolute difference between consecutive frames, as percent of full 8-bit range, at 1× (x4 master BOX-downsampled to source canvas, RGB over black). `src` is the source animation; `frame` and `seq` are the two SeedVR2 arms. The source includes real motion; lower is not automatically better if detail is blurred.
- **static flicker%** = mean absolute RGB change between consecutive frames at x4 master pixels where the source pixel is opaque and **identical** in both frames (excluding shadow); percent of full scale. `ratio` = frame% ÷ seq% (>1 means sequence is steadier). `max` per-direction values are in `metrics.json`.
- **wrap** = last→first frame MAD at 1×; ratio is seq/src (measures loop-closure continuity).

| creature | action | dir | src MAD% | frame MAD% | seq MAD% | seq/src | frame/src | static flicker frame% | seq% | flicker ratio | wrap seq/src |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| human_fighter_axe | walk | dir0 S | 8.344 | 8.142 | 5.650 | 0.68 | 0.98 | 8.039 | 5.382 | 1.49x | 1.06 |
| human_fighter_axe | walk | dir1 SSW | 7.406 | 7.348 | 5.285 | 0.71 | 0.99 | 8.358 | 6.189 | 1.35x | 1.02 |
| human_fighter_axe | walk | dir2 SW | 6.563 | 6.598 | 4.811 | 0.73 | 1.01 | 8.095 | 6.052 | 1.34x | 0.98 |
| human_fighter_axe | walk | dir3 SWW | 6.296 | 6.290 | 4.795 | 0.76 | 1.00 | 7.589 | 6.753 | 1.12x | 1.00 |
| human_fighter_axe | walk | dir4 W | 6.719 | 6.791 | 5.255 | 0.78 | 1.01 | 8.788 | 6.840 | 1.28x | 1.03 |
| human_fighter_axe | walk | dir5 NWW | 7.040 | 7.101 | 5.196 | 0.74 | 1.01 | 7.982 | 6.314 | 1.26x | 0.97 |
| human_fighter_axe | walk | dir6 NW | 7.637 | 7.700 | 5.612 | 0.73 | 1.01 | 7.687 | 5.307 | 1.45x | 0.99 |
| human_fighter_axe | walk | dir7 NNW | 6.948 | 6.875 | 4.885 | 0.70 | 0.99 | 6.798 | 4.613 | 1.47x | 1.00 |
| human_fighter_axe | walk | dir8 N | 6.095 | 6.165 | 4.212 | 0.69 | 1.01 | 6.640 | 4.896 | 1.36x | 1.11 |
| human_fighter_axe | attack | dir0 S | 4.092 | 4.049 | 3.761 | 0.92 | 0.99 | 7.782 | 6.696 | 1.16x | 1.01 |
| human_fighter_axe | attack | dir1 SSW | 4.546 | 4.506 | 4.300 | 0.95 | 0.99 | 7.892 | 7.068 | 1.12x | 1.05 |
| human_fighter_axe | attack | dir2 SW | 3.418 | 3.445 | 3.263 | 0.95 | 1.01 | 8.522 | 7.178 | 1.19x | 1.10 |
| human_fighter_axe | attack | dir3 SWW | 2.520 | 2.528 | 2.384 | 0.95 | 1.00 | 7.379 | 5.960 | 1.24x | 1.02 |
| human_fighter_axe | attack | dir4 W | 2.495 | 2.507 | 2.422 | 0.97 | 1.00 | 6.564 | 6.434 | 1.02x | 1.01 |
| human_fighter_axe | attack | dir5 NWW | 2.946 | 2.969 | 2.827 | 0.96 | 1.01 | 6.502 | 5.717 | 1.14x | 1.03 |
| human_fighter_axe | attack | dir6 NW | 3.669 | 3.735 | 3.498 | 0.95 | 1.02 | 6.891 | 5.850 | 1.18x | 1.05 |
| human_fighter_axe | attack | dir7 NNW | 4.571 | 4.634 | 4.403 | 0.96 | 1.01 | 6.125 | 5.340 | 1.15x | 1.03 |
| human_fighter_axe | attack | dir8 N | 4.621 | 4.696 | 4.423 | 0.96 | 1.02 | 6.605 | 5.061 | 1.31x | 1.03 |
| beetle | walk | dir0 S | 1.749 | 1.507 | 1.375 | 0.79 | 0.86 | 1.834 | 1.340 | 1.37x | 0.83 |
| beetle | walk | dir1 SW | 1.445 | 1.266 | 1.256 | 0.87 | 0.88 | 1.828 | 1.537 | 1.19x | 0.82 |
| beetle | walk | dir2 W | 1.943 | 1.736 | 1.611 | 0.83 | 0.89 | 2.185 | 1.615 | 1.35x | 0.79 |
| beetle | walk | dir3 NW | 1.280 | 1.103 | 1.060 | 0.83 | 0.86 | 1.644 | 1.409 | 1.17x | 0.81 |
| beetle | walk | dir4 N | 1.428 | 1.258 | 1.158 | 0.81 | 0.88 | 1.924 | 1.412 | 1.36x | 0.86 |
| beetle | attack | dir0 S | 2.050 | 1.740 | 1.377 | 0.67 | 0.85 | 1.559 | 1.343 | 1.16x | 2.85 |
| beetle | attack | dir1 SW | 2.608 | 2.221 | 2.112 | 0.81 | 0.85 | 1.673 | 1.926 | 0.87x | 3.09 |
| beetle | attack | dir2 W | 3.253 | 2.825 | 2.858 | 0.88 | 0.87 | 1.858 | 2.299 | 0.81x | 2.96 |
| beetle | attack | dir3 NW | 2.063 | 1.844 | 1.799 | 0.87 | 0.89 | 1.819 | 2.145 | 0.85x | 2.51 |
| beetle | attack | dir4 N | 2.476 | 2.140 | 2.076 | 0.84 | 0.86 | 1.855 | 2.166 | 0.86x | 3.58 |

**Aggregate per action** (mean of direction means; static flicker in action-mean x4%):
- human walk: MAD 7.01 → frame 7.00 → seq 5.08; static flicker 7.78 → **5.82** (ratio 1.34×); seq sharpness 0.86× frame.
- human attack: MAD 3.65 → 3.67 → 3.48; static flicker 7.14 → **6.15** (1.16×); sharpness 0.82×.
- beetle walk: MAD 1.57 → 1.37 → 1.29; static flicker 1.88 → **1.46** (1.29×); sharpness 0.88×.
- beetle attack: MAD 2.49 → 2.15 → 2.05; static flicker 1.75 → **1.98** (0.89×, worse); sharpness 0.97×.
- Delivery-scale static flicker (1× x4 BOX, action means): human walk 5.43→4.49, human attack 4.46→5.11, beetle walk 1.20→0.97, beetle attack 1.19→1.37.
- Loop wrap: human and beetle walk/attack mostly 0.8–1.1× source; **beetle attack** is the outlier at 2.5–3.6× source (source closes almost exactly — wrap MAD 0.28–0.70% — while sequence frames disagree more at the loop seam, 0.82–2.0%; loop-boundary review required).

**Fidelity vs source (delivery 1×, over black):**

| creature | action | SSIM frame | SSIM seq | MAE% frame | MAE% seq | sharp src | sharp frame | sharp seq | sharp seq/frame | static1x frame% | static1x seq% |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| human_fighter_axe | walk (mean 9 dirs) | 0.9554 | 0.8672 | 2.003 | 3.557 | 18.92 | 17.63 | 15.10 | 0.856 | 5.429 | 4.487 |
| human_fighter_axe | attack (mean 9 dirs) | 0.9852 | 0.9618 | 0.671 | 1.105 | 19.81 | 17.19 | 14.14 | 0.823 | 4.464 | 5.111 |
| beetle | walk (mean 5 dirs) | 0.9426 | 0.9409 | 0.765 | 0.768 | 14.71 | 13.61 | 11.94 | 0.877 | 1.201 | 0.974 |
| beetle | attack (mean 5 dirs) | 0.9463 | 0.9208 | 0.699 | 0.967 | 14.82 | 13.39 | 13.00 | 0.971 | 1.191 | 1.374 |

The humanoid walk degradation is the clearest per-direction result (e.g. dir0 SSIM 0.934→0.842, MAE 3.00→4.60%, sharpness 17.72→15.01); the beetle walk is essentially at parity on SSIM/MAE but still ~12% softer at x4. Full per-direction numbers (including per-pair MAD arrays, static pixel counts and 1×/4× flicker) are in `metrics.json`.

## Visual review

All 28 direction strips (source nearest x4 | frame-by-frame x4 | sequence x4, every frame) and 28 side-by-side animated PNG loops are in scratch:
- strips: `~/hd-exp/sprite-pilot/seqvsframe/sheets/<creature>_<action>_dir<d>_strip.png` and overviews `overview_<creature>_<action>_frame<mid>.png`
- loops (source | frame-by-frame | sequence, 150 ms/frame, side by side): `~/hd-exp/sprite-pilot/seqvsframe/loops/<creature>_<action>_dir<d>_loop.png`
- A small committed selection is in `pack/review/sprite-pilot/seqvsframe/`: the 4 action overviews (`overview_*.png`) and dir0 loops for human walk, human attack, beetle walk and beetle attack (`*_dir0_loop.png`).

What the stills and loops show: both arms preserve silhouette, anchor and weapon read on the key palette; the sequence arm is slightly smoother/less crunchy on the humanoid walk limbs and axe, and its consecutive frames sit more consistently in place (lower frame-to-frame MAD), but the beetle attack loop has a more visible last→first pose/contrast jump than frame-by-frame. No new weapons, limbs or faces were invented in either arm on the inspected directions; the policy's remaining gates (palette-indexed outputs, runtime palettes, normal maps, tile-composited sheets at 1×/1.5×/2×) are still open.

## Caveats / next steps

1. **Palette-indexed finalisation was not run.** All numbers are on raw RGB x4 masters with the key palette; index mapping/range preservation and the quality cost of quantising back to 256 indices (and whether quantisation masks or exposes the static-pixel shimmer) remain for the dedicated palette stage.
2. **Normal maps per animation were not run** (separate worker). Static-source flicker here is RGB only.
3. **Sequence mode is not a temporal lock.** Its gains are action-dependent and reversed on beetle attack; the policy's proposed static-flicker alarm is exceeded by both arms on humanoid data. Investigate seed/padding options (e.g. cyclic padding to 4n+1 instead of last-frame repeat; longer 3B vs 7B comparison; temporal overlap/chunk settings; a temporal-consistency post-pass or x2 target) before accepting sprites.
4. **Detail loss:** video latent temporal compression (4×) softens fast humanoid motion (sharpness 0.82–0.86×, SSIM loss on walk). If visual target requires the pilot-1 detail level, use sequence for throughput/coarse pass and frame-by-frame (or x2) for the final hero directions, or add a detail-restoration step.
5. **Scope:** only attack variant A1 (`attack_slash`) for the humanoid; backslash A3 / jab A5 not run. Mirror directions (NE/E/SE) reuse exported cycles horizontally flipped; normal-map x flip is the other arm's job. Frame playback timing comes from the engine, not BAM.
6. **Reproduce:** `python pipeline/seedvr2/run_sequence.py <frames_dir> <out_dir> --mode sequence|frame [--shadow-dir DIR --fill nearest]`; pilot driver/analysis scripts are scratch under `~/hd-exp/work/s28b/` (`prepare_frames.py`, `run_all.py`, `evaluate.py`, `make_sheets.py`). All game-derived images stay under `~/hd-exp` or `pack/review/sprite-pilot/seqvsframe/`, never `pipeline/`.
