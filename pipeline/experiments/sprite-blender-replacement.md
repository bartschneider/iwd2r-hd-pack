# HD-pack sprite — Blender replacement for the first player character (`human_fighter_axe` pilot): pack-ready set + creature coverage map (issue #6, route item 2 step 1)

**Date:** 2026-12-24 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/player-character-blender-replacement` (off upstream/main `5f01d46` = PR #32 merged) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Route decision applied (issue #6, 2026-12-21 22:35):** item 2 — *Blender renders for the player characters first, then the most common monsters; they replace the baseline creature by creature.* This arm is item 2 step 1: the pilot's `human_fighter_axe` Blender rig becomes a pack-ready replacement asset set, and the rest of the creature is mapped.
**Scripts (repo):** `pipeline/sprite_blender_replacement.py` (pack pass: alignment check, `g_1x_mode` → `hmf_l`, baseline-layout writer, coverage/replacement manifests, metrics, review sheets) · `pipeline/blender/sprite_blender_3d_v3.py` (+ `ready` action: `READY_BREATH` / `ready_pose(k)`, `LIVE_ACTIONS` keeps the live scene walk/attack only)
**Metrics (repo):** `pipeline/experiments/sprite-blender-replacement-metrics.json` (scratch copies: `~/hd-exp/sprite-blender-metrics.json`, `~/hd-exp/sprite-blender.md`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/blender-replacement/` — `strip_{walk,attack,ready}_dir{0,2,4,8}_{1x,1p5x,x4}.png`, `strip_{walk,attack,ready}_dir{1,3,5,6,7}_x4.png`, `{walk,attack,ready}_replacement_all_dirs_x4.png`, `head_compare.png` (55 PNGs, 3.6 MB)
**Scratch output (product, not git):** `~/hd-exp/sprite-blender/human_fighter_axe/` — `bifs/<BIF>/<RESOURCE>/{manifest.json,palette.pal,<sequence>/cycleCC_dirDD/frame_NN.idx}`, `replacement.json`, `coverage.json` (765 `.idx` frames, 777 files, 13 MB)
**Ready-sequence renders (scratch):** `~/hd-exp/sprite-pilot/blender-3d-v3/ready/{renders,renders_body,renders_shadow,render_meta_ready.json,render_meta_ready_passA.json,pose_offsets_ready.json,pose_offsets_ready_fit.json}`

## Verdict

- **Asset identity finding first:** the pilot sample calls itself `human_fighter_axe`, animation ID `0x6100 FIGHTER_MALE_HUMAN`, but its body resources are **`CDMB1*`** (dwarf/gnome male fighter body set, 39–45 px tall) and its weapon layer is **`WQLAXG1/WQLAXA1`** (the `WQL` height-code axe drawn for the 0x6100 human body, 57–67 px tall). Engine source `CGameAnimationTypeCharacter` constructor maps `0x6100` → `CHMB` + height code `WQL`, and `CDMB` → `0x6102`/`0x6104` + height code **`WQS`**. `WQSAXG1` block frame counts match the CDMB1 G1 blocks exactly (2,116 slots); `WQLAXG1` has 2,610 because blocks 1–4/7–8 carry human frame counts (e.g. WQL ready 25 vs CDMB body ready 12). Walk (`10` frames) and attack_slash (`14`) happen to have matching counts, which is why the pilot's walk/attack sheets looked plausible. This replacement replaces **exactly the baseline frames of the pilot pair `CDMB1G11/A1 + WQLAXG1/A1`** (plus READY on `CDMB1G1 + WQLAXG1`); if the pack corrects the pair, the same body assets pair with `WQSAX*` (re-point the weapon blanks; nothing else changes).
- **Coverage map (from `CGameAnimationTypeCharacter::SetSequence`, axe loadout = weaponCode 4):** 16 engine sequences (nseq 1–15, 17), **18 BAMs / 324 cycles / 7,678 frame slots** active for the axe loadout (14 body BAMs: 198 cycles / 4,690 slots; 4 weapon BAMs: 126 cycles / 2,988 slots). Full CDMB1 + WQLAX resource family including other-loadout attack variants = **34 BAMs / 558 cycles / 12,178 frame slots** (23 body + 11 weapon) — recomputed from the baseline manifests, equals `inventory.json` for every resource.
  - **Covered by the v3 Blender rig:** `walk` (10 f × 9 dirs; CDMB1G11 + WQLAXG1), `attack_slash` (14 f × 9; CDMB1A1 + WQLAXA1), new **`ready`** (12 f × 9; CDMB1G1 block 1 + WQLAXG1 block 1); `shoot`/`emerge`/`hide` share the exact same BAM cycles (`A1`, `G1` block 1) and are therefore covered too. **6 of 16 axe-loadout engine sequences**; **3 of 15 axe-loadout motion clips** (walk, ready, attack_slash; 27 of 198 active body cycles); **324 rendered frames of 4,690 body slots (6.9%)**.
  - **Remaining baseline-only engine sequences:** `awake`, `cast` (CA odd blocks), `conjure` (CA even blocks), `damage`, `die`, `head_turn` (3 variants), `twitch`, `attack_backslash`, `attack_jab`, `sleep`, plus the two-handed `ready_alt` variant (`CDMB1G13` + `WQLAXG1` block 3) that the axe never uses.
- **Pack-ready replacement written and verified:** 5 resources (`CDMB1G11`, `CDMB1A1`, `CDMB1G1`, `WQLAXG1`, `WQLAXA1`), 54 cycles, **765 baseline frame slots replaced** (324 body composite frames + 441 blank weapon-layer frames), in the baseline layout (`…/<RESOURCE>/<sequence>/cycleCC_dirDD/frame_NN.idx` + `palette.pal` + `manifest.json` copied from baseline with centres/LUTs/hashes/geometry updates). **Every frame passes: 0 palette-membership violations, 0 new colours, 0 transparent/shadow violations, 0 SetRange changed-outside, 0 SetRange missed, 0 x4 nearest-block violations** across 765 frames / 219,251 primary 1× px / 4,251,200 opaque ×4 px / 10.8 MB of `.idx` bytes. An independent read-back audit (file sizes, sha256, NEAREST-4× block constancy, palette index range, anchor containment, LUT/frame-count identity vs baseline, union-canvas recomputation, blank weapon frames all-zero) found **0 issues**.
- **Geometry / anchor contract:** frame boxes expand per frame to `union(baseline frame rect, rendered opaque bbox)` in anchor coordinates (306 of 324 body frames expanded; 18 unchanged; max ×4 frame 248×396 = 62×99 source px); `center_x/center_y = (-left, -top)` keeps each frame's draw top-left at `(anchor_x - center_x, anchor_y - center_y)` exactly — LUTs, frame counts, cycle/dir numbering, palette bytes and `source_idx_sha256` all unchanged from baseline. The source-union crop of v3 clipped 2,241 hi-res attack px and 14,602 hi-res READY px; the pack pass widens the anchor canvas to the rendered silhouette (**clipped_hi_px = 0 on all 324 rendered frames**).
- **New sequence READY (proves the loop):** keyed as a 12-frame standing guard idle (6 breathing keys played there-and-back from the measured source body-area curve), rendered 9 dirs × 12 frames (108 EEVEE + 108 shadow + 108 pass-A body-only, 11.7 s / 10.1 s), per-frame root offsets from source body centroids applied (mean |dx| 0.92 px, |dy| 1.65 px), run through the same `g_1x_mode` → `hmf_l` pack pass: **0 palette/SetRange violations**, silhouette **IoU mean 0.599 / min 0.550** vs source composite.
- **Metrics vs source composite (silhouette IoU / head-zone skin+hair IoU):** walk **0.631 / 0.232** (v3 0.631), attack_slash **0.550 / 0.071** (v3 0.5505; 0.5499 after un-clipping), ready **0.599 / 0.252**. Head/face identity is the **weakest axis**: skin-block IoU is ~0.005–0.006, hair-block drives the proxy; the v3 face reads as a dark hair/beard mass at 1× (source skin ≈13 px/frame in the head zone vs 6.9 generated walk). Honest gaps remain the v3 ones: 11–13% heavier silhouette, darker steely look, 2D lunge/crouch poses approximated, READY source draws only an 11×14 px axe blade peeking behind the body while the 3D axe is held in hand.
- **What replacing a creature means for the rest of the player characters:** 37 distinct PC-class animation IDs are used by 438 CRE files (26.4% of the game's 1,659 CREs; top IDs 0x6100 108, 0x6200 41, 0x6105 36, 0x6102 34, 0x6101 33, 0x6000 31, 0x6500 28, 0x6510 17). Those IDs map onto **36 unique 4-letter body stems × armor codes = 79 stem/armor combos** (1,849 `ANMchar` resources = 36 body stems × 23 BAM slots × armor variants) and 4 weapon height codes (`WQL/WQM/WQN/WQS`, 1,037 `ANMweap` resources). Replacing one body stem×armor combo at the current depth needs a model + 10 more keyed G1 actions + CA + A3/A5 + weapon layers; covering all PC sets is a model/keying pipeline, not a single asset task.

## 1. Coverage map for the character (step 1)

Source: `~/source/iwd2r/src/CGameAnimationTypeCharacter.cpp` — constructor (resource stems/height codes), `SetSequence` (0x6C40B0, cases 1–15, 17), `ChangeDirection` (cycle formula), `EquipArmor` / `Equip1HWeapon` / `EquipWeapon` / `EquipOffHWeapon` (weapon-loadout bindings). Direction model: 9-dir blocks, 9 cycles per block; 16 facings via `MIRROR_BAM=1` mirror (`cycle = 9*seq + dir` for dir ≤ 8, `9*seq - dir + 16` for dir 9..15).

### 1.1 Engine-visible sequences for `CDMB1` (and every `CGameAnimationTypeCharacter` body; axe = weaponCode 4)

| nseq | constant | body BAM (block, cycles) | body frames/dir × dirs | weapon BAM (block) | weapon frames/dir × dirs | status |
|---:|---|---|---|---|---|---|
| 1 | `AWAKE` | CDMB1G19 block 9 (81–89) | 15 × 9 | WQLAXG1 block 9 | 15 × 9 | baseline-only |
| 2 | `CAST` | CDMB1CA random odd block {1,3,5,7} (36 cycles) | 10/20/8/7 per dir (405 slots) | — (weapons hidden) | — | baseline-only |
| 3 | `CONJURE` | CDMB1CA random even block {0,2,4,6} (36 cycles) | 56/29/94/20 per dir (1,791 slots) | — (weapons hidden) | — | baseline-only |
| 4 | `DAMAGE` | CDMB1G14 block 4 (36–44) | 6 × 9 | WQLAXG1 block 4 | 9 × 9 | baseline-only |
| 5 | `DIE` | CDMB1G15 block 5 (45–53) | 19 × 9 | — (weapons+helmet hidden) | — | baseline-only |
| 6 | `HEAD_TURN` | CDMB1G12 block 2 60% / G17 block 7 37% / G18 block 8 3% | 56 / 38 / 46 × 9 | WQLAXG1 blocks 2/7/8 | 65 / 40 / 60 × 9 | baseline-only |
| 7 | `READY` | axe: CDMB1G1 block 1 (9–17); 2H: CDMB1G13 block 3 (27–35) | 12 × 9 (both) | axe: WQLAXG1 block 1; 2H: block 3 | 25 × 9 / 26 × 9 | **covered (axe: CDMB1G1 + WQLAXG1 block 1)**; 2H variant baseline-only |
| 8 | `SHOOT` | CDMB1A1 block 0 (0–8) | 14 × 9 | WQLAXA1 block 0 | 14 × 9 | **covered (same BAM cycles as attack_slash)** |
| 9 | `TWITCH` | CDMB1G16 block 6 (54–62) | 6 × 9 | — (weapons+helmet hidden) | — | baseline-only |
| 10 | `WALK` | CDMB1G11 block 0 (0–8) | 10 × 9 | WQLAXG1 block 0 | 10 × 9 | **covered (v3 walk)** |
| 11 | `ATTACK_SLASH` | CDMB1A1 block 0 | 14 × 9 | WQLAXA1 block 0 | 14 × 9 | **covered (v3 attack)** |
| 12 | `ATTACK_BACKSLASH` | axe: CDMB1A3 block 0 (equip binds a2=A3; 2H A4; dual A8) | 14 × 9 | WQLAXA3 | 14 × 9 | baseline-only |
| 13 | `ATTACK_JAB` | axe: CDMB1A5 block 0 (equip binds a3=A5; 2H A6; dual A9) | 14 × 9 | WQLAXA5 | 14 × 9 | baseline-only |
| 14 | `EMERGE` | same branch as READY (nSequence=7): CDMB1G1 block 1 / G13 block 3 | 12 × 9 | WQLAXG1 block 1 / block 3 | 25 / 26 × 9 | **covered via READY cycles (G1 block 1)**; 2H variant baseline-only |
| 15 | `HIDE` | same as EMERGE | 12 × 9 | same | 25 / 26 × 9 | **covered via READY cycles**; 2H variant baseline-only |
| 17 | `SLEEP` | CDMB1G19 block 10 (90–98) | 15 × 9 | WQLAXG1 block 10 | 15 × 9 | baseline-only |

No case 0 / 16 in `Character::SetSequence` (SEQ_ATTACK 0 is mapped by `CGameSprite::SetSequence` to slash/backslash/jab; default falls into `UTIL_ASSERT`). `AWAKE` calls `DecrementFrame()` after `FrameSet`. Cast/conjure pick a random CA block each call; head-turn picks a random variant by 60/37/3 weights; READY/EMERGE/HIDE start at a random frame for the non-2H branch.

**Equipment-dependent BAMs in the same family (not bound for the one-handed axe, baseline-present unless noted):** two-handed weaponCode 5 → body `CDMB1A2/A4/A6` (weapon `WQLAXA2/A4/A6` absent in `ANMweap`); dual/offhand weaponCode 17/19 → body `CDMB1A7/A8/A9` + weapon `WQLAXA7/A8/A9`, `WQLAXOG1/OA7/OA8/OA9`; special weaponCode 1/2/3 → body `CDMB1SA/SX/SS`. Full detail in `~/hd-exp/sprite-blender/human_fighter_axe/coverage.json` (`engine_sequences`, `equipment_variants`).

### 1.2 Totals and baseline inventory cross-check

| set | BAMs | cycles | frame slots |
|---|---:|---:|---:|
| CDMB1G1 sequence space (10 variant BAMs G1/G11..G19, blocks 0–10 × 9 dirs = 99 exported cycles) | 10 | 99 | 2,116 |
| CDMB1 axe-loadout body (G1 family + CA + A1/A3/A5) | 14 | 198 | 4,690 |
| WQLAX axe-loadout weapon (G1 all 11 blocks 99 cyc + A1/A3/A5) | 4 | 126 | 2,988 |
| **axe loadout total** | **18** | **324** | **7,678** |
| full CDMB1 family (23 BAMs) + full WQLAX family (11 BAMs) incl. other-loadout variants | 34 | 558 | 12,178 |
| baseline inventory `inventory.json` (recomputed per resource) | 23+11 | 279+279 | 5,824+6,354 |

- **G1's 99 cycles:** one 99-cycle G1 BAM = 11 blocks × 9 dirs. Baseline exports only the engine-selected block(s) per body variant (G11→block 0, G1→block 1, G12→2, G13→3, G14→4, G15→5, G16→6, G17→7, G18→8, G19→9+10) = 99 exported body cycles across 10 variant BAMs; weapon `WQLAXG1` has no variant digit and exports all 11 blocks (99 cycles).
- **Covered cycles:** 27 body cycles (walk 9, attack_1 9, ready 9) + 27+18 weapon cycles (WQLAXG1 blocks 0+1, WQLAXA1) = 27 body + 45 weapon = **72 cycles**; **765 frame slots replaced** (body 90 + 126 + 108 = 324; weapon blanked 90 + 126 + 225 = 441).
- **`WQLAXG1` axis caveat:** because the pilot sample pairs a CDMB1 body with the `WQL` weapon layer, READY's weapon block has 25 frames per dir where the body has 12 (engine `FrameSet(nFrame)` indexes the weapon with the body's frame index); the engine-correct `WQSAXG1` has 12. The replacement blank frames carry the baseline weapon LUT untouched (25 entries/dir).

## 2. Pack-ready replacement (step 2)

**Layout (baseline contract, overlay):**

```text
~/hd-exp/sprite-blender/human_fighter_axe/
  bifs/ANMchar/CDMB1G11/walk/cycle00_dir00/frame_00.idx …      (walk composite, 90 frames)
  bifs/ANMchar/CDMB1A1/attack_1/cycle00_dir00/frame_00.idx …   (attack_slash composite, 126 frames)
  bifs/ANMchar/CDMB1G1/ready/cycle09_dir00/frame_00.idx …      (new READY composite, 108 frames)
  bifs/ANMweap/WQLAXG1/{walk,ready}/cycleCC_dirDD/frame_NN.idx (blanked, 90 + 225 frames)
  bifs/ANMweap/WQLAXA1/attack_1/cycleCC_dirDD/frame_NN.idx     (blanked, 126 frames)
  replacement.json   covered sequences, per-resource manifests/hashes/verification, geometry rule, totals
  coverage.json      engine sequence/cycle/frame coverage map + inventory cross-check
```

- **Per resource:** `palette.pal` copied byte-identical from the baseline (`palette_sha256` matches); `manifest.json` is a copy of the baseline manifest with the replaced cycles' frame records updated. Kept unchanged: `resource`, `bif`, `creature`, `sequence_code/variant`, `source` (BAM hashes, palette hash), `palette_model`, `direction_model`, `flags`, `all_cycle_frame_counts`, `all_cycle_lut_starts`, each cycle's `lut`, `frame_count`, `frame_entries`, `dir`, `sequence`, `block`, `bam_direction`, per-frame `frame_entry` + `source_idx_sha256` + `baseline_geometry`. Updated: per-frame `width/height/width_x4/height_x4/center_x/center_y/center_x_x4/center_y_x4`, `idx_sha256`, pixel counts, `verify`, `anchor_rel_rect`, `geometry_expanded`; cycle `sizes/centers/union_canvas`; `exported_cycles` (replaced cycles only), `exported_frame_entries`, `unique_idx_bytes`, `verification`, `replacement` block. WQLAXG1's manifest keeps only cycles 0–17 (walk + ready); its other 9 blocks stay baseline.
- **Body vs weapon:** the v3 renders are body+axe composites, so the indexed composite is the body replacement and the same-sequence weapon-layer frames are all-transparent (zero bytes, baseline geometry/LUT kept). Net draw = composite exactly once. The engine itself hides weapon layers in die/twitch/cast/conjure.
- **Geometry/anchor rule:** frame box = `union(baseline frame rect, rendered opaque bbox)` in anchor coordinates (q1 logical cell includes shadow index 1); `center_x = -left`, `center_y = -top`; draw top-left stays `(anchor_x - center_x, anchor_y - center_y)`. Anchor is preserved; frames never shrink below baseline. 306 of 324 body frames expanded, 18 unchanged; max frame 248×396 ×4 px. Bijective 4×4 blocks: `x4 = NEAREST repeat(q1,4)`.
- **Verification (all 765 frames, per-resource and aggregate in `replacement.json`/manifests):** the `g_1x_mode` checks of PR #17/#18 via `verify_q_frame` mirroring `g3.verify_frame`:

| check | result |
|---|---:|
| frames checked (body 324 + weapon blank 441) | 765 |
| primary 1× px / opaque ×4 px | 219,251 / 4,251,200 |
| `palette_membership_violations` (block id of q1 vs semantic block map) | **0** |
| `transparent_violations` / `shadow_violations` | **0 / 0** |
| `setrange_changed_outside` / `setrange_missed` (7 ranges emulated) | **0 / 0** |
| `x4_nearest_block_violations` (written file vs 1× cell) | **0** |
| ×4 bytes checked | 10,795,488 |
| SetRange expected px by range | metal 120,483 · main_cloth 32,782 · skin 5,107 · leather 44,649 · hair 16,230 · minor_cloth/armor 0 |
| asset audit (size, sha256, 4×4 constancy, index range ⊆ {0,1,4..87}, anchor containment, LUT/count identity, union-canvas recompute, blank frames zero) | **0 issues** |

- **What it would replace in baseline terms:** `CDMB1G11` walk cycles 0–8 (90/90 baseline frames), `CDMB1A1` attack_1 cycles 0–8 (126/126), `CDMB1G1` ready cycles 9–17 (108/108), `WQLAXG1` cycles 0–8 + 9–17 (315 baseline frames blanked; its other 81 cycles untouched baseline), `WQLAXA1` cycles 0–8 (126/126). The other baseline resources for this character (CDMB1G12..G19, G13, CA, A3, A5, SA/SX/SS, WQLAXA3/A5/A7.. etc.) remain baseline-only.

## 3. New sequence READY on the same rig (step 3)

**Engine/source facts:** `CGAMESPRITE_SEQ_READY (7)` for the battle-axe loadout (weaponCode 4) sets `m_currentBamSequence = 1` and resref `CDMB1G1` (block 1, cycles 9–17), weapon `WQLAXG1` block 1; `bRandomFrame = TRUE` starts on a random frame. `CDMB1G1` cycle LUT for dir 0 is `[11,12,13,14,15,16,16,15,14,13,12,11]` — 12 frames = **six breathing keys played there and back** (body bbox fixed at 29×42–44 px, body silhouette area 611→623→611 px = +2%, centroid moves ≤0.3 px). The source weapon layer is an **11×14 px blade sliver** (opaque 24–27 px in dir 0, 27–44 px across dirs) peeking beside/behind the body and drifting ~4 px over the loop — the axe is almost entirely hidden in the 2D art.

**Keying (`ready_pose(k)` in `pipeline/blender/sprite_blender_3d_v3.py`):** honest hand-keyed idle on the existing 20-bone rig — a standing guard stance (feet apart, knees soft, torso upright, both arms slightly out/forward with bent elbows, axe held low in `hand.R` at the constant v3 grip) with a 12-frame `READY_BREATH = [0, .08, .08, .42, .83, 1, 1, .83, .42, .08, .08, 0]` curve derived from the measured source body-area per frame driving chest/spine/hips/shoulders/arms/head and a small root z bob. The axe stays bone-parented (no detach), so its full 3D crescent is drawn where the source draws only a blade peek.

**Render + alignment:** pass A body-only 108 renders (`--skip-full --bodyonly-out`, 10.1 s) → `sprite_blender_replacement.py offsets`: per-frame ground-plane root offsets from measured source body centroid vs body-only rendered centroid at the v3 per-direction alignment, same formula as walk/attack (mean |dx| 0.92 px, |dy| 1.65 px; max 2.05 / 3.66 px; 108 frames) → pass B full EEVEE + shadow pass 9 dirs × 12 frames (`--actions ready --pose-offsets-json`, 108 full renders + 108 shadow renders, 11.7 s total) → same `g_1x_mode` → `hmf_l` pack pass. Renders: `~/hd-exp/sprite-pilot/blender-3d-v3/ready/renders{,_body,_shadow}/ready_dirD_fKK.png`.

**Result:** 0 palette/SetRange violations; silhouette IoU vs source composite **mean 0.599, min 0.550, max 0.687** (by dir: 0 0.573, 1 0.594, 2 0.572, 3 0.575, 4 0.555, 5 0.589, 6 0.676, 7 0.656, 8 0.604); generated/source area 1.115; 0 detached frames; 0 clipped hi-res px. Head skin+hair IoU 0.252 (hair 0.240, skin 0.000).

**What was hard / what a sequence needs (learned):**
- **READY:** body is easy (6-key breathing palindrome, visible in the area curve); the **weapon placement is the hard part** — the 2D art hides it behind the body (blade peek) while the rig has a fixed held grip; matching it would need world-space axe keys (the existing airborne-axe machinery) or back-slung axe handling. The per-direction 2D guard poses differ (arm/axe silhouette changes with facing), a single 3D stance + camera rotation only approximates them.
- **G1/other sequences, rough effort from the source frames:**
  - `T W I T C H` block 6 (6 f): near-static flinch — like READY, cheap (small torso/head jitter).
  - `DAMAGE` block 4 (6 f): torso recoil + axe thrown up/out — needs world-space axe keys (reuse airborne machinery) and hit-reaction lean; medium.
  - `WALK` (done), `ATTACK_SLASH` (done), `A3/A5` (14 f each): same length/layout as A1; reuse the attack table with different arm arcs; medium.
  - `HEAD_TURN` blocks 2/7/8 (56/38/46 f): 2D-painted head/torso turns; 3D head/neck bone rotation + body sway, face painted in profile interpolation cannot be matched; the longest of the G1 set; medium-hard.
  - `AWAKE`/`SLEEP` (blocks 9/10, 15 f each): sleep/kneel-to-stand poses the upright rig has no pose for; hard.
  - `DIE` block 5 (19 f): collapse to lying frames — needs new prone/ground poses (no ragdoll/lying keys in the rig); hardest.
  - `CAST`/`CONJURE` CA (72 cycles; 8 blocks of 56/10/29/20/94/8/20/7 f, no weapon layer): long hand/arm spell gestures; the 94- and 56-frame blocks dominate the remaining frame budget; hard to key honestly without per-frame arm choreography.

## 4. Review sheets + metrics (step 4)

Review sheets (`pack/review/sprite-pilot-1/blender-replacement/`): read **stored replacement `.idx` files back from disk** and place them by their manifest centers on the per-direction anchor canvas (weapon layer blank), rows **source composite (1×, runtime `hmf_l`) | Blender v3 replacement ×4 asset**; zooms 1× / 1.5× / ×4 for dirs 0, 2, 4, 8 and ×4 all 9 dirs for each sequence; `head_compare.png` crops the top 40% of the source body bbox at ×8 for walk d0/4/8 f04, attack d0/4/8 f07, ready d0/4/8 f00.

| metric | walk | attack_slash | ready |
|---|---:|---:|---:|
| rendered frames (9 dirs) | 90 | 126 | 108 |
| silhouette IoU mean / min / max | 0.631 / 0.494 / 0.750 | 0.550 / 0.414 / 0.732 | 0.599 / 0.550 / 0.687 |
| v3 metrics IoU mean (cross-check) | 0.6312 (equal) | 0.5505 (0.5499 here after un-clip) | — |
| gen/src silhouette area | 660.6 / 584.8 px (+13.0%) | 687.4 / 616.8 (+11.4%) | 677.6 / 607.9 (+11.5%) |
| clipped hi-res px | 0 | 0 (v3 crop had 2,241) | 0 (v3 crop had 14,602) |
| head-zone skin+hair IoU mean / min | 0.232 / 0.054 | 0.071 / 0.000 | 0.252 / 0.097 |
| head-zone skin IoU / hair IoU | 0.005 / 0.230 | 0.006 / 0.070 | 0.000 / 0.240 |
| head skin+hair centroid err (px) / skin centroid err | 3.41 / 5.27 | 7.25 / 8.26 | 2.20 / 5.85 |
| head-zone skin px src → gen / hair px src → gen | 13.2 → 6.9 / 50.8 → 68.9 | 31.2 → 8.9 / 46.4 → 16.9 | 10.9 → 7.7 / 53.7 → 56.6 |
| palette / SetRange violations | 0 / 0 | 0 / 0 | 0 / 0 |

**Reading the metrics honestly:**
- **Palette contract is exact** (0 violations on all 324 rendered + 441 blank frames; palette byte-identical; runtime `hmf_l` stays indexed so `SetRange` works unchanged).
- **Silhouette:** same as v3 (heavier layered plates/fauld/hair/crescent axe + 0.5 px outline give +11–13% area); READY sits in the same band despite a different pose (min 0.550 better than attack's 0.414 because the idle is upright and in the calibrated stance band). The pack pass un-clips the axe so attack/ready IoU is marginally lower than the v3 clipped-crop number (0.5505→0.5499; ready 0.6002→0.5992).
- **Face/head identity is weak and this is the metric to watch:** skin+hair IoU 0.23 walk / 0.25 ready is almost entirely the hair mass; skin IoU ~0.005 because the 3D head has small skin patches (forehead/cheeks) and the quantiser maps the rest to hair/leather rays, while the source paints flat tan face blocks (13.2 skin px/frame head zone walk vs 6.9 generated). Attack is worse (0.071) because the lunge moves the head out of the zone and raised arms/hands add source skin px (31.2). At 1×/1.5× the head reads as a dark rounded hair/beard mass; at ×4 the brow/nose/beard planes read. If pack review weighs faces, the next arm is a head/face model pass (see PR #22 face experiments) — this replacement is honest about not solving it.
- `head_compare.png` shows the gap at ×8; the body silhouette, palette blocks and armour/outline read are the strong part.

## 5. What "replacing a creature" means for the rest of the player characters

- **Animation IDs:** `CGameAnimationType.h` defines 48 PC-class IDs in the `0x6000` family: cleric 12 (`0x6000–0x6015`), fighter 12 (`0x6100–0x6115`), mage 10 (`0x6200–0x6215`, no halfling), thief 12 (`0x6300–0x6315`), monk 2 (`0x6500/0x6510`) — race nibble low 0..5 × female bit 0x10. `CGameSprite`/`CInfGame` lists are the same set. **37 distinct PC-class IDs are used by 438 CRE files** (26.4% of 1,659; top: 0x6100 108, 0x6200 41, 0x6105 36, 0x6102 34, 0x6101 33, 0x6000 31, 0x6500 28, 0x6510 17, 0x6210 16, 0x6110 11, 0x6010 8, 0x6300 7). The other 3 of 40 `0x6xxx` IDs with CREs are `0x6402`/`0x6403`/`0x6405` (monk/skeleton/doom-guard).
- **Body resources:** the constructor maps those IDs to **36 unique 4-letter body stems** (human CHMB/CHFB, elf CEMB/CEFB, dwarf CDMB, halfling CIMB, gnome CDMB, half-orc CHMB; female CHFB/CEFB/CIFB; mage/cleric/thief/fighter variants CDMW/CEMW/CHMW/CIFW …; monk CMNK; `CHMM/CHFM` for old 0x5000) × armor codes `'1'..'4'` = **79 stem+armor combos**, 23 body BAM slots each (1,849 `ANMchar` resources in total across 36 stems).
- **Weapon/equipment layers:** 4 height codes `WQL` (human/half-orc male), `WQM` (elf), `WQN` (female), `WQS` (dwarf/gnome/halfling) — 1,037 `ANMweap` resources including axes, swords, bows, polearms and the `O*`/dual/ranged variants; all share the same anchor/false-colour palette model.
- **Art effort to replace the PC set:** one creature animation set = one 3D body model per race/female/armor look (the 79 combos collapse to race/female/monk body models × armor looks; the false-colour palette remap then covers colour variants) + one model per weapon family, and **keying 13 actions** per set (G1 blocks: walk, ready, ready_alt, damage, die, twitch, 3× head_turn, awake, sleep; CA cast/conjure; A1/A3/A5 body+weapon; plus loadout-dependent A2/A4/A6, A7/A8/A9, SA/SX/SS). Current depth: 1 model + 1 weapon, 3 of 15 axe-loadout motion clips keyed **324 of 4,690 axe-loadout body frame slots (6.9%)**. Remaining axe-loadout body BAMs: 11 (CDMB1G12–G19, CDMB1CA, CDMB1A3, CDMB1A5); remaining motion clips: 12 across 10 engine sequences (awake, cast, conjure, damage, die, head_turn, twitch, attack_backslash, attack_jab, sleep). At the v3 render/post cost (~0.16 s/frame EEVEE + 0.013 s shadow + ~0.1 s/frame post at 9 dirs), rendering all 4,690 slots is ~15 min per body set; the real cost is modelling/keying, not render time. Doing every PC body+armor+weapon set is a fleet of models; recommend per-race/model arms with a shared weapon library and the baseline staying the fallback for everything unrendered (as decided in issue #6).

## 6. Reproduce

```sh
cd ~/source/iwd2r-hd-pack-worktrees/s53a
# 1) READY pass A (body-only calibration renders, 108; axe hidden)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v3.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v3/ready/renders \
  --bodyonly-out ~/hd-exp/sprite-pilot/blender-3d-v3/ready/renders_body \
  --align-json ~/hd-exp/sprite-pilot/blender-3d-v3/alignment.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v3/ready/render_meta_ready_passA.json \
  --dirs all --actions ready --skip-full
# 2) READY root offsets from source body centroids
~/hd-exp/venv/bin/python pipeline/sprite_blender_replacement.py offsets
# 3) READY pass B (full EEVEE + shadow, 108 each, with offsets)
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
  --python pipeline/blender/sprite_blender_3d_v3.py -- \
  --out ~/hd-exp/sprite-pilot/blender-3d-v3/ready/renders \
  --shadow-out ~/hd-exp/sprite-pilot/blender-3d-v3/ready/renders_shadow \
  --align-json ~/hd-exp/sprite-pilot/blender-3d-v3/alignment.json \
  --pose-offsets-json ~/hd-exp/sprite-pilot/blender-3d-v3/ready/pose_offsets_ready.json \
  --meta ~/hd-exp/sprite-pilot/blender-3d-v3/ready/render_meta_ready.json \
  --dirs all --actions ready --skip-bodyonly
# 4) pack pass for walk + attack_slash (v3 renders) + ready: assets, coverage, replacement manifest, metrics, review sheets
~/hd-exp/venv/bin/python pipeline/sprite_blender_replacement.py pack
```

Prereqs: Blender 5.3.1, venv `~/hd-exp/venv`, baseline at `~/hd-exp/sprite-baseline`, v3 renders at `~/hd-exp/sprite-pilot/blender-3d-v3/{renders,renders_shadow,renders_body}`, read-only game install `~/.local/share/iwd2r/game`. Deterministic (no RNG in geometry/quantise; alignment refit matches v3 metrics to 0.0 in all 9 dirs).

## 7. Caveats / open items

1. **Pilot sample identity mismatch** (§Verdict): `CDMB1` body is the dwarf/gnome male fighter set paired with the human `WQLAX` weapon layer; engine-correct stems are `CHMB1`+`WQLAX` for 0x6100 and `CDMB1`+`WQSAX` for 0x6102/0x6104. The replacement follows the pilot's actual baseline resources; re-pointing the weapon blanks to `WQSAXG1`/`WQSAXA1` (ready block 1 frames 12/dir) is a small coverage change.
2. **Weapon-in-body composite:** pack format/engine must accept a body-resource frame that contains the weapon (weapon layer blanked) or later split body/axe renders into separate layers; current pack format proposal doesn't exist yet (`pack/README.md`).
3. **Geometry expansion:** 306 of 324 body frames are larger than baseline (anchor preserved, centre = -left/-top), max 62×99 source px vs baseline per-frame body bbox; a pack/engine loader must use the manifest frame geometry + centers (as baseline does), not assume baseline frame sizes.
4. **Face/head identity** is weak (skin IoU ~0.005, dark hair/beard mass at 1×); v3's heavier silhouette (+11–13%), darker steely look, 2D lunge/crouch approximation, and READY's hidden-vs-held axe remain.
5. **8 more sequences for this character** (10 engine sequences baseline-only: awake, cast, conjure, damage, die, head_turn, twitch, backslash, jab, sleep) + other loadout variants (2H, dual, special) + other PC bodies/weapons; estimated effort per sequence in §3.
6. No engine replay/runtime BAM rebuild was run in this arm; verification is the indexed/frame contract (palette, SetRange, anchor, geometry, layout), not a live engine draw test.
