# HD-pack sprite pilot — Blender 3D v2: shaped model, full rig, keyed animation, EEVEE shading + outline

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-blender-3d-v2` (off `origin/sprite/pilot-blender-3d` = PR #25, which merged into upstream `main`) · **Scripts (repo):**
- `pipeline/blender/sprite_blender_3d_v2.py` — Blender-side procedural model (20-bone rig), battle axe, pose tables, EEVEE shading, outline, separate shadow pass, numeric checks, renderer (headless Blender 5.3.1).
- `pipeline/sprite_blender_3d_v2.py` — post-process: render+shadow composite, per-direction alignment fit, per-frame body-centroid root offsets, `g_1x_mode` downscale, semantic block map → runtime `hmf_l`, SetRange verification, IoU/metrics, sheets/APNG/GIF.
- `pipeline/sprite_blender_3d_v2_measure.py` — source-character measurement from the 1x `.idx` pixel data (proportions, block/tone stats, axe dimensions).

**Metrics (repo copy):** `pipeline/experiments/sprite-blender-3d-v2-metrics.json` (scratch: `~/hd-exp/sprite-pilot/blender-3d-v2-metrics.json`, `~/hd-exp/sprite-pilot/blender-3d-v2/blender-3d-v2-metrics.json`; `source_measurements.json`, `alignment.json`, `pose_offsets.json`, `pose_offsets_fit.json`, `render_meta.json`, `render_meta_no_outline.json` in `~/hd-exp/sprite-pilot/blender-3d-v2/`).
**Review sheets (repo):** `pack/review/sprite-pilot-1/blender-3d-v2/` — `strip_{walk,attack}_dir{0,2,4,8}_{1x,1p5x,x4}.png` (rows: source composite | 3D render RGBA on grey | downscaled + hmf_l), `strip_{walk,attack}_dir{1,3,5,6,7}_x4.png`, `{walk,attack}_3d_all_dirs_x4.png`, `outline_compare.png`, `anim_{walk,attack}_dir{0,4}.{png,gif}`.
**Inputs:** source 1x frames/manifest `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`, PR #21 `sprite-anim-study-trajectory.json` (body/weapon centroids, bboxes, PCA axes) + choreography table, runtime `hmf_l` `[30,27,66,84,23,30,0]` from the read-only game install. **No FLUX / generative calls.**

## Verdict

v1's owner verdict was "nah you just lazy fam. you can do better". v2 replaces the Minecraft blockout with a **shaped procedural model, 20-bone armature, hand-authored poses, EEVEE key/fill/rim shading, inverted-hull outline and a separate ground-shadow pass**, and keeps the exact `g_1x_mode` → `hmf_l` contract. It also fixes the v1 alignment error: v1's feet sat at the anchor while the source body bottoms sit ~6.7 source px below the anchor, and v1 never tuned the per-direction anchor. v2 fits scale **and** x/y anchor per direction against the source body silhouette, then adds per-frame ground-plane root offsets from the PR #21 body centroids.

| metric | v1 (blockout) | **v2 (shaped/EEVEE/outline)** | delta |
|---|---:|---:|---:|
| silhouette IoU walk mean / min | 0.582 / 0.435 | **0.647 / 0.514** | **+0.065** |
| silhouette IoU attack mean / min | 0.483 / 0.329 | **0.587 / 0.451** | **+0.104** |
| centroid error walk / attack (px) | 1.40 / 3.82 | **0.71 / 1.50** | −0.69 / −2.32 |
| gen / src silhouette area (px) walk | 552 / 585 | **625 / 585** | +13.3% → +6.9% over |
| gen / src silhouette area (px) attack | 580 / 617 | **653 / 617** | −6.0% → +5.8% over |
| clipped hi-res px (all 216 frames) | 12,138 | **2,065** | −83% |
| palette / SetRange violations | 0 | **0** | same |
| render | Workbench FLAT, 3.75 s (216) | **EEVEE 28.65 s + shadow 7.92 s** (216) | ~10× cost, still trivial |

- **Best directions:** walk dir8 N 0.717, dir7 NNW 0.703, dir0 S 0.693; attack dir6 NW 0.606, dir7 NNW 0.593, dir8 N 0.592. **Weakest:** walk dir3 SWW 0.570 / dir4 W 0.590, attack dir0–dir4 0.579–0.583 with **f7 lunge 0.45–0.52** and **f3/f4 airborne apex 0.46–0.49 in dir0/1**.
- **Palette contract exact:** 216 frames / 138,488 opaque x4 px → **0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed**; ranges used metal 60,681 / main_cloth 36,616 / skin 7,615 / leather 25,992 / hair 7,584 x4 px (`minor_cloth` and `armor` unused: `g3.semantic_blocks` maps them into the 5 semantic blocks).
- **Rig / axe numeric checks:** held f0/f7 across all 9 dirs: 18/18 frames — axe grip point is bone-parented to `hand.R` with a constant local grip transform, **BVH hand–axe triangle overlap ≥139 pairs**, **3D hand–axe min distance ≤0.0025 world**, **projected hand–axe gap ≤0.17 px**, bbox overlap 18/18. Airborne f2–f6 across all 9 dirs: 45/45 frames **3D detached from body ≥0.345 world**, **no hand–axe BVH overlap**, 44/45 projected 2D gap >10 render px; the exception is dir8 f3 where the axe is behind the body and overlaps it in projection (3D gap 0.35 world; source also draws the axe mostly hidden there).
- **Honest visual verdict:** at 1x/1.5x/x4 the downscaled sprite now reads as a **shaded, outlined, big-headed plate-armoured fighter with a beard, pauldrons, tunic skirt, leather legs/boots and a real battle axe**, not a stack of flat boxes: the walk alternates legs with knee bend and arm swing, the attack guards, tosses, tumbles the axe overhead, catches/strikes low, crouches and recovers. It still is **not the same painting**: geometry is primitive/spherical (ball pauldrons, round head, mitt hands, no sculpted armour filigree), the art is brighter/cleaner than the dark painterly source, the 2D per-facing lunge/crouch drawings cannot be matched by one 3D rig, and the airborne axe is a full 3D axe where the source often draws 3–10 px glints (mitigated by data-driven tumble/roll but not eliminated). The route is viable and the model/rig/animation step from v1 is large; it remains a pilot, not shippable art.

## 1. Source character measurements (`pipeline/sprite_blender_3d_v2_measure.py`)

Measured from the sample 1x `.idx` maps (body layer `CDMB1G11`/`CDMB1A1`, weapon layer `WQLAXG1`/`WQLAXA1`), all 9 dirs × 24 frames (walk 10 + attack 14):

| quantity | measured value |
|---|---:|
| body height mean (per-dir means) | **40.55 px** (38.21 S … 41.71 N; per-frame 29–56) |
| body width mean | 27.85 px |
| head (hair+skin+beard) height / width | **16.03 px = 0.393 of body** / 13.34 px = 0.481 of body width |
| face skin patch (mean) | 11.76 × 10.83 px |
| shoulder width max (mean, per-dir 22.0–27.1) | **24.70 px = 0.624 of body height**; metal-row width 22.04 px |
| visible leg below tunic hem | **10.32 px = 0.261 of body height**; hip-row-to-sole 0.584 |
| body top / bottom relative anchor | −33.89 px / **+6.66 px** (feet extend below the anchor) |
| axe held bbox max dim | walk 15.31 px mean (range 2–25); attack held 15.97 px (3–26) |
| axe airborne bbox max dim | 18.33 px mean (range 2–29); compact end-on glints 2×3 / 8×8 px |
| profile W axe bbox | 24 × 7 px (`0.70 world` at 1.8-height scale) |

**Source runtime block pixel counts** (composite body+weapon, non-shadow, 216 frames, 155,357 px):

| block | px | share | mean runtime RGB | dominant runtime tones |
|---|---:|---:|---|---|
| metal | 9,445 | 7.25% | (87.7, 89.3, 90.6) | (61,61,64) (51,52,55) (73,75,74) (87,89,86) |
| minor_cloth | 7,516 | 5.77% | (117.1, 117.1, 120.0) | (171,171,175) (56,55,57) (135,134,139) |
| main_cloth | 36,635 | **28.10%** | (38.8, 39.5, 38.5) | (33,33,33) (41,42,42) (61,62,61) (23,24,22) |
| skin | 10,510 | 8.06% | (168.0, 114.1, 74.8) | (126,77,44) (229,174,128) (152,94,55) |
| leather | 26,356 | **20.22%** | (93.0, 67.3, 53.2) | (66,42,27) (80,55,42) (53,33,20) |
| armor | 4,018 | 3.08% | (106.1, 108.1, 108.3) | (73,75,74) (87,89,86) (101,103,103) |
| hair | 10,773 | 8.26% | (82.2, 69.6, 62.5) | (102,92,85) (125,120,116) (80,68,61) |
| fixed (AA/outer) | 25,104 | 19.26% | (84.6, 68.8, 58.9) | (116,116,118) (49,37,30) (60,48,42) |

These numbers drove the v2 proportions (1.80 world height, horizontal world scale ≈0.0286 per source px: shoulders/pauldrons ≈0.86 world wide, torso ≈0.46, skirt hem ≈0.50, legs x=±0.14, arm shoulder→hand ≈0.43 world, axe ≈0.79 world long incl. a ~0.28 world blade extension) and the material base colours (targeting the measured runtime ramps, then verified by the semantic block counts).

## 2. What was built

**Model** (`pipeline/blender/sprite_blender_3d_v2.py`, procedural spheres/lofts/tubes/bevelled boxes/extruded prisms; character faces −Y, feet z=0, height 1.80):
- hips: flared tunic skirt loft (belt z=1.00 → hem z=0.50), front tabard panel + leather trim, belt band + steel buckle, side leather tassets with steel plates;
- spine: lower cloth belly + 3 dark-steel abdominal lames;
- chest: tapered cuirass loft (dark steel), raised lighter breastplate shell, centre ridge crest, chest emblem, gorget collar ring, back plate shell;
- neck (skin) + head: skull/jaw skin mass, ears, grey-brown hair cap (top), dark nape, dark hairline strip, brow ridge, two dark eye sockets, nose, moustache, jaw-hugging beard + chin mass, sideburns;
- shoulders: two overlapping rounded pauldron shells + raised steel crest + rim trim per side;
- arms R/L: tapered olive-grey cloth sleeve, leather elbow ball, leather forearm, dark-steel vambrace/bracer, cuff, skin mitt hand + thumb, leather cuff plate;
- legs R/L: leather hip ball + tapered leather thigh, light-leather knee cop + dark-steel knee plate, leather boot shaft + dark cuff, bevelled leather boot + light toe cap + dark sole;
- battle axe (local grip at origin, shaft +Z, blade +X): tapered steel haft, leather grip wrap with 4 rings, pommel, collar bands, head socket, broad 11-vertex blade polygon, lighter inner bevel panel, bright cutting-edge strip, back spike, top finial — sized from the source weapon pixel bbox.
- Flat black ground shadow pool (3 overlapping ellipse fans, z=0.004), rendered in its own Workbench pass and composited **behind** the body/axe in post-process (source engine draw order), so boots occlude the shadow rather than the shadow covering the boots.

**Materials / shading:** 18 material definitions (15 used lit Principled materials — base sRGB converted to linear, roughness 0.34–0.94, specular IOR level 0.22, steel/cloth/leather/skin/hair tuned to the hmf_l ramps — plus unlit emission materials for outline and shadow; one unused wood entry) + 4 shadowless EEVEE area lights fixed in camera space (Key 215 W, Fill 85 W, Rim 115 W, Top 45 W) + dim world fill; `Standard` view transform, transparent film, 768×768 RGBA. **Inverted-hull outline** (`--outline 1`, default): per part a copy of the mesh offset 0.030 world along vertex normals, flipped faces, backface-culled unlit dark warm grey (34,28,26) — classified as main_cloth/hair dark tones after quantisation, not as ground shadow (mx 34 > 16).

**Rig (20 bones):** root → hips → spine → chest → neck → head; chest → shoulder.R/L → upper_arm.R/L → forearm.R/L → hand.R/L; hips → thigh.R/L → shin.R/L → foot.R/L. Rigid part skinning (one vertex group per bone, armature modifier), ball-joint overlaps; the axe object is **bone-parented to `hand.R`** with a constant local grip transform computed from the rest hand matrix (grip orientation: shaft forward −Y tilted 9° down, blade plane vertical — this matches the measured source PCA weapon axis across facings: dir0 ≈90°, dir4 ≈170–178°, dir8 ≈89–103° mod 180). Held frames `{0,7,8,13}` use that constant local grip (axe rigidly in the hand); airborne frames `{1..6, 9..12}` are keyed in world space (axe local transform = inverse hand-parent matrix × desired world transform).

**Airborne axe:** position = measured PR #21 weapon centroid mapped through the per-direction alignment (scale + shift) with the axe's local centroid offset removed; screen orientation from the measured per-frame PCA axis (`choose_axis_dir`), tumble/roll from an authored spin table for normal frames, and for source frames with tiny/thin weapon silhouettes (`area ≤ 20 px` or max dim ≤ 9 px) a data-driven tumble `acos(max_dim / model_extent_px)` + edge-on/face-on roll parity from the measured bbox/PCA aspect — so compact apex frames (source 8×8 / 2×3 px) render as compact end-on shapes and thin slivers (2×17, 21×2) as thin lines instead of a permanently full-size axe.

**Animation:** `walk` 10 frames (contact → down → passing → up, two strides): thigh swing ±28° (−2° offset), knee table `[5,8,16,30,24,5,10,32,40,18]` shifted 5 frames for the other leg, foot counter-pitch, hips/spine/chest/neck counter-yaw (−5/+7/+4/−4/∓3°), left arm swing ±24° with elbow bend, right arm reduced 3° swing holding the axe carried forward-down at his side, 5-frame-period vertical bob, head bob. `attack_slash` 14 frames: explicit 20-bone pose table per frame on the PR #21 choreography (guard f0 → toss f1 → stretched tall/right arm up f2–f4 → tip over f5 → lean/coil f6 → catch + forward lunge strike f7 → low crouch follow-through f8 → crouched recovery arc f9–f12 → settle guard f13), with per-frame root translation (lunge forward/down, crouch depth) and torso pitch/lean, head look, leg lunge/stance and left-arm counter-balance.

**Camera / alignment:** fixed 48° pitch / 50 mm lens / 36 mm sensor (v1 camera angles kept); render 768×768 with 5.20 world vertical span at the target plane and anchor pixel (384, 535) so the 100-px-tall attack canvas fits at the fitted 5.88–6.35 render px/source px scale without render-frame clipping. Per-direction canonical alignment (one scale + x/y anchor shift for all 24 frames of that direction, no per-frame rescale) is fitted by maximizing mean body-only silhouette IoU against the source body-layer silhouette:

| dir | compass | src body h px | gen body h render px | scale | render px/src px | shift x / y (src px) | body IoU |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | S | 38.21 | 223.50 | 1.1050 | 6.120 | +0.43 / −1.73 | 0.657 |
| 1 | SSW | 39.33 | 227.04 | 1.1258 | 6.235 | +0.25 / −1.95 | 0.657 |
| 2 | SW | 40.33 | 232.25 | 1.1458 | 6.346 | +0.46 / −1.48 | 0.652 |
| 3 | SWW | 40.67 | 235.58 | 1.0916 | 6.046 | +0.31 / −0.39 | 0.646 |
| 4 | W | 40.58 | 237.00 | 1.0824 | 5.995 | +0.42 / −0.98 | 0.639 |
| 5 | NWW | 41.25 | 242.62 | 1.0619 | 5.881 | +0.65 / −0.65 | 0.634 |
| 6 | NW | 41.25 | 249.21 | 1.1069 | 6.131 | +0.26 / −0.64 | 0.647 |
| 7 | NNW | 41.58 | 249.92 | 1.1157 | 6.179 | +0.44 / −0.60 | 0.658 |
| 8 | N | 41.71 | 243.83 | 1.1060 | 6.126 | −0.42 / −0.11 | 0.669 |

Then a per-frame root-motion fit compares the body-only render centroid against the source body centroid from PR #21 (`body.centroid`, anchor-relative) and converts the residual (mean |dx| 1.05 px, |dy| 1.03 px; max 3.64 / 3.93 px) into a **ground-plane local x/y** armature+shadow offset (z=0, so feet stay grounded; no vertical float). Applied in pass 2 and to the shadow pass.

## 3. Metrics (216 frames, all 9 dirs, both clips)

### 3.1 Silhouette IoU / centroid / area vs source composite (non-shadow body+weapon)

| dir | compass | walk IoU mean / min | attack IoU mean / min | walk centroid err px | attack centroid err px | gen/src area walk | gen/src area attack | clipped hi px |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | S | 0.693 / 0.638 | 0.582 / 0.456 | 0.83 | 2.05 | 683 / 562 | 702 / 617 | 179 |
| 1 | SSW | 0.652 / 0.608 | 0.579 / 0.466 | 0.65 | 1.68 | 635 / 567 | 667 / 598 | 461 |
| 2 | SW | 0.613 / 0.571 | 0.582 / 0.457 | 0.83 | 1.56 | 583 / 554 | 595 / 589 | 163 |
| 3 | SWW | 0.570 / 0.514 | 0.582 / 0.451 | 0.90 | 1.71 | 575 / 551 | 597 / 598 | 61 |
| 4 | W | 0.590 / 0.554 | 0.583 / 0.472 | 1.01 | 1.42 | 561 / 561 | 591 / 600 | 0 |
| 5 | NWW | 0.629 / 0.579 | 0.587 / 0.519 | 1.14 | 1.28 | 632 / 586 | 665 / 618 | 31 |
| 6 | NW | 0.660 / 0.568 | 0.606 / 0.517 | 0.58 | 1.23 | 622 / 597 | 668 / 646 | 306 |
| 7 | NNW | 0.703 / 0.592 | 0.593 / 0.534 | 0.18 | 1.18 | 659 / 631 | 690 / 649 | 684 |
| 8 | N | 0.717 / 0.659 | 0.592 / 0.522 | 0.25 | 1.41 | 675 / 654 | 699 / 638 | 180 |
| **all** | | **0.647 / 0.514** | **0.587 / 0.451** | **0.71** | **1.50** | **625 / 585** | **653 / 617** | **2,065** |

- Walk: 0/90 detached silhouette frames (weapon always connected via hand). Attack detached frames 10/10/10/10/10/10/10/10/6 for dirs 0..8 (airborne/recovery beats; dir8 axe overlaps behind the body more).
- Gen area is +6.9% walk / +5.8% attack vs source, partly the ~0.5–0.7 source-px outline expansion and the full 3D axe; the source black outline/AA pixels are in the source's `fixed` block but still silhouette pixels.
- Weakest frames: attack dir0 f3/f4 0.46–0.49 (compact apex + arm beside head), dir4 f7 0.47, all dirs f7 0.45–0.52 (source lunge/crouch drawings differ in torso/leg foreshortening from one 3D pose), recovery f9–f12 0.55–0.63.

### 3.2 Palette / SetRange verification (all frames)

| check | all 216 frames | walk (90) | attack (126) |
|---|---:|---:|---:|
| opaque x4 px | 138,488 | 56,258 | 82,230 |
| membership violations | **0** | 0 | 0 |
| transparent violations | **0** | 0 | 0 |
| shadow violations | **0** | 0 | 0 |
| SetRange changed outside | **0** | 0 | 0 |
| SetRange missed | **0** | 0 | 0 |

Range shares (opaque non-shadow x4 px): metal 60,681 / main_cloth 36,616 / skin 7,615 / leather 25,992 / hair 7,584; `minor_cloth` and `armor` unused (semantic heuristic outputs only the 5 blocks; quantiser restricted to runtime `hmf_l` 12-entry range).

Semantic block shares on the hi-res render (walk / attack): metal 45.8% / 47.0%, main_cloth 21.1% / 21.5%, skin 5.1% / 5.9%, leather 23.5% / 20.3%, hair 4.5% / 5.0%. This is the honest gap vs the source indexed blocks (grey ranges 16.1% + fixed 19.3%, main_cloth 28.1%, skin 8.1%, leather 20.2%, hair 8.3%): the heuristic classifies most lit neutral steel as metal, whereas the hand-indexed source puts much of its dark plate/cloth in `main_cloth`/`fixed`. Visually the result is therefore cleaner/lighter grey than the source's dark painterly plate; v2 mitigates with darker steel/leather base colours and outline but does not reproduce the source tonal blocks/filigree.

### 3.3 Axe / hand numeric checks (`axe_checks` in metrics)

| check | result |
|---|---|
| held f0/f7 (attack, 9 dirs = 18 frames) | BVH hand–axe overlap pairs min **139**; 3D min dist max **0.00254 world**; projected 2D gap max **0.17 render px**; bbox overlap 18/18 |
| airborne f2–f6 (attack, 9 dirs = 45 frames) | 3D axe–body min dist min **0.345 world** (all >0.2 ✓); no hand–axe BVH overlap 45/45; 2D projected gap >10 px in 44/45 (dir8 f3 projects over the body while 3D-detached behind it) |
| grip | constant local transform under `hand.R` (rest grip: shaft forward −9°, blade vertical) |

### 3.4 Render cost (Apple Silicon, Blender 5.3.1, 768×768 RGBA)

| item | value |
|---|---:|
| EEVEE main renders | 216 (0.1326 s mean, 0.3445 s max, **28.65 s sum**) |
| shadow Workbench pass | 216 (**7.92 s**; 0.037 s/frame incl. overdraw) |
| full Blender pass 2 (rig + actions + axe keys + 216 EEVEE + 216 shadow + checks) | **76.75 s** |
| body-only calibration pass 1 (216 EEVEE body-only renders + keying/checks) | ~55 s |
| post-process (alignment + offsets + downscale + palette + IoU + metrics) | 9.4 s |
| review sheets + APNG/GIF | 8.7 s |

## 4. Visual judgement vs source composite + outline comparison

Sheets: `pack/review/sprite-pilot-1/blender-3d-v2/`. `outline_compare.png` shows source composite | EEVEE + inverted-hull outline | EEVEE without outline at 6× for walk dir0/dir4 f0, attack dir0 f0/f4/f7, attack dir4 f7.
- **Reads correctly:** facing order S→SW→W→NW→N; shaped silhouette (big rounded pauldrons, high collar, head with grey hair cap + tan face patch + dark brow/beard, tapered cuirass, flared dark tunic skirt + belt buckle, leather legs/boots, bright-edged battle axe); walk legs alternate with visible knee bend and boots (right lead f0 / left lead f5), arms swing, head/torso counter-rotate, axe bobs in the right hand; attack guard f0 → axe leaves hand f1 → right arm thrown up/out f2–f4 with compact tumbling axe overhead → lean/coil f6 → forward lunge strike f7 with axe down/forward → low crouch f8 → rising recovery f9–f12 with axe arcing back around his right side → guard f13. Downscaled output has dark ink edges, lit/shaded form on steel/leather/skin, real dither-free tonal variation inside the runtime ramps, clean 4×4 logical pixels and 0 palette violations.
- **Outline comparison:** without outline the model reads as a flat cut-out (grey ball shoulders, soft edges); with the inverted-hull outline the silhouette gets a crisp dark contour close to the source's dark edge, separates limbs from torso and makes the downscaled sprite read much closer to the source at 1×/×4. Shipped with outline ON; no-outline renders kept in scratch for the comparison sheet.
- **What still falls short (honest):** (1) primitive/spherical shapes — pauldrons are two ball shells, head is a round skull+hair cap with a small tan face patch/moustache/beard, hands are mitts, no armour engraving/trim detail; (2) colour/tone — clean EEVEE shading is lighter and greyer than the dark painterly source, metal block share ~46% vs source grey ranges ~16% + fixed ~19%; the source's hand-pixelled speculars/dither/paint texture are absent; (3) per-facing drawing inconsistency — source body height swings 38–42 mean px / 29–56 per frame, lunge/crouch f7/f8 foreshortening and tilt differ per facing, one 3D rig with per-direction scale/shift and centroid-root offsets can only approximate it (f7 0.45–0.52; dir3/dir4 walk 0.57–0.59); (4) airborne axe silhouette — source draws tiny glints/slivers in many directions/frames (2–10 px area) while a full 3D axe must be foreshortened by tumble/roll; our data-driven spin matches area much better than v1 but still over-draws in some frames (total clipped hi-res px 2,065 across 216 vs v1 12,138); (5) camera — pitch/lens kept from v1 and only scale+shift per direction fitted; per-direction pitch/focal was not retuned (future work), and no per-frame rescale is used; (6) output cell — still the source 1× logical sprite cell with `g_1x_mode` + NEAREST ×4, not a larger HD logical cell/dedicated HD delivery format; (7) identity likeness to the HMF_L portrait is untouched (dark plate, red scarf, sword portrait vs the 1× sprite design with axe/round shield-free fighter).

## 5. Reproduce

```sh
# prereqs: Blender 5.3.1 at /Applications/Blender.app, venv ~/hd-exp/venv,
#          source samples + read-only game install (same as PR #18/#21/#23/#25).
# 1) measure source character pixel data (scratch json)
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d_v2_measure.py
# 2) pass 1: body-only calibration renders (216; axe + shadow hidden)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v2.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v2/renders \
  --bodyonly-out ~/hd-exp/sprite-pilot/blender-3d-v2/renders_body \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v2/render_meta.json --dirs all --skip-full
# 3) fit per-direction scale+anchor and per-frame body-centroid root offsets
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d_v2.py --calibrate-only
# 4) pass 2: full EEVEE renders + separate Workbench shadow pass with alignment + offsets
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v2.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v2/renders \
  --shadow-out ~/hd-exp/sprite-pilot/blender-3d-v2/renders_shadow \
  --align-json ~/hd-exp/sprite-pilot/blender-3d-v2/alignment.json \
  --pose-offsets-json ~/hd-exp/sprite-pilot/blender-3d-v2/pose_offsets.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v2/render_meta.json --dirs all --skip-bodyonly
# 5) outline-off comparison subset (6 frames, EEVEE no outline)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v2.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v2/renders_no_outline \
  --align-json ~/hd-exp/sprite-pilot/blender-3d-v2/alignment.json \
  --pose-offsets-json ~/hd-exp/sprite-pilot/blender-3d-v2/pose_offsets.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v2/render_meta_no_outline.json \
  --dirs 0,4 --actions walk,attack \
  --frame-list "walk:0:0,walk:4:0,attack:0:0,attack:0:4,attack:0:7,attack:4:7" \
  --skip-bodyonly --outline 0
# 6) downscale + palette + SetRange + IoU + sheets/APNG/GIF (+ outline_compare.png)
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d_v2.py
```

Deterministic (no RNG). Outputs: scratch `~/hd-exp/sprite-pilot/blender-3d-v2-metrics.json` + repo copy `pipeline/experiments/sprite-blender-3d-v2-metrics.json`, review sheets `pack/review/sprite-pilot-1/blender-3d-v2/`. The repo gets code + text + metrics + review sheets only; renders/body-only/shadow/no-outline renders/assets live in scratch `~/hd-exp/sprite-pilot/blender-3d-v2/`.

## 6. Caveats

- EEVEE shading is lit-and-shaded, not painterly: all material tones are constrained to the runtime `hmf_l` ramp by the semantic-block quantiser, so the downscaled sprite has tonal steps but no hand-painted texture.
- Per-direction scale+shift and per-frame ground-plane root offsets are calibration against 2D source art that is not projection-consistent; they use a single fixed 3D camera (48°/50 mm) and a fixed model, not per-frame rescaling. The offsets are derived from the measured PR #21 body centroids and applied to the armature + shadow, so the body silhouette centroid follows the source while the feet remain on the ground plane.
- The held/airborne split `{0,7,8,13}` vs `{1..6,9..12}` follows the PR #21 weapon-body gap measurements; held axe is rigidly bone-parented at a constant grip offset (no per-frame screen-axis override), airborne frames use the measured centroids/PCA axes with data-driven compact/thin corrections.
- Shadow is a 3D ground-plane ellipse pool rendered in a separate pass and composited behind the body/axe, not a painted shadow; source shadow shapes/positions vary per frame.
- Preview animation timing (APNG/GIF 120 ms) is a convention only, not source timing.
- No engine replay or runtime BAM rebuild was performed in this pilot (same as v1). Patch/text/≥JSON/review sheets only in git; game-derived renders and per-frame assets stay in scratch.
