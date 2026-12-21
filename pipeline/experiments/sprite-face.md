# HD-pack sprite pilot follow-up — face consistency across animation frames

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-face-consistency` · **Script (repo):** `pipeline/sprite_face.py`
**Metrics:** `~/hd-exp/sprite-pilot/face-metrics.json` (repo copy `pipeline/experiments/sprite-face-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/face/` — `face_contact_baseline.png` (4 dirs: walk S/W, attack S/W; source | frame | sequence per frame) and `face_contact_mitigations.png` (walk S, attack S; source, sequence base, canonical, canonical blend, head nearest, head lanczos, temporal median, Gaussian σ=2, detail median, ensemble). Scratch copies in `~/hd-exp/sprite-pilot/face/sheets/`.
**Inputs (scratch, not committed):** `human_fighter_axe` s28b source composites + x4 masters `~/hd-exp/sprite-pilot/seqvsframe/{frames,masters}/human_fighter_axe/{walk,attack}/dir0..8/` (walk 10 f × 9 dirs, attack_slash 14 f × 9 dirs = 216 frames, both `frame` and `sequence` arms), s28a `.idx` + manifest in `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`; SeedVR2 recipe variants at `~/hd-exp/sprite-pilot/face/recipe_variants/{seed42,steps2,model3b}/masters/`.

## Verdict

- **Observation confirmed and quantified.** Both x4 arms redraw the face per frame: **56.6 % (walk) / 56.5 % (attack)** of head pixels differ from the source nearest-x4 face by >32/255 in the frame-by-frame arm, and **68.4 % / 73.1 %** in the sequence arm (`face_src_bigdiff32_pct`). The change from the canonical frame is **1.23× / 1.03×** the change the source actually makes in the frame arm and **1.08× / 0.98×** in the sequence arm, but correlates with the real source change at only **0.53 / 0.75** (frame) and **0.30 / 0.68** (sequence) — most of the frame-to-frame face change is invented, not pose. Face correlation across all frame pairs falls from source **0.685 / 0.504** to **0.626 / 0.461** (frame) and **0.612 / 0.496** (sequence); attack frame pairs with correlation <0.3 rise from 10.6 % to **15.5 %** (frame). Contact strip: eyes, mouth, brow and outline are redrawn every frame; in `walk dir4` several frames lose or redraw the eye entirely.
- **Sequence mode smooths the body but does not hold the face.** Body-region consecutive MAD: source 16.22 % walk / 13.84 % attack, frame 18.73 / 17.03, sequence **12.20 / 14.38**. Yet sequence face fidelity to the source face is visibly worse than frame-by-frame (correlation **0.739 / 0.833** vs **0.842 / 0.852**; MAD **15.31 / 15.72 %** vs **11.89 / 11.80 %**). On fast attack frames the video latent also adds coloured smearing/ghosting around the head and shoulder (see attack dir0 frames 2–6 in the baseline sheet) — sequence mode is not a face/temporal lock.
- **Head-separate upscaling fixes it cheaply and preserves identity.** Compositing the head region from a deterministic **lanczos-x4** source upscale onto the sequence body gives: face correlation **0.773 / 0.545**, MAD **12.19 / 21.97 %**, correlation to the frame's own source face **0.921 / 0.926**, MAD **7.02 / 7.27 %**, real-pose tracking `face_canon_delta_corr` **0.737 / 0.883** with delta ratio 0.86 / 0.95 (not >1), and high-pass detail flicker **3.11 / 3.66 %** (0.49 / 0.54× source; −45–49 %). Plain **nearest-x4** head is exact source (fidelity 1.0, metrics identical to source) but blocky at 1.5×+ zoom. Neither invents facial features.
- **Canonical-face paste and temporal filters are consistency tricks with a real fidelity cost.** Hard canonical paste reaches correlation 0.994 / 0.975 and 0.4 / 1.5 % MAD, but source fidelity collapses on the turning attack (**corr 0.455, MAD 26.2 %** vs 0.833 / 15.7 % base) because one pose is stamped on every frame; temporal median similarly smears turns (attack fidelity 0.667 / 19.2 %). The **detail-stabilised temporal median** keeps per-frame pose and cuts detail flicker most (−78 % / −73 %), but still inherits sequence low-frequency smear.
- **Recipe tuning is not the fix.** A different seed (42) and 2 sampler steps are statistically flat vs the baseline (correlation 0.602–0.623 / 0.492–0.503); the 3B model is slightly worse on attack (corr 0.462, MAD 28.05 %, fidelity 0.808 / 17.00 %). The empty/partial ensemble average improves over both arms but requires running both passes (loses the 9.2× throughput).
- **Recommendation:** keep the lower-detail target; add a **deterministic head-separate x4 source composite (lanczos-x4 preferred; nearest-x4 if exact source pixels are required) before the palette stage** as a mandatory humanoid sprite post-stage. Face identity is fixable; the remaining raw-arm face is not ship quality. Canonical-face anchor is only acceptable per-animation where head orientation is static (e.g. walk) — do not use it on turning attack; if independent head composite is forbidden, use the detail-stabilised temporal median as the fallback, not plain median/Gaussian.

## 1. Measurement

- **Head mask at 1× (union canvas):** hair indices 76–87 occur only on the head (top hair + beard) and fix the head bbox in every frame/direction — a raised hand during attack cannot pull it off the head. Inside hair bbox +1 px, the head core is hair (76–87), skin (40–51) and the fixed face ramp (indices ≥ 88; the actual yellow face is the 12-level fixed ramp 224–231, not the skin range), opaque only; body material ranges 4–75 are excluded. Core area **44–148 px** (mean 92.4 walk / 93.4 attack); evaluation region = 1 px dilation (mean 127 walk / 133 attack px at 1×; range 69–189). A skin+hair mask alone would have measured only the green hair/beard and missed the face.
- **Alignment & crop:** each frame aligned by its source head-core centroid to **x4 (quarter-1×-px)** precision into an **80×80 x4** (20×20 1×) crop; evaluation mask = head region ∩ opaque, over-black RGB, applied identically to source nearest-x4 and both arms. Alignment is translation-only (no rotation) so the source face itself changes with head turn: source all-pairs face correlation is **0.685 walk / 0.504 attack** — absolute numbers are judged against this source floor and against fidelity to the source face.
- **Canonical frame per direction:** the frame with the most non-hair face pixels in the head (cleanest unobstructed face read); recorded in the metrics JSON (`canon_frame`). Examples: walk dir0 → frame 8, dir4 → 6, dir6 → 0; attack dir0 → 3, dir4 → 9.
- **Metrics (per direction, action averages of 9 dirs in the JSON):**
  - `face_corr_allpairs` / `face_mad_allpairs_pct`: mean luma Pearson correlation and mean abs RGB difference over all frame pairs (identity spread across the cycle).
  - `face_src_corr` / `face_src_mad_pct` / `face_src_bigdiff32_pct`: per-frame face vs that frame's source nearest-x4 face (does the face still look like the original?).
  - `face_canon_delta_corr` / `face_canon_delta_mad_ratio`: correlation and magnitude of the arm's frame→canonical change vs the source's own frame→canonical change (invented change vs real pose).
  - `face_detail_temporal_std_pct`: temporal std of x4 high-pass luma (σ=2 x4 px) over the cycle (invented micro-detail flicker), and its ratio to source.
  - `body_mad_consec_pct`: anchor-aligned body-only (opaque, non-shadow, head excluded) consecutive MAD control.

### Baseline (action means over 9 dirs; walk / attack)

| arm | face corr all-pairs | face MAD all-pairs % | face vs source >32/255 % | canon Δ corr (real pose) | canon Δ ratio | src fidelity corr | src fidelity MAD % | detail flicker % | body consec MAD % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| source nearest-x4 | 0.685 / 0.504 | 14.09 / 23.35 | 0.0 / 0.0 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.00 / 0.00 | 6.36 / 6.71 | 16.22 / 13.84 |
| frame-by-frame x4 | 0.626 / 0.461 | 16.88 / 25.63 | 56.6 / 56.5 | 0.529 / 0.749 | 1.231 / 1.027 | 0.842 / 0.852 | 11.89 / 11.80 | 7.09 / 7.36 | 18.73 / 17.03 |
| sequence x4 | 0.612 / 0.496 | 17.35 / 26.07 | 68.4 / 73.1 | 0.304 / 0.683 | 1.078 / 0.981 | 0.739 / 0.833 | 15.31 / 15.72 | 6.07 / 5.57 | 12.20 / 14.38 |

Per-direction values are in `face-metrics.json` (`baseline.<arm>.by_sequence`). The sequence arm is worse than frame-by-frame on face fidelity in **every walk direction** (e.g. walk dir3 src fidelity 0.650 vs 0.823; dir5 0.654 vs 0.833) and adds the latent colour smear; its body is smoother (body MAD below source). The face is where the invented-detail consistency problem lives.

## 2. Mitigations (all on sequence arm unless noted; action means walk / attack)

| mitigation | face corr all-pairs | face MAD all-pairs % | canon Δ corr / ratio | src fidelity corr | src fidelity MAD % | detail flicker % (ratio) |
|---|---:|---:|---:|---:|---:|---:|
| **(a) canonical** hard paste (cleanest frame, frame-arm x4 face) | 0.994 / 0.975 | 0.41 / 1.49 | 0.000 / 0.000 | 0.676 / 0.455 | 16.28 / 26.19 | 0.69 / 1.06 (0.11 / 0.16) |
| (a) canonical blend 65 % | 0.948 / 0.900 | 6.34 / 10.10 | 0.304 / 0.683 · 0.377 / 0.343 | 0.755 / 0.655 | 14.04 / 20.17 | 2.39 / 2.40 |
| **(b) head nearest-x4** composite | 0.685 / 0.504 | 14.09 / 23.35 | 1.000 / 1.000 · 1.000 / 1.000 | 1.000 / 1.000 | 0.00 / 0.00 | 6.36 / 6.72 (1.00) |
| **(b) head lanczos-x4** composite | **0.773 / 0.545** | **12.19 / 21.97** | **0.737 / 0.883 · 0.859 / 0.950** | **0.921 / 0.926** | **7.02 / 7.27** | **3.11 / 3.66 (0.49 / 0.54)** |
| **(c) temporal median** (all frames) | 1.000 / 1.000 | 0.00 / 0.00 | 0.000 / 0.000 | 0.770 / 0.667 | 13.96 / 19.23 | 0.65 / 1.00 (0.10 / 0.15) |
| (c) temporal Gaussian σ=1.0 | 0.864 / 0.731 | 9.15 / 16.13 | 0.270 / 0.642 · 0.544 / 0.560 | 0.792 / 0.821 | 13.94 / 15.61 | 2.85 / 2.99 (0.45 / 0.44) |
| (c) temporal Gaussian σ=2.0 | 0.962 / 0.873 | 4.49 / 10.10 | 0.180 / 0.530 · 0.270 / 0.325 | 0.794 / 0.776 | 13.90 / 17.13 | 1.62 / 2.03 (0.26 / 0.30) |
| (c) temporal detail-stabilised median | 0.831 / 0.614 | 11.53 / 21.34 | 0.336 / 0.717 · 0.648 / 0.792 | 0.796 / 0.852 | 13.76 / 14.92 | **1.40 / 1.83 (0.22 / 0.27)** |
| (d) sequence+frame ensemble average | 0.703 / 0.526 | 14.45 / 23.27 | 0.517 / 0.788 · 0.960 / 0.909 | 0.853 / 0.886 | 11.80 / 11.81 | 5.12 / 5.12 (0.81 / 0.76) |
| (c) recipe seed 42 (7B, 1 step) | 0.602 / 0.492 | 17.85 / 26.04 | 0.285 / 0.678 · 1.100 / 0.986 | 0.729 / 0.831 | 15.63 / 15.75 | 6.27 / 5.62 |
| (c) recipe 2 sampler steps (7B) | 0.623 / 0.503 | 17.36 / 26.04 | 0.311 / 0.683 · 1.042 / 0.954 | 0.744 / 0.832 | 15.40 / 15.81 | 5.66 / 5.39 |
| (c) recipe 3B INT8 model, same seed | 0.610 / 0.462 | 17.34 / 28.05 | 0.357 / 0.653 · 1.130 / 1.049 | 0.760 / 0.808 | 14.77 / 17.00 | 5.95 / 5.90 |

Frame-arm counterparts: `frame_canonical_replace` agrees (corr 0.991 / 0.973, attack fidelity 0.457 / 25.8 %); `frame_head_nearest` is identical to source; `frame_head_lanczos` matches the sequence values above to 3 decimals (head replacement is independent of body arm); `frame_temporal_median` gives 0.796 / 0.665 fidelity corr and 12.39 / 18.49 % MAD.

### (a) Canonical-face anchor — perfect consistency, but breaks on turns

Picking the cleanest face frame and stamping it on every frame kills face variation by construction (all-pairs corr 0.994 / 0.975; MAD 0.4 / 1.5 %). **Identity judgement:** on walk (head barely changes orientation) it still resembles the original (source fidelity 0.676 / 16.3 % vs base 0.739 / 15.3 %), but on the turning attack the pasted face is the wrong pose for half the frames — fidelity falls to **0.455 / 26.2 %** vs the 0.833 / 15.7 % baseline, and the contact sheet shows a fixed face sliding over a moving head. The 65 % blend keeps almost all of the consistency gain (0.948 / 0.900) and recovers some fidelity (0.655 / 20.2 % attack) but is still worse than the unmodified sequence face. Not a general fix; only defensible per-animation where the head keeps one orientation (walk).

### (b) Head treated separately — identity preserved, no invented features

- **nearest-x4 head:** metrics equal the source floor exactly; the face literally is the original (fidelity 1.0, 0 % deviation), so the upscaled face cannot invent anything. Cost: hard 4×4 logical-pixel blocks show against the smooth body at 1.5×/2× zoom (already a known matte/shadow-class issue).
- **lanczos-x4 head:** deterministic smooth upscale of the same source head. Consistency is as good as/better than source (corr 0.773 / 0.545; MAD 12.19 / 21.97 %), real pose changes are tracked strongly (canon Δ corr 0.737 / 0.883; ratio 0.86 / 0.95 — it does not over-change), fidelity to the source face is high (corr 0.921 / 0.926; MAD 7.02 / 7.27 %) and temporal high-pass detail flicker is roughly **halved** (3.11 / 3.66 % vs 6.36 / 6.71 % source). The contact sheet shows a clean, steady face that matches the source frame's orientation and blends with the smoothed body; no eyes/mouth are invented; slight softening of palette edges is the only visible change. **Best identity-preserving mitigation.**

### (c) Temporal filters and recipe variants — smear turns; recipe not the driver

- **Head-aligned temporal median** gives exact consistency (all frames share the median crop) but smears where the head turns: attack fidelity 0.667 / 19.2 % (worse than the sequence base 0.833 / 15.7 %), and the sheet shows a blurred averaged face. Walk fidelity is roughly at the sequence baseline (0.770 / 13.96 %).
- **Cyclic Gaussian** is the knob between smear and consistency: σ=1 keeps motion better (fidelity 0.792 / 0.821, attack MAD 15.61 %) with consistency 0.864 / 0.731 and detail flicker 0.45×; σ=2 trades fidelity on attack (0.776 / 17.13 %) for consistency 0.962 / 0.873.
- **Detail-stabilised median** keeps each frame's low-frequency pose and colour from the sequence master and replaces only the high-pass detail with its head-aligned temporal median. It gives the strongest micro-detail flicker cut (**0.22 / 0.27×** source; detail std 1.40 / 1.83 %, vs 6.07 / 5.57 sequence), keeps real-pose tracking close to baseline (canon Δ corr 0.336 / 0.717), and preserves attack fidelity (0.852 / 14.92 % — near the frame baseline). It does not remove the sequence low-frequency colour smear, visible in the attack sheet.
- **Recipe variants:** seed 42 and 2 steps are within noise of the default sequence arm; 3B is no better on attack and slightly worse on all-pairs face MAD. Runtime: seed42 51.8 s, steps2 82.4 s, 3B 48.3 s for the 18 human sequences (same order as the baseline 7B 1-step sequence run). Seed/step/model is not what drives the face instability; do not chase it.

### (d) Ensemble average

Averaging the independent sequence and frame-by-frame x4 outputs in the head region (50/50) beats both arms on consistency (0.703 / 0.526), fidelity (0.853 / 0.886, MAD 11.80 / 11.81 %) and detail flicker (5.12 / 5.12 %; 0.81 / 0.76× source), and visually reduces the frame arm's expression churn, but it still invents per-frame features and costs both passes (9.2× throughput advantage gone). Useful only if the frame arm is already produced for another reason.

## 3. Recommendation

1. **Keep the lower sprite detail target; add a head-separate stage for humanoids.** The face is not unfixable and does not require a different rendering target. For the humanoid pass, composite the **head region** from a deterministic source upscale onto the sequence-mode x4 body master:
   - default **lanczos-x4 head** — smooth, consistent with the "cleaner/smoother original at 1.5× zoom" target, exact source identity/tracking, no invented facial features, ~halves detail flicker, zero extra inference; or
   - **nearest-x4 head** if exact source pixel blocks/membership are wanted (blocky at zoom >1.5×).
   Run this **before the palette-indexed stage** so index block membership and `SetRange` stay exact (the nearest head is trivially exact; the lanczos head must still be indexed nearest-within-source-block as in part 4).
2. **Do not ship the raw sequence/frame face.** If a single-model-output policy precludes head compositing, use the **detail-stabilised temporal median** on the sequence head as a cheap post-pass (keeps pose, cuts detail flicker 73–78 %); optionally canonical-face paste only on cycles with static head orientation (walk) and never on the turning attack.
3. **Revisit sequence mode for attack heroes.** Sequence mode lowers body flicker but worsens face fidelity and adds a visible coloured latent smear on fast attack frames (attack dir0 frames 2–6). After the head composite, review the body smear at 1×/1.5×; consider frame-by-frame for the attack hero directions or keep the sequence arm for throughput once the smear is judged at zoom.
4. **No recipe chase.** Seed/step/3B variants did not improve face consistency; keep the established 7B 1-step sequence recipe.

## Caveats

- Only `human_fighter_axe` (`walk`, `attack_slash` A1, 9 dirs, 216 frames); beetle, attack variants A3/A5 and mirrored facings not tested.
- Humanoid frames are the raw false-colour key palette; the eyes/mouth visibility and face ramp colours will change under runtime palettes, though inventing/flicker metrics are palette-relative and the head composite is independent of palette.
- Alignment is centroid translation only; head rotation/turn makes part of the source face variation genuine pose, so absolute all-pairs correlation is not an identity-purity score — compare against the source floor and per-frame fidelity.
- Canonical frame selection is the heuristic "most visible non-hair face pixels"; per-direction picks are in `face-metrics.json`.
- Visual judgement is from the committed contact strips (`pack/review/sprite-pilot-1/face/`), not an in-engine replay; blend/lanczos head looks softer at x4 but should be judged at the 1×/1.5× delivery zoom next.
- Recipe variants were run once on the 18 human sequences (no repeats); timing from the same warm M5 Max server as the pilot.

## Reproduce

- Main script (all baseline + mitigation metrics, review sheets, JSON):
  ```sh
  ~/hd-exp/venv/bin/python pipeline/sprite_face.py \
      --root ~/hd-exp/sprite-pilot \
      --out ~/hd-exp/sprite-pilot/face-metrics.json \
      --review-dir ~/hd-exp/sprite-pilot/face/sheets
  ```
- Recipe variants were produced with the stock `pipeline/seedvr2/run_sequence.py` workflow (`workflow_sequence`, 7B/3B INT8, seed 42 / 2 steps / 3B as listed) and assembled into `~/hd-exp/sprite-pilot/face/recipe_variants/<variant>/masters/<action>/dir<d>/frame_NNN.png`; the script picks them up from `--recipe-dir` (default `ROOT/face/recipe_variants`).
- Scratch work directory for this arm: `~/hd-exp/work/s32a/` (`run_variants.py` + exploratory scripts; not part of the deliverable).
- Review sheets committed: `pack/review/sprite-pilot-1/face/face_contact_baseline.png`, `face_contact_mitigations.png`. No game-derived images under `pipeline/`.
