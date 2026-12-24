# HD-pack sprite — Blender replacement v2 for `human_fighter_axe` (0x6100, engine-correct **CHMB1 + WQLAX**): readable head, brightened armour, direct ×4 render/quantise

**Date:** 2026-12-24 · **Issue:** thierbig/iwd2r-hd-pack#6 (PR #33 review follow-up) · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/blender-replacement-v2` (off upstream/main `977826b` = PR #33 merged) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Scripts (repo):** `pipeline/blender/sprite_blender_3d_v4.py` (rig/model/render: slim CHMB1 proportions, readable head, brightened ramps, 25-frame READY key, `--traj`) · `pipeline/sprite_blender_replacement_v2.py` (CHMB1 calibration, direct-×4 downscale recipes, per-×4-pixel `hmf_l` quantise + palette/SetRange verification, asset writer, CHMB1+WQLAX coverage, metrics, review sheets) · `pipeline/experiments/sprite-anim-study-trajectory-chmb1.json` (CHMB1+WQLAX attack/walk weapon/body trajectory for the airborne-axe keys)
**Metrics (repo):** `pipeline/experiments/sprite-blender-replacement-v2-metrics.json` (scratch: `~/hd-exp/sprite-blender-v2-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/blender-replacement-v2/` — 55 PNGs (11 MB): `strip_{walk,attack,ready}_dir{0,2,4,8}_{1x,1p5x,x4}.png`, `strip_{walk,attack,ready}_dir{1,3,5,6,7}_x4.png`, `{walk,attack,ready}_replacement_v2_all_dirs_x4.png`, `head_compare.png`; rows **source `hmf_l` | #32 baseline EPX ×4 | v4 direct-×4 render**
**Scratch output (product, not git):** `~/hd-exp/sprite-blender-v2/human_fighter_axe/` — `bifs/<BIF>/<RESOURCE>/{manifest.json,palette.pal,<sequence>/cycleCC_dirDD/frame_NN.idx}`, `replacement.json`, `coverage.json` (882 replaced frame slots, 882 frames: 441 rendered composite body frames + 441 blanked weapon-layer frames; 19.0 MB `.idx` bytes)
**Renders (scratch):** `~/hd-exp/sprite-blender-v2/{renders,renders_body,renders_shadow,render_meta.json,render_meta_passA.json,alignment.json,alignment_metrics.json,pose_offsets.json,pose_offsets_fit.json,trajectory_chmb1.json}` (441 EEVEE + 441 shadow + 441 body-only renders, 512² RGBA, Blender 5.3.1); scratch doc `~/hd-exp/sprite-blender-v2.md`

## Verdict

- **Pairing corrected to the engine-correct 0x6100 pair: CHMB1 body + WQLAX weapon.** Engine source `CGameAnimationTypeCharacter` constructor maps `0x6100 FIGHTER_MALE_HUMAN` → `m_resRef="CHMB"` + `m_heightCode="WQL"`; `CDMB1` is the dwarf/gnome male fighter body (`0x6102`/`0x6104`) and pairs with `WQS` (`WQSAX*`). PR #33's pilot sample paired the dwarf `CDMB1` body with the human `WQLAXG1/A1` weapon (the mismatch it documented). This arm replaces the CHMB1 resources: walk `CHMB1G11 + WQLAXG1` (10 f × 9), attack `CHMB1A1 + WQLAXA1` (14 f × 9), ready `CHMB1G1 + WQLAXG1` (25 f × 9; **CHMB1G1 has 25 frame slots/dir** driven by a 6-drawing breathing LUT — WQLAXG1 ready is also 25, so the body/weapon frame counts match exactly and PR #33's WQL/WQS axis caveat is gone for this pair). **882 baseline frame slots replaced** (441 composite body frames + 441 blanked weapon frames).
- **Proportions moved from the squat CDMB1 dwarf to the tall, slim CHMB1 human male.** CHMB1 source body-layer height is **57.2–61.0 src px** per direction (mean 58.3–61.0 by dir; composite bbox up to 64.8 px) vs CDMB1's ~40.5 px. The v4 rig slims horizontally (`MODEL_SX=0.57`, `MODEL_SY=0.52`), tightens head height (×0.78 about neck), shrinks the pauldron stacks (×0.78/0.86/0.70), scales the axe to 0.68, and scales lateral arm abduction/leg spread in the old pose tables (×0.40/×0.55) so the arms stay close to the torso. Per-direction alignment is refitted on the CHMB1 body layer (scale 0.636–0.696, render px/src px 2.35–2.57, body-only IoU 0.515–0.617).
- **Head and brightness fixed relative to v3.** The head is rebuilt for the source look: a proud tan face patch (forehead to nose line), larger dark eye sockets + dark eyebrows, brow shadow, nose wedge, cheeks, dark swept-back hair cap/crest, smaller jaw/chin beard + moustache/tuft (leaves the cheeks/face visible), dark ears/sideburns. Torso/hips move from steel plate to the source's dark cloth tunic + brown leather fauld/straps; bright steel stays on pauldrons, bracers, gorget, knee cops and boots. Steel/leather/skin/hair ramps were lifted to the CHMB1 baseline `hmf_l` block brightness (`steel` 170/176/184, `steel_dark` 110/116/126, `steel_light` 222/226/232, `leather` 152/110/78, `skin` 222/184/146, `hair` 84/68/56; dark cloth 14–28). Block mean luminance now matches: **metal/steel 96.6–98.3** vs source metal+armor weighted ~101–105, **main_cloth 25.6–25.9** vs source 24.8–25.9, **leather 62.9–64.3** vs 56.3–67.7, **hair 61.2–64.7** vs 66.5–75.3, **skin 126.7–133.3** vs source 101.7–126.2 (a little bright); overall mean luminance **73.2 / 73.5 / 73.1** vs source 66.2 / 78.4 / 67.9 and #32 baseline 66.4 / 78.2 / 68.1, luminance std **39.3 / 41.4 / 40.5** vs source 40.5 / 48.9 / 42.4 and baseline 40.5 / 49.0 / 42.5. The figure no longer collapses into one dark shape at 1.5× — face, steel and leather read.
- **Rendered at ×4 directly.** The 512² render crop is resampled straight to the ×4 sprite cell (`W*4 × H*4` source px) and quantised per ×4 pixel to the runtime `hmf_l` blocks (no 1× logical grid, no NEAREST ×4). Three recipes tested (`x4_box` area, `x4_lanczos`, `x4_lanczos_sharp`); **`x4_box` kept** (highest combined silhouette + head + brightness score 1.91734 vs 1.91606 / 1.91175; differences are small — box has the best walk/ready silhouette and brightness match, LANCZOS is 0.0012 better on walk IoU). Palette/SetRange contract **exact: 0 violations per ×4 pixel** over all 882 frames (6,285,090 primary ×4 px, 7,555,061 opaque ×4 px, 19,001,216 bytes; palette copied byte-identical; 0 file round-trip differences). Anchor preserved; frame boxes outward-aligned to 4-px source-cell boundaries (439 expanded, 2 unchanged; max 272×424 ×4 px).
- **Honest evaluation vs the #32 baseline — the baseline is still the better look for this character and should stay the default for now.** #32 EPX ×4 is source-faithful by construction: silhouette IoU vs source **0.973 / 0.965 / 0.971** (walk/attack/ready), area ratio 0.977, head skin+hair IoU **0.964 / 0.947 / 0.961**, brightness mean/std matching source within 0.2. This v4 render is a different drawn character approximation: silhouette IoU **0.605 / 0.469 / 0.519**, area **+23%** (still heavier), head skin+hair IoU **0.254 / 0.143 / 0.238**, head **skin IoU 0.045 / 0.063 / 0.053** (up from PR #33's 0.005–0.006 — a 7–10× improvement, with tan face pixels now present at 586 / 602 / 585 ×4 px vs source 1,042 / 1,370 / 1,001; but still ~40–60% of the source's skin pixels), hair IoU 0.185 / 0.114 / 0.172. The walk strip is the strongest (peak IoU 0.757, source dots); attack is the weak spot (0.469; the 2D lunge poses are still approximated by one upright rig, and the source's bare-arm slash is not matched). Palette is exact and the ×4 detail survives, but the baseline wins silhouette, pose fidelity, skin area and colour identity. **Verdict: keep the #32 baseline for `human_fighter_axe` for now; v4 v2 is the improved experimental arm (readable face + bright armour + direct ×4) to iterate from before any replacement.**
- **Coverage (CHMB1 + WQLAX, axe loadout weaponCode 4):** 16 engine sequences (nseq 1–15, 17); **18 BAMs / 324 cycles / 8,172 frame slots** active (14 body `CHMB1*` BAMs 198 cycles / 5,184 slots; 4 weapon `WQLAX*` 126 cycles / 2,988 slots); full 23+11 BAM family = 558 cycles / 12,672 slots (recomputed from baseline manifests = `inventory.json`). Covered by v4: `walk` (CHMB1G11+WQLAXG1, 10 f), `attack_slash` (CHMB1A1+WQLAXA1, 14 f), `ready` (CHMB1G1+WQLAXG1 block 1, 25 f; also `shoot`/`emerge`/`hide` share those cycles) — **6 of 16 axe-loadout sequences, 3 of 15 motion clips, 441 of 5,184 active body frame slots (8.5%)**.

## 1. Corrected pairing and CHMB1 source measurements

| item | value |
|---|---|
| animation ID claim | `0x6100 FIGHTER_MALE_HUMAN` (sample was human, body resources were dwarf CDMB1) |
| engine-correct pair for 0x6100 | **CHMB1 body + WQLAX weapon** (`m_resRef="CHMB"`, `m_heightCode="WQL"` in `CGameAnimationTypeCharacter` constructor) |
| CDMB1 pair (for reference) | CDMB1 + WQS (`0x6102`/`0x6104` dwarf/gnome; WQSAXG1 ready 12 f vs CHMB1G1/WQLAXG1 25 f) |
| CHMB1 body height (source body layer, per dir) | 57.21–60.96 src px mean (min dir1, max dir8); composite bbox height walk 57.5–64.8 px |
| CDMB1 body height (PR #33) | ~40.55 src px mean — CHMB1 is ~1.45× taller |
| covered resources | body `CHMB1G11`, `CHMB1A1`, `CHMB1G1`; weapon `WQLAXG1`, `WQLAXA1`; palette copied byte-identical from baseline |
| ready keying | 25 frame slots → 25 renders/dir over the 6 breathing keys: key index sequence `0,0,1,1,2,2,3,3,4,4,5,5,5,5,5,4,4,3,3,2,2,1,1,0,0` applied to `READY_BREATH[0..5]` (duplicate slots draw identical poses like the source's duplicated frame entries) |
| weapon scaling / trajectory | axe world length ×0.68 to CHMB1 weapon bbox; airborne attack axe keyed from the new `sprite-anim-study-trajectory-chmb1.json` (decoded CHMB1A1 + WQLAXA1 weapon centroids/axes) |

**Rig changes (`pipeline/blender/sprite_blender_3d_v4.py`):** `MODEL_SX=0.57`, `MODEL_SY=0.52` (X/Y applied to all body parts + armature rest bones; Z/height unchanged 1.80), head Z ×0.78 about z=1.40 (head height fraction 0.249), shoulder part stacks ×0.78/0.86/0.70 about the shoulder joint, pauldrons/chest/fauld/straps recoloured to the CHMB1 look, bare-skin upper arms (sleeve shortened) and bare thighs (`skin_shadow`), axe scale 0.68, shadow pool reduced (0.32/0.24/0.22 radii vs 0.58/0.44/0.40), outline thickness 0.008 world, pose arm abduction ×0.40 / leg spread ×0.55. v4 model: 5,837 body verts (+5,837 outline) + 660 axe verts, 20-bone rig unchanged, 18 materials + outline/shadow.

Per-direction alignment on CHMB1 body silhouettes (`~/hd-exp/sprite-blender-v2/alignment.json`, metrics `alignment.per_direction`): source body height 58.33/57.21/57.88/58.42/58.96/59.38/60.21/60.83/60.96 px (dirs 0–8), fitted render px/src px 2.4738/2.5691/2.5347/2.4158/2.3492/2.4113/2.5457/2.5613/2.5546, bodies IoU 0.577/0.580/0.572/0.544/0.516/0.515/0.530/0.574/0.617. Per-frame root offsets from CHMB1 body centroids (441 frames, mean |dx| 1.22 px, |dy| 2.43 px, max 5.92/6.93 px).

## 2. Head, materials and brightness pass

**Head geometry (v4):** tan face plate (0.285×0.230, skin) over the 12-point faceted skull; brow ridge `skin_shadow`; enlarged dark `eye` sockets (0.094×0.052 at z≈1.572) + `hair_dark` brow strips; cheek bone wedges; nose wedge prism; ears; swept-back `hair` cap with raised crest + `hair_light` strands + temple/sideburn wedges; smaller dark `hair_dark` beard arc covering only the jaw/chin (z 1.25–1.455) + `hair` ridge strips + moustache bars + chin tuft; nose/scarf/neck unchanged. The head is no longer a hair/beard capsule: tan face patch, dark eyes/brows, dark hair and beard read at 1×/1.5×/×4 (`head_compare.png`).

**Material ramps vs source `hmf_l` block brightness (mean luminance per block, chosen `x4_box`):**

| block | walk src / v4 | attack src / v4 | ready src / v4 | note |
|---|---:|---:|---:|---|
| metal (steel; src metal+armor) | 64.1 (+112.2 armor) / **96.8** | 93.0 (+119.4) / **98.3** | 65.4 (+111.8) / **96.6** | steel covers more area than the source's small steel accents: 33–35% vs src metal+armor 9–10% |
| main_cloth (dark tunic) | 24.8 / **25.9** | 25.5 / **25.6** | 25.9 / **25.9** | matched |
| leather | 56.3 / **64.3** | 67.7 / **62.9** | 63.5 / **63.2** | matched / slightly bright walk |
| skin | 101.7 / **126.7** | 126.2 / **132.6** | 106.0 / **133.3** | ~15–25 lum too bright; semantic skin share 7.4–8.2% vs source 17.5–20.0% (source is barer-armed) |
| hair | 67.0 / **64.1** | 75.3 / **61.2** | 66.5 / **64.7** | matched (heuristic counts dark non-metal pixels in the top 20% head zone as hair, so v4 hair px 1,680–1,799 ×4 vs src 576–592) |
| minor_cloth / armor | src 7–8% / 6–7% | 8% / 6% | 7% / 7% | v4 0% (heuristic maps steel to metal and dark cloth to main_cloth) |

Overall brightness/contrast (runtime `hmf_l` RGB, opaque non-shadow pixels): luminance mean/std — walk source 66.2/40.5, baseline 66.4/40.5, v4 **73.2/39.3**; attack source 78.4/48.9, baseline 78.2/49.0, v4 **73.5/41.4**; ready source 67.9/42.4, baseline 68.1/42.5, v4 **73.1/40.5**. RGB mean: walk source (80.4,62.2,49.6), v4 (82.4,70.5,62.5) — the v4 figure is slightly brighter/cooler because of the steel share; no dark-mass collapse.

## 3. Direct ×4 render and quantise

`pipeline/sprite_blender_replacement_v2.py` crops the 512² RGBA render at the fitted per-direction anchor/scale, resamples the crop directly to `W*4 × H*4` with a real filter (premultiplied alpha), maps the resized RGB to `g3.semantic_blocks`, quantises each ×4 pixel to the nearest runtime `hmf_l` entry within its block (CIE Lab KD-tree, `RestrictedRuntimeQuantizer`), writes shadow as index 1 and transparent as 0. No 1× logical map and no NEAREST ×4 step.

**Recipe comparison (mean over 9 dirs × frames; x4 resolution; score = Σ silhouette IoU + 0.5·head skin+hair IoU + 0.25·head skin IoU − 0.002·|lum−src|):**

| recipe | walk IoU / head sh / lum | attack IoU / head sh / lum | ready IoU / head sh / lum | score | picked |
|---|---|---|---:|---:|---|
| **`x4_box`** (area/box) | **0.6053 / 0.2538 / 73.15** | 0.4693 / 0.1429 / 73.52 | **0.5191 / 0.2382 / 73.10** | **1.91734** | ✓ |
| `x4_lanczos` | 0.6065 / 0.2532 / 73.63 | 0.4694 / 0.1428 / 73.96 | 0.5187 / 0.2370 / 73.45 | 1.91606 | |
| `x4_lanczos_sharp` (unsharp σ1.0, 0.55) | 0.6050 / 0.2518 / 74.26 | 0.4685 / 0.1440 / 74.62 | 0.5172 / 0.2360 / 74.11 | 1.91175 | |

**Assets + verification (chosen `x4_box`, all 882 frames in 5 resources):**

| check | result |
|---|---:|
| frames checked (441 rendered body composites + 441 blank weapon frames) | 882 |
| primary ×4 px / opaque ×4 px | 6,285,090 / 7,555,061 |
| ×4 bytes checked / file round-trip diffs | 19,001,216 / **0** |
| palette membership violations | **0** |
| transparent violations / shadow violations | **0 / 0** |
| SetRange changed-outside / missed (7 ranges emulated per ×4 pixel) | **0 / 0** |
| by range expected px: metal 2,178,610 · main_cloth 1,196,165 · skin 482,570 · leather 1,753,402 · hair 674,343 · minor_cloth/armor 0 | |
| geometry | 439 frames expanded, 2 unchanged; max ×4 frame 272×424; anchor preserved (`center_x_x4=-left`, `center_y_x4=-top`; frame box = union(baseline ×4 rect, rendered ×4 bbox, outward-aligned to 4-px source-cell boundaries)) |
| baseline #32 palette contract (CHMB1G11/A1/G1 + WQLAXG1/A1 manifests) | 3,177 frames, 0 palette membership violations, 0 new colours, source-index-in-4×4 0, shadow/transparent index ok |

Palette files in every replacement resource are byte-identical to baseline (`palette_sha256` matches). The replacement is an overlay manifest listing only the replaced cycles; LUTs, frame counts, cycle/dir numbering, source hashes and palette bytes are unchanged from baseline.

## 4. Evaluation vs source and #32 baseline (same source frames)

| metric | walk | attack_slash | ready |
|---|---:|---:|---:|
| rendered frames (9 dirs × f) | 90 (10) | 126 (14) | 225 (25) |
| v4 silhouette IoU mean / min / max | 0.605 / 0.439 / 0.757 | 0.469 / 0.317 / 0.656 | 0.519 / 0.449 / 0.636 |
| #32 baseline silhouette IoU mean | 0.973 | 0.965 | 0.971 |
| v4 / source silhouette area ratio | 1.233 | 1.230 | 1.235 |
| #32 baseline area ratio | 0.977 | 0.977 | 0.977 |
| v4 head skin+hair IoU mean / min | 0.254 / 0.144 | 0.143 / 0.004 | 0.238 / 0.152 |
| #32 baseline head skin+hair IoU mean | 0.964 | 0.947 | 0.961 |
| v4 head skin IoU / hair IoU | 0.045 / 0.185 | 0.063 / 0.114 | 0.053 / 0.172 |
| #32 baseline head skin / hair IoU | 0.963 / 0.963 | 0.943 / 0.950 | 0.961 / 0.959 |
| v4 head skin px src → gen (×4) | 1,042 → 586 | 1,370 → 602 | 1,001 → 585 |
| v4 head hair px src → gen (×4) | 592 → 1,799 | 521 → 862 | 576 → 1,680 |
| v4 head skin+hair / skin centroid err (×4 px) | 8.21 / 13.52 | 19.42 / 20.53 | 10.26 / 14.35 |
| v4 luminance mean / std | 73.15 / 39.33 | 73.52 / 41.36 | 73.10 / 40.53 |
| source luminance mean / std | 66.22 / 40.48 | 78.36 / 48.87 | 67.94 / 42.42 |
| #32 baseline luminance mean / std | 66.41 / 40.51 | 78.21 / 48.99 | 68.14 / 42.47 |
| palette / SetRange violations (v4) | 0 / 0 | 0 / 0 | 0 / 0 |

v4 per-direction silhouette IoU (walk / attack / ready): dir0 0.637/0.462/0.509, dir1 0.637/0.486/0.503, dir2 0.586/0.492/0.452, dir3 0.537/0.482/0.478, dir4 0.504/0.447/0.469, dir5 0.542/0.440/0.483, dir6 0.608/0.459/0.577, dir7 0.686/0.465/0.621, dir8 0.711/0.489/0.582. Head skin+hair IoU by dir is in the metrics JSON (`summary.by_dir_head_skin_hair_iou_mean`).

**Reading the metrics honestly:** the baseline is an EPX ×4 of the source pixels, so it wins identity metrics by construction (and keeps source colours exactly). v4 is a 3D drawn approximation: the face/armour brightness and readability are fixed (face patch present, steel/leather/cloth block luminances close to source, contrast close to source, no dark-mass collapse), direct ×4 quantise keeps more Blender detail than PR #33's 1×→NEAREST path, but the silhouette is still ~23% heavier, the source's bare-armed/bare-thighed human silhouette is only partly matched (semantic skin share 7–8% vs 17–20%; steel surface 33–35% vs 9–10%), and attack poses remain the weakest (IoU 0.469, min 0.317). **Recommendation: keep #32 baseline for `human_fighter_axe` for now (per thierbig's PR #33 decision); v4 v2 is an improvement on PR #33's replacement (correct pairing, readable face, bright armour, direct ×4) but not yet a baseline-beating character.**

Review sheets (`pack/review/sprite-pilot-1/blender-replacement-v2/`): `strip_{walk,attack,ready}_dir{0,2,4,8}_{1x,1p5x,x4}.png` show source | baseline EPX | v4 at 1×/1.5×/×4; dirs 1,3,5,6,7 ×4; `{walk,attack,ready}_replacement_v2_all_dirs_x4.png` all 9 dirs × all frames; `head_compare.png` top-40% head crops ×8-equivalent for walk d0/4/8 f04, attack d0/4/8 f07, ready d0/4/8 f00.

## 5. Coverage map (CHMB1 + WQLAX, axe loadout weaponCode 4)

`~/hd-exp/sprite-blender-v2/human_fighter_axe/coverage.json` (also in metrics `coverage_totals`) recomputes from the baseline manifests (cross-checked against `inventory.json`):
- **Axe-loadout active set:** 14 body BAMs (`CHMB1A1/A3/A5/CA/G1/G11..G19`: 198 cycles / 5,184 frame slots) + 4 weapon BAMs (`WQLAXA1/A3/A5/G1`: 126 cycles / 2,988 frame slots) = **18 BAMs / 324 cycles / 8,172 frame slots**.
- **Full CHMB1+WQLAX family:** 23 + 11 BAMs, 558 cycles, 12,672 frame slots (including other-loadout variants A2/A4/A6/A7/A8/A9/SA/SX/SS/WQLAXA7..9/O*; identical sequence map to PR #33 with CHMB1 substituted for CDMB1).
- **Covered now:** walk (`CHMB1G11` block 0 + `WQLAXG1` block 0, 10 f × 9), attack_slash (`CHMB1A1` block 0 + `WQLAXA1` block 0, 14 f × 9), ready (`CHMB1G1` block 1 + `WQLAXG1` block 1, 25 f × 9); shoot/emerge/hide reuse those exact BAM cycles. 6 of 16 axe-loadout engine sequences; 3 of 15 motion clips; 27 of 198 active body cycles; **441 of 5,184 active body frame slots (8.5%)**.
- **Baseline-only:** awake, cast, conjure, damage, die, head_turn (3 variants), twitch, attack_backslash, attack_jab, sleep and the 2H ready_alt variant (`CHMB1G13` + `WQLAXG1` block 3).

## 6. Reproduce

```sh
cd ~/source/iwd2r-hd-pack-worktrees/s54a
# 1) pass A: body-only calibration renders (441; axe + shadow hidden)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v4.py -- \
  --out ~/hd-exp/sprite-blender-v2/renders \
  --bodyonly-out ~/hd-exp/sprite-blender-v2/renders_body \
  --meta ~/hd-exp/sprite-blender-v2/render_meta_passA.json \
  --dirs all --actions walk,attack,ready --skip-full
# 2) fit alignment + per-frame root offsets on the CHMB1 source body layer
~/hd-exp/venv/bin/python pipeline/sprite_blender_replacement_v2.py calibrate
# 3) pass B: full EEVEE + shadow renders with CHMB1 alignment/offsets + CHMB1 airborne trajectory (default --traj)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v4.py -- \
  --out ~/hd-exp/sprite-blender-v2/renders \
  --shadow-out ~/hd-exp/sprite-blender-v2/renders_shadow \
  --align-json ~/hd-exp/sprite-blender-v2/alignment.json \
  --pose-offsets-json ~/hd-exp/sprite-blender-v2/pose_offsets.json \
  --meta ~/hd-exp/sprite-blender-v2/render_meta.json \
  --dirs all --actions walk,attack,ready --skip-bodyonly
# 4) direct-x4 recipes, verification, assets, coverage, metrics, review sheets
~/hd-exp/venv/bin/python pipeline/sprite_blender_replacement_v2.py pack
```

Prereqs: Blender 5.3.1, `~/hd-exp/venv`, baseline `~/hd-exp/sprite-baseline` (all BAMs), read-only game install `~/.local/share/iwd2r/game`, `~/hd-exp/sprite-pilot/samples/human_fighter_axe/palettes` (runtime LUT helper). Deterministic (no RNG; fixed grid search alignment; fixed FFT/Lab quantiser).

## 7. Caveats / open items

1. **Silhouette/pose gap remains:** +23% area, attack IoU 0.469 (min 0.317); one upright 3D rig approximates the 2D lunge/overhead drawings, and the model still wears more armoured volume than the source's bare-armed tunic/leather look. Baseline #32 remains the default for this character.
2. **Semantic-heuristic block shares differ from source palette usage:** `g3.semantic_blocks` has no armor/minor-cloth class for rendered RGB and marks dark non-metal pixels in the top 20% of the figure as hair, so v4 reports 0% minor_cloth/armor and 12–18% hair in the head zone; block *brightness* was matched, block *shares* are not. Only 5 of 7 runtime ranges are exercised by the render (metal, main_cloth, skin, leather, hair); SetRange emulation still verifies all 7 with 0 violations.
3. **Skin share/read:** tan face patch + skin IoU 0.045–0.063 is 7–10× PR #33's ~0.005–0.006, but source skin is 17–20% of pixels vs v4 7–8%; skin luminance is ~15–25 lum brighter than source.
4. **Direct-×4 contract change:** frames are not NEAREST-4× block-constant; palette membership + SetRange are verified per ×4 pixel, and baseline EPX-only checks (source index in every 4×4 block, BOX roundtrip) do not apply. A pack/engine loader must accept arbitrary per-pixel indexed ×4 frames (as #32 baseline EPX already is) and read frame geometry/centres from the manifest.
5. **Weapon-in-body composite:** axe is baked into the body resource; weapon-layer frames are blanked (baseline geometry kept) so the engine draws the composite once. `CHMB1G1`/`WQLAXG1` ready 25 f per dir (duplicate LUT slots rendered identically).
6. **No engine replay / runtime BAM rebuild:** verification is the indexed/frame contract (palette, SetRange, anchor, geometry, layout), not a live engine draw test. Other CHMB1 sequences/loadouts and other PC bodies/weapons remain baseline-only.
