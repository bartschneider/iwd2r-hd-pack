# HD-pack sprite pilot — animation mitigation: deterministic scale normalisation + canonical-head anchor

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-anim-mitigation` (off PR #19 `sprite/pilot-whole-figure-animation` 59c4a5c) · **Script (repo):** `pipeline/sprite_anim_mitigation.py`
**Metrics:** `~/hd-exp/sprite-pilot/anim-mitigation-metrics.json` (repo copy `pipeline/experiments/sprite-anim-mitigation-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/anim-mitigation/` — `strip_{walk,attack}_dir0_{x4,1x,1p5x}.png`, `face_strip_{walk,attack}_dir0.png`, `head_zoom_{walk,attack}_dir0.png`, `walk_strength_ab_{x4,1x}.png`, `anim_{walk,attack}_dir0.png` (APNG) / `.gif`. Scratch copies + per-frame assets in `~/hd-exp/sprite-pilot/anim-mitigation/{sheets,assets}/`, walk A/B images in `~/hd-exp/sprite-pilot/anim-mitigation/walk-test/`.
**Inputs (scratch, NOT regenerated for the main arm):** the 24 PR #19 hi-res frames `~/hd-exp/sprite-pilot/anim-gen/hi/{walk,attack}_dir0_f*.png` and the PR #17 canonical whole-figure hi-res `~/hd-exp/sprite-pilot/gen-head-flux3/hi/{walk,attack}_dir0.png`, source 1× frames `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`, runtime `hmf_l` `[30,27,66,84,23,30,0]`.

## Verdict

- **Both mechanical defects from PR #19 are fixed deterministically at zero generation cost for the 24 cached frames.** Per-frame source-aspect area-box scale normalisation kills the figure-scale flicker (**generated silhouette area rel std 2.86 % walk / 5.38 % attack vs source 2.98 % / 3.79 %; PR #19 was 4.7 % / 12.8 %**) and removes canvas clipping (**0 x4 px clipped vs PR #19 attack 192 x4 px = 12 logical px on f09**). The canonical-head anchor stops face identity drift: **face corr all-pairs 0.7425 walk / 0.6821 attack** (PR #19 0.2844 / 0.0976; frozen g_1x 0.2647 / 0.1723), **face MAD all-pairs 4.01 % / 6.73 %** (PR #19 11.66 % / 13.71 %; frozen 11.40 % / 7.33 %), **face corr consecutive 0.7955 / 0.6936** (PR #19 0.2999 / 0.1547; frozen 0.3144 / 0.2987).
- **Motion/silhouette also improves:** attack silhouette IoU vs source body **0.6087** (PR #19 0.4589, frozen 0.3466), walk **0.5691** (PR #19 0.5039, frozen 0.5052); attack centroid error vs source body **2.30 mean / 4.25 max** logical px (PR #19 5.51 / 9.90); attack axe-tip angle range **164.9° vs source 177.7°** (PR #19 165.7°), axe-tip distance trajectory corr **0.9124** (PR #19 0.693), bbox trajectory corr 0.75–0.97. The generated figures also become source-chunky instead of 26–35 % thinner: walk area 674 vs source 728 logical px (−7 % vs PR #19 −35 %), attack 695 vs 748 (−7 % vs −26 %).
- **Style/palette still exact:** uniform 4×4 = 1.00 and 2×2 = 1.00 on all 24 frames, flat pairs 0.865 walk / 0.867 attack, blurred band 0.022 / 0.025, hard steps 0.050 / 0.056, 23.7 / 30.2 indexed colours; over 24 frames / **263,456 opaque x4 px: 0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 missed**.
- **Walk-strength A/B (8 generations, $0.328 / 358 s):** a stronger stocky/stride prompt helps modestly — silhouette IoU vs source body on 4 test frames **0.5856 vs PR #19 0.5541 (+3.1 pts)**, full non-shadow +2.6 pts, hi-res aspect 0.664 vs 0.609 and lower-body spread 29.0 vs 25.8 logical px (source ~29); a body-only weapon-free pose reference adds almost nothing beyond the prompt (IoU 0.5750, fill 0.506). So the residual walk weakness is mainly FLUX 3 pose adherence / low-res reference capacity, not detached-weapon confusion; deterministic widening already recovers most of the thickness, full stride motion still needs rigging / stronger pose control.
- **Remaining honest gaps:** attack **face SSIM 0.268 is still below frozen 0.618** (the source-head-mask crop includes shoulders/body which vary per frame), attack **body MAD consec 10.64 %** is worse than PR #19 9.71 % / frozen 6.52 % (bigger per-frame generated body changes more pixels), walk stride is still subtle, the locked head is the accepted **canonical generated** head (invented detail, source face fidelity remains low: face_src_corr 0.203 walk / 0.021 attack, MAD 34–36 %), the 12×12 logical head stamp is visually blocky at x4 zoom (seam risk at delivery size looks low in the 1×/1.5× sheets), and the source's detached axe afterimage fragments still are not reproduced.
- **Honest verdict:** **still not shippable as final game sprites, but this turns the PR #19 motion draft into a credible, release-shaped candidate for attack and a clearly better walk baseline.** Identity and scale are now locked deterministically; the remaining blockers are creative/motion quality (weak walk stride, attack body flicker, blocky canonical head seam at x4, single facing/cycle scope, no in-engine replay), not mechanical drift. Keep the scale normalisation + canonical-head anchor as a mandatory post-process stage.

## 1. What was tested

### 1.1 Deterministic scale normalisation — source-aspect area box (chosen)

For every cached per-frame hi-res painting `hi_path`:

1. Measure foreground: `segment_figure` → `figure_info` → bbox `W×H`, hi-res foreground area `A_hi`, fill fraction `fill = A_hi / (W·H)`; source body-layer bbox `B_w × B_h` and source body silhouette area `A_src` (logical 1× px) on frame `t`.
2. Target logical box = source body bbox scaled by `k = sqrt(A_src / (fill · B_w · B_h))` about its bottom-centre, i.e. the box whose area × generated fill equals the source silhouette area. The box keeps the source body bbox aspect, is capped to the sprite canvas (`h ≤ bbox bottom y`, `w ≤ canvas W`, widening/growing the other dimension to preserve the area target when one dimension is capped), keeps bottom at the source body bbox bottom, and horizontally centres on the source body bbox centre with minimal clamp inside the canvas.
3. Pool the original hi-res figure directly into that target logical box with PR #18 `g_1x_mode` (palette-first hi-res semantic block quantise → modal runtime palette colour per 1× logical pixel with hard >50 % coverage) → NEAREST ×4.

Alternatives evaluated on the same 24 cached frames (`variants` in the metrics JSON):

| variant | what it does |
|---|---|
| `canonical_fixed_g1x` | PR #19 reproduction: PR #17 canonical hi→x4 scale, same placement, no head anchor |
| `per_frame_height_match_g1x` | per-frame uniform scale so generated figure bbox height equals source frame body bbox height (keeps uniform aspect; tested because brief suggested height/width match) |
| `scale_norm_g1x` | chosen source-aspect area-box normalisation, no head anchor |
| `scale_norm_head_gen_g1x` | scale normalisation + canonical-head anchor aligned to the generated head centroid |
| `scale_norm_head_src_g1x` | **final**: scale normalisation + canonical-head anchor aligned to per-frame source head-core centroid (PR #14 alignment) |

Why not height/width box match alone: matching generated bbox height/width to the source bbox preserves the slim generated shape; matching silhouette area with source bbox aspect is what kills the flicker and restores chunkiness. Per-frame height match made area rel std worse (7.9 % walk / 20.4 % attack) and still clipped 32 x4 px attack; canonical fixed had 12.8 % attack rel std and 192 x4 px clip.

### 1.2 Canonical-head anchor (PR #14-style, at 1× logical resolution)

- Extract the canonical PR #17 whole-figure → `g_1x_mode` cell head: the connected component of skin (indices 40–51) + hair (76–87) + derived (≥88) touching the top of the canonical cell (walk canonical frame 7: 8×8 logical, 45 px; attack canonical frame 10: 8×7 logical, 45 px).
- Upscale that logical-pixel stamp NEAREST ×1.5 to a fixed **12×12 logical head stamp** (101 / 112 pasted px walk / attack; pixel pattern identical every frame, only integer translation varies).
- Detect the generated frame's head in hi-res: face seed = largest skin-block connected component in the upper half of the figure; head mask = foreground connected region of skin + warm-dark hair/beard colours touching the seed, clipped to a window around the face bbox so clothing/axe handle cannot leak into the body. Erase the generated head in the normalised logical cell where the local hi-res block has > 2 % generated-head coverage (`HEAD_ERASE_COV = 0.02`), so no double head remains.
- Paste the 12×12 canonical stamp over the erased area, aligned by stamp centroid to the **per-frame source head-core centroid** (`Seq.infos[t]['centroid']`, the PR #14 canonical-head alignment), keeping bottom/centre placement otherwise untouched.
- **Weapon pixels preserved in front:** source weapon-layer mask `sh.weapon_mask_1x(seq, t)` is checked per logical pixel and protected from both erase and paste. On these 24 dir0 frames the source weapon layer never overlapped the head erase/paste footprint (`weapon_protected_logical_px = 0` everywhere), so the rule was enforced but never triggered; generated raised axe/arms outside the footprint are untouched.
- Resulting indices remain runtime `hmf_l` palette indices; block map = `human_block_ids(modal index)`, palette/SetRange contract re-verified on every frame (0 violations).
- Alignment choice: under the scale normalisation the generated head sits roughly 5–13 logical px above the source head centroid (generated figure top is stretched to fill the source area box). Aligning the stamp to the generated head centroid (`scale_norm_head_gen_g1x`) keeps the head attached where FLUX drew it but does not improve the PR #19 source-aligned face metrics (walk 0.449 / 8.84 %, attack 0.033 / 14.45 %). Aligning to the source head centroid (`scale_norm_head_src_g1x`) matches the PR #14 method and puts the locked face at the animation's real head position; both are reported in the metrics.

### 1.3 Walk-strength A/B (8 generations, 4 walk frames × 2 variants)

On walk dir0 frames 0, 1, 4, 5 (stride extremes) generate two alternatives (FLUX 3 via OpenRouter, same canonical + portrait refs; new outputs only, PR #19 originals untouched; scratch `anim-mitigation/walk-test/`):

- **A `A_prompt`** — same 3 references as PR #19 (canonical figure, runtime full-sprite frame ref, portrait) + a stronger prompt suffix: very stocky/broad shoulders/thick limbs/big head, fill frame width, exaggerated wide separated-leg stride, visibly different leg/arm pose each frame.
- **B `B_bodyonly_ref`** — same stronger prompt but the second reference is the source frame's **body layer only**, weapon layer and shadow removed (`src_bodyonly_walk_dir0_f*.png`), to quantify whether weapon/slash clutter was confusing the walk pose.
- All 8 generated at 672×880, cost **$0.328** (8 × $0.041), 357.84 s total (mean 44.73 s/frame, 20.85–70.15 s); prompts/refs/cost logged in `anim-mitigation-metrics.json → walk_strength_ab.generation.gen_log`.

## 2. Metrics

### 2.1 Identity / frame-to-frame consistency (`sprite_face.face_metrics` / `body_metrics`, source-head aligned 80×80 x4 window — same geometry as PR #19)

| action | arm | face corr all-pairs | face MAD all-pairs % | face bigdiff >32 % | face SSIM all-pairs | face corr consec | face MAD consec % | body MAD consec % | body corr consec |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| walk | PR #19 per-frame | 0.2844 | 11.66 | 46.99 | 0.4024 | 0.2999 | 11.50 | 6.72 | 0.558 |
| walk | frozen canonical `g_1x_mode` | 0.2647 | 11.40 | 43.31 | 0.4177 | 0.3144 | 10.67 | 3.87 | 0.735 |
| walk | per-frame height match | 0.5419 | 8.71 | 35.36 | 0.4185 | 0.6041 | 8.09 | 7.64 | 0.529 |
| walk | scale-norm only | 0.4472 | 9.31 | 37.99 | 0.3252 | 0.4859 | 8.86 | 6.11 | 0.659 |
| walk | scale-norm + head anchor (gen-aligned) | 0.4489 | 8.84 | 35.29 | 0.3364 | 0.5032 | 8.18 | 6.16 | 0.641 |
| walk | **scale-norm + canonical-head anchor (final)** | **0.7425** | **4.01** | **18.51** | **0.4879** | **0.7955** | **3.36** | **6.19** | 0.652 |
| attack | PR #19 per-frame | 0.0976 | 13.71 | 52.01 | 0.3683 | 0.1547 | 12.38 | 9.71 | 0.348 |
| attack | frozen canonical `g_1x_mode` | 0.1723 | 7.33 | 27.84 | 0.6178 | 0.2987 | 5.62 | 6.52 | 0.419 |
| attack | per-frame height match | 0.1287 | 15.10 | 54.96 | 0.2929 | 0.2197 | 13.66 | 9.68 | 0.332 |
| attack | scale-norm only | 0.0111 | 14.02 | 57.68 | 0.1258 | 0.0844 | 13.25 | 10.63 | 0.215 |
| attack | scale-norm + head anchor (gen-aligned) | 0.0326 | 14.45 | 57.30 | 0.1216 | 0.0854 | 13.72 | 10.61 | 0.209 |
| attack | **scale-norm + canonical-head anchor (final)** | **0.6821** | **6.73** | **25.22** | 0.2678 | **0.6936** | **6.56** | 10.64 | 0.206 |

Final source fidelity: `face_src_corr` 0.203 walk / 0.021 attack, `face_src_mad_pct` 34.30 / 36.17; `face_detail_temporal_std_pct` 3.22 / 4.84. The final head is the accepted canonical generated head (invented detail, disclosed) — source fidelity stays low by design, same as PR #17–19.

### 2.2 Motion (per-frame final `g_1x` vs source sprite; source body layer and full non-shadow silhouette)

| metric | walk PR #19 | walk frozen | walk scale-norm | **walk final** | attack PR #19 | attack frozen | attack scale-norm | **attack final** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| silhouette IoU vs source body mean | 0.504 | 0.505 | 0.5602 | **0.5691** | 0.459 | 0.347 | 0.5898 | **0.6087** |
| silhouette IoU vs source body min | 0.447 | 0.443 | 0.528 | **0.540** | 0.218 | 0.222 | 0.505 | **0.5353** |
| silhouette IoU vs source full non-shadow mean (min) | 0.479 (0.280) | 0.492 (0.422) | 0.5303 (0.475) | **0.5392 (0.479)** | 0.351 | 0.280 (0.155) | 0.5164 (0.412) | **0.5329 (0.419)** |
| centroid error vs source body mean / max (logical px) | 0.96 / 1.45 | 1.91 / 2.48 | 2.62 / 3.25 | 1.99 / 2.56 | 5.51 / 9.90 | 7.29 / 9.47 | 3.24 / 6.14 | **2.30 / 4.25** |
| bbox trajectory corr vs source body (x0, y0, x1, y1) | −0.36, −0.06, 0.11, 0.81 | 0.51, −0.30, −0.15, 1.00 | None, None, None, 0.58 | None, 0.40, None, 0.58 | 0.77, 0.73, 0.89, 0.80 | — | 0.75, 0.98, 0.85, 0.74 | 0.75, 0.97, 0.85, 0.74 |
| bbox MAE vs source body (x0, y0, x1, y1 logical px) | 2.40, 2.10, 3.90, 0.20 | 0.90, 1.70, 5.40, 0.00 | 1.2, 2.1, 1.5, 0.3 | 1.2, 1.4, 1.5, 0.3 | 4.36, 4.79, 3.86, 1.71 | — | 2.79, 6.93, 1.71, 2.07 | 2.79, 4.57, 1.71, 2.07 |
| generated silhouette area mean (logical px) | 470.5 | 487.0 | 704.6 | 673.7 | 550.9 | 482.0 | 749.4 | 694.9 |
| source body area mean | 728.2 | 728.2 | 728.2 | 728.2 | 747.7 | 747.7 | 747.7 | 747.7 |
| **generated silhouette area rel std** | 4.7 % | 0 % | 2.49 % | **2.86 %** | 12.8 % | 0 % | 3.27 % | **5.38 %** |
| source body area rel std | 3.0 % | 3.0 % | 2.98 % | **2.98 %** | 3.8 % | 3.8 % | 3.79 % | **3.79 %** |
| consecutive silhouette IoU generated / source | 0.686 / 0.784 | 0.824 | 0.832 | **0.814** | 0.490 / 0.728 | 0.619 | 0.590 | **0.569** |
| axe-tip angle range generated / source (circular) | 23.8° / 32.0° | 0.0° | 60.7° | 63.3° / 32.0° | 165.7° / 177.7° | 0° | 170.9° | **164.9° / 177.7°** |
| axe-tip distance range norm canvas height gen / source | 0.058 / 0.176 | 0 | 0.057 | 0.056 / 0.176 | 0.076 / 0.364 | 0 | 0.121 | **0.133 / 0.364** |
| axe-tip angle traj corr / mean abs angle err | 0.085 / 14.0° | — | 0.162 / 22.0° | 0.013 / 32.4° | 0.329 / 96.4° | — | 0.082 / 105.0° | −0.081 / 77.7° |
| axe-tip distance traj corr / mean abs dist err norm | 0.404 / 0.059 | — | 0.401 / 0.058 | 0.539 / 0.055 | 0.693 / 0.171 | — | 0.864 / 0.117 | **0.912 / 0.120** |
| clipping x4 px total / max frame | 0 / 0 | 0 | 0 | **0 / 0** | 192 / 192 | — | 0 | **0 / 0** |

Per-frame boxes/scales and head anchor counts are in `variants.scale_norm_head_src_g1x.frames[<seq>]` (`scale_norm`, `head_anchor`). Final walk boxes are all 33×42–45 logical (canvas 33×45) at (0,0), `k` 1.04–1.16; attack boxes 28–42 × 41–63 logical on the 52×96 canvas, `k` 1.07–1.32 (larger where FLUX drew a compact/large-axe figure, e.g. f05 28×63, f11 42×52). Attack `bbox y0` corr rises 0.73→0.97 but MAE y0 4.57 because the area box is taller than the source body bbox (PR #19 metric compares bbox extents to body layer).

### 2.3 Pixel-art style + palette verification (all 24 frames of the final variant)

| metric | walk dir0 mean (min–max) | attack dir0 mean (min–max) | source / PR #18 reference |
|---|---:|---:|---|
| uniform 4×4 / 2×2 aligned blocks | 1.00 / 1.00 | 1.00 / 1.00 | source 1.00 / 1.00; PR #18 g 1.00 / 1.00 |
| flat pair frac | 0.865 (0.859–0.870) | 0.867 (0.851–0.881) | source 0.859; PR #18 g 0.854 |
| blurred band 0.5–12 | 0.022 (0.020–0.025) | 0.025 (0.019–0.034) | source 0.038; PR #18 g 0.034 |
| hard step ≥24 | 0.050 (0.046–0.057) | 0.056 (0.043–0.074) | source 0.069; PR #18 g 0.056 |
| soft share of non-zero steps | 0.167 | 0.190 | source 0.269; PR #18 g 0.233 |
| unique indexed colours | 23.7 (21–26) | 30.2 (27–33) | source 103.3; PR #18 g 26.5 (24–31) |
| opaque canvas fraction | 0.454 | 0.139 | — |

**Palette / SetRange (final variant, all 24 frames):** 263,456 opaque x4 px; membership 0 / transparent 0 / shadow 0 / SetRange changed-outside 0 / missed 0. By range expected px: metal 62,336; main_cloth 41,168; skin 7,072; leather 115,024; hair 37,856; minor_cloth 0; armor 0. All 5 evaluated variants separately have 0 palette/SetRange violations (canonical_fixed 24 frames/198,688 px; height_match 221,088; scale_norm 280,608; head_gen 286,288; final 263,456).

### 2.4 Walk-strength A/B (4 walk frames, same scale normalisation, no head anchor)

| variant | hi figure aspect W/H | hi fill frac | silhouette area 1× | IoU vs source body | IoU vs source full | lower-body spread 1× (source ≈29) |
|---|---:|---:|---:|---:|---:|---:|
| PR #19 original (frames 0,1,4,5) | 0.6091 | 0.4832 | 703.3 | 0.5541 | 0.5293 | 25.8 |
| A stronger stocky/stride prompt (same refs) | 0.6638 | 0.5016 | 732.3 | **0.5856** | 0.5550 | **29.0** |
| B body-only weapon-free pose ref + stronger prompt | 0.6573 | 0.5056 | 726.8 | 0.5750 | **0.5546** | 28.8 |

Per-frame means and individual frames: `walk_strength_ab` in the metrics JSON; visual: `walk_strength_ab_x4.png` / `_1x.png`. Both alternatives are visibly wider/stockier than PR #19; A is best on body IoU and full silhouette; B adds nothing beyond the prompt (slightly lower body IoU, higher hi fill). Lesson: the walk weakness is mostly the model's weak pose adherence at this tiny reference resolution / prompt, not weapon fragments; a stronger prompt is a cheap +3 pt IoU gain and can be rolled into any future walk regeneration, but it does not produce the source's full forward stride — that still needs pose/rig conditioning.

## 3. Visual judgement (review sheets in `pack/review/sprite-pilot-1/anim-mitigation/`)

- **`strip_{walk,attack}_dir0_x4.png`** — rows: source x4 runtime | PR #19 per-frame | scale-norm | scale-norm + canonical-head anchor (final) | frozen canonical. Final row reads as the same figure at consistent scale in every frame; no f09 clip; walk figure is now chunky/wide like the source instead of a thin upright figure; attack keeps the full wind-up → chop → crouch → recovery arc. The head is the same edge-to-edge shape every frame (dark brown hair + tan face block).
- **`strip_{walk,attack}_dir0_1x.png` / `_1p5x.png`** — delivery zoom: final sprites read as crisp chunky pixel art with exact palette; at 1×/1.5× the locked head reads as the same bearded dark-haired fighter across the cycle; the 12×12 head stamp is visibly blocky at x4 asset zoom but acceptable at delivery size. Source head is larger/taller (head core 9×17 logical on these dir0 poses) than the 12×12 generated stamp; the metric crop still includes some generated shoulders, which is why attack face SSIM is lower and MAD not near zero.
- **`face_strip_{walk,attack}_dir0.png`** — source-head-aligned 80×80 x4 crops (×2 nearest): source | PR #19 | scale-norm | final | frozen. The final row repeats the same face/head pixel pattern at the source head position every frame; PR #19 row shows the drifting redrawn faces.
- **`head_zoom_{walk,attack}_dir0.png`** — logical 1× pixels around the per-frame source head centroid (×8 nearest): scale-norm vs final. Directly shows the generated dark-hair/beard head being replaced by the fixed canonical stamp (and the generated head moved up relative to the source centroid).
- **`anim_{walk,attack}_dir0.png` / `.gif`** — 1×-delivery animations (source | PR #19 | scale-norm | final | frozen; ×3 nearest), 10 and 14 frames. Attack reads as a real overhead swing with stable identity and stable size; walk is chunky but still a subtle shuffle rather than the source stride; frozen row is static.
- **`walk_strength_ab_{x4,1x}.png`** — 4-frame walk A/B: source | PR #19 | A stronger prompt | B body-only pose ref; both A/B wider and slightly more stride-spread than PR #19, neither matches the source's full forward stride.

## 4. Verdict & what remains

| question | answer |
|---|---|
| does the silhouette/centroid follow source motion? | **Attack yes** (IoU vs source body 0.609 vs PR #19 0.459; centroid err 2.30 px vs 5.51; bbox traj corr 0.75–0.97; axe angle range 164.9° vs source 177.7°). **Walk better but still weak** (IoU 0.569 vs 0.504; area −7 % instead of −35 %; stride motion still shallow). |
| does the attack swing read? | **Yes** — overhead wind-up, chop, crouch/follow-through and recovery remain; axe stays closer to the body than source detached fragments (distance range 0.133 vs 0.364) but distance trajectory corr rises to 0.912. |
| one identity through the cycle? | **Yes for the locked head** (canonical stamp pixels identical every frame; face corr 0.743/0.682 all-pairs, 0.796/0.694 consec; MAD 4.01/6.73 %) — attack now beats frozen/PR #19 on corr & MAD; face SSIM 0.268 attack remains below frozen 0.618 because the source-mask crop includes varying generated shoulders/body around the smaller stamp. Body still changes per frame (body MAD 6.19 walk / 10.64 attack). |
| style/grid/palette? | **Pass exactly.** Uniform 4×4/2×2 = 1.00, 23.7/30.2 indexed colours, 0 palette/SetRange violations over 24 frames / 263,456 x4 px. |
| figure scale flicker? | **Killed.** Area rel std 2.86 % walk / 5.38 % attack vs source 2.98 / 3.79 % (was 4.7 / 12.8 %); zero clipping (was 192 x4 px f09). |
| walk-strength fix? | **Prompt helps ~+3 IoU pts, body-only ref no extra; not solved.** Residual is model pose adherence; deterministic widening + stronger prompt is the cheap ceiling; rig/pose control needed for true stride. |
| ship as-is? | **No, not as final game sprites.** Mechanical drift/clipping/scale are solved and attack is a credible release-shaped motion draft; remaining blockers: weak walk stride, attack body flicker (MAD 10.6 %), blocky 12×12 head stamp seam at x4, disclosed invented canonical head not source-faithful, dir0 single cycle, no in-engine replay. |

**Cheapest next steps (in order):** (1) adopt `scale_norm_head_src_g1x` as the deterministic post-process stage for all whole-figure animation arms; (2) try a slightly larger/taller head stamp or canonical head upscaled from the canonical hi-res crop to close the source head-mask SSIM gap while keeping pixel identity; (3) for walk, regenerate with the A prompt + consider body-only refs and/or pose-rig transfer; (4) add light head-anchored temporal stabilisation or per-frame body smoothing if attack body MAD 10.6 % is too high; (5) only then extend to all dirs/attacks and run an in-engine replay + human review gate.

## 5. Cost & scale

- **Main mitigation arm:** **0 new generations / $0 API** — reuses the 24 cached PR #19 hi-res frames + 2 canonical PR #17 hi-res figures. All 5 variants + metrics: **21.8 s** CPU (no review); full run with all review sheets: **51.8 s** CPU. Per-character, per dir0 cycle (24 frames) CPU post-process is ~seconds; it scales linearly with frame count and needs no GPU/API.
- **Walk strength A/B:** 8 FLUX 3 images = **$0.328** ($0.041/image), **357.84 s** generation (mean 44.7 s, 20.9–70.2 s). Including main arm (0 calls) total this arm: 8 images / $0.328 / ~6 min generation + <1 min CPU.
- For context, PR #19's 24 frames cost $0.984 / 811 s; the mitigation is ~25 % of the generation cost of a 24-frame cycle but removes the two defects that blocked shipping.

## Caveats

- Pilot scope: `human_fighter_axe`, walk + attack_slash A1, **dir0 only** (10 + 14 frames), one character, no other dirs/attacks, no beetle, no in-engine replay. Main arm uses the same cached PR #19 hi-res frames (no regeneration); only the walk A/B used 8 new generations on 4 walk frames.
- The canonical-head anchor is the accepted PR #17 canonical generated head (invented detail, disclosed under `fidelity.md`), not source-faithful; source face fidelity remains low (face_src_corr 0.203/0.021, MAD 34–36 %). The 12×12 logical head stamp is a 1.5× NEAREST upscale of the 8×8/8×7 canonical `g_1x` head; choice of stamp size (tested 8×8 … 12×14 in scratch) trades face-mask coverage vs blockiness; 12×12 chosen as fixed uniform 1.5×.
- Source-head-aligned face metrics include generated body pixels around the smaller generated head stamp (source head core is 9×17 logical on these dir0 poses); attack face SSIM 0.268 vs frozen 0.618 reflects that geometry, while face pixels of the stamp itself are identical across frames by construction (see `head_zoom_*` sheets).
- Generated head alignment (`scale_norm_head_gen_g1x`) was evaluated and does not improve the source-aligned face metrics because the generated head sits 5–13 logical px above the source head centroid after scale normalisation; source-head-centroid alignment (`scale_norm_head_src_g1x`) is the chosen PR #14-style method.
- Weapon-in-front protection uses the source weapon-layer mask and did not trigger on any of these 24 dir0 frames (0 protected px); generated raised axe/arms outside the head footprint are untouched. Higher dirs/attacks with the axe crossing the face need visual re-check.
- Walk A/B was only 4 frames × 2 variants (8 images); it tests prompt and body-only reference directionally, not a full walk regeneration. All walk A/B comparisons are on 4 frames, not the full 10-frame cycle.
- Axe-tip / swing metrics use the furthest opaque pixel from the silhouette centroid; source detached weapon-layer fragments make source tip distance/angle noisy (mean abs angle err remains high 77.7° attack, angle traj corr −0.081; distance traj corr 0.912). Body silhouette IoU/area are the more meaningful motion geometry measures.

## Reproduce

```sh
# main mitigation arm on cached PR #19 hi-res (0 API calls, ~52 s CPU incl. sheets)
~/hd-exp/venv/bin/python pipeline/sprite_anim_mitigation.py \
    --root ~/hd-exp/sprite-pilot \
    --out ~/hd-exp/sprite-pilot/anim-mitigation-metrics.json \
    --review-dir ~/hd-exp/sprite-pilot/anim-mitigation/sheets \
    --pack-review-dir pack/review/sprite-pilot-1/anim-mitigation
cp ~/hd-exp/sprite-pilot/anim-mitigation-metrics.json pipeline/experiments/sprite-anim-mitigation-metrics.json
# optional walk-strength A/B (8 FLUX 3 calls, ~6 min, $0.328): scratch helper
#   ~/hd-exp/sprite-pilot/anim-mitigation/walk_test_gen.py -> walk-test/hi + gen-log.json
# then re-run the main script (it auto-detects ROOT/anim-mitigation/walk-test)
```
