# HD-pack sprite pilot — layered route: body-only generation + authored weapon layer at its anchors

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-body-weapon-layers` (off `sprite/pilot-anim-regen-choreo` `c593bd0` = PR #22) · **Script (repo):** `pipeline/sprite_body_weapon_layers.py`
**Metrics:** `~/hd-exp/sprite-pilot/body-weapon-layers-metrics.json` (repo copy `pipeline/experiments/sprite-body-weapon-layers-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/body-weapon-layers/` — `strip_{walk_dir0,attack_dir0,attack_dir4}_{x4,1x,1p5x}.png`, `face_strip_{walk_dir0,attack_dir0,attack_dir4}.png`, `anim_{walk_dir0,attack_dir0,attack_dir4}.png` (APNG) / `.gif`. Scratch copies + generated hi-res + refs + per-frame assets in `~/hd-exp/sprite-pilot/body-weapon-layers/{hi,refs,assets,sheets}/`.
**Inputs (scratch, not committed):** PR #21 choreography `pipeline/experiments/sprite-anim-study-choreography.json`, PR #17 canonical whole-figure hi-res `~/hd-exp/sprite-pilot/gen-head-flux3/hi/{walk,attack}_dir{0,4}.png`, source 1× frames + manifest `~/hd-exp/sprite-pilot/samples/human_fighter_axe/` (`CDMB1A1`/`CDMB1G11` body, `WQLAXA1`/`WQLAXG1` weapon), read-only game install `~/.local/share/iwd2r/game` (runtime `hmf_l` `[30,27,66,84,23,30,0]`), OpenRouter key `~/.config/openrouter/api_key` (read, never printed), PR #22 cached regen assets for the comparison strip.

## Verdict

- **The layered route makes the toss → spin → catch → forward strike → arc-back recovery read correctly, in all 14 frames of both attack directions — because the weapon is the authored source layer frame for frame.** The source weapon BAM layer (`WQLAXA1` attack / `WQLAXG1` walk) is composited over the generated body at its exact authored 1× anchor (frame top-left = `origin − (center_x, center_y)`, weapon over body) and repeated NEAREST ×4 with its exact runtime `hmf_l` palette indices (no palette mapping needed — source indices already are `hmf_l`). Every airborne frame (attack dir0 f01–f06, attack dir4 f01–f06 = 12/12) has the weapon genuinely detached at positive gap and zero body overlap; the tiny glint/fragment frames (dir0 f09, dir4 f09–f12) that FLUX could never place are present verbatim; the walk carries the axe at his right side on all 10 frames with no detached weapon. The generator never drew an axe: **0/38 generated body hi-res frames have a detached/misplaced axe blob**, and the body-only prompts produced empty hands on all 38 frames.
- **Body-only generation + PR #20 source-aspect scale normalisation on the source BODY layer non-shadow silhouette tracks source scale almost exactly.** Silhouette area mean **554.6 vs 562.1 / 620.3 vs 617.0 / 601.5 vs 599.6 logical px** (walk d0 / attack d0 / attack d4); area rel std **4.40 % vs 5.13 % / 9.63 % vs 10.26 % / 13.23 % vs 13.20 %**; **0 clipped x4 px on all 38 frames**; scale factor k 0.884–1.030 / 0.984–1.117 / 0.918–1.153 (mean ≈ 0.96 / 1.06 / 1.06). The source body area itself varies 478–658 px during the attack (weapon occludes/reveals body; limbs extend); the box follows that motion.
- **Silhouette IoU vs source composite beats PR #22 on all three poses** (because the weapon is exact and the body box is locked to the source body silhouette): **0.651 / 0.615 / 0.493** (walk d0 / attack d0 / attack d4) vs PR #22 + head anchor 0.571 / 0.499 / 0.456 (PR #22 no-head 0.560 / 0.477 / 0.416; PR #20 0.539 / 0.534 d0 only; PR #19 0.479 / 0.353). Bounding-box trajectory correlations vs source composite: **0.764 / 0.268 / 0.598 / 1.000** walk (bottom y1 exact; top y0 weak — generated walk barely changes height), attack d0 **0.998 / 0.999 / 0.978 / 1.000**, attack d4 **0.995 / 0.997 / 0.998 / n/a**; bbox MAE 0.0–2.4 logical px. Centroid error mean 2.54 / 1.93 / 1.77 px.
- **Weapon lands in the hand at f0 and at the catch/strike f7.** Authored anchor, no rescale: attack dir0 f00 weapon-body gap **4.24 px** (source 2.83), f07 gap **3.0 px** (source 1.0, no overlap); attack dir4 f00 overlap **4 px** gap 0 (source gap 3.16), f07 overlap **4 px** gap 0 (source gap 1.0); walk all 10 frames overlap 10–28 px gap 0 (source gap 1.0; generated body is placed at the source body box so the axe sits on the arm/side, drawn over it). Honest caveats: dir4 f13 settle guard gap 7.81 vs source 1.0 and d0 f13 gap 4.24 vs 3.61 — the generated arm is not back at the source guard hand position; dir0 f08 follow-through axe overlaps the body 9 px (source gap 1.0). **Scaling the weapon by the frame body factor k was tested and rejected** (`layered_scaled_k`): it needs nearest warping of the 1× weapon grid per frame, jitters the weapon size/shape with k, and drops IoU to 0.642 / 0.585 / 0.450, dir0 bbox y0 correlation to 0.995 (from 0.999) with y0 MAE 2.43 vs 0.43 logical px, and dir4 y0 MAE 3.43 vs 0.64 px; the source weapon pixels are sharpest and the trajectory exact only at the authored 1× anchor, so the default `layered_authored_anchor` is kept.
- **Does the 1× source weapon look OK next to the generated body?** In the 1×/1.5×/×4 strips: yes for a pixel-art sprite — the body itself is a 4×4-block 1× logical sprite after `g_1x_mode`, so the ×4-nearest source weapon sits on the same 4×4 block grid, exact `hmf_l` colours, sharp and identical to the source composite row. It is darker/thinner and less "HD-painted" than PR #22's FLUX-generated silver axe (no invented detail; the original 1× pixels stay 1×), which is the fidelity trade the brief asks for. An optional generated-weapon-layer variant was **not** run (budget/time; 1–2 generations would only sample 2 of 14 frames and lose the exact trajectory — the authored layer is already exact in all 9 directions).
- **Identity/consistency is still per-frame FLUX body generation, without a head anchor in this arm.** Face corr all-pairs **0.188 / 0.026 / −0.007**, face MAD **13.38 / 13.53 / 15.87 %** (PR #22 no-head 0.192 / 0.028 / 0.028, MAD 14.4 / 16.6 / 17.1 %); body MAD consec **10.69 / 8.77 / 9.02 %** (PR #22 no-head 12.16 / 11.15 / 13.62 %; frozen canonical 3.87 / 6.52 / 6.66 %). Body flicker is slightly better than PR #22 but still the main weakness; face still changes every frame; source face fidelity low (face_src_corr 0.053 / 0.138 / −0.093, MAD 33.5 / 34.2 / 39.3 % — invented generative detail, disclosed under `fidelity.md`). The PR #20 canonical-head anchor was not applied here (it can be reused unchanged if this arms ships).
- **Style/palette contract holds exactly on every frame.** Uniform 4×4 = 1.00 and uniform 2×2 = 1.00 on all 38 frames; flat pair frac 0.846 / 0.854 / 0.856, blurred band 0.025 / 0.024 / 0.024, hard steps ≥24 0.059 / 0.059 / 0.054, unique indexed colours mean 33.8 / 37.9 / 36.4 (source 103.3; PR #18 26.5). Palette / SetRange verification: **38 frames / 362,416 opaque x4 px, 0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed** (both variants).
- **Keying fix was essential for the body-only route.** PR #22's magenta key kept two non-body things as foreground on these body-only generations: enclosed magenta background pockets (pink between the wide-stance legs, painted score ≈47, just under `g3.segment_figure`'s enclosed-pocket threshold of 50 — despilled to a grey wedge that read as a skirt) and the generated ground shadow (darkened magenta tint, RGB ≈ (71,34,48)). `segment_body_figure` keys both out (raw magenta score > 28; magenta tint `score > 6 & r > 1.12g & b > 1.02g`; drop specks < 40 px) before `g_1x_mode`. Without this fix the body was over-scaled (area 745–778 vs source 562–617) and carried a grey shadow blob.
- **Cost:** 38 body-only FLUX 3 images (walk dir0 10, attack dir0 14, attack dir4 14), **$1.558** (38 × $0.041), 1356.6 s summed call time (mean 35.7 s/frame, range 17.0–152.8 s), **$0 for the weapon layer** (authored source). All prompts/refs/cost/time in `cost.gen_log` and `meta.generation.prompts`. Generation was a single run; the evaluation re-runs reused the cached hi-res log.
- **Honest verdict:** the layered route **does** fix the airborne-axe problem — exact toss/spin/catch/strike/recovery trajectory and weapon colours with zero generator ambiguity, at the same $1.6 cost and better silhouette IoU + scale tracking than PR #22. It does **not** fix per-frame body/face flicker or pose fidelity to the source (generated bodies approximate the PR #21 body sentence; hands are not always at the source hand position, e.g. dir4 f13 guard). Shippable as the right architecture for the weapon; the body still needs head anchor/temporal stabilisation/per-pose control before game-ready.

## 1. What was tested

- **Scope:** `human_fighter_axe` walk dir0 (S, 10 frames), attack_slash dir0 (S, 14 frames), attack_slash dir4 (W profile, 14 frames) = 38 frames.
- **Body-only prompt:** `STYLE_BODY + COMMON_BODY + " Pose: <PR #21 body sentence>. (frame i of N)"`. The PR #21 per-frame sentence has all weapon clauses removed (regex drops any comma-clause containing axe/blade/shaft/glint/sliver/weapon/spinning/rotating/edge-on/end-on/angled/tumbling/foreshortened/down-screen/vertical at/closing on/following through; phrase rewrites keep the arm pose: "right arm raised high tracking the overhead point", "right arm reaching up and forward", "hand open as if to catch something overhead"). Style/proportion wording = PR #17 identity + chunky proportions + painterly oil brushwork + flat magenta `#FF00FF` background, no ground shadow. Explicit body-only constraint: *"Ignore and DO NOT DRAW the battle axe shown in the first reference — this character has no weapon in this picture. … His right hand is EMPTY — no weapon, no axe in the picture; both hands empty, nothing held in either hand, no axe anywhere in the image."*
- **`input_references` (2):**
  1. PR #17 canonical whole-figure hi-res (`gen-head-flux3/hi/{walk,attack}_dir{0,4}.png`, 672×880) — identity/design anchor (axe in it explicitly ignored by prompt);
  2. **source BODY-LAYER-ONLY frame i**: `sh.composite_idx(seq, i, roles=('body',))` (body layer + its shadow index, weapon layer `WQLAXA1`/`WQLAXG1` omitted) rendered in runtime `hmf_l` on neutral grey (84,84,84), **×12 NEAREST** (walk d0 396×540; attack d0 624×1152; attack d4 1032×1080).
- **Generation:** FLUX 3 `black-forest-labs/flux-3-image` via OpenRouter `POST /api/v1/images`, `resolution=768`, `aspect_ratio=3:4`, `response_format=b64_json`, output 672×880; 4 concurrent workers, 3 retries/keyless errors logged. `seed` not exposed/passed (non-deterministic).
- **Body downscale + scale normalisation:** PR #18 `g_1x_mode` (palette-first hi-res semantic block quantise → modal runtime `hmf_l` index per 1× logical pixel, hard coverage > 50 % → NEAREST ×4) into PR #20's source-aspect area box computed from the **source body layer non-shadow silhouette** (`source_body_mask` = body-layer `idx > 1`; bbox + area `a_src`): `k = sqrt(a_src / (fill_gen · bw · bh))`, box `k·(bw,bh)`, bottom on the source body bbox bottom `y1l`, horizontally centred on source body bbox centre, clamped to canvas (widening/growing the other axis if capped). `fill_gen = A_hi / (genW·genH)` from the shadow-free generated body foreground. Placement never clipped (0 x4 px).
- **Weapon composite:** source weapon layer per frame (`WQLAXA1`/`WQLAXG1`) loaded as 1× index map on the union canvas using the manifest draw rule (frame top-left = `origin − (center_x, center_y)`), exact source `hmf_l` indices; drawn over the body (`q1[wm] = weapon_idx[wm]`, mask union); repeated NEAREST ×4 (same 4×4 block grid as the body); block map `human_block_ids(q4)`. Two alignment variants evaluated: `layered_authored_anchor` (exact 1× anchor, chosen) and `layered_scaled_k` (weapon nearest-warped at 1× by the frame's body k about the source body bbox bottom-centre; rejected — see §2.2).
- **Evaluation:** same metrics as PR #22 on the layered x4 assets — detached-blob check (generated body hi-res blob analysis to prove the body is weapon-free; layered x4 composite connected components; plus the direct source weapon/body gap + overlap at 1×, which catches the sparse glint fragments the blob-area threshold misses), silhouette IoU / centroid / bbox trajectory / scale flicker / consecutive IoU / axe-tip angle+distance all vs source composite non-shadow silhouette; body-only silhouette vs source body layer; face/body consistency (`sprite_face`); style stats `ga.summarize_style`; palette/SetRange `g3.verify_frame`.
- **Frozen/old-arm references:** quoted from PR #22 metrics (`~/hd-exp/sprite-pilot/anim-regen-metrics.json`): PR #22 + head anchor / no-head, PR #19, PR #20, frozen canonical `g_1x`.

## 2. Metrics

### 2.1 Motion / scale vs source composite (body+weapon, non-shadow) — `layered_authored_anchor`

| metric | walk dir0 | attack dir0 (S) | attack dir4 (W) |
|---|---:|---:|---:|
| silhouette IoU mean — new layered | **0.6505** | **0.6147** | **0.4925** |
| silhouette IoU min — new layered | 0.5154 | 0.4747 | 0.4075 |
| silhouette IoU mean — PR #22 + head anchor | 0.5711 | 0.4989 | 0.4558 |
| silhouette IoU mean — PR #22 no-head | 0.5596 | 0.4770 | 0.4161 |
| silhouette IoU mean — PR #20 final / PR #19 (same metric) | 0.5392 / 0.4788 | 0.5344 / 0.3533 | — |
| centroid error vs source composite (mean / max, logical px) | 2.54 / 4.95 | 1.93 / 4.58 | 1.77 / 4.08 |
| bbox traj corr (x0 / y0 / x1 / y1) | 0.764 / 0.267 / 0.598 / 1.000 | 0.998 / 0.999 / 0.978 / 1.000 | 0.995 / 0.997 / 0.998 / n/a |
| bbox MAE (x0 / y0 / x1 / y1, logical px) | 1.00 / 2.40 / 0.90 / 0.00 | 0.21 / 0.43 / 0.93 / 0.00 | 0.64 / 0.64 / 0.50 / 0.00 |
| generated silhouette area mean (logical px) | 554.6 | 620.3 | 601.5 |
| source composite area mean (logical px) | 562.1 | 617.0 | 599.6 |
| generated silhouette area rel std | 4.40 % | 9.63 % | 13.23 % |
| source composite area rel std | 5.13 % | 10.26 % | 13.20 % |
| consecutive silhouette IoU — new / source composite | 0.707 / 0.784 | 0.576 / 0.725 | 0.481 / 0.651 |
| axe-tip angle range new / source composite | 38.0° / 32.0° | 179.2° / 177.7° | 173.2° / 179.1° |
| axe-tip distance range norm canvas height new / source | 0.115 / 0.176 | 0.343 / 0.364 | 0.344 / 0.394 |
| axe-tip distance trajectory corr (new / angle traj corr) | 0.943 / 0.578 | 0.997 / 0.971 | 0.991 / 0.009 |
| body-only silhouette IoU vs source body layer | 0.619 | 0.598 | 0.461 |
| body-only area mean gen / source (rel std) | 543.0 / 533.1 (4.61 % / 4.89 %) | 590.1 / 586.2 (10.21 % / 10.98 %) | 556.1 / 552.7 (10.06 % / 10.40 %) |
| clipping x4 px total / max frame | 0 / 0 | 0 / 0 | 0 / 0 |

The weapon itself is exact source pixels, so the axe-tip trajectory range/corr is essentially the source's (small differences are body-vs-composite silhouette tip metrics — e.g. dir4 angle traj corr 0.009 is a sparse-source-weapon tip-following artefact, not a weapon position error; the distance corr is 0.991). Walk bbox y0 corr 0.27 is weak: the generated walk barely changes top extent; source body area rel std is matched (4.4 % vs 5.1 %). Attack dir4 body-only IoU 0.461 is the weakest pose/layout match (generated profile bodies diverge in limb/lean).

### 2.2 Weapon-body landing check (1× weapon mask vs body mask, logical px)

`layered_authored_anchor` (chosen) vs source composite; gap = nearest opaque distance (0 = touching/overlapping), overlap = shared 1× px.

**attack dir0 (S)** — source state from PR #21:

| frame | source state | source gap | layered gap | layered overlap |
|---|---|---:|---:|---:|
| f00 | held guard | 2.83 | 4.24 | 0 |
| f01 | airborne | 5.39 | 5.39 | 0 |
| f02 | airborne | 16.76 | 18.68 | 0 |
| f03 | airborne | 23.00 | 23.71 | 0 |
| f04 | airborne | 20.10 | 16.03 | 0 |
| f05 | airborne | 21.19 | 20.12 | 0 |
| f06 | airborne | 20.62 | 20.88 | 0 |
| f07 | catch + strike | 1.00 | 3.00 | 0 |
| f08 | follow-through | 1.00 | 0.00 | 9 |
| f09 | recovery airborne | 9.22 | 7.81 | 0 |
| f10 | recovery airborne | 17.80 | 17.03 | 0 |
| f11 | recovery airborne | 12.21 | 14.21 | 0 |
| f12 | recovery airborne | 6.71 | 7.81 | 0 |
| f13 | settle guard | 3.61 | 4.24 | 0 |

**attack dir4 (W)**:

| frame | source state | source gap | layered gap | layered overlap |
|---|---|---:|---:|---:|
| f00 | held guard | 3.16 | 0.00 | 4 |
| f01 | airborne | 11.31 | 7.81 | 0 |
| f02 | airborne | 21.00 | 23.85 | 0 |
| f03 | airborne | 19.72 | 28.02 | 0 |
| f04 | airborne | 19.21 | 29.68 | 0 |
| f05 | airborne | 21.02 | 24.41 | 0 |
| f06 | airborne | 23.02 | 20.02 | 0 |
| f07 | catch + strike | 1.00 | 0.00 | 4 |
| f08 | follow-through | 1.00 | 0.00 | 13 |
| f09 | holding/adjacent | 4.00 | 5.39 | 0 |
| f10 | recovery airborne | 17.09 | 16.55 | 0 |
| f11 | recovery airborne | 12.21 | 14.42 | 0 |
| f12 | recovery airborne | 6.40 | 12.04 | 0 |
| f13 | settle guard | 1.00 | 7.81 | 0 |

**walk dir0:** source gap 1.0 every frame (held at side); layered gap 0.0, overlap 10–28 px every frame (generated body silhouette covers more of the weapon's side position; weapon drawn on top, still reads carried in the right hand).

**Weapon-body gap deviations vs source** are purely body-pose differences (weapon pixels/positions are identical to source). Airborne frames: all 12/12 lose body contact (gap > 0, overlap 0); gap matches source within ~0–10 px (largest dir4 f04 29.68 vs 19.21 — generated body is less extended there). **Held/catch frames:** f0 and f7 land on the hand in both attack directions (gap ≤4.2 px or 4 px overlap); f13 guard sits 4–8 px from the generated arm in dir0/dir4, and dir4 f08 overlaps 13 px (generated hand lower/closer) — noted, not hidden.

The layered-x4 composite connected-component check (`layered_x4_blobs`, same rule as PR #22) flags 8/12 attack-dir0 frames and 8/14 dir4 frames with a detached blob above the main body; it misses the smallest end-on glint fragments (dir0 f05, dir4 f11/f12 are separate but below the 150 px x4 blob area threshold or split into fragments) and flags dir4 f13/f00 whose generated body top/hip differs from source. The direct 1× gap/overlap table above is the authoritative weapon-detachment check.

**Generated body hi-res detached-blob check (`generated_body_hi_blobs`): 0/38 frames have any detached blob** — the body-only prompts did not leak the axe into any frame.

### 2.3 Identity / frame-to-frame consistency (source-head aligned 80×80 x4 crops)

| action | arm | face corr all-pairs | face MAD all-pairs % | face SSIM | face corr consec | face MAD consec % | body MAD consec % | body corr consec |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| walk d0 | new layered (body-only, no head anchor) | 0.188 | 13.38 | 0.312 | 0.218 | 12.68 | 10.69 | 0.407 |
| walk d0 | PR #22 no-head / + head anchor | 0.192 / 0.705 | 14.41 / 5.09 | 0.251 / 0.445 | 0.193 / 0.759 | 14.29 / 4.51 | 12.16 / 12.17 | 0.255 / 0.253 |
| attack d0 | new layered | 0.026 | 13.53 | 0.152 | 0.163 | 12.17 | 8.77 | 0.299 |
| attack d0 | PR #22 no-head / + head anchor | 0.028 / 0.685 | 16.61 / 6.89 | 0.168 / 0.342 | 0.063 / 0.685 | 15.73 / 6.89 | 11.15 / 11.12 | 0.167 / 0.164 |
| attack d4 | new layered | −0.007 | 15.87 | 0.205 | 0.250 | 12.68 | 9.02 | 0.412 |
| attack d4 | PR #22 no-head / + head anchor | 0.028 / 0.564 | 17.12 / 7.49 | 0.273 / 0.403 | 0.102 / 0.591 | 16.13 / 6.91 | 13.62 / 13.53 | 0.167 / 0.169 |

Source fidelity low by construction (generated body): face_src_corr 0.053 / 0.138 / −0.093 (walk / attack d0 / attack d4), face_src_MAD 33.5 / 34.2 / 39.3 %. No canonical-head anchor in this arm — a later shipping arm can reuse the PR #20 anchor unchanged (the weapon pixels are protected by construction because the weapon composite runs after or weapon mask is preserved).

### 2.4 Pixel-art style + palette verification (all 38 frames, both variants)

| metric | walk d0 | attack d0 | attack d4 | source / PR #18 ref |
|---|---:|---:|---:|---:|
| uniform 4×4 / 2×2 aligned blocks | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |
| flat pair frac | 0.846 | 0.854 | 0.856 | source 0.859; PR #18 0.854 |
| blurred band 0.5–12 | 0.025 | 0.024 | 0.024 | source 0.038; PR #18 0.034 |
| hard step ≥24 | 0.059 | 0.059 | 0.054 | source 0.069; PR #18 0.056 |
| unique indexed colours (mean, min–max) | 33.8 (30–37) | 37.9 (32–43) | 36.4 (29–42) | source 103.3; PR #18 26.5 |

Palette / SetRange: `layered_authored_anchor` 38 frames / **362,416 opaque x4 px**; `layered_scaled_k` 38 frames / 362,336 px; **0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed** in both. All frames raw runtime `hmf_l` colours; body block map from modal index, weapon indices verbatim source `hmf_l`.

### 2.5 Alignment variants (why authored anchor is kept)

| metric | walk d0 authored / scaled-k | attack d0 authored / scaled-k | attack d4 authored / scaled-k |
|---|---:|---:|---:|
| silhouette IoU mean vs source composite | **0.6505** / 0.6415 | **0.6147** / 0.5850 | **0.4925** / 0.4500 |
| bbox corr y0 | 0.267 / 0.267 | **0.999** / 0.995 | **0.997** / 0.985 |
| bbox MAE y0 (logical px) | 2.40 / 2.40 | **0.43** / 2.43 | **0.64** / 3.43 |
| centroid error mean (px) | **2.54** / 2.60 | 1.93 / 1.91 | **1.77** / 1.70 |
| axe-tip distance range gen / source | 0.115 / 0.176 | 0.343 / 0.364 | 0.344 / 0.394 |
| weapon custom: warped per frame? | no / yes | no / yes | no / yes |

The scaled-k weapon is nearest-warped on the 1× logical grid about the source body bbox bottom-centre by that frame's k (0.88–1.15), so pixel blocks shift/scale differently every frame; it visibly jitters the weapon and slightly degrades its trajectory/IoU. Because the generated body is already area-normalised to the source body silhouette (mean k ≈ 1.0), the authored anchor is the better alignment and preserves exact source weapon pixels. Documented as the requested alignment decision.

## 3. Review sheets (in `pack/review/sprite-pilot-1/body-weapon-layers/`)

- `strip_{walk_dir0,attack_dir0,attack_dir4}_x4.png` — rows: source composite ×4 | **new layered (authored body + source weapon)** | new body-only (diagnostic) | PR #22 regen + head anchor. Frame columns f00…f09/f13.
- `strip_*_1x.png`, `strip_*_1p5x.png` — same rows at engine delivery zoom 1× / 1.5× (alpha-aware LANCZOS of x4 master on dark review background).
- `face_strip_{walk_dir0,attack_dir0,attack_dir4}.png` — source-head-centroid-aligned 80×80 ×4 window (×2 nearest): source head crop | new layered | new body-only | PR #22.
- `anim_{walk_dir0,attack_dir0,attack_dir4}.png` + `.gif` — APNG/GIF triptych per frame (source composite | new layered | PR #22 regen + head), 1× delivery scaled ×3 nearest.

## 4. Recommendation

The layered route is the one to build on for weapon-carrying sprites:

1. **Generate the body layer only, weapon-free** (empty-hands prompt + body-only source ref) and **keep the authored source weapon layer** composited over it per frame at the manifest anchor, upscaled ×4 nearest (same 4×4 logical block grid as `g_1x_mode` body). This gives the exact artist trajectory in all 9 directions/frames at $0 weapon cost, with the weapon in true runtime `hmf_l` colours.
2. Keep `layered_authored_anchor` (no per-frame weapon rescale). Lock the body to the PR #20 source-aspect area box computed on the **source body layer non-shadow silhouette**, keying out generated ground shadow and enclosed magenta pockets first (`segment_body_figure`).
3. Remaining body work before game-ready: per-frame body/face flicker (body MAD 8.8–10.7 %; face corr ≈ 0.0–0.19 without anchor), generated pose fidelity to the source (weakest attack dir4 body IoU 0.461), and arm/hand position at settle/recovery frames (dir4 f13 gap 7.8 px). Add the PR #20 canonical-head anchor (protecting the weapon mask) and/or temporal stabilisation; consider pose-control if exact hand contact at every frame is required. An HD painted weapon layer variant (generated or upscaled separately) remains optional if 1× source weapon detail is judged too low-HD next to HD bodies — not needed for trajectory correctness.

## 5. Remaining gaps / caveats

- Body-only per-frame FLUX 3 still re-invents armour/cloth/limbs every frame (body MAD consec 8.8–10.7 % vs frozen 3.9–6.7 %); face drifts without the head anchor (face corr all-pairs 0.19 / 0.03 / −0.01).
- Generated hand position is approximate: source-authored axe lands in the hand at f0/f7 in both attacks (gap ≤4 px or overlap), walk overlaps the arm/side every frame; dir4 f13 guard 7.8 px off source contact and dir0 f08 overlaps 9 px — pose differences, visible in strips.
- Generated bodies include a magenta-tinted ground shadow on many attack frames; keyed out post-hoc (`segment_body_figure`). The prompt still says no ground shadow, but the model paints one; production needs the shadow-key step (and/or a stronger no-shadow prompt).
- The magenta key also kept enclosed pink background pockets (between legs of wide stances) as foreground; fixed in `segment_body_figure` (raw magenta score > 28 incl. enclosed pockets). Without it a grey despilled wedge inflated body area by ~18 %.
- 1× source weapon ×4 nearest reads as original pixel-art detail (darker/thinner than FLUX-generated axe at PR #22); faithful to source but not HD-repainted. Optional generated/upscaled weapon layer not run.
- Scope is walk dir0 + attack dir0/dir4 only; no other facings, no in-engine replay; source body fidelity low by construction (disclosed generative detail).
