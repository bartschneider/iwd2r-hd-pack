# HD-pack sprite pilot — regenerate walk + attack with the true choreography (FLUX 3 + `g_1x_mode` + scale norm)

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-anim-regen-choreo` (off upstream/main `3406515` = PR #21 merged) · **Script (repo):** `pipeline/sprite_anim_regen.py`
**Metrics:** `~/hd-exp/sprite-pilot/anim-regen-metrics.json` (repo copy `pipeline/experiments/sprite-anim-regen-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/anim-regen/` — `strip_{walk,attack}_dir0_{x4,1x,1p5x}.png`, `strip_attack_dir4_{x4,1x,1p5x}.png`, `face_strip_{walk,attack}_dir0.png`, `face_strip_attack_dir4.png`, `anim_{walk,attack}_dir0.png` (APNG) / `.gif`, `anim_attack_dir4.png` / `.gif`. Scratch copies + generated hi-res + composite refs + per-frame assets in `~/hd-exp/sprite-pilot/anim-regen/{hi,refs,assets,sheets}/`.
**Inputs (scratch, not committed):** PR #21 choreography `pipeline/experiments/sprite-anim-study-choreography.json` (216 per-frame prompt sentences), PR #17 canonical whole-figure hi-res `~/hd-exp/sprite-pilot/gen-head-flux3/hi/{walk,attack}_dir{0,4}.png`, source 1× frames + manifest `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`, read-only game install `~/.local/share/iwd2r/game` (runtime `hmf_l` `[30,27,66,84,23,30,0]`), OpenRouter key `~/.config/openrouter/api_key` (read, never printed).

## Verdict

- **With the PR #21 choreography sentence + the composited source frame as reference, FLUX 3 actually renders the axe-toss attack — in the W profile completely, in S mostly.** Detached-axe blob check on the generated hi-res foreground (connected component analysis, 38 frames):
  - **W profile attack dir4: 6/6 airborne-phase frames f01–f06 have a genuinely detached axe in mid-air above/away from the body** (blob gaps 62–206 hi-res px ≡ 8–26 logical px; source weapon-body gaps 11–23 logical px), plus detached recovery axe at **f10, f11, f12** (source airborne/fragment recovery f9–f12). This is the clearest forward throw in the source and it is reproduced.
  - **S attack dir0: 4/6 airborne frames succeed** — f01 (gap 35 px hi-res), f02 (18 px), f04 (26 px), f06 (15 px) show a separate airborne axe above the raised empty hand; **f03 and f05 fail** — the model reverts to the old PR #19 behaviour and puts the axe in his raised hand overhead. Recovery: f11 has a detached axe at his side (gap 14 px, not above the main body top); f09/f10/f12 have the axe attached.
  - **Walk dir0: 0/10 detached blobs; axe carried in his right hand on every frame** — matches the PR #21 finding (walk carries the axe, no swing, bob only).
  - So the answer to "can the model leave the axe in the air?" is **yes, but not reliably on the front view** (84 % of airborne frames in dir4, 67 % in dir0; 19/24 airborne+recovery frames across both? exact: attack airborne phase 10/12 = 83 %; dir0 4/6, dir4 6/6). The **cheapest guaranteed route is still the separate-layer architecture the engine already uses** (see §4): regenerate/upscale the body layer weapon-free and let the engine draw the original weapon BAM layer `WQLAXA1`/`WQLAXG1` on top (or generate a weapon layer separately); no prompt has to make FLUX float an axe at an exact pixel position.
- **Scale normalisation tracks the source composite silhouette almost exactly.** Because the generated foreground now contains the airborne axe, PR #20's source-aspect area-box formula was applied to the **source composite non-shadow (body+weapon) silhouette** instead of the body layer (a generated frame with a detached axe crammed into the body-layer box would crush the body). Result: silhouette area relative std **5.34 % walk / 10.19 % attack d0 / 12.84 % attack d4** vs source composite **5.13 % / 10.26 % / 13.20 %** (mean area 562.5 vs 562.1, 615.9 vs 617.0, 600.9 vs 599.6 logical px), **0 clipped x4 px on all 38 frames**. The source composite area itself varies 10–13 % during the attack because the airborne/edge-on/sparse axe changes the silhouette; the box follows that motion.
- **Motion vs the true source composite (body+weapon, non-shadow), same metric for old arms:** silhouette IoU mean **0.560 walk / 0.477 attack d0 / 0.416 attack d4** without head anchor; **0.571 / 0.499 / 0.456** with head anchor. Frozen canonical `g_1x_mode` baseline 0.492 / 0.281 / 0.393; old PR #19 per-frame 0.479 / 0.353 (dir0 only); old PR #20 final 0.539 / 0.534 (its body-only normalisation now renders 674/695 px area vs composite source 562/617 — a body-target overshoot on this metric). Attack bbox trajectory correlation vs source composite dir0 **0.96 / 0.97 / 0.74 / 0.95** (x0/y0/x1/y1), dir4 0.91 / 0.89 / 0.99 / n/a (source x1 nearly constant on 3 frames). Axe-tip distance range **0.269 d0 vs source 0.364** (PR #19 0.076), **0.388 d4 vs source 0.394**; distance-traj corr 0.86 / 0.85 (PR #19 0.70); tip-angle range 177.9° vs 177.7° d0, 163.8° vs 179.1° d4. Honest exception: **dir4 f03–f05 have low silhouette IoU (0.10 / 0.29 / 0.02)** — the axe is genuinely airborne there but the generated body pose/layout diverges from the source frame (and sparse source axe fragments make the source composite fill only 0.17–0.18, shrinking the area-matched box).
- **Identity: prompting alone still does not lock a face; the PR #20 canonical-head anchor still does.** Without head anchor face corr all-pairs 0.192 walk / 0.028 d0 / 0.028 d4 (MAD 14.4 / 16.6 / 17.1 %); with head anchor **0.705 / 0.685 / 0.564**, MAD **5.09 / 6.89 / 7.49 %**, face SSIM 0.445 / 0.342 / 0.403 (PR #19 0.284 / 0.098, PR #20 0.743 / 0.682). Body flicker is unchanged by the anchor and remains the main weakness: body MAD consec **12.16 / 11.15 / 13.62 %** vs frozen 3.87 / 6.52 / 6.66 % (PR #19 6.72 / 9.71 %, PR #20 6.19 / 10.64 %) — per-frame generation still re-invents armour/cloth/limbs every frame. Source face fidelity stays near zero (face_src_corr 0.087 / 0.046 / 0.080, MAD 34–38 %; invented generative detail, disclosed under `pipeline/fidelity.md`).
- **Style/palette contract holds exactly on every frame.** Uniform 4×4 = 1.00 and uniform 2×2 = 1.00 on all 38 frames; flat pair frac 0.848–0.853 (no head) / 0.861–0.866 (head), blurred band 0.020–0.026, hard steps ≥24 0.058–0.064, 23–35 unique indexed colours vs source 103. Palette / SetRange verification: **0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 missed** over 38 frames / **362,560 opaque x4 px** (no head) and **359,392 px** (head anchor).
- **Generation cost:** 38 final images (walk dir0 10, attack dir0 14, attack d4 14), **$1.558** (38 × $0.041), 1858.9 s summed call time (mean 48.9 s/frame, 17.4–86.8 s), plus 1 smoke-test frame (attack d0 f03) $0.041 → **39 images / $1.599** for the arm. All prompts/refs/cost/time in `cost.gen_log` and `meta.generation.prompts`.
- **Honest verdict:** the true choreography + composite refs fix the *action* (airborne axe now genuinely appears, especially in the W profile, and the forward strike / low follow-through / recovery read correctly) and the composite-area normalisation fixes overall scale flicker. They do **not** fix front-view consistency (2/6 airborne frames revert to held axe), per-frame body identity flicker, or the blocky 12×12 canonical head stamp visible at 1.5×/×4. Not shippable as final game sprites; a clear step forward on motion, and the layered body+weapon route is the right next architecture.

## 1. What was tested

- **Scope:** `human_fighter_axe` walk dir0 (S, 10 frames), attack_slash dir0 (S, 14 frames), and the optional clearest forward-throw **W profile attack dir4 (14 frames)** = 38 frames. No other directions/actions, no in-engine replay.
- **Prompt:** for each frame, the **PR #21 choreography sentence** (`sprite-anim-study-choreography.json`, per action × direction × frame) wrapped as `STYLE_PRE + COMMON + Pose: <sentence>. <weapon-state sentence> (beat: <beat>; frame i of N)`:
  - PR #17 identity/design + chunky-proportion wording (`g3.IDENT`, large head ≈ 1/4 height, stocky compact torso, short sturdy legs, chunky limbs, painterly oil brushwork, muted cold palette, crisp dark outline, magenta `#FF00FF` background, no ground shadow, full figure centred, feet visible). "holding" removed from COMMON so airborne frames do not conflict.
  - explicit weapon-state sentence: airborne frames get *"In this animation frame the battle axe is detached and airborne in mid-air at the position shown in the second reference: draw the whole battle axe floating there, clearly separated from his hands, with his right hand empty."*; held frames get *"…held whole in his right hand at the position shown in the second reference."* The PR #19 instruction "keep the battle axe whole and held in his hands" is gone.
- **`input_references` (2):**
  1. PR #17 canonical whole-figure hi-res for that action × facing (`gen-head-flux3/hi/{walk,attack}_dir{0,4}.png`, 672×880) — identity/design anchor;
  2. **source composite frame i**: body + weapon (+ shadow) BAM layers composited at the shared anchor (`sprite_anim_study.composite_frame`), rendered in runtime `hmf_l` on neutral grey (84,84,84), **×12 NEAREST** (walk d0 444×588; attack d0 672×1200; attack d4 1116×1128) — pose, motion and **weapon position** guide; the airborne axe is visible in the reference at f2–f6. Portrait is not used in this arm.
- **Generation:** FLUX 3 `black-forest-labs/flux-3-image` via OpenRouter `POST /api/v1/images`, `resolution=768`, `aspect_ratio=3:4`, `response_format=b64_json`, output 672×880. 4 concurrent workers, 3 retries. All 38 images logged with prompt, two reference names, elapsed, cost, size, seed note. `seed` is still not exposed/passed (non-deterministic).
- **Keying finding — 4/38 frames ignored the magenta background.** `walk_dir0_f00`, `walk_dir0_f07`, `attack_dir4_f01`, `attack_dir4_f10` came back on a flat **neutral grey studio background** (border median 86–108 grey, per-channel std 0–2) instead of magenta, so `g3.segment_figure` returned the whole canvas as foreground. `pipeline/sprite_anim_regen.py` adds `segment_figure_regen`: magenta key first; if foreground covers > 95 % of canvas, flood-key the uniform grey background from the border (max channel distance < 18 from border median, connected components touching border, drop fg specks < 80 px). All 4 frames then keyed correctly (attack d4 f01 becomes 2 components = body + detached axe). Residual artefacts: a neutral enclosed background patch between right arm/torso and a few faint floor-shadow pixels in walk d0 f00; noted, not cleaned.
- **Downscale + normalisation:** PR #18 `g_1x_mode` (palette-first hi-res semantic block quantise → modal runtime palette index per 1× logical pixel, hard coverage > 50 % → NEAREST ×4) into a normalised target box:
  - `composite_area_box` (chosen): PR #20's area-box formula with the **source composite non-shadow silhouette** as the target: `k = sqrt(A_src_comp / (fill_gen · B_w · B_h))`, box = `k · (B_w, B_h)` preserving the source composite bbox aspect, bottom on the source composite bbox bottom, horizontally centred on the source composite bbox centre, clamped to canvas (widening/growing the other axis if capped). `B, A` from the composited body+weapon masks on the 1× seq canvas; `fill_gen = A_hi / (genW·genH)`.
  - Why not literal PR #20 body-layer box: the generated foreground now includes the airborne axe, so its bbox height is 2–3× the body bbox; pooling that crop into the body box would compress the body and misplace the axe. The alternatives `composite_height_match` (uniform height match to source composite bbox height) and `pr20_body_box` are implemented via `--box-mode`; the chosen mode is the PR #20 formula applied to the reference actually shown to the model.
  - **Two variants evaluated:** `regen_scale_norm_g1x` (no head anchor) and `regen_scale_norm_head_src_g1x` (**PR #20 canonical-head anchor**: fixed 12×12 logical stamp from the canonical PR #17 whole-figure `g_1x_mode` cell head, NEAREST ×1.5; generated head detected in hi-res via skin seed + warm hair/beard component and erased where local hi-block head coverage > 2 %; stamp aligned by centroid to the per-frame source head-core centroid; source weapon-layer pixels preserved in front — weapon-protected 4 logical px total on attack d4 only, 0 elsewhere; erased 42–96 logical px, pasted 101–112 px).
  - Palette / SetRange contract verified with `g3.verify_frame` on every frame of both variants (0 violations asserted).
- **Evaluation:** silhouette IoU, centroid error, bbox trajectory corr/MAE, silhouette area rel std, consecutive silhouette IoU, axe-tip angle/distance ranges & trajectory corr all vs the **source composite non-shadow silhouette** (same mask definition for old arms recomputed from cached PR #19 and PR #20 RGBA assets, in `old_arms_same_composite_metric`); `sprite_face` face/body consistency on source-head-aligned 80×80 x4 crops for both variants + frozen baseline; style stats & palette checks per frame; **weapon position check** = connected components of the generated hi-res foreground (blob ≥ max(150 px, 0.15 % fg)), reporting detached blobs, area, centroid, gap to main body component, whether above main top (source weapon-body gaps from PR #21 trajectory).
- **Frozen baseline:** PR #17 canonical whole figure → `g_1x_mode` pasted rigidly per frame on the source body bbox (no motion), evaluated under the same composite metric.

## 2. Metrics

### 2.1 Motion vs source composite (body+weapon, non-shadow)

| metric | walk dir0 | attack dir0 (S) | attack dir4 (W) |
|---|---:|---:|---:|
| silhouette IoU mean — new no-head | 0.5596 | 0.4770 | 0.4161 |
| silhouette IoU min — new no-head | 0.4609 | 0.3303 | 0.0173 |
| silhouette IoU mean — new + head anchor | **0.5711** | **0.4989** | **0.4558** |
| silhouette IoU mean — frozen canonical g_1x | 0.4918 | 0.2811 | 0.3926 |
| silhouette IoU mean — old PR #19 (same metric) | 0.4788 | 0.3533 | — |
| silhouette IoU mean — old PR #20 final (same metric) | 0.5392 | 0.5344 | — |
| centroid error vs composite (logical px mean / max) — no-head | 2.71 / 5.22 | 4.52 / 9.81 | 5.29 / 16.25 |
| centroid error vs composite (logical px mean / max) — head anchor | 2.57 / 4.67 | 4.12 / 9.15 | 4.57 / 14.07 |
| centroid error — old PR #19 | 4.25 / 5.79 | 8.43 / 12.49 | — |
| bbox traj corr (x0 / y0 / x1 / y1) — no-head | 0.60 / 0.39 / 0.72 / 1.00 | 0.96 / 0.97 / 0.74 / 0.95 | 0.87 / 0.88 / 0.99 / n/a |
| bbox MAE (x0 / y0 / x1 / y1, logical px) — no-head | 0.70 / 1.60 / 0.60 / 0.00 | 2.14 / 5.57 / 2.43 / 1.43 | 3.79 / 7.21 / 2.29 / 2.29 |
| generated silhouette area mean (logical px) | 562.5 | 615.9 | 600.9 |
| source composite area mean (logical px) | 562.1 | 617.0 | 599.6 |
| generated silhouette area rel std | 5.34 % (head 7.63 %) | 10.19 % (head 11.24 %) | 12.84 % (head 13.27 %) |
| source composite area rel std | 5.13 % | 10.26 % | 13.20 % |
| consecutive silhouette IoU — new / source composite | 0.584 / 0.784 | 0.444 / 0.725 | 0.346 / 0.651 |
| consecutive silhouette IoU — old PR #19 / PR #20 | 0.686 / 0.814 | 0.490 / 0.569 | — |
| axe-tip angle range new / source composite | 133.4° / 32.0° | **177.9° / 177.7°** | 163.8° / 179.1° |
| axe-tip distance range norm canvas height new / source | 0.102 / 0.176 | **0.269 / 0.364** | 0.388 / 0.394 |
| axe-tip distance traj corr (no-head / head) | 0.733 / 0.789 | 0.860 / 0.877 | 0.847 / 0.832 |
| axe-tip distance range — old PR #19 | 0.058 | 0.076 | — |
| clipping x4 px total / max frame | 0 / 0 | 0 / 0 | 0 / 0 |

Per-frame IoU/area/centroid records in `variants[*].per_pose[*].frames[*].motion`; note `dir4 f03–f05` low IoU (0.100 / 0.292 / 0.017) despite detached axe: the model's body pose/layout differs from the source frame and sparse source axe fragments make the area target tight. Walk `bbox y0 corr` 0.39 is weak: generated walk barely changes top extent frame to frame; the axe-tip range is inflated by a stray detached pixel/speck in some generated walk frames, not a real swing (0 detached blobs ≥ threshold).

### 2.2 Frame-by-frame weapon position (airborne axe) check

Detached blob = connected foreground component ≥ max(150 px, 0.15 % fg) other than the main body component on the generated 672×880 hi-res; gap = min distance to main component in hi-res px (≈ x4 logical px); "above" = centroid above main component top.

**attack dir0 (S)** — source weapon state/gap from PR #21:

| frame | source state (gap logical px) | generated detached blob | verdict |
|---|---|---|---|
| f00 | held (2.83) | no | OK held guard |
| f01 | airborne (5.39) | YES 9,473 px, gap 35.1, above | ✓ airborne |
| f02 | airborne (16.76) | YES 9,034 px, gap 18.4, above | ✓ airborne |
| f03 | airborne (23.0) | no | ✗ reverted to axe held overhead |
| f04 | airborne (20.1) | YES 13,143 px, gap 26.3, above | ✓ airborne |
| f05 | airborne (21.19) | no | ✗ reverted to axe held overhead |
| f06 | airborne (20.62) | YES 9,742 px, gap 15.3, above | ✓ airborne |
| f07 | catch + strike (1.0) | no | OK held forward strike |
| f08 | follow-through (1.0) | no | OK held low |
| f09 | recovery airborne (9.22) | no | ✗ held |
| f10 | recovery airborne (17.8) | no | ✗ held |
| f11 | recovery airborne (12.21) | YES 11,323 px, gap 14.3, at his side (not above top) | ✓ detached recovery axe |
| f12 | recovery airborne (6.71) | no | ✗ attached |
| f13 | settle guard (3.61) | no | OK held guard |

**attack dir4 (W)**:

| frame | source state (gap logical px) | generated detached blob | verdict |
|---|---|---|---|
| f00 | held (3.16) | no | OK guard |
| f01 | airborne (11.31) | YES 5,357 px, gap 108.8, above | ✓ airborne |
| f02 | airborne (21.0) | YES 4,959 px, gap 198.0, above | ✓ airborne |
| f03 | airborne (19.72) | YES 10,996 px, gap 62.2, above | ✓ airborne (pose mismatch; IoU 0.10) |
| f04 | airborne (19.21) | YES 5,000 px, gap 133.1, above | ✓ airborne (pose mismatch; IoU 0.29) |
| f05 | airborne (21.02) | YES 7,798 px, gap 83.9, above | ✓ airborne (pose mismatch; IoU 0.02) |
| f06 | airborne (23.02) | YES 5,955 px, gap 206.0, above | ✓ airborne (overhead) |
| f07 | catch + forward strike (1.0) | no | OK held forward strike |
| f08 | follow-through (1.0) | no | OK held low |
| f09 | holding_or_adjacent (4.0) | no | OK held |
| f10 | recovery airborne (17.09) | YES 4,948 px, gap 38.6, above | ✓ detached recovery axe |
| f11 | recovery airborne (12.21) | YES 12,052 px, gap 49.8, at head/shoulder side | ✓ detached recovery axe |
| f12 | recovery airborne (6.4) | YES 4,554 px, gap 10.0, above | ✓ returning to hand |
| f13 | settle guard (1.0) | no | OK held guard |

**walk dir0:** 0/10 frames have a detached blob; every frame carries the axe in the right hand (matches source: gap 1.0 logical px, carried, no swing). Per-frame blob details in `variants[*].per_pose[*].frames[*].generated_hi_blobs`.

### 2.3 Identity / frame-to-frame consistency (source-head aligned 80×80 x4 crops)

| action | arm | face corr all-pairs | face MAD all-pairs % | face SSIM | face corr consec | face MAD consec % | body MAD consec % | body corr consec |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| walk d0 | new no-head | 0.192 | 14.41 | 0.251 | 0.193 | 14.29 | 12.16 | 0.255 |
| walk d0 | **new + head anchor** | **0.705** | **5.09** | 0.445 | **0.759** | 4.51 | 12.17 | 0.253 |
| walk d0 | frozen canonical `g_1x` | 0.265 | 11.40 | 0.418 | 0.314 | 10.67 | 3.87 | 0.735 |
| attack d0 | new no-head | 0.028 | 16.61 | 0.168 | 0.063 | 15.73 | 11.15 | 0.167 |
| attack d0 | **new + head anchor** | **0.685** | **6.89** | 0.342 | **0.685** | 6.89 | 11.12 | 0.164 |
| attack d0 | frozen canonical `g_1x` | 0.172 | 7.33 | 0.618 | 0.299 | 5.62 | 6.52 | 0.419 |
| attack d4 | new no-head | 0.028 | 17.12 | 0.273 | 0.102 | 16.13 | 13.62 | 0.167 |
| attack d4 | **new + head anchor** | **0.564** | **7.49** | 0.403 | **0.591** | 6.91 | 13.53 | 0.169 |
| attack d4 | frozen canonical `g_1x` | 0.093 | 15.27 | 0.293 | 0.237 | 11.31 | 6.66 | 0.485 |

Source fidelity is low by construction: face_src_corr 0.087 / 0.046 / 0.080 (walk / attack d0 / attack d4, head anchor), face_src_MAD 34.1 / 36.5 / 38.3 %. The head anchor locks an invented canonical head; at 1.5×/×4 the 12×12 orange-brown stamp reads as a blocky square over a detailed face (see strips); without it the face changes every frame (attack face corr 0.03).

### 2.4 Pixel-art style + palette verification (all 38 frames)

| metric | walk d0 (no-head / head) | attack d0 | attack d4 | source / PR #18 ref |
|---|---:|---:|---:|---:|
| uniform 4×4 / 2×2 aligned blocks | 1.00 / 1.00 both | 1.00 / 1.00 both | 1.00 / 1.00 both | 1.00 / 1.00 |
| flat pair frac | 0.848 / 0.861 | 0.851 / 0.866 | 0.853 / 0.863 | source 0.859; PR #18 0.854 |
| blurred band 0.5–12 | 0.026 / 0.023 | 0.023 / 0.020 | 0.026 / 0.022 | source 0.038; PR #18 0.034 |
| hard step ≥24 | 0.059 / 0.058 | 0.064 / 0.061 | 0.060 / 0.060 | source 0.069; PR #18 0.056 |
| unique indexed colours (mean, min–max) | 25.8 (23–30) / 23.1 (20–25) | 29.1 (25–33) / 28.8 (25–35) | 28.2 (21–34) / 28.4 (23–32) | source 103.3; PR #18 26.5 |

Palette / SetRange: no-head 38 frames / 362,560 opaque x4 px; head anchor 38 frames / 359,392 px; **0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed** in both. All frames are raw runtime `hmf_l` palette colours with block map derived from the modal index.

## 3. Review sheets (in `pack/review/sprite-pilot-1/anim-regen/`)

- `strip_{walk_dir0,attack_dir0,attack_dir4}_x4.png` — rows: source composite ×4 | new regen scale-norm | new regen + head anchor | old PR #19 per-frame (dir0 only) | frozen canonical `g_1x`. Frame columns f00…f09/f13.
- `strip_*_1x.png`, `strip_*_1p5x.png` — same rows at engine delivery zoom 1× / 1.5× (alpha-aware LANCZOS of the x4 master on dark review background).
- `face_strip_{walk_dir0,attack_dir0,attack_dir4}.png` — source-head-centroid-aligned 80×80 ×4 window (×2 nearest): source head crop | new regen | new + head anchor | old PR #19 | frozen.
- `anim_{walk_dir0,attack_dir0,attack_dir4}.png` + `.gif` — APNG/GIF triptych per frame (source composite | new regen | new + head anchor | old PR #19 | frozen), 1× delivery scaled ×3 nearest.

## 4. Recommendation: layered body + weapon is the cheapest guaranteed airborne axe

FLUX 3 now demonstrably *can* draw a detached airborne axe (dir4 f01–f06 all six; dir0 f01/f02/f04/f06), but the request is non-deterministic and failed on dir0 f03/f05 even with an explicit "right hand empty, clearly separated from his hands" sentence and a composite reference that shows the axe floating. The engine **already draws body and weapon as separate BAM layers** (`CDMB1G11`/`CDMB1A1` body + `WQLAXG1`/`WQLAXA1` weapon, weapon over body, shared anchor — the PR #21 study used exactly this). The cheapest robust architecture is:

1. **Generate the body layer only, weapon-free** — reference = source body-layer-only frame (`sh.body_rgba(seq, i)` on grey ×12) + canonical weapon-free body hi-res; prompt = PR #21 body sentence with both hands empty. Then **keep the source weapon layer** (`WQLAXA1`/`WQLAXG1`), upscaled/quantised independently with `g_1x_mode` (or palette-mapped to `hmf_l` at 1×/4× nearest), and composite it over the body per frame exactly like the engine and the PR #21 study. Airborne axe position/rotation/spin/occlusion then comes from the artist's original weapon BAM, at **zero extra generation cost** for the weapon layer, at every one of the 9 directions and 14/10 frames, including the sparse glint frames and f11 recovery that FLUX cannot match.
2. Cost: body-only regeneration is the same ~$0.041/frame (24 frames ≈ $1 for dir0 walk+attack); the weapon layer needs no API calls (original WQLAXA1/WQLAXG1 indices are already exact `hmf_l`; only the body needs HD painting; the weapon can stay 1× source pixels or be upscaled separately).
3. If whole-figure FLUX is kept as a stopgap: dir4 W profile attack is already usable for the toss (6/6 airborne, f01–f06) if f03–f05 pose/IoU can be accepted; for dir0 f03/f05 either retry generation (~$0.08 for two rerolls, unpredictable) or composite the source weapon layer over a body-only f03/f05 generation. The 4 grey-background outputs also show the model needs a stronger background constraint or a keying fallback in production.

## 5. Remaining gaps / caveats

- Per-frame body flicker remains high (body MAD consec 11.1–13.6 % vs frozen 3.9–6.7 %); the scale box locks overall silhouette area but not limb/torso/cloth pixels or pose detail.
- Walk motion is only loosely followed: silhouette IoU 0.56–0.57 vs frozen 0.49, consecutive IoU 0.58 vs source 0.78 (PR #20 better at 0.81), bbox y0 corr 0.39; the walk still needs rig/pose control (as PR #20 found).
- Front-view airborne consistency 4/6; dir4 airborne 6/6 but f03–f05 body pose differs from source (IoU 0.10–0.29); recovery axe matches f10–f12 in dir4, only f11 in dir0 (detached at side).
- Canonical-head anchor gives strong face-consistency numbers but a visibly blocky 12×12 logical stamp at delivery/x4 zoom and an invented (non-source-faithful) face; without it face drift is severe.
- Grey-background fallback key (4/38 frames) leaves a neutral enclosed patch in walk d0 f00 and minor floor-shadow pixels.
- Scope is walk dir0 + attack dir0/dir4 only; no other facings, no in-engine replay; source fidelity low by construction (disclosed generative detail).
