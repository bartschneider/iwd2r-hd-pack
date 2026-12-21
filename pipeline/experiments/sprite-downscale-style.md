# HD-pack sprite pilot — downscaling style arm (make the generated sprite read as pixel art)

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-downscale-style` (off PR #17's `sprite/pilot-gen-head-flux3` at 8c5352c) · **Script (repo):** `pipeline/sprite_downscale_style.py`
**Metrics:** `~/hd-exp/sprite-pilot/downscale-style-metrics.json` (repo copy `pipeline/experiments/sprite-downscale-style-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/downscale-style/` — `sheet_x4_assets.png`, `sheet_delivery_1x.png`, `sheet_delivery_1p5x.png`, `zoom_crop_walk_dir0.png`, `recolour_proof.png`. Scratch copies + canonical variant RGBA assets in `~/hd-exp/sprite-pilot/downscale-style/{sheets,assets}/`.
**Inputs (scratch, not committed):** the same 8 FLUX 3 whole-figure hi-res PNGs as PR #17 (`~/hd-exp/sprite-pilot/gen-head-flux3/hi/{walk,attack}_dir{0,2,4,8}.png`, 672×880 — **not regenerated**), source 1× frames/palettes `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`, x4 sequence masters `~/hd-exp/sprite-pilot/seqvsframe/`, read-only game install `~/.local/share/iwd2r/game` (runtime `hmf_l` palette `[30,27,66,84,23,30,0]`, same derivation as w34a).

## Verdict

- **The downscale is the style failure, and it is fixable without regenerating anything.** PR #17's LANCZOS cover-fit to the x4 cell + nearest-within-block quantisation keeps single-x4-pixel painterly texture: 6,451 distinct raw RGB colours per cell (mean) collapse to 42–45 palette entries, but the result has **0 %** aligned uniform 4×4 blocks, **38.3 %** flat neighbouring pairs and **23.9 %** blurred-band luminance steps — the source sprite has **100 %** aligned uniform 4×4 blocks, **85.9 %** flat pairs and only **3.8 %** blurred-band steps. The generated asset is a small painting, not a sprite on the game's logical pixel grid.
- **Grid alignment is the whole answer: only the 1× logical-cell variants (e, e2, g) match the game's sprite-art structure.** The source sprite is a 1× pixel grid (each logical pixel is a 4×4 uniform block in the x4 master), 89–118 indexed colours per cell, hard edges and flat clusters. Downscaling the generated figure to the **1× logical cell** (same canvas W×H as the source) and nearest-upscaling ×4 produces exactly that structure: **100 %** aligned uniform 4×4 blocks (and 2×2), hard per-logical-pixel edges, 27–29 indexed runtime colours per cell, at 1× delivery it is indistinguishable in pixel-grid terms from a hand-drawn 1× sprite. Everything at x4 resolution (a, b, c, c2, d, d2, f, f2) stays sub-logical painterly/speckled: 0–7 % uniform 4×4 blocks, 35–69 % flat pairs, 5–28 % blurred-band pairs. The 2× logical cell (g2) sits in between (uniform 2×2 = 100 %, uniform 4×4 = 9 %), still sub-logical detail at 1× delivery.
- **Recommended default: `g_1x_mode` — palette-first hi-res semantic quantisation → per-1×-logical-pixel modal palette colour → nearest ×4.** Its neighbour-step profile is the closest to the source sprite of any variant (flat 0.854 vs source 0.859; blurred band 0.034 vs 0.038; soft share of non-zero steps 0.233 vs 0.269; hard steps ≥24 0.056 vs 0.069), its final palette quantisation error is **0.00 %** (raw output is already runtime-palette colours; 24–31 indexed colours per pose, identical raw and indexed counts), and it is visually the crispest chunky flat-cluster sprite in the zoom crop. **`e_1x_lanczos` is the runner-up** (1× LANCZOS → quantise at 1× → nearest ×4): better hi-res tonal fidelity (MAE 5.75 % / ΔE00 8.21 vs 6.38 % / 8.59) but a more anti-aliased step profile (blurred band 0.059, soft share 0.368) and 2.36 % palette-quantisation loss.
- **Every variant keeps the palette / SetRange contract exact.** Over all 96 frames (8 poses × 10/14 frames; 887,584–894,075 opaque x4 px per variant): **0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed** for all 12 variants. Baseline `a_lanczos` reproduces PR #17 exactly (892,990 px; metal 289,144 / main_cloth 234,606 / skin 12,681 / leather 298,320 / hair 58,239). Recommended `g_1x_mode`: 890,336 px; metal 296,384 / main_cloth 186,976 / skin 13,312 / leather 331,264 / hair 62,400; `recolour_proof.png` shows each range recolouring its own pixels on the walk/attack d0 canonical frames.
- **Honest limits of the winning look.** At the logical 1× cell the generated figure has the source's chunky pixel granularity by construction, but it is still a generated painting: its silhouette/proportions/pose differ from the source sprite (out of this arm's scope), it uses 24–31 runtime colours vs the source's 89–118 (the semantic heuristic uses 5 of the 7 runtime ranges + fixed, no derived blends), and the face is a handful of logical pixels (one tan patch + dark hair/beard blocks). MAE/ΔE00 vs the hi-res painting is expectedly higher than the x4 painterly variants (6.38 % / 8.59 vs 2.54 % / 5.90) because the algorithm deliberately throws away sub-logical detail to match the game's pixel-art grid; the owner's criterion is style match, not hi-res L2 fidelity.

## 1. What was tested

Same 8 hi-res FLUX 3 PNGs, same x4 sprite cell/placement policy as PR #17 (figure cover-fit to the source body-layer bbox height, bottom-centre on the source body bbox per frame; canonical frame placement clipping 0 px in every pose; per-frame clipping ≤ ~9 logical px / 128–140 x4 px on edge-hugging frames — same rigid-placement policy, not downscaler-specific), same runtime `hmf_l` palette, same semantic colour-range block map and nearest-within-block CIE Lab quantiser, same block-membership + SetRange verification. Only the downscale/quantise order and resampling grid change.

| id | algorithm | grid / factor |
|---|---|---:|
| `a_lanczos` | PR #17 baseline: RGB LANCZOS cover-fit to x4 + semantic quantise | x4 (×1) |
| `b_area` | foreground-aware area/BOX average to x4, hard alpha >50 % coverage + quantise | x4 (×1) |
| `c_pal_first_nn` | quantise hi-res to runtime palette inside the hi-res semantic block map, NEAREST downscale to x4, re-quantise | x4 (×1) |
| `c2_pal_first_area` | palette-first hi-res, BOX/area downscale of palette colours, re-quantise | x4 (×1) |
| `d_mode_pool` | palette-first hi-res, per-x4-pixel modal palette index over its hi-res foreground block + quantise | x4 (×1) |
| `d2_median_pool` | per-x4-pixel per-channel median hi-res RGB over the block + quantise | x4 (×1) |
| `e_1x_lanczos` | premultiplied-alpha LANCZOS to the 1× logical sprite cell, semantic quantise at 1×, NEAREST ×4 | 1× (×4) |
| `e2_1x_box` | same with area/BOX to the 1× cell | 1× (×4) |
| `g_1x_mode` | palette-first hi-res, per-1×-logical-pixel modal palette colour → NEAREST ×4 (**recommended**) | 1× (×4) |
| `g2_2x_lanczos` | LANCZOS to the 2× logical cell (2×2 x4 blocks), semantic quantise, NEAREST ×2 | 2× (×2) |
| `f_posterise4` | PR #17 LANCZOS raw, quantise restricted to 4 ramp levels per range (offsets 0,3,7,11) | x4 (×1) |
| `f2_sharp_posterise4` | hi-res foreground-normalised unsharp (σ 4 hi px, amount 1.0) → LANCZOS x4 → 4-level posterised quantise | x4 (×1) |

All placements of the 1×/2× variants are aligned to the source logical pixel grid (`source_body_bbox_x4 // factor`), then NEAREST-repeated to x4 so each logical pixel is an exact 4×4 (or 2×2) block aligned with the x4 master grid. `g_1x_mode` sets its block map from the modal palette index (`human_block_ids`) so no second-palette reclassification touches the pooled colours; all other variants derive the semantic block map from their own raw x4/m-resolution RGB and quantise within-block, so membership is exact by construction and verified on every frame.

## 2. Metrics (dirs 0/2/4/8, mean over 8 poses; canonical frames; runtime `hmf_l`)

Definitions: **flat pair** = opaque 4-neighbour pair with |Δluma| < 0.5; **blurred band** = 0.5 ≤ |Δluma| < 12 (soft/AA-type steps); **soft share NZ** = share of non-flat pairs in the blurred band; **hard ≥24** = |Δluma| ≥ 24; **uniform 4×4 / 2×2** = fraction of aligned canvas blocks (all pixels opaque) that are one flat colour; **MAE % / ΔE00 vs hi-res** = final runtime asset vs the PR #17 palette-free LANCZOS x4 downscale (common mask); **quant MAE %** = final runtime asset vs the variant's raw pre-quantise x4 RGB.

| variant | colours/cell | flat pair | blurred 0.5–12 | soft share NZ | hard ≥24 | uniform 4×4 | uniform 2×2 | MAE % vs hi | ΔE00 vs hi | quant MAE % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **source sprite** | **103.3** (89–118) | **0.859** | **0.038** | **0.269** | **0.069** | **1.00** | **1.00** | — | — | — |
| `a_lanczos` (PR #17) | 43.8 | 0.383 | 0.239 | 0.387 | 0.139 | 0.00 | 0.13 | 2.54 | 5.90 | 2.54 |
| `b_area` | 41.0 | 0.431 | 0.226 | 0.398 | 0.119 | 0.01 | 0.16 | 2.88 | 6.14 | 2.40 |
| `c_pal_first_nn` | 34.0 | 0.352 | 0.215 | 0.333 | 0.228 | 0.00 | 0.10 | 4.28 | 7.33 | 0.83 |
| `c2_pal_first_area` | 43.5 | 0.392 | 0.275 | 0.453 | 0.119 | 0.00 | 0.13 | 3.07 | 6.79 | 1.83 |
| `d_mode_pool` | 31.5 | 0.472 | 0.157 | 0.297 | 0.196 | 0.01 | 0.19 | 4.23 | 7.20 | 0.81 |
| `d2_median_pool` | 44.2 | 0.425 | 0.222 | 0.387 | 0.138 | 0.00 | 0.16 | 3.29 | 6.35 | 2.39 |
| `e_1x_lanczos` (runner-up) | 28.9 | 0.840 | 0.059 | 0.368 | 0.040 | **1.00** | **1.00** | 5.75 | 8.21 | 2.36 |
| `e2_1x_box` | 27.1 | 0.844 | 0.059 | 0.379 | 0.036 | **1.00** | **1.00** | 5.66 | 8.14 | 2.36 |
| **`g_1x_mode` (recommended)** | **26.5** (24–31) | **0.854** | **0.034** | **0.233** | **0.056** | **1.00** | **1.00** | 6.38 | 8.59 | **0.00** |
| `g2_2x_lanczos` | 37.2 | 0.688 | 0.120 | 0.384 | 0.070 | 0.09 | **1.00** | 4.76 | 7.42 | 2.39 |
| `f_posterise4` | 16.2 | 0.598 | 0.053 | 0.132 | 0.257 | 0.07 | 0.35 | 5.09 | 7.71 | 5.09 |
| `f2_sharp_posterise4` | 17.0 | 0.497 | 0.047 | 0.094 | 0.350 | 0.03 | 0.22 | 5.91 | 8.24 | 5.00 |

Per-pose ranges in `downscale-style-metrics.json`. Notes:
- Source `blurred_pair_frac` 0.038 is not anti-aliasing: aligned uniform 4×4 = 1.00 means every logical pixel is flat; the 3.8 % are small ramp steps between adjacent logical pixels. The discriminating structure metric is `uniform_4x4_frac` (1.00 for the source; 0.00–0.07 for all x4-native variants; 1.00 for e/e2/g).
- Raw colour counts before final quantisation show the painterly source: `a_lanczos` 6,452 mean raw RGB colours/cell, `d2_median_pool` 6,304, `g2_2x_lanczos` 1,937; `g_1x_mode` 26.5 = final indexed (no post-quantise loss); `c_pal_first_nn` 47 raw / 34 indexed, `d_mode_pool` 40.5 / 31.5 (palette-first hi-res produces runtime palette colours, reclassification sharpens the count).
- Per-pose recommended `g_1x_mode`: indexed colours 25/27/26/24 (walk d0/2/4/8) and 26/26/27/31 (attack d0/2/4/8); MAE vs hi-res 5.42–7.26 %, ΔE00 8.09–9.74. Runner-up `e_1x_lanczos`: 26–31 colours, MAE 5.06–6.84 %, ΔE00 7.70–9.25. Baseline `a_lanczos`: 42–45 colours, MAE 2.45–2.63 %, ΔE00 5.60–6.16 (exactly PR #17's numbers).
- Hard alpha/coverage changes the silhouette edge slightly vs the x4 baseline (mask IoU vs baseline 0.870 for g, 0.872 for e; opaque canvas fraction 0.205 vs 0.206 baseline), i.e. logical-pixel coverage drops or keeps sub-logical edge pixels; no lime/magenta fringe (premultiplied foreground-only resampling for all non-baseline variants).

### Palette / SetRange verification (all 96 frames × 12 variants)

| check | all 12 variants |
|---|---:|
| frames / opaque x4 px | 96 / 887,584–894,075 |
| membership violations | **0** |
| transparent violations | **0** |
| shadow violations | **0** |
| SetRange changed outside | **0** |
| SetRange missed | **0** |

Expected px per range differ slightly per variant because each variant's own raw RGB drives the semantic block map and its hard-alpha/coverage mask differs at edges (e.g. `a_lanczos` matches PR #17's 289,144 / 234,606 / 12,681 / 298,320 / 58,239; `g_1x_mode` 296,384 / 186,976 / 13,312 / 331,264 / 62,400 for metal / main_cloth / skin / leather / hair; minor_cloth and armor unused by the heuristic).

## 3. Visual judgement (the owner's criterion)

Sheets in `pack/review/sprite-pilot-1/downscale-style/`:
- **`sheet_x4_assets.png`** — rows = 8 poses, columns = source x4 runtime | 12 variants at x4 asset view. Source is flat 4×4 logical blocks with dark contour/outline clusters and bright separation; `a`–`d2` and `f`/`f2` are visibly soft/noisy mini-paintings; `e`/`e2`/`g` are the only columns whose pixels form a chunky logical grid, with `g` the flattest/clusteriest and `e` slightly more shaded/noised.
- **`sheet_delivery_1x.png`** / **`sheet_delivery_1p5x.png`** — 1× and 1.5× delivery zoom in native pixels, rows = 8 poses, source | 12 variants. At delivery size `e`/`e2`/`g` hold a crisp chunky pixel silhouette with hard edge steps; `a`–`d2`/`f` soften into small blurry sprites; `g2` is intermediate.
- **`zoom_crop_walk_dir0.png`** — walk dir0 head/shoulders ×3 and torso/axe ×2 at x4 asset pixels (source + 12 variants, NEAREST). Source shows 4×4 logical blocks, flat bright pauldrons, tan face patch, dark hair mass. `a`–`d2` show smooth painterly armour highlights and AA edges at single-x4-pixel scale; `e`/`e2` show the same logical blocks as the source (tan face pixels, steel plates, brown leather) with a bit of intermediate ramp shading; `g` shows flat palette clusters with the hardest edges and no AA mush; `f`/`f2` are posterised noise (outline banding) rather than clean pixel clusters; `g2` still shows half-logical 2×2 detail.
- **`recolour_proof.png`** — `g_1x_mode` walk/attack d0 canonical assets with each runtime range replaced by a synthetic ramp (sub-ranges recalculated): metal recolours steel armour/axe, main_cloth dark cloth/red, skin face/hands, leather browns, hair hair/beard; unused minor_cloth/armor leave the asset unchanged. Exact SetRange membership shown on the recommended asset.

## 4. Verdict per variant

| variant | verdict | why |
|---|---|---|
| `a_lanczos` | **Reject** (PR #17 baseline) | Best hi-res fidelity (MAE 2.54 % / ΔE00 5.90) but painterly: 0.00 uniform 4×4, 0.383 flat, 0.239 blurred band, 43.8 colours; soft AA mini-painting at x4 and 1×/1.5×. |
| `b_area` | **Reject** | Hard alpha helps edges slightly; still x4-resolution soft (uniform 4×4 0.01, blurred 0.226, flat 0.431). |
| `c_pal_first_nn` | **Reject as style match** | Palette-first preserves flat palette colours and hard steps (quant MAE 0.83, hard 0.228), but x4 NEAREST sampling produces 1-x4-pixel speckle/single-pixel noise on the wrong grid (uniform 4×4 0.00, flat 0.352, blurred 0.215). |
| `c2_pal_first_area` | **Reject** | BOX blending of palette colours re-softens/re-quantises (3,623 raw colours, quant MAE 1.83; flat 0.392, blurred 0.275, uniform 4×4 0.00). |
| `d_mode_pool` | **Reject as style match** | Per-x4 mode pooling keeps clusters flatter (flat 0.472, blurred 0.157) but the grid is still 4× sub-logical (uniform 4×4 0.01); reads as speckled mini-painting, not a 1× sprite. |
| `d2_median_pool` | **Reject** | Median RGB per x4 pixel stays painterly (6,304 raw colours, flat 0.425, blurred 0.222, uniform 4×4 0.00). |
| `e_1x_lanczos` | **Accept / runner-up** | Matches the game's logical pixel grid (uniform 4×4 1.00), crisp chunky 1× sprite, 28.9 colours, better hi-res fidelity than g (MAE 5.75 / ΔE00 8.21); soft/ramped step profile slightly above source (blur 0.059 vs 0.038, soft share 0.368 vs 0.269) and 2.36 % post-quantise blend loss. |
| `e2_1x_box` | **Accept / runner-up** | Essentially tied with e (MAE 5.66 / ΔE00 8.14, 27.1 colours, flat 0.844, blurred 0.059, uniform 4×4 1.00); BOX slightly less smooth in hi-res downscale. |
| **`g_1x_mode`** | **Recommended default** | Matches the logical grid (uniform 4×4 1.00), flat clusters and hard edges, closest neighbour-step profile to the source (flat 0.854 vs 0.859, blurred 0.034 vs 0.038, soft share 0.233 vs 0.269, hard 0.056 vs 0.069), zero post-quantise palette loss (raw = runtime palette colours, quant MAE 0.00), 26.5 colours; slightly lower hi-res fidelity (MAE 6.38 / ΔE00 8.59) is the deliberate trade for pure flat pixel-art structure. |
| `g2_2x_lanczos` | **Reject as default** | 2× logical grid keeps more detail (37.2 colours, MAE 4.76 / ΔE00 7.42, hard 0.070) but 2×2 half-logical blocks (uniform 4×4 0.09, uniform 2×2 1.00) are still sub-logical detail at 1× delivery and do not match the source's 1× pixel grid. |
| `f_posterise4` | **Reject** | Colours drop to 16.2 but stays x4-resolution posterised noise (uniform 4×4 0.07, flat 0.598, hard 0.257); 5.09 % quantisation loss; reads as noisy posterisation, not pixel clusters. |
| `f2_sharp_posterise4` | **Reject** | Unsharp + posterise exaggerates contour noise/banding (uniform 4×4 0.03, flat 0.497, hard 0.350, MAE 5.91); worst as pixel-art structure. |

## 5. Recommendation

**Adopt `g_1x_mode` as the default downscaler for generated sprites:** quantise the hi-res figure to the runtime palette inside the semantic block map (palette-first), pool each **1× logical sprite pixel** by the modal palette colour of its hi-res foreground block (hard alpha >50 % coverage), then NEAREST-upscale ×4 onto the x4 sprite cell. Keep `e_1x_lanczos` as the fallback/runner-up when preserving hi-res tonal fidelity matters more than the flattest palette clusters. Do not use the x4-native painterly downscalers (a–d2/f/f2) for sprite delivery; `g2_2x_lanczos` is only an option if the pack later wants sub-logical detail, and it costs the source pixel-grid match.

This is still a pixel-art-grid conclusion for the canonical rigid figure pilot only: animation (per-frame generation/pose transfer), generated-vs-source silhouette/proportion drift, face detail at 1× logical resolution, non-human palettes, and an in-engine replay remain the next gates. The whole figure remains disclosed generative detail under `fidelity.md`; SetRange recolouring stays exact because the block map is carried with the pooled palette indices.

## Caveats

- Pilot scope unchanged from PR #17: `human_fighter_axe` only, walk + attack_slash A1, dirs 0/2/4/8, one canonical generated figure per facing × pose placed rigidly per frame (no walk/attack motion yet), no beetle, no other attack variants, no in-engine replay. Runtime palette preview is the w34a `MPALETTE.BMP` + `PORTCOLR` HMF_L derivation; no engine lighting/tint/item overrides applied.
- All 12 variants use the same 8 hi-res PNGs; no FLUX 3 calls were made (cost $0 this arm). `g_1x_mode`'s pool ties (equal-count modal palette colours in a 1× pixel's hi-res block) resolve deterministically by lowest palette index; clipped per-frame edge placement is recorded per pose.
- Style thresholds (blurred band <12 luma, flat <0.5, hard ≥24, aligned uniform 4×4) are descriptive pixel-art triage statistics, not calibrated acceptance gates. Colour counts are per canonical cell (opaque mask) and include the weapon for the source sprite.
- All review sheets are committed PNGs under `pack/review/`; game-derived frames/masters/portrait/generated hi-res and per-variant scratch assets stay in `~/hd-exp`, not git. No images under `pipeline/`.

## Reproduce

```sh
~/hd-exp/venv/bin/python pipeline/sprite_downscale_style.py \
    --root ~/hd-exp/sprite-pilot \
    --out ~/hd-exp/sprite-pilot/downscale-style-metrics.json \
    --review-dir ~/hd-exp/sprite-pilot/downscale-style/sheets \
    --assets-dir ~/hd-exp/sprite-pilot/downscale-style/assets \
    --pack-review-dir pack/review/sprite-pilot-1/downscale-style
cp ~/hd-exp/sprite-pilot/downscale-style-metrics.json pipeline/experiments/sprite-downscale-style-metrics.json
# deterministic CPU only (~10 s for all 12 variants x 8 poses x 96-frame palette validation + 5 sheets);
# needs the 8 hi-res PNGs in ~/hd-exp/sprite-pilot/gen-head-flux3/hi/ and the read-only game install
# ~/.local/share/iwd2r/game for the runtime hmf_l palette. `--variants` / `--dirs` subset for fast probes.
```
