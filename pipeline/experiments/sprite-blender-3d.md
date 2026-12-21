# HD-pack sprite pilot — 3D re-render route (Blender): crude rigged humanoid + battle axe -> 9 directions -> x4 sprite

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-blender-3d` (off `upstream/main` `eb03b76`, PR #23 merged / #24 open) · **Scripts (repo):** `pipeline/blender/sprite_blender_3d.py` (Blender-side builder + renderer, run with `Blender -b --factory-startup --python`), `pipeline/sprite_blender_3d.py` (post-process: downscale, palette map, evaluation, sheets, APNG/GIF)
**Metrics (repo copy):** `pipeline/experiments/sprite-blender-3d-metrics.json` (scratch: `~/hd-exp/sprite-pilot/blender-3d-metrics.json`, `~/hd-exp/sprite-pilot/blender-3d/blender-3d-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/blender-3d/` — `strip_{walk,attack}_dir{0,2,4,8}_{1x,1p5x,x4}.png` (rows: source composite | 3D render RGBA | downscaled + hmf_l), `strip_{walk,attack}_dir{1,3,5,6,7}_x4.png`, `{walk,attack}_3d_all_dirs_x4.png` (all 9 directions x4), `anim_{walk,attack}_dir{0,4}.{png,gif}` (APNG + GIF).
**Scratch (not committed):** `~/hd-exp/sprite-pilot/blender-3d/renders/` (216 full RGBA renders, 512x512), `renders_body/` (216 body-only renders for scale calibration), `render_meta.json`, `dir_scale.json`, `assets/` (per-frame x4 RGBA), `~/hd-exp/sprite-pilot/blender-3d.md`.
**Inputs:** PR #21 choreography `pipeline/experiments/sprite-anim-study-choreography.json` + trajectory `pipeline/experiments/sprite-anim-study-trajectory.json`; source 1x frames/manifest `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`; runtime `hmf_l` `[30,27,66,84,23,30,0]` from the read-only game install `~/.local/share/iwd2r/game`. **No FLUX / generative calls.**

## Verdict

- **The 3D re-render route works end-to-end headless as a feasibility proof.** One procedural Blender script builds a blocky human fighter + battle axe, an armature (root/spine/head/arms/legs, rigid weights), two keyed actions (`walk` 10 frames, `attack_slash` 14 frames), a 48° downward-pitch 50 mm camera and renders **all 9 BAM directions x both clips = 216 RGBA frames (512x512)** in **3.75 s of render time** (0.0174 s/frame mean, 0.120 s max, Workbench FLAT + transparent film; whole Blender run **7.64 s** including keying + 216 extra body-only measurement renders). Post-process/downscale/evaluation/sheets takes **~9 s**.
- **The choreography reads correctly in all 9 directions.** Walk: legs alternate (right-lead / left-lead stride, knee bend table), arms swing, axe carried in the right hand at the side (screen-plane carry axis from the measured per-direction PCA axis). Attack: guard f0 → toss f1 → **airborne spinning axe f2–f6** (keyed independently from the measured per-direction weapon centroids/axes; tumbles out of screen and rolls around the shaft) → catch + forward lunge strike f7 → low crouch follow-through f8 → **recovery arc f9–f12** with the axe back in the air around his right side → settle guard f13. Silhouette connectivity confirms the walk never detaches the weapon (**0 / 90 walk frames have a detached silhouette component**) while attack frames detach/overlap around the airborne and arc beats as expected (8–10 of 14 frames per direction have ≥1 detached component).
- **Scale/palette contract is exact after a per-direction canonical scale.** The source pixel art is not a consistent 3D camera: source body-layer bbox height varies from **34 px (dir4 W walk) to 49 px (dir8 N walk)** and mean **38.2–41.7 px** across directions; a single fixed 3D camera cannot match all facings. Using the brief's allowed **single canonical scaling per direction** (rule below; no per-frame rescale) the mean gen/source body area is **552 / 585 px** (walk) and **580 / 617 px** (attack). Palette / SetRange: **216 frames, 122,795 opaque x4 px, 0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed** (g3.verify_frame over all 7 runtime ranges; only 5 ranges are used: metal, main_cloth, skin, leather, hair; minor_cloth and armor unused by the semantic heuristic).
- **Silhouette IoU vs the source composite (body + weapon, non-shadow, same source canvas):** mean **0.582** walk (dir0 S 0.606, dir2 SW 0.578, dir4 W 0.494, dir8 N 0.613, min frame 0.435) and mean **0.483** attack (dir0 S 0.463, dir2 SW 0.474, dir4 W 0.448, dir8 N 0.494, min frame 0.329). Centroid error mean **1.4 px** walk / **3.8 px** attack. That is in the same ballpark as the PR #23 layered FLUX-body + authored weapon composite (0.65 / 0.61 / 0.49 on 3 tested poses) and clearly above the PR #22/PR #19 generated-body arms — **with zero generated art and a crude block model** — because the action, facing, anchors, scale and axe trajectory are all measured/rigged rather than invented.
- **Honest visual verdict: it reads as the same *kind* of character doing the *right* action, not as the same painting.** At 1x/1.5x/x4 the downscaled result is a chunky flat-colour, big-headed block knight: dark hair cap, tan face patch, light steel cuirass/pauldrons, olive sleeves, brown leather trousers/boots, bright steel axe; source is a dark painterly plate-armoured fighter with sculpted limbs, outline, shading and beard/face detail. Where the crude model falls short: blocky rectangular silhouette (no contoured limbs/torso, big hair box instead of a head/helmet), lunge/follow-through f7–f8 in the front S view folds the torso into a low huddle rather than the source's readable forward strike, the axe is drawn face-on with its full blade silhouette in every facing (source S/W walk shows a thin 5 px edge-on sliver, dir4 W a 24 px horizontal axe), the 3D shadow is a simple ellipse vs the source's painted pool, and the quantised colours are flat blocks with far fewer tonal steps than the source sprite (source 1x uses 89–118 indexed colours; this uses five semantic blocks and no highlights/outlines). The blocky pilot is **not shippable art** — it proves that the geometry→rig→key→render→g_1x_mode→runtime-palette pipeline is viable and gives a measured baseline for what a real production model would improve.
- **What a real production would need:** (1) **art time per creature**: sculptor/modeller builds a creature-specific mesh with real proportions/anatomy, rig + weights, hand-authored keyframes per action (the pilot's 1:1 procedural clip took minutes and gives a crude pose; a production humanoid with readable lunge/crouch/carry poses and per-facing polish is days of animation/modeling per creature/action family), plus textures/materials or a hand-painted shading ramp so the downscaled sprite keeps the source's painterly tonal blocks (a Workbench flat material colour cannot carry the source's highlights, leather folds or outline); (2) **per-direction camera/scale calibration is mandatory**, because the 2D source art is not projection-consistent: source body height swings 34–49 px across facings and the anchor shifts with the drawing; a production pipeline should either fit a per-facing camera/scale from the source body silhouettes (as this pilot does per direction) or accept a different HD identity/style; (3) **render cost is trivial** (Workbench: ~10–14 frames in 0.15–0.26 s per 512² clip at flat shading; EEVEE/Cycles with real lighting/materials will cost seconds per frame and is where the compute budget moves), so the real cost is art, not rendering; (4) **output contract is already solved** by the existing `g_1x_mode` + semantic block map + runtime `hmf_l` + SetRange verification; (5) a true HD sprite also needs a **larger logical/x4 cell or a dedicated HD delivery format** — this pilot writes into the existing 1x cell so at 1x it is still a chunky low-res sprite, just a cleaner/consistent 3D one.

## 1. What was built (all procedural, no external assets)

**Model** (`pipeline/blender/sprite_blender_3d.py`): box primitives in rest space, character facing **-Y**, feet on z=0, height ~1.79 world units.

| part | bone / weight | material (sRGB) | semantic block (g3.semantic_blocks) |
|---|---|---|---|
| pelvis / tunic skirt | `root` | cloth_dark (54,62,70) | main_cloth (4) |
| torso cuirass, belt, pauldrons, chest accent | `spine` | metal_mid (123,127,130), leather_dark (80,55,42), metal_light (160,162,164) | metal (2), leather (6), metal (2) |
| neck, head, nose | `head` | skin (216,153,105), skin_dark (198,132,89) | skin (5) |
| hair cap, hair back, beard, brow | `head` | hair (52,34,25) | hair (8) |
| upper arms (sleeves) | `upper_arm.R/.L` | cloth (52,68,48) | main_cloth (4) |
| forearms (bracers) | `forearm.R/.L` | leather (120,92,77) | leather (6) |
| hands | `hand.R/.L` | skin (216,153,105) | skin (5) |
| thighs (trousers) | `thigh.R/.L` | leather (120,92,77) | leather (6) |
| shins + boots | `shin.R/.L`, `foot.R/.L` | leather_dark (80,55,42) | leather (6) |
| battle axe: handle/grip, blade/edge, back spike/cap | axe object parented to `hand.R` (keyed separately) | leather_dark/leather, metal_blade (235,236,238), metal_dark, metal_light | leather/metal |
| ground shadow blob | child of `RigRoot`, counter-rotated per direction, follows lunge y | shadow (0,0,0) | shadow (1) |

Materials are flat `diffuse_color` values converted **sRGB→linear** and rendered with Workbench `FLAT`/`MATERIAL`, `Standard` view transform, transparent film, so the PNG pixel RGB equals the chosen sRGB material colours exactly (no lighting/textures). The semantic block ids are produced by the unchanged PR #17/#18 `g3.semantic_blocks` heuristic on the hi-res render RGB, then `ds.RestrictedRuntimeQuantizer(rth, range(12))` picks the nearest runtime `hmf_l` entry **within that block** (CIE Lab KD-tree); shadow geometry → index 1.

**Armature:** 15 bones — `root` → `spine` → `head`; `spine` → `upper_arm.R/.L` → `forearm.R/.L` → `hand.R/.L`; `root` → `thigh.R/.L` → `shin.R/.L` → `foot.R/.L`. Meshes are rigidly skinned (one vertex group per mesh at weight 1.0, `ARMATURE` modifier). The axe is bone-parented to `hand.R`; for held frames its local key keeps it in the hand, for airborne frames its local transform is computed per frame from the desired world transform (see §2).

**Camera:** fixed `SpriteCam`, pitch **48°** down from horizontal, **50 mm** lens on 36 mm sensor (slight perspective, distance 5.625 world units), 512×512, transparent RGBA, vertical span 4.05 world units at the target plane. World anchor (origin) projects to render pixel **(256.0, 355.0)** (verified with `world_to_camera_view`). Directions rotate the rig empty around Z in **22.5° steps**: `dir0 S` faces the camera (-Y), `dir4 W` faces viewer-left (-X), `dir8 N` faces away (+Y) — matching the 9 BAM cycle facings in the manifest.

**Render settings:** `BLENDER_WORKBENCH`, `display.shading.light='FLAT'`, `color_type='MATERIAL'`, shadows/cavity/outline/specular off, `film_transparent=True`, PNG RGBA 8-bit, `Standard` view. Blender 5.3.1's EEVEE identifier is `BLENDER_EEVEE` (not `BLENDER_EEVEE_NEXT`); Workbench was chosen for deterministic flat colours and speed, and no EEVEE/Cycles render was needed for this proof.

## 2. Animation clips

**`walk` (10 frames, two strides):** phase `2πk/10`; thighs `±24°` opposite (right lead at f0), knee-bend table `[4,6,12,22,18,4,8,30,36,16]°` shifted 5 frames for the left leg, feet counter-pitched, arms swing opposite legs (left `±22°`, right reduced to `±8°` because it carries the axe, elbow bent), small torso twist and vertical double-bob on the armature root. The axe is held at the rigged right hand, its screen-plane shaft axis taken from the measured source weapon PCA axis for that (dir, frame) with a walk rule (steep axis → blade up-screen; near-horizontal → blade leading viewer-left); it is drawn slightly toward the camera so the source's "weapon layer over body" read survives occlusion.

**`attack_slash` (14 frames):** explicit pose table following the PR #21 beats:
- f0 guard (knees slightly bent, axe low in right hand); **f1 toss/release** (rig straightens, right arm swings up; axe treated as airborne from the measured gap 5.4 px); **f2–f6 airborne** (stretch tall on toes, right arm overhead, left arm balance/drop, leaning forward at f6 to meet it); **f7 catch + forward lunge strike** (torso pitched low, right arm thrust out, rear leg extended); **f8 low crouch follow-through**; **f9–f12 recovery crouch rising** (right arm sweeping out/up to his right side, legs straightening); **f13 upright guard**.
- **Airborne frames** `{1,2,3,4,5,6,9,10,11,12}`: the axe world position is `origin + cam_right·dx·w_d + cam_up·(-dy)·w_d` using the measured per-direction weapon centroid `(dx,dy)` from `sprite-anim-study-trajectory.json` (`w_d` = per-direction world-per-source-px scale, §3), its screen-plane shaft direction from the measured PCA axis, plus an out-of-screen tumble (0→220° over f1–f6, continuing over f9–f12) and shaft roll (55° steps) so it visibly spins end-over-end and edge-on/face-on. Held frames `{0,7,8,13}` keep the axe at the `hand.R` grip with its orientation from that frame's measured weapon axis (attack rule: steep axis → blade down-screen, near-horizontal → blade leading viewer-left).
- The axe remains a child of `hand.R` throughout; its local location/quaternion are keyframed per frame so airborne world transforms are exact while the parent bone drives the rig. 14-frame poses are authored for facing `-Y` and rotated with the rig for the other directions; airborne axe keys are in world camera space from each direction's own trajectory data.

## 3. Downscale + palette + scale calibration

- **Downscale (`g_1x_mode`, PR #18 recommended):** crop the 512 RGBA render to the source 1× union canvas region (body+weapon union + 2 px margin) at the direction's canonical scale; foreground hi-res = alpha > 127; black geometry (max RGB ≤ 16) = shadow hi-res; body hi-res → `g3.semantic_blocks` → `ds.RestrictedRuntimeQuantizer` → per-1×-logical-pixel modal palette index over its hi-res block with hard >50 % coverage (`ds.pool_mode_indices`); shadow gets index 1 where shadow coverage > 50 % and body does not; NEAREST ×4 for the x4 asset. This reproduces the source's 4×4 logical pixel grid exactly (uniform 4×4 blocks) and uses only runtime `hmf_l` entries.
- **Per-direction canonical scaling (explicitly allowed by the brief; no per-frame rescale):** for each direction, `dir_scale = mean rendered body-only silhouette height (render px) / s_r_base / mean source body-layer bbox height (px)` where both means are over all 24 frames (walk 10 + attack 14), the rendered height comes from body-only renders (axe + shadow hidden) and the source height from `body.size[1]` in the PR #21 trajectory. Equivalently the mean rendered body height in source px is matched to the mean source body height. Resulting `dir_scale` **1.094–1.157** (render px per source px **5.19–5.48** at base `s_r = world_per_source_px / world_per_render_px = 0.0375 / (4.05/512)`). Airborne axe world offsets use the same per-direction `world_per_source_px = 0.0375 · dir_scale_d`, so the axe lands at its measured source-px offset after the per-direction crop. Anchor is the rendered origin at pixel (256, 355); no vertical shift. (A single global scale was tried first and is clearly worse because the source art's body height changes by ~30% between facings; the per-direction rule recovered ~+0.02–0.04 IoU on walk and matched mean area within ~6 %.)

| dir | compass | src body h mean px | gen body h at base scale px | dir_scale | render px / src px |
|---:|---|---:|---:|---:|---:|
| 0 | S | 38.21 | 42.25 | 1.1058 | 5.242 |
| 1 | SSW | 39.33 | 44.16 | 1.1226 | 5.322 |
| 2 | SW | 40.33 | 45.19 | 1.1205 | 5.312 |
| 3 | SWW | 40.67 | 45.25 | 1.1126 | 5.275 |
| 4 | W | 40.58 | 45.24 | 1.1147 | 5.284 |
| 5 | NWW | 41.25 | 46.47 | 1.1265 | 5.340 |
| 6 | NW | 41.25 | 47.71 | 1.1565 | 5.483 |
| 7 | NNW | 41.58 | 47.54 | 1.1432 | 5.420 |
| 8 | N | 41.71 | 45.63 | 1.0941 | 5.187 |

## 4. Metrics (216 frames, all 9 directions, both clips)

### 4.1 Silhouette IoU / centroid / area vs source composite (non-shadow body+weapon)

| dir | compass | walk IoU mean / min | attack IoU mean / min | walk centroid err px | attack centroid err px | gen/src area walk | gen/src area attack |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | S | 0.606 / 0.570 | 0.463 / 0.337 | 1.01 | 5.14 | 556 / 562 | 639 / 617 |
| 1 | SSW | 0.605 / 0.565 | 0.488 / 0.356 | 0.73 | 3.97 | 568 / 567 | 646 / 598 |
| 2 | SW | 0.578 / 0.533 | 0.474 / 0.338 | 1.21 | 4.00 | 560 / 554 | 616 / 589 |
| 3 | SWW | 0.502 / 0.435 | 0.470 / 0.329 | 1.32 | 4.23 | 533 / 551 | 543 / 598 |
| 4 | W | 0.494 / 0.458 | 0.448 / 0.379 | 1.26 | 3.98 | 479 / 561 | 488 / 600 |
| 5 | NWW | 0.574 / 0.534 | 0.496 / 0.404 | 1.18 | 3.42 | 524 / 586 | 541 / 618 |
| 6 | NW | 0.623 / 0.565 | 0.508 / 0.415 | 1.12 | 3.19 | 534 / 597 | 566 / 646 |
| 7 | NNW | 0.639 / 0.561 | 0.500 / 0.401 | 1.61 | 2.69 | 584 / 631 | 588 / 649 |
| 8 | N | 0.613 / 0.567 | 0.494 / 0.364 | 3.13 | 3.78 | 631 / 654 | 595 / 638 |
| **all** | | **0.582 / 0.435** | **0.483 / 0.329** | **1.40** | **3.82** | **552 / 585** | **580 / 617** |

- Per-frame silhouette components (8-connectivity): **walk 0/90 frames detached**, attack detached frames 10/9/9/8/8/8/10/8/3 for dirs 0..8 (airborne/recovery beats; dir8 N has only 3 because the back-view axe overlaps the body more in the crude model).
- Source canvas clipping of the rendered figure: **12,138 hi-res px total** over 216 frames (~0.8 source px/frame average at these scales); zero for all walk dirs except dir8 (1,811 hi px, blade/arm edge) and small per-frame edges on attack dirs 0/1/2/7/8 where the full-size 3D axe sweeps past the authored source union canvas (the source back/side weapon frames are tiny glints, the 3D axe is always a full ~20 source-px axe). This is a known limitation of using the source union canvas as the cell.
- Attack centroid error is largest at the f7/f8 lunge/crouch and f9–f12 recovery (max 11.35 px dir0): the crude rig's crouch folds and axe arc positions differ from the source drawing even though the axe centroid keys are measured — the body silhouette is the mismatched part.

### 4.2 Palette / SetRange verification (all frames)

| check | all 216 frames | walk (90) | attack (126) |
|---|---:|---:|---:|
| opaque x4 px | 122,795 | 49,676 | 73,119 |
| membership violations | **0** | 0 | 0 |
| transparent violations | **0** | 0 | 0 |
| shadow violations | **0** | 0 | 0 |
| SetRange changed outside | **0** | 0 | 0 |
| SetRange missed | **0** | 0 | 0 |

Range pixel shares (opaque non-shadow x4 px): walk metal 15,002 / main_cloth 12,380 / skin 4,471 / leather 10,280 / hair 7,543; attack metal 21,209 / main_cloth 17,587 / skin 8,420 / leather 21,560 / hair 4,343. `minor_cloth` and `armor` are unused because `g3.semantic_blocks` maps the pilot materials to the 5 semantic blocks (cloth→main_cloth, steel→metal, leather→leather, skin→skin, hair→hair).

### 4.3 Render cost (Apple Silicon, Blender 5.3.1 Workbench FLAT 512²)

| item | value |
|---|---:|
| full RGBA renders | 216 frames |
| render time mean / max per frame | **0.0174 s / 0.120 s** |
| full render time sum | **3.749 s** |
| per-clip full render sum (10/14 frames) | walk dirs 0.143–0.242 s; attack dirs 0.216–0.263 s |
| whole Blender run (rig + 2 armature actions + axe keys + 216 full renders + 216 body-only calibration renders) | **7.64 s** |
| post-process (downscale/palette/IoU/metrics) | ~4.0 s |
| review sheets + APNG/GIF | ~5.0 s |

EEVEE (`BLENDER_EEVEE` in 5.3) / Cycles with real lights, textures and materials were not needed; with real art they would move render cost to seconds per frame (still trivial for 216 frames), while the dominant production cost is model/rig/texture/animation art time.

## 5. Visual judgement vs source composite

Sheets: `pack/review/sprite-pilot-1/blender-3d/strip_{walk,attack}_dir{0,2,4,8}_{1x,1p5x,x4}.png` show the three bands per frame in the same source canvas: source composite (runtime `hmf_l` on grey) / raw 512 3D render RGBA (canvas region) / downscaled `g_1x_mode` + `hmf_l` x4. `walk_3d_all_dirs_x4.png` / `attack_3d_all_dirs_x4.png` show all 9 directions; `anim_{walk,attack}_dir{0,4}.{png,gif}` animate source vs downscaled at 2× preview (120 ms convention, not source timing).

- **Reads correctly:** facing order (S → SW → W → NW → N) is right; the silhouette changes facing, stands/walks, carries the axe on the right side, tosses it high above the head (f2–f6 axe clearly detached/spinning above the head in S/SW and up-behind/overhead in W/N views), catches/strikes forward at f7, crouches at f8 and brings the axe back in an arc around his right side f9–f13; the downscaled x4 frame is a clean flat-pixel sprite on the 4×4 logical grid with exact runtime palette blocks and no AA fringe.
- **Where the crude model falls short (honest):** proportions are rectangular/toy-like (huge box head/hair cap with a single skin face patch and dark brow, no beard silhouette or helmet; solid torso slab; stick limbs); the front-view lunge f7/f8 collapses into a low huddle (torso pitched forward hits the camera plane, hair block dominates) instead of a readable arm-out strike; the axe blade is always shown in its broad face orientation (source dir0 S walk is a 5 px edge-on sliver, dir4 W a 24 px horizontal carry); the source has painted shadows/ground pool and painterly shading/highlights, while the 3D Workbench material is flat per-block colour (downscaled: 5 semantic blocks → flat islands, no outline, no metallic ramp detail); colours are overall lighter/greyer than the source dark plate; the 3D ellipse shadow is a plain black patch; the source's per-facing drawing inconsistencies (body height 34–49 px across directions) mean one 3D model always mismatches some facings' proportions even with per-direction scale. No face/identity likeness to HMF_L is attempted — this is a rough block humanoid used as the action/facing/scale/axe-trajectory test bed.
- **What would make it shippable:** production creature mesh + rig + authored animation clips per action (with the same measured trajectory anchors), a textured/hand-shaded material setup (or a painted sprite-shading pass / ramps + dark outline) rendered with EEVEE or Cycles under a fitted BG-like camera per facing, a consistent direction-specific scale/anchor calibration from the source silhouettes (the `dir_scale` method here is a starting point), and an output policy decision on cell size (this pilot preserves the source 1× logical grid and uses `g_1x_mode`; a real HD pack would want a larger logical sprite cell or a dedicated HD delivery format). Render compute is negligible compared to the art time.

## 6. Reproduce

```sh
# 0) prerequisites: Blender 5.3.1 at /Applications/Blender.app, venv ~/hd-exp/venv,
#    source samples + read-only game install (same as PR #18/#21/#23).
# 1) render 512 RGBA frames + body-only calibration frames (all 9 dirs, 216 frames)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d/renders \
  --bodyonly-out ~/hd-exp/sprite-pilot/blender-3d/renders_body \
  --meta ~/hd-exp/sprite-pilot/blender-3d/render_meta.json --dirs all
# 2) calibrate per-direction canonical scale -> ~/hd-exp/sprite-pilot/blender-3d/dir_scale.json
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d.py --calibrate-only
# 3) re-render with per-direction airborne-axe world scale
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d/renders \
  --bodyonly-out ~/hd-exp/sprite-pilot/blender-3d/renders_body \
  --dir-scale-json ~/hd-exp/sprite-pilot/blender-3d/dir_scale.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d/render_meta.json --dirs all
# 4) downscale + semantic palette + SetRange + IoU + sheets/APNG/GIF
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d.py
```

Step 4 writes `~/hd-exp/sprite-pilot/blender-3d-metrics.json` and the repo copy `pipeline/experiments/sprite-blender-3d-metrics.json`, and review sheets into `pack/review/sprite-pilot-1/blender-3d/`. The script is deterministic (no RNG).

## 7. Caveats

- Workbench flat rendering was sufficient for a feasibility proof; flat shading means material colour is the only tonal information. It is not a claim that Workbench/EEVEE/Cycles produces painterly sprite art.
- The 3D model is intentionally crude and blocky; silhouette IoU ~0.48–0.58 is the honest score of that crude model against hand-drawn source sprites, not a ceiling for the route. The axe is a full 3D axe while source side/back frames only draw thin glints/slivers, so some attack frames clip at the authored source union canvas edge (12,138 hi-res px total across 216 frames) and weapon silhouette area is inherently larger in those dirs.
- Per-direction canonical scaling is a calibration choice; per-frame scaling or fitting a separate camera per facing was not attempted. Source animation timing is not stored in the BAM/manifest; the APNG/GIF 120 ms duration is a preview convention only (same as PR #19–#23).
- Palette / SetRange contract is verified exactly on every downscaled frame; no engine replay or runtime BAM rebuild was performed in this pilot. Text/code + review sheets are committed; renders, body-only calibration frames, per-frame assets and scratch metrics live under `~/hd-exp/sprite-pilot/blender-3d/`.
