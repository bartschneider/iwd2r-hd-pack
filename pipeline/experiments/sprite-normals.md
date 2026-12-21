# HD-pack sprite pilot part 3 — normal maps per animation + flicker check

**Date:** 2026-12-21 (UTC) · **Machine:** Apple M5 Max, MPS · **Issue:** thierbig/iwd2r-hd-pack#6
**Script:** [`../sprite_normals.py`](../sprite_normals.py) · **Scratch handoff:**
`~/hd-exp/sprite-pilot/normals.md` · **Metrics:** `~/hd-exp/sprite-pilot/normals-metrics.json`
**Renders (scratch, game-derived):** `~/hd-exp/sprite-pilot/normals_work/out/`

## Model

**Depth Anything V2 Small** (`depth-anything/Depth-Anything-V2-Small-hf`, revision
`5426e4f0f36572d16453bbda7a8389317b1bef99`, **Apache-2.0**, 99 MB / 24.8 M params).
Weights SHA-256 `3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70`,
stored at `~/hd-exp/models/normals/depth-anything-v2-small/`. Runs natively on MPS
(~6 ms/frame; ~10 s for the full 216-frame pilot). Chosen over NormalBae/DSINE (ViT-L,
CUDA ops) and Marigold (slow diffusion); Small/Base/Large are Apache-2.0.

## Inputs and method

`human_fighter_axe` body+axe composites on a fixed per-direction canvas, all 9 BAM
directions (cycles 0..8 = S, SSW, SW, SWW, W, NWW, NW, NNW, N):
walk `CDMB1G11`+`WQLAXG1` (10 frames/dir) and attack_slash `CDMB1A1`+`WQLAXA1` (14
frames/dir). Palette-index-1 shadow pixels are excluded and filled from nearest sprite
colour for the model. Per frame: disparity → robust 2–98 % normalise → Gaussian blur
1.5 px → image-space normal `normalize(-k·dz/dx, -k·dz/dy, 1)`, k=16 (x right, y down,
z toward viewer; flip x for engine-mirrored facings).

- **raw:** normal derived independently per frame.
- **temporal (per animation):** cyclic Gaussian over the frame axis in normal-vector
  space, σ=1.0 frame, truncate ±3σ, wrap modulo the frame count, renormalise.
- Lighting probe: fixed top-left key light, ambient 0.25, factor
  `0.25 + 0.75·max(N·L,0)`; deltas are mean absolute frame-to-frame changes over the
  shared opaque mask (loop-wrap pair reported separately).

## Results (pooled over 9 directions; per-direction table in the metrics JSON)

| Action | frames/dir | raw normal Δ °/f | temporal Δ °/f | reduction | raw light Δ % | temporal light Δ % | reduction | wrap raw→temporal ° |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| walk | 10 | 5.93 | 1.97 | −66.8 % | 3.16 | 1.06 | −66.6 % | 6.41→1.77 |
| attack_slash | 14 | 8.14 | 3.04 | −62.6 % | 4.44 | 1.61 | −63.7 % | 7.05→2.77 |

Every direction improves (normal reduction 59.5–69.3 %; lighting-factor reduction
60.1–69.8 %). Stabilised normals stay 2.0–4.1° from raw on average, far below the
4–6° frame-to-frame delta removed — the removed component is estimator jitter, not
pose motion. Full shaded-sprite delta is dominated by source pose/palette motion
(walk 8.74→8.55 %, attack 10.22→9.99 %), so normal stabilisation fixes the lighting
flicker, not the sprite's overall frame change.

## Caveats and recommendation

- Per-frame raw estimates are moderately stable (5.9–8.1°/frame); filtering is a ~2/3
  reduction, not a rescue.
- Monocular depth on 33–118 px key-palette sprites gives soft, low-relief normals
  (mostly near +Z); `slope_scale` trades relief against noise and the maps need hand
  retouch / engine-lighting tests before release. Palette-indexed colour ranges are
  untouched (normals are a separate layer).
- Adopt the cyclic temporal filter for the sprite normal pass; validate the beetle
  (fixed-palette, mirrored monster directions) and engine lighting next.
