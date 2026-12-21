# HD-pack sprite pilot — per-frame whole-figure animation (FLUX 3 + `g_1x_mode`)

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-whole-figure-animation` (off upstream/main 19b8652, which has PR #17 + PR #18) · **Script (repo):** `pipeline/sprite_gen_anim.py`
**Metrics:** `~/hd-exp/sprite-pilot/anim-gen-metrics.json` (repo copy `pipeline/experiments/sprite-anim-gen-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/anim-gen/` — `strip_{walk,attack}_dir0_x4.png`, `strip_{walk,attack}_dir0_1x.png`, `strip_{walk,attack}_dir0_1p5x.png`, `face_strip_{walk,attack}_dir0.png`, `anim_{walk,attack}_dir0.png` (APNG) / `.gif`. Scratch copies + generated hi-res + refs + per-frame assets in `~/hd-exp/sprite-pilot/anim-gen/{hi,refs,assets,sheets}/`.
**Inputs (scratch, not committed):** PR #17 canonical whole-figure hi-res `~/hd-exp/sprite-pilot/gen-head-flux3/hi/{walk,attack}_dir0.png` (identity/design anchors, **not regenerated**), source 1x frames/palettes `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`, x4 sequence masters `~/hd-exp/sprite-pilot/seqvsframe/`, portrait `HMF_L` (`~/hd-exp/samples/HMF_L.png`), read-only game install `~/.local/share/iwd2r/game` (runtime `hmf_l` palette `[30,27,66,84,23,30,0]`), OpenRouter key `~/.config/openrouter/api_key` (chmod 600; read, never printed).

## Verdict

- **Per-frame FLUX 3 generation works mechanically and cheaply, and the `g_1x_mode` downscaler survives animation unchanged.** 24/24 frames generated (walk dir0 10, attack dir0 14) at 672×880, keyed, downscaled with PR #18's accepted `g_1x_mode` and placed bottom-centre on each frame's source body bbox at the PR #17 canonical hi→x4 scale. Final run: **24 images, 811.3 s generation (mean 33.81 s/frame, 17.76–84.84 s), $0.984 ($0.041/image)**; including the 3 smoke-test frames, 27 calls / $1.107. CPU stage (downscale + metrics + sheets) is ~8 s.
- **Style and palette contract hold 100 %.** Every frame produces the accepted pixel-art grid: aligned **uniform 4×4 = 1.00** and **uniform 2×2 = 1.00** in all 24 frames, flat neighbouring pairs **0.855 walk / 0.850 attack** (source 0.859, PR #18 canonical `g_1x_mode` 0.854), blurred-band steps **0.026 / 0.027** (source 0.038), hard steps ≥24 **0.053 / 0.059** (source 0.069), 23.2 (21–28) walk / 29.4 (25–34) attack runtime indexed colours vs source 103.3. Palette / SetRange verification over **24 frames / 198,688 opaque x4 px: 0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed** (metal 55,008; main_cloth 33,504; skin 4,384; leather 94,032; hair 11,760 px). Quantitative palette loss is 0 by construction (raw = runtime palette colours). **The style failure is solved; what remains is generative identity/motion quality.**
- **Motion: partial pass. The attack swing is clearly there; the walk is weak.** Attack dir0 captures the full wind-up → overhead chop → crouch/follow-through → recover arc: axe-tip angle range **165.7° vs source 177.7°**, bbox trajectory correlation vs source body **0.73–0.89** (x0 0.773, y0 0.729, x1 0.888, y1 0.803), silhouette IoU vs source body **0.459** (frozen same-downscaler baseline 0.347; full non-shadow 0.351 vs 0.280). But the generated axe stays much closer to the body than the source weapon layer (**axe-tip distance range 0.076 vs 0.364 canvas-height**, centroid error vs source body mean **5.51** max **9.90** logical px), and the source's detached weapon afterimage fragments are not reproduced (axe-tip angle trajectory corr 0.329, mean abs angle error 96.4° — the metric is noisy because the source weapon layer jumps far from the body). Walk dir0 only follows the subtle bob/stride loosely: centroid error vs source body mean **0.96** max **1.45** logical px (frozen baseline 1.91 / 2.48), bottom bbox MAE 0.2 px but top/left/right MAE 2.1/2.4/3.9 px, body silhouette IoU **0.504** (frozen 0.505), axe angle range 23.8° vs 32.0° (angle corr 0.085, mean abs error 14.0°). Visually the generated walk is mostly an upright figure with small foot/arm/axe changes, not the source's chunky forward stride.
- **Identity: frames drift — this is not one locked identity through the cycle.** Run through `sprite_face.py` on the same source-head-aligned crops, per-frame generation is worse than the frozen canonical `g_1x_mode` baseline, most clearly in attack:

  | action | arm | face corr all-pairs | face MAD all-pairs % | face bigdiff >32 % | face SSIM | face corr consec | face MAD consec % | body MAD consec % | body corr consec |
  |---|---|---:|---:|---:|---:|---:|---:|---:|---:|
  | walk | **per-frame anim (this arm)** | 0.284 | 11.66 | 46.99 | 0.402 | 0.300 | 11.50 | **6.72** | 0.558 |
  | walk | frozen canonical `g_1x_mode` | 0.265 | 11.40 | 43.31 | 0.418 | 0.314 | 10.67 | **3.87** | 0.735 |
  | attack | **per-frame anim (this arm)** | **0.098** | **13.71** | **52.01** | **0.368** | **0.155** | **12.38** | **9.71** | 0.348 |
  | attack | frozen canonical `g_1x_mode` | **0.172** | **7.33** | **27.84** | **0.618** | **0.299** | **5.62** | **6.52** | 0.419 |
  | walk | PR #17 recorded frozen `a_lanczos` (4 dirs, not directly comparable) | 0.413 | 8.51 | — | — | — | — | 7.17 | — |
  | attack | PR #17 recorded frozen `a_lanczos` (4 dirs, not directly comparable) | 0.129 | 12.99 | — | — | — | — | 7.74 | — |

  Walk face consistency is about the same as frozen (both are low because the source-head mask/centroid crop does not line up with the generated head), but body flicker is ~1.7× frozen. Attack face consistency drops well below frozen (corr 0.098 vs 0.172; MAD 13.71 % vs 7.33 %; bigdiff 52 % vs 28 %; SSIM 0.368 vs 0.618) and body flicker rises (9.71 % vs 6.52 %). The face-crop strip shows the head/beard/face pixel pattern changing frame to frame; at 1x/1.5x the figure still reads as the same bearded dark-haired iron-armoured fighter (same general identity), but cheeks/beard/armour highlights and head angle change per frame.
- **Figure scale/placement flicker is a major, fixable contributor.** The generated hi-res figure bbox height varies per frame (walk 755–821 px vs canonical 820; attack **589–849 px vs canonical 634**), and with a fixed canonical scale that makes the drawn body jump in size: generated silhouette area relative std **12.8 % attack / 4.7 % walk** vs source body **3.8 % / 3.0 %**. Attack frame 09 also clips **192 x4 px = 12 logical px** off the right canvas edge (walk clipping 0; attack clipping total/max 192/192 x4 px). The generated figure is also thinner/smaller than the source body: area 470.5 vs 728.2 logical px (walk, −35 %) and 550.9 vs 747.7 (attack, −26 %).
- **Honest verdict:** per-frame whole-figure generation is a credible **motion draft** — attack arc, crouch and recovery read correctly and the accepted `g_1x_mode` gives clean chunky pixel art with an exact palette/SetRange contract — but it **does not hold identity and scale** tightly enough to ship as-is (drift in face/beard/armour detail, ~18 % attack figure-scale flicker, thinner silhouette, one clipped frame). The cheapest mitigation is not more generation: **(1) deterministic per-frame scale/position normalisation** of the existing hi-res frames before `g_1x_mode` (normalise generated body/head size to canonical or to the source frame body bbox; no API calls) to remove the zoom flicker and improve head alignment, then **(2) lock the head identity** by anchoring/pasting the canonical generated head (scaled/translated to each frame's generated head, weapon preserved) over the moving per-frame body, as a 1×-logical-resolution variant of the PR #16 canonical-face mitigation. (1) is free and definitely worth trying; (2) is worth a small 3–4 frame A/B on attack wind-up/crouch/recover before any full run. Re-prompting alone with the same references is not likely to fix non-deterministic face drift; a body-only source pose reference (stripping detached weapon fragments/shadow) might reduce pose noise but should be tested only after (1)–(2).

## 1. What was tested

- **Scope:** `human_fighter_axe`, walk 10 frames + attack_slash A1 14 frames, **dir0 (S) only** (the brief's first required cycles). No other dirs, no other attacks, no beetle, no in-engine replay.
- **Generation (per frame):** FLUX 3 via OpenRouter `POST /api/v1/images`, model `black-forest-labs/flux-3-image`, `resolution: "768"`, `aspect_ratio: "3:4"`, `response_format: "b64_json"`, three `input_references`:
  1. the PR #17 canonical generated whole figure for that action × facing (`gen-head-flux3/hi/{action}_dir0.png`, 672×880) — identity/design anchor;
  2. the source 1x sprite frame `i` rendered in runtime `hmf_l` ×12 nearest on grey (`refs/src_runtime_{action}_dir0_f{ii}.png`) — pose/motion guide;
  3. `HMF_L` portrait upscaled 420×660 — face/identity.
  Prompt keeps PR #17's style/proportion/identity wording (`IDENT` + `COMMON` + stocky large-head sprite proportions) and adds the frame pose (`Pose: <frame pose>. (frame i of N)`), including an instruction to keep the axe whole if the source shows detached animation fragments. All 24 prompts/refs/costs/timings are in `anim-gen-metrics.json` → `cost.gen_log` and `meta.generation.pose_texts`; cached hi-res + log in scratch `anim-gen/hi/` + `anim-gen/gen-log.json`. `seed`: the OpenRouter images response exposes no seed and none was passed; generation is non-deterministic.
- **Smoke tests:** 3 frames before the run (walk f00, attack f04 peak wind-up, attack f08 follow-through) in scratch `anim-gen/test/` — 3 × $0.041 = $0.123, excluded from the final metrics/sheets.
- **Downscale / placement:** PR #18 `g_1x_mode` per frame, reusing `sprite_downscale_style.py` — magenta key/despill, semantic runtime-palette block quantise at hi-res, modal palette colour per 1× logical pixel with hard >50 % coverage, NEAREST ×4. Each frame's hi-res figure is placed bottom-centre on that frame's source body-layer bbox at the **PR #17 canonical scale** (walk 0.195122, attack 0.227129; derived from canonical PR #17 hi figure height vs canonical source body bbox height), i.e. the same pixel grid as PR #17/18. Canonical frames: walk k=7, attack k=10 (`sh.choose_canonical`).
- **Frozen baseline for comparison:** the same PR #18 `g_1x_mode` asset built from the canonical PR #17 hi figure and pasted rigidly on every frame at the same per-frame source body bbox placement (no generation changes; isolates "same look, no motion" from "per-frame generation"). Its face/body and motion metrics are in `evaluation.frozen_canonical_g1x` and `per_pose[*].frozen_baseline_motion`.

## 2. Metrics

### Motion (per-frame generated g_1x vs source sprite; source body layer and full non-shadow silhouette)

| metric | walk dir0 | attack dir0 |
|---|---:|---:|
| silhouette IoU vs source body (mean / min) | 0.504 / 0.447 | 0.459 / 0.218 |
| silhouette IoU vs source full non-shadow (mean / min) | 0.479 | 0.351 |
| frozen-baseline IoU vs source body / full | 0.505 / 0.492 | 0.347 / 0.280 |
| centroid error vs source body (logical px, mean / max) | 0.96 / 1.45 | 5.51 / 9.90 |
| frozen-baseline centroid error vs source body (mean / max) | 1.91 / 2.48 | 7.29 / 9.47 |
| bbox trajectory corr vs source body (x0, y0, x1, y1) | −0.36, −0.06, 0.11, **0.81** | **0.77, 0.73, 0.89, 0.80** |
| bbox MAE vs source body (logical px: x0, y0, x1, y1) | 2.40, 2.10, 3.90, 0.20 | 4.36, 4.79, 3.86, 1.71 |
| generated silhouette area (logical px mean; rel std) | 470.5; 4.7 % | 550.9; 12.8 % |
| source body area (logical px mean; rel std) | 728.2; 3.0 % | 747.7; 3.8 % |
| consecutive silhouette IoU (generated / source) | 0.686 / 0.784 | 0.490 / 0.728 |
| axe-tip angle range (generated / source) | 23.8° / 32.0° | **165.7° / 177.7°** |
| axe-tip distance range norm. canvas height (gen / source) | 0.058 / 0.176 | 0.076 / 0.364 |
| axe-tip angle traj corr / mean abs angle err | 0.085 / 14.0° | 0.329 / 96.4° |
| axe-tip distance traj corr / mean abs dist err | 0.404 / 0.059 | 0.693 / 0.171 |

Per-frame bbox / centroid / axe-tip values are in `per_pose[*].frames[*].motion`; per-frame angle/distance trajectories are in `per_pose[*].motion.axe_swing`. The "source full non-shadow" axe tip is the source's detached weapon-layer fragments (far from the body during the attack wind-up/follow-through), so the distance range and angle error overstate visual mismatch: the body-attached generated axe clearly swings overhead (frames 2–6), chops down (7–8), and recovers (10–13).

### Identity / frame-to-frame consistency (`sprite_face.face_metrics` / `body_metrics`, source-head aligned 80×80 x4 window)

See the main table in the Verdict; per-sequence full records in `evaluation.per_frame_anim_g1x` and `evaluation.frozen_canonical_g1x` (`face_src_corr` −0.076 walk / −0.126 attack, `face_src_mad_pct` 34.6 / 38.0; frozen `face_src_corr` 0.084 / −0.145, MAD 35.1 / 39.9; detail temporal std 4.91 / 5.32 % vs frozen 5.22 / 3.41 %). Generated source fidelity is near zero by design (the whole figure is newly invented detail, matching PR #17's finding).

### Pixel-art style + palette verification (all 24 frames)

| metric | walk dir0 mean (min–max) | attack dir0 mean (min–max) | source / PR #18 reference |
|---|---:|---:|---:|
| uniform 4×4 / 2×2 aligned blocks | 1.00 / 1.00 | 1.00 / 1.00 | source 1.00 / 1.00; PR #18 g 1.00 / 1.00 |
| flat pair frac | 0.855 (0.848–0.858) | 0.850 (0.833–0.865) | source 0.859; PR #18 g 0.854 |
| blurred band 0.5–12 | 0.026 (0.023–0.030) | 0.027 (0.022–0.031) | source 0.038; PR #18 g 0.034 |
| hard step ≥24 | 0.053 (0.047–0.062) | 0.059 (0.042–0.083) | source 0.069; PR #18 g 0.056 |
| soft share of non-zero steps | 0.176 | 0.181 | source 0.269; PR #18 g 0.233 |
| unique indexed colours | 23.2 (21–28) | 29.4 (25–34) | source 103.3; PR #18 g 26.5 (24–31) |
| opaque canvas fraction | 0.317 | 0.110 | — |

**Palette / SetRange (all 24 frames):** 198,688 opaque x4 px; membership 0 / transparent 0 / shadow 0 / SetRange changed-outside 0 / missed 0. By range expected px: metal 55,008; main_cloth 33,504; skin 4,384; leather 94,032; hair 11,760; minor_cloth 0; armor 0 (semantic heuristic uses 5 ranges + fixed). Clipping: walk 0 x4 px all frames; attack 0 except f09 = 192 x4 px (12 logical px) at the right edge. Generated hi figure bbox heights: walk 755–821 px (canonical 820); attack 589–849 px (canonical 634).

## 3. Visual judgement (review sheets in `pack/review/sprite-pilot-1/anim-gen/`)

- **`strip_{walk,attack}_dir0_x4.png`** — all frames at x4 asset view, rows = source runtime | per-frame FLUX 3 + `g_1x_mode` | frozen canonical `g_1x_mode`. Walk: per-frame row shows a coherent small pixel warrior with subtle foot/arm/axe shifts; the source row has much bigger forward-stride leg motion and a chunkier, wider body. Attack: per-frame row clearly reproduces the sequence — ready stance f00, wind-up/overhead f01–f06, crouched downward chop/follow-through f07–f09, recovery f10–f13 — while the frozen row repeats one pose. The generated figure is visibly slimmer/smaller than the source and its size changes between attack frames (f01/f05 shrink, f02–f04/f11 grow); f09's axe tip clips the right edge.
- **`strip_{walk,attack}_dir0_1x.png` / `_1p5x.png`** — delivery zooms in native pixels: the per-frame output reads as crisp chunky pixel art (same flat clusters/hard edges as the frozen `g_1x_mode` row; no painterly mush), and the attacker is recognizably the same bearded dark-haired iron-armoured warrior throughout the swing. At 1x the generated figure is noticeably smaller/thinner than the source sprite; walk motion is barely perceptible at delivery size, attack motion is clear.
- **`face_strip_{walk,attack}_dir0.png`** — source-head-aligned 80×80 x4 crops (×2 nearest) for every frame: source | per-frame | frozen. The frozen face crop is identical every frame except placement offset; the per-frame crops show head/face/beard pixels moving and changing (turn/lean with the swing; brightness/hair/beard blocks vary frame to frame). This is the direct visual evidence of identity drift, and the reason the attack face metrics drop below frozen.
- **`anim_walk_dir0.png`/`.gif`, `anim_attack_dir0.png`/`.gif`** — 1x-delivery triptych animations (source | per-frame | frozen; ×3 nearest for viewing), 10 and 14 frames. The attack reads as a real overhead swing followed by crouch and recovery; the walk is a subtle shuffle rather than the source's stride; the frozen row is static (root motion only).
- **`recolour`/SetRange:** no new recolour sheet; the standard palette/SetRange verification (all 7 ranges, `verify_frame` on every frame) is exact — see metrics above. Per-frame assets use PR #18's block-map contract (block ids derived from modal runtime palette indices).

## 4. Verdict & cheapest mitigation

| question | answer |
|---|---|
| does the silhouette/centroid follow source motion? | **Attack: yes broadly** (angle range 165.7° vs 177.7°, bbox traj corr 0.73–0.89, IoU vs source body 0.459 vs frozen 0.347). **Walk: weakly** (centroid error < 1 logical px; bbox bottom follows placement; top/left/right weak; stride not visually convincing). |
| does the attack swing read? | **Yes** — overhead wind-up, downward chop, crouch/follow-through, recovery are visible in the per-frame row and animation. The source's detached weapon afterimage/fragments are not reproduced; generated axe stays closer to the body (distance range 0.076 vs 0.364). |
| one identity through the cycle? | **No, drifting.** Walk face/body flicker on par/worse than frozen (body MAD 6.72 % vs 3.87 %); attack clearly worse (face corr 0.098 vs frozen 0.172, face MAD 13.71 % vs 7.33 %, face SSIM 0.368 vs 0.618, body MAD 9.71 % vs 6.52 %). General character identity (bearded dark-haired iron-armoured fighter with crescent axe) is recognizable; fine face/beard/armour pixels and figure scale change per frame. |
| style/grid/palette? | **Pass exactly.** Same `g_1x_mode` pixel-art structure as PR #18; 0 palette/SetRange violations over 24 frames. |
| ship as-is? | **No.** Good motion draft + accepted style, but identity drift, ~18 % attack figure-scale flicker, thinner silhouette, and 12 logical px clip on attack f09. |

**Cheapest mitigation (in order, worth trying):**
1. **Deterministic per-frame scale/position normalisation (free, no API calls).** The largest mechanical defect is not face drift but the generated figure's variable scale (attack hi bbox height 589–849 px → area rel std 12.8 % vs source 3.8 %). Before `g_1x_mode`, normalise each frame's generated figure body height (or head size from the semantic skin+hair/head block, or match the head-centroid to the source head centroid) to the canonical PR #17 scale / source frame body bbox, then place. This also improves the source-head-aligned face crop alignment and should recover a good part of the face/SSIM gap at zero generation cost. Worth doing first; re-run is ~8 s CPU on cached hi-res.
2. **Anchor the head identity.** Lock the head/face region to the canonical generated head (or canonical `g_1x_mode` head crop) scaled/translated to each frame's generated head location, pasted or blended over the per-frame body, preserving any axe crossing in front (PR #16's canonical-face mitigation, but at 1× logical resolution the head is only a few logical px so seam risk is lower). This should make the face pixel-identical across the cycle while keeping per-frame body/axe motion. Worth a 3–4 frame A/B on attack f02/f05/f08/f12 before a full generation run; if it passes, apply to the cached 24 frames deterministically (no new generations needed for the existing frames).
3. **Prompt/reference tweak (lower priority).** Use a body-only source frame reference (strip the detached weapon/slash fragments and shadow) so the model is not confused by floating weapon pixels; possibly pass a fixed seed if OpenRouter exposes one (currently not). Do not spend more API calls on prompt tweaks alone before (1) and (2): non-deterministic FLUX 3 call-to-call variation will keep redrawing cheeks/beard/armour.

## 5. Cost & scale

- **This arm:** final 24 frames = **811.3 s generation (mean 33.81 s, 17.76–84.84 s), $0.984** at $0.041/image; plus 3 smoke tests (3 × $0.041 = $0.123) → 27 API images, **$1.107**, ~14 min generation wall (script total 816 s including ~8 s CPU). Downscale + metrics + all sheets on cached hi-res: **~8 s**.
- **Per character, per-frame animation estimate:** 9 dirs × (10 + 14) = 216 images → **$8.86**, ~2.0 h generation at the observed 33.8 s mean (latency varies 18–85 s; PR #17's earlier 20.7 s mean would be ~74.5 min). 200 creatures = 43,200 images ≈ $1,770 and ~250 h generation at observed latency. Every character/direction still needs a human identity/motion review gate; the unresolved drift means a canonical-anchor/rig+face-lock pipeline is likely cheaper than regenerating until identity holds.

## Caveats

- Pilot scope: `human_fighter_axe`, walk + attack_slash A1, **dir0 only** (10 + 14 frames), one character, no other dirs/attacks, no beetle, no in-engine replay. `g_1x_mode` is applied unchanged from PR #18; generated body+head is disclosed invented generative detail under `fidelity.md` and is not source-faithful (source face fidelity corr ≈ 0 / MAD 35–38 %).
- Per-frame generation is non-deterministic (OpenRouter images response exposes no seed; seed not passed). Prompts reference the PR #17 canonical hi-res + runtime source frame + portrait; per-frame outputs vary in figure scale/pose even with the same canvas (attack hi bbox height 589–849 px).
- Face/body numbers use the existing `sprite_face.py` metric aligned by the **source** head-centroid crop and source head mask; generated heads do not align perfectly with source head centroids, so absolute face-corr values are low for both per-frame and frozen arms. The comparison per-frame vs frozen on the same geometry is the meaningful part; PR #17 recorded numbers are for `a_lanczos` on dirs 0/2/4/8 and are shown for context only.
- Axe-tip / swing metrics use the furthest opaque pixel from the silhouette centroid; the source weapon layer is a separate sparse layer with detached fragments far from the body, so source tip distance/angle is noisy and the generated attached axe cannot match source fragment positions exactly.
- All review sheets are committed PNG/GIF under `pack/review/`; generated hi-res, source refs and per-frame assets stay in `~/hd-exp`, not git. Smoke-test images are in scratch `anim-gen/test/` and excluded from final metrics.

## Reproduce

```sh
# API key mode 600, never printed: ~/.config/openrouter/api_key
~/hd-exp/venv/bin/python pipeline/sprite_gen_anim.py \
    --root ~/hd-exp/sprite-pilot \
    --out ~/hd-exp/sprite-pilot/anim-gen-metrics.json \
    --review-dir ~/hd-exp/sprite-pilot/anim-gen/sheets \
    --pack-review-dir pack/review/sprite-pilot-1/anim-gen
cp ~/hd-exp/sprite-pilot/anim-gen-metrics.json pipeline/experiments/sprite-anim-gen-metrics.json
# full run = 24 FLUX 3 calls (~14 min, $0.98) + ~8 s CPU; cached hi-res in
# ~/hd-exp/sprite-pilot/anim-gen/hi/ and gen-log.json are reused with --no-gen (~8 s CPU only);
# --force regenerates; --actions/--dirs select subsets (pose wording is hand-written for dir0;
# other dirs fall back to PR #17 POSE_TEXT + frame number).
```
