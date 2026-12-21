# HD-pack sprite pilot — Blender 3D v3: hard-surface low-poly model (layered plates, faceted head, procedural materials)

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-blender-3d-v3` (off `origin/sprite/pilot-blender-3d-v2` = PR #26) · **Scripts (repo):**
- `pipeline/blender/sprite_blender_3d_v3.py` — Blender-side procedural **hard-surface low-poly** model builder (20-bone rig), shaped battle axe, PR #21 pose tables, EEVEE key/fill lighting, procedural bump/roughness materials, inverted-hull outline, separate shadow pass, numeric checks, headless renderer + live-scene builder (`build_live_scene` / `pose_live_frame`).
- `pipeline/sprite_blender_3d_v3.py` — post-process: render+shadow composite, per-direction alignment fit, per-frame body-centroid root offsets, `g_1x_mode` downscale, semantic block map → runtime `hmf_l`, SetRange verification, IoU/centroid/area metrics, sheets/APNG/GIF, outline + cavity comparison sheets.
- `pipeline/sprite_blender_3d_v3_measure.py` — source silhouette proportion measurement (front dir0 / profile dir4 / back dir8: head height, shoulder width, waist, hips, visible legs) + composite block statistics.

**Metrics (repo copy):** `pipeline/experiments/sprite-blender-3d-v3-metrics.json` (scratch: `~/hd-exp/sprite-pilot/blender-3d-v3-metrics.json`, `~/hd-exp/sprite-pilot/blender-3d-v3/blender-3d-v3-metrics.json`; `source_measurements_v3.json`, `alignment.json`, `pose_offsets.json`, `pose_offsets_fit.json`, `render_meta.json`, `render_meta_no_outline.json`, `render_meta_cavity.json` in `~/hd-exp/sprite-pilot/blender-3d-v3/`).
**Live scene:** `~/hd-exp/sprite-pilot/blender-3d-v3/human_fighter_axe_v3.blend` (packed; actions `walk_v3` + `attack_v3` + dir0 axe actions; timeline 1–14; built/refined in the live Blender GUI via MCP 9876).
**Review sheets (repo):** `pack/review/sprite-pilot-1/blender-3d-v3/` — `strip_{walk,attack}_dir{0,2,4,8}_{1x,1p5x,x4}.png` (rows: source composite | 3D render RGBA on grey | downscaled + hmf_l), `strip_{walk,attack}_dir{1,3,5,6,7}_x4.png`, `{walk,attack}_3d_all_dirs_x4.png`, `outline_compare.png`, `cavity_compare.png`, `anim_{walk,attack}_dir{0,4}.{png,gif}`.
**Inputs:** source 1× frames/manifest `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`, PR #21 `sprite-anim-study-trajectory.json` + choreography, runtime `hmf_l` `[30,27,66,84,23,30,0]` from the read-only game install, design reference `~/hd-exp/samples/HMF_L.png`. **No FLUX / generative calls** (all AI mesh providers disabled).

## Verdict

The v2 owner verdict was "that blender model still looks like a playdoh figure". v3 rebuilds the **model itself** as hard-surface low-poly geometry — explicit polygon prisms + bmesh chamfer bevels, curved arc-shell armour plates, boolean-cut axe notch, faceted limb tubes, a faceted head with brow ridge / nose / ears / eye sockets and shaped swept-back hair + beard, and procedural (noise/voronoi bump + roughness/colour variation) materials — then runs the unchanged v2 pipeline: 20-bone rig, PR #21 walk/attack pose keys, airborne axe trajectory, per-direction scale+anchor alignment, per-frame body-centroid root offsets, `g_1x_mode` → runtime `hmf_l`, inverted-hull outline, separate ground-shadow pass, EEVEE key/fill.

| metric | v2 (shaped blobs) | **v3 (hard-surface low-poly)** | delta |
|---|---:|---:|---:|
| silhouette IoU walk mean / min | 0.647 / 0.514 | **0.631 / 0.494** | −0.016 / −0.020 |
| silhouette IoU attack mean / min | 0.587 / 0.451 | **0.551 / 0.415** | −0.037 / −0.036 |
| centroid error walk / attack (px) | 0.71 / 1.50 | **0.62 / 1.98** | −0.09 / +0.48 |
| gen / src silhouette area (px) walk | 625 / 585 | **661 / 585** | +6.9% → **+13.0%** |
| gen / src silhouette area (px) attack | 653 / 617 | **687 / 617** | +5.8% → **+11.3%** |
| clipped hi-res px (all 216 frames) | 2,065 | **2,241** | +176 |
| palette / SetRange violations | 0 | **0** | same (145,995 x4 px) |
| geometry | spheres/lofts/tubes | **5,879 body verts (+5,879 outline) + 660 axe verts, 41 meshes, 18 procedural materials** | hard-surface refit |
| render (512² RGBA) | EEVEE 28.65 s + shadow 7.92 s, pass2 76.75 s | **EEVEE 34.77 s + shadow 3.51 s, pass2 61.47 s** | similar |

- **Visual verdict:** v3 no longer reads as a clay figurine — at 1×/1.5×/×4 the downscaled sprite is a dark-inked, hard-surfaced plate-armoured fighter with **three-layer angular pauldrons with rims, segmented breastplate + centre keel + gorget/standing neck guard, plackart lames, fauld + pointed tassets, belt buckle, diagonal chest strap + buckle + hip pouch, ragged pointed cloth skirt panels, knee cops/greaves/cuffed boots with steel toe caps, blocky finger+thumb gauntlets, flared vambrace cuffs + elbow cops, a faceted face with brow ridge/nose/ears/dark eye sockets, swept-back hair mass + full beard, a red neck scarf, and a crescent battle axe with ground edge bevel + boolean-cut notch + socket/spike/pommel**. It is still not the source painting: silhouette fit is slightly *worse* than v2 because the v3 body is 11–13% heavier (wider/layered pauldrons, fauld bulk, tall hair, larger crescent axe + outline), the 1× sprite reads darker/steelier and busier than the source's flat dark-cloth + tan-arm blocks, and the procedural bump/noise mostly averages out at 40 px sprite scale.
- **Proportions fitted to the source silhouettes** (`sprite_blender_3d_v3_measure.py`): source head = **0.39–0.43** of body height (front 0.426, profile 0.434, back 0.387; all 216 frames 0.423), shoulders **0.57–0.73** (all 0.624), waist **0.31–0.42** (all 0.362), hips **0.43–0.50** (all 0.457), visible legs **0.23–0.26** (all 0.261). v3 model: head incl. hair+beard **0.319** of 1.80 world (width 0.250), shoulders **0.618**, chest **0.281**, waist **0.273**, hips/fauld **0.354**, visible leg below side hem **~0.20–0.26** (pointed tabards reach z 0.36). Head ratio is now close to the source's visual ~1/3 (v2's round head was ~1/5–0.30); torso/waist stays slightly narrower than the source's central run.
- **Palette contract exact:** 216 frames / 145,995 opaque x4 px → **0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed**; ranges used metal 80,212 / main_cloth 21,725 / skin 3,393 / leather 30,619 / hair 10,046 x4 px (`minor_cloth`/`armor` unused as before). Metal share rose (80k vs v2 60k) because the hard-surface plates dominate.
- **Rig / axe checks:** held f0/f7 (attack, 9 dirs = 18 frames): BVH hand–axe overlap min **280 pairs**, 3D min dist max **0.00369**, projected 2D gap max **0.11 px**, bbox overlap 18/18. Airborne f2–f6 (9 dirs = 45 frames): 3D axe–body min dist min **0.342 world**, no hand–axe BVH overlap 45/45, 44/45 projected gap >10 px (exception dir8 f3 behind body, same as v2).

## 1. Source silhouette measurements (`pipeline/sprite_blender_3d_v3_measure.py`)

Measured from the 1× body-layer `.idx` maps (all 24 frames per direction), head = contiguous hair(8)+skin(5) component from the body top, shoulder = max row width in top 10–55%, waist = narrowest central torso run in 40–60% band (arms excluded), hips = widest central torso run in 55–72%, visible legs = bottom − cloth/metal-majority skirt hem:

| quantity (mean px; fraction of body height) | dir0 S front | dir4 W profile | dir8 N back | all 9 dirs, 216 frames |
|---|---:|---:|---:|---:|
| body height px | 38.21 | 40.58 | 41.71 | 40.55 |
| body width px | 29.42 | 27.33 | 28.88 | 27.85 |
| head height px (frac) | 16.33 (**0.426**) | 17.79 (**0.434**) | 16.33 (**0.387**) | 17.28 (**0.423**) |
| head width px (frac) | 11.67 (0.310) | 14.83 (0.368) | 15.83 (0.378) | 14.53 (0.361) |
| shoulder width px (frac) | 26.92 (**0.735**) | 22.79 (**0.570**) | 26.08 (**0.629**) | 24.70 (**0.624**) |
| shoulder row (frac from top) | 0.316 | 0.336 | 0.332 | 0.325 |
| waist width px (frac) | 15.13 (**0.417**) | 12.38 (**0.309**) | 14.79 (**0.360**) | 14.20 (**0.362**) |
| hip width px (frac) | 18.21 (0.496) | 17.04 (0.431) | 18.83 (0.460) | 18.01 (0.457) |
| skirt hem row (frac from top) | 0.711 | 0.718 | 0.749 | 0.714 |
| visible leg px (frac) | 9.42 (**0.262**) | 10.17 (**0.256**) | 9.42 (**0.227**) | 10.32 (**0.261**) |
| top / bottom relative anchor px | −33.9 / +6.7 | −34.0 / +5.2 | −36.7 / +5.0 | −33.89 / +6.66 |

Runtime block counts (composite body+weapon, 216 frames): metal 9,445 / minor_cloth 7,516 / main_cloth 36,635 / skin 10,510 / leather 26,356 / armor 4,018 / hair 10,773 / fixed 25,104 px (shares 7.25 / 5.77 / 28.1 / 8.06 / 20.2 / 3.08 / 8.26 / 19.3%). The model materials were darkened toward these ramps for v3 (steel 92/96/102, steel_dark 50/54/60, steel_light 132/136/140, cloth 56/60/58, leather 108/76/52, skin 208/150/106, hair 56/44/36, red scarf 156/36/30).

**v3 model proportions** (from `render_meta.json` geometry bounds, height 1.80): head incl. hair+beard 0.574 world = **0.319** of height (width 0.450 = 0.250); shoulders 1.112 = **0.618**; chest 0.505 = 0.281; spine/waist core 0.491 = 0.273; hips/fauld 0.637 = 0.354; skirt hem min z 0.360 → visible leg 0.360 = **0.200** below the side hem (front tabard point reaches z 0.36; boots and greaves read below the hem; source 0.26). Head is ~1/3 of the figure (v2's round head was ~1/5–0.30), shoulders match the source mean 0.62, hips/fauld slightly narrower, legs slightly shorter in the lowest panel tips, waist narrower than the source central run (0.27 vs 0.36).

## 2. What was built (v3 hard-surface model)

All geometry is deterministic Python in `pipeline/blender/sprite_blender_3d_v3.py` (`Part` accumulates primitives per bone, flat-shaded, `bmesh.ops.bevel` crisp chamfers; inverted-hull outline generated from the final mesh):

- **Hips** — faceted cloth underskirt + **8 pointed folded skirt panels** (two-half folded slabs per panel, distinct flare/angle/length, alternating cloth/cloth_dark), front tabard leather trim + diamond crest, faceted **leather belt band** with two-layer **steel buckle** (light frame + dark tongue) and side studs, **two overlapping fauld arc-shell lames** with bright upper rims, **pointed tasset plates** over the sides, leather side tassets with steel caps, **small leather pouch** on the right hip with flap + steel stud.
- **Spine** — dark cloth/leather core + **three overlapping plackart abdominal lames** (arc-shell plates with bright lower rims), leather back panel, **diagonal chest strap lower segments** (5 bevelled leather bars following the torso front) down to the right waist.
- **Chest** — faceted cuirass core, **two raised curved breastplate halves** (arc shells, 4 cm thick) separated by a **centre keel ridge**, upper plastron band, chevron engraving hint bars + rivets + centre diamond emblem, **gorget / neck guard ring** with bright rim, **standing high back collar** (arc shell) with rim, back plate shell + spine ridge, **diagonal strap upper segments** + strap buckle + shoulder strap over the left shoulder, **red scarf** neck tail (leather-wrapped box + pointed prism).
- **Neck** — faceted skin neck + thick **red scarf ring** with front knot box.
- **Head** — 12-point faceted skull/face loft with explicit jaw/cheek/brow/crown rings, overhanging **brow ridge**, two dark recessed **eye sockets** + angled dark eyebrow strips, cheekbone wedges, faceted **nose wedge prism**, angular **ears** (outer + inner), **swept-back faceted hair helmet** (superellipse cap with a hairline that rises at the forehead, dips behind the ears and nape, sweeps back at the rear) + raised front-to-back **crest ridge** + light highlight strand wedges + temple wedges/sideburns + back swept spikes, **full shaped dark beard** (11-point arc shell wrapping the jaw to a pointed chin, thickness 6 cm) + beard ridges + two **moustache** bars + chin tuft.
- **Shoulders** — per side **three overlapping angular plates**: upper shoulder cap (Plate A) with low ridge, outer flare plate (Plate B) at a separate angle, lower rim lame (Plate C) with pointed outer edge and bright rim strip, dark front/back wrap under-plates and rivets (left 2% larger).
- **Arms** — faceted bare-skin upper arm (8-sided tapered tube) + dark short arming sleeve + leather strap + **angular elbow cop** (dark cap + light ridge); faceted forearm core + **flared 8-sided steel vambrace shell** with **bright flared cuff** at the elbow end + wrist band + raised bracer ridge; **blocky gauntlets**: leather wrist cuff, bevel box palm, leather back-of-hand plate, **four separate curled finger blocks + tips**, angled **thumb** + thumb tip, dark knuckle plate.
- **Legs** — faceted dark-trouser thigh + leather strap + **thigh guard plate** (steel box + bright raised panel); **kite-shaped steel knee cop** (6-gon prism + bright ridge); faceted leather shin + **steel greave** box with centre ridge + **flared boot cuff** (8-gon loft) with bright rim; **boot**: bevelled leather body, angular **steel toe cap** + bright toe plate, dark **sole slab** + heel block.
- **Axe** (local grip at origin, shaft +Z, blade +X; ~1.0 world long, ~0.36 wide blade matched to the 24×7 px source profile weapon bbox) — faceted tapered iron haft, **leather grip wrap** with 4 raised rings, faceted **pommel**, bright collar bands, **socket/neck** bevel box + top cap, two langet strips, **crescent bearded blade** (narrow neck, tall curved cutting edge, top/bottom horns) with a **boolean-cut V notch** in the lower beard edge (EXACT boolean modifier on the blade prism, polygon fallback), raised lighter **cheek panel**, **bright ground cutting-edge bevel strip** hugging the outer arc, two socket rivets, **back spike/hook** (dark + steel face), no tall finial.
- **Tech used:** explicit polygon builds (`geom_prism_plane`, `geom_ring_loft`, `geom_slab`), curved plate shells (`geom_arc_shell`), `bmesh.ops.bevel` chamfers on boxes/prisms/slabs, 8/faceted loft/tube limbs, boolean modifier cut for the axe notch, procedural material graphs (Noise + Voronoi distance-to-edge → Bump + MapRange roughness variation + Multiply colour variation; per-material texture scale/strength table).
- **Shadow** — flat black ground pool (3 overlapping ellipse fans at z=0.004), rendered in Workbench and composited behind body/axe as v2.

**Materials / shading:** 18 materials (16 lit Principled + unlit emission outline/shadow), 4 shadowless EEVEE area lights (Key 195 W / Fill 72 W / Rim 100 W / Top 36 W, slightly dimmer than v2's 215/85/115/45 to match the darker source ramps), `Standard` view transform, transparent film, **512×512 RGBA** (the brief's requested size; v2 used 768×768), 48° pitch / 50 mm lens / 5.20 world vertical span / anchor (256, 357). Inverted-hull outline thickness 0.017 world (≈0.35 source px after downscale; v2 used 0.030 at 768²). Outline on/off and flat vs **subtle ray-traced AO cavity** (`use_raytracing=True, SCREEN`, `use_fast_gi=True, fast_gi_method='AMBIENT_OCCLUSION_ONLY'`, distance 0.18) compared in `outline_compare.png` / `cavity_compare.png`: outline still makes the 1×/1.5×/×4 sprite read (no-outline is a flat cut-out with limbs merging into the torso); the ray-traced AO is a subtle crevice darkening visible at ×6 but barely survives the 40 px downscale, so the **shipped look stays flat EEVEE + outline (cavity off)**.

## 3. Metrics (216 frames, all 9 dirs, both clips)

### 3.1 Silhouette IoU / centroid / area vs source composite (non-shadow body+weapon)

| dir | compass | walk IoU mean / min | attack IoU mean / min | walk centroid err px | attack centroid err px | gen/src area walk | gen/src area attack | clipped hi px |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | S | 0.665 / 0.624 | 0.528 / 0.431 | 0.84 | 2.54 | 698 / 562 | 714 / 617 | 191 |
| 1 | SSW | 0.638 / 0.609 | 0.529 / 0.415 | 0.63 | 2.12 | 681 / 567 | 692 / 598 | 641 |
| 2 | SW | 0.594 / 0.558 | 0.543 / 0.439 | 0.81 | 2.08 | 638 / 554 | 626 / 589 | 210 |
| 3 | SWW | 0.549 / 0.494 | 0.551 / 0.424 | 1.00 | 2.24 | 653 / 551 | 669 / 598 | 189 |
| 4 | W | 0.577 / 0.536 | 0.552 / 0.453 | 0.64 | 1.95 | 624 / 561 | 650 / 600 | 58 |
| 5 | NWW | 0.629 / 0.579 | 0.556 / 0.504 | 0.73 | 1.65 | 616 / 586 | 676 / 618 | 40 |
| 6 | NW | 0.653 / 0.577 | 0.577 / 0.500 | 0.55 | 1.62 | 634 / 597 | 690 / 646 | 202 |
| 7 | NNW | 0.678 / 0.601 | 0.557 / 0.495 | 0.23 | 1.74 | 683 / 631 | 719 / 649 | 556 |
| 8 | N | 0.697 / 0.659 | 0.562 / 0.464 | 0.15 | 1.89 | 719 / 654 | 744 / 638 | 154 |
| **all** | | **0.631 / 0.494** | **0.551 / 0.415** | **0.62** | **1.98** | **661 / 585** | **687 / 617** | **2,241** |

- Walk: 0/90 detached silhouette frames. Attack detached frames 10/10/9/9/9/9/10/9/5 for dirs 0..8 (airborne/recovery beats).
- Per-direction alignment (body-only calibration, 24 frames/dir): source body height 38.21–41.71 px, rendered body height 152.58–168.92 px, fitted scale 1.0951–1.1869 (4.04–4.38 render px / source px), anchor shifts +0.85…−0.19 x / −0.72…−2.55 y; body-only silhouette IoU **0.617–0.654** (v2 0.634–0.669). Per-frame root offsets from source body centroids: mean |dx| 1.10 px, |dy| 1.09 px, max 3.66 / 3.96 px.
- Gen area is +13.0% walk / +11.3% attack over source (v2 +6.9% / +5.8%): heavier layered plates/fauld, tall hair mass, crescent axe and the 0.5 source-px outline ring around a more detailed silhouette. Attack IoU is ~0.04 below v2 because the heavier silhouette + crescent axe diverge from the source's thin 2D lunge/overhead poses; centroid error +0.5 px follows from the larger body extent.

### 3.2 Palette / SetRange verification (all frames)

| check | all 216 frames | walk (90) | attack (126) |
|---|---:|---:|---:|
| opaque x4 px | 145,995 | — | — |
| membership violations | **0** | 0 | 0 |
| transparent violations | **0** | 0 | 0 |
| shadow violations | **0** | 0 | 0 |
| SetRange changed outside | **0** | 0 | 0 |
| SetRange missed | **0** | 0 | 0 |

Range shares (opaque non-shadow x4 px): metal 80,212 / main_cloth 21,725 / skin 3,393 / leather 30,619 / hair 10,046; `minor_cloth` and `armor` unused (semantic heuristic outputs only the 5 blocks).

### 3.3 Axe / hand numeric checks (`axe_checks` in metrics)

| check | result |
|---|---|
| held f0/f7 (attack, 9 dirs = 18 frames) | BVH hand–axe overlap pairs min **280**; 3D min dist max **0.00369 world**; projected 2D gap max **0.11 render px**; bbox overlap 18/18 |
| airborne f2–f6 (attack, 9 dirs = 45 frames) | 3D axe–body min dist min **0.342 world** (all >0.2 ✓); no hand–axe BVH overlap 45/45; projected 2D gap >10 px in 44/45 (dir8 f3 projects over body while 3D-detached behind it, as v2) |
| grip | constant local transform under `hand.R` (rest grip: shaft forward −9°, blade vertical), live `.blend` has dir0 axe keys on `walk_axe_dir0_v3` / `attack_axe_dir0_v3` |

### 3.4 Render cost (Apple Silicon, Blender 5.3.1, 512×512 RGBA)

| item | value |
|---|---|
| EEVEE main renders | 216 (0.161 s mean, 0.900 s max, **34.77 s sum**) |
| shadow Workbench pass | 216 (**3.51 s**) |
| full Blender pass 2 (rig + actions + axe keys + 216 EEVEE + 216 shadow + 216 checks) | **61.47 s** |
| body-only calibration pass 1 (216 EEVEE body-only renders + keying/checks-free) | **31.23 s** |
| post-process (alignment + offsets + downscale + palette + IoU + metrics) | ~34 s |
| no-outline subset (6 frames) / cavity subset (6 frames) | 2.71 s / 10.73 s |

## 4. Visual judgement vs source composite, outline + cavity comparison

Sheets: `pack/review/sprite-pilot-1/blender-3d-v3/`.
- **Reads as the character now:** layered angular plate pauldrons with rims and rivets, segmented steel breastplate with centre keel/emblem/gorget, dark standing collar, fauld lames + pointed tassets, belt buckle, diagonal leather strap + hic pouch, ragged dark cloth skirt panels, kite knee cops/greaves/steel toe caps/cuffed boots, blocky separated fingers + thumbs, flared vambrace cuffs, faceted face with brow/nose/dark beard, swept-back dark hair, red scarf accent, and a crescent bearded axe with bright ground edge + notch + back spike. Walk alternates legs/arms with knee bend and boot stride; attack follows guard → toss → spinning airborne axe → catch/lunge f7 → crouch f8 → recovery arc → settle f13 in all 9 facings.
- **Outline comparison** (`outline_compare.png`): outline ON (shipped) separates layered plates/limbs and gives crisp dark contour at 1×/1.5×/×4; OFF is flat and merged.
- **Cavity comparison** (`cavity_compare.png`): subtle ray-traced AO darkens plate crevices/under-beard at ×6, almost invisible after downscale; not shipped.
- **Honest gaps:** (1) silhouette fit regressed slightly vs v2 (walk 0.647→0.631, attack 0.587→0.551) because v3 is 11–13% heavier; torso central run is narrower than source and visible legs slightly shorter; (2) look — the 1× downscale reads dark bluish-steel and busy vs the source's flat dark-cloth + warm tan arms + painterly speculars, and the head at 1× reads as a dark rounded hair/beard mass (face planes read at ×4, not at 1×); (3) procedural noise/voronoi/roughness variation survives at ×4–×6 but averages away in the 40 px runtime cell; (4) no armour filigree/engraving matching `HMF_L.png`; (5) airborne axe full 3D geometry still over-draws some source 2–10 px glints (clipping 2,241 hi px vs v2 2,065); (6) one 3D rig still approximates the per-facing 2D lunge/crouch drawings (attack f7/f8 weak, min IoU 0.415 dir1); (7) output is still the 1× source cell with `g_1x_mode` + NEAREST ×4, not an HD logical cell; (8) no engine replay/runtime BAM rebuild.

## 5. Reproduce

```sh
# prereqs: Blender 5.3.1 at /Applications/Blender.app, venv ~/hd-exp/venv,
#          source samples + read-only game install (same as PR #18/#21/#23/#25/#26).
# 1) measure source silhouette proportions (front dir0 / profile dir4 / back dir8)
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d_v3_measure.py
# 2) pass 1: body-only calibration renders (216; axe + shadow hidden)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v3.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v3/renders \
  --bodyonly-out ~/hd-exp/sprite-pilot/blender-3d-v3/renders_body \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v3/render_meta.json --dirs all --skip-full
# 3) fit per-direction scale+anchor and per-frame body-centroid root offsets
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d_v3.py --calibrate-only
# 4) pass 2: full EEVEE renders + separate Workbench shadow pass with alignment + offsets
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v3.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v3/renders \
  --shadow-out ~/hd-exp/sprite-pilot/blender-3d-v3/renders_shadow \
  --align-json ~/hd-exp/sprite-pilot/blender-3d-v3/alignment.json \
  --pose-offsets-json ~/hd-exp/sprite-pilot/blender-3d-v3/pose_offsets.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v3/render_meta.json --dirs all --skip-bodyonly
# 5) outline-off subset (6 frames) and cavity subset (6 frames)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v3.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v3/renders_no_outline \
  --align-json ~/hd-exp/sprite-pilot/blender-3d-v3/alignment.json \
  --pose-offsets-json ~/hd-exp/sprite-pilot/blender-3d-v3/pose_offsets.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v3/render_meta_no_outline.json \
  --dirs 0,4 --actions walk,attack \
  --frame-list "walk:0:0,walk:4:0,attack:0:0,attack:0:4,attack:0:7,attack:4:7" \
  --skip-bodyonly --outline 0
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v3.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v3/renders_cavity \
  --align-json ~/hd-exp/sprite-pilot/blender-3d-v3/alignment.json \
  --pose-offsets-json ~/hd-exp/sprite-pilot/blender-3d-v3/pose_offsets.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v3/render_meta_cavity.json \
  --dirs 0,4 --actions walk,attack \
  --frame-list "walk:0:0,walk:4:0,attack:0:0,attack:0:4,attack:0:7,attack:4:7" \
  --skip-bodyonly --outline 1 --cavity 1
# 6) downscale + palette + SetRange + IoU + sheets/APNG/GIF (+ outline/cavity compare)
~/hd-exp/venv/bin/python pipeline/sprite_blender_3d_v3.py
# 7) live scene (Blender GUI + MCP on 127.0.0.1:9876): execute_code loads the
#    builder and calls build_live_scene(), then pack_all + save_as_mainfile to
#    ~/hd-exp/sprite-pilot/blender-3d-v3/human_fighter_axe_v3.blend
```

Deterministic (no RNG in geometry; boolean solver EXACT). Outputs: scratch `~/hd-exp/sprite-pilot/blender-3d-v3-metrics.json` + repo copy `pipeline/experiments/sprite-blender-3d-v3-metrics.json`, review sheets `pack/review/sprite-pilot-1/blender-3d-v3/`, live `.blend` `~/hd-exp/sprite-pilot/blender-3d-v3/human_fighter_axe_v3.blend`. The repo gets code + text + metrics + review sheets only; renders/body-only/shadow/no-outline/cavity renders/assets live in scratch `~/hd-exp/sprite-pilot/blender-3d-v3/`.

## 6. Caveats

- EEVEE shading is still lit-and-shaded, not painterly; all material tones are constrained to the runtime `hmf_l` ramp by the semantic-block quantiser. Procedural bump/noise richness reads at ×4–×6 and is mostly averaged away at the 40 px runtime cell.
- 512×512 renders (brief) instead of v2's 768×768; fitted scale compensates (4.04–4.38 render px/source px) and no frame clips its canvas (max attack canvas 99 px × 4.38 ≈ 434 px within 512²).
- Per-direction scale+shift and per-frame ground-plane root offsets remain calibration against 2D source art that is not projection-consistent; one fixed 3D camera and one fixed model, no per-frame rescale.
- Held/airborne split `{0,7,8,13}` vs `{1..6,9..12}` follows PR #21 weapon–body gap measurements; held axe bone-parented at a constant grip transform; airborne axe uses measured centroids/PCA axes with data-driven compact/thin tumble corrections.
- Shadow is a 3D ground-plane ellipse pool rendered in a separate pass and composited behind body/axe, not a painted shadow.
- Preview animation timing (APNG/GIF 120 ms) is a convention only, not source timing.
- No engine replay or runtime BAM rebuild was performed in this pilot.
