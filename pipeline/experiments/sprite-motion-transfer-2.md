# HD-pack sprite pilot — motion transfer round 2: a CLEAN animation (no floating axe)

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-motion-transfer-2` (off `origin/sprite/pilot-motion-transfer` `61366ba` = PR #28, open) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Scripts (repo):** `pipeline/sprite_attack_variants.py` (A3/A5 study), `pipeline/sprite_motion_transfer_2.py` (beetle motion-transfer run + pack pass + metrics + sheets)
**Metrics (repo copy):** `pipeline/experiments/sprite-motion-transfer-2-metrics.json` (scratch: `~/hd-exp/sprite-pilot/motion-transfer-2-metrics.json`, `motion-transfer-2/{variants.json,run-log.json,prep.json}`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/motion-transfer-2/` — `human_attack_variants_{backslash,jab}_dir{0,4}_{S,W}_x4.png`, `strip_attack_dir{0,2}_{x4,1x,1p5x}.png`, `anim_attack_dir{0,2}.{png,gif}`
**Scratch:** `~/hd-exp/sprite-pilot/motion-transfer-2/{samples/variants,inputs,raw,assets,sheets,variants}` (game-derived / generated images stay in scratch; only review sheets in git). Weights reused from `~/hd-exp/seedvr2/ComfyUI/models/` (no new download, no FLUX-3 / hosted API call).

## Owner feedback answered

> "bro, that wan-animate gif is body horror. the sprite stretches like rubber during the motion because the model does not know what to do with the fact that the axe seems to be floating. honestly I also don't understand what is going on in the source animation. a magic axe maybe? better pick a different animation to test this on"

## Verdict

- **The clean animation does not come out with the rubber-stretch body horror.** Round 2 ran Wan-Animate-2 Arm 1 (source-frames-driven, exact PR #28 graph/weights/settings: 384², 6 steps, seed 12345, cfg 1, shift 5) on the **beetle attack** (`MBETA1`, 13 frames, single body layer, fixed real-colour palette, no weapon), facings S (dir0) and W (dir2). Raw 384² outputs show a coherent horned beetle in all 26 frames: shell, head/horns, six legs stay attached and in proportion; the model moves the horned head/legs slightly between frames without stretching the body. Raw-frame silhouette bbox aspect ratio rel std is **0.063 / 0.030** (dir0 / dir2) vs **0.240 / 0.224** for the PR #28 Arm 1 human axe-toss attack (Arm 2: 0.176 / 0.345) and **0.129 / 0.065** for the PR #28 Arm 1 human walk control. **So yes: the floating/airborne axe was the trigger for the human body horror; a clean non-weapon clip transfers without it.**
- **Human attack variants A3 (backslash) and A5 (jab) are not a clean held-weapon swing either — both also toss/detach the axe.** Extracted from the game install and composited body+weapon at the shared anchor: weapon-body gap exceeds 4 px on **5–12 of 14 frames per direction** in every facing, max gap **18.97 px (A3)** and **14.42 px (A5)** vs **23.77 px (A1)**. A3 is another overhead toss/spin like A1; A5 is a shorter overhead lift then a forward/downward jab with the axe still separated by up to ~14 px. So there is **no human melee variant in the sample that tests a held-weapon swing** — none was run through motion transfer (candidate 1 rejected on evidence, candidate 2 used).
- **The PR #28 human walk was a clean control, with a caveat.** Re-inspecting the Arm 1 walk raw frames: dir0 and dir4 are coherent across 8/10 frames (same painted fighter striding, axe carried in hand, no rubber stretch) — but frames **f00–f01** in both facings show start-of-clip artifacts (dir0 f0–f1: a small detached pale axe-blade smear left of the figure; dir4 f0–f1: smeared limb/axe glitch). From f02 onward both walks are clean. That is far milder than the toss attack, where the body stretches/turns blobby through most of the clip (f02–f09), so the walk remains a valid direct control for "floating axe was the problem" — with the first-frame glitch disclosed.
- **Motion transfer is usable on a normal attack at the body/identity level, not yet as a production sprite.** Beetle outputs are stable in form and palette-contract-clean (**0 membership / 0 transparent / 0 shadow-index violations**, 26 frames, 526,832 opaque x4 px, 0 clipped x4 px; fixed palette so SetRange is n/a) and cost only **48.5 s / 40.7 s** (peak RSS 10.5 GB) on the local MPS stack. But the 1×/1.5× read is a dark repainted beetle with **residual bright-cream specks** around the legs (palette quantisation of soft edge pixels; see gaps), and the motion follows the source only loosely: silhouette IoU **0.522 / 0.399** vs source, centroid err **4.0 / 7.7 px**, consecutive silhouette IoU **0.624 / 0.749** vs source **0.838 / 0.768**, silhouette RGB MAD consecutive **10.7 % / 9.3 %** vs source **4.8 % / 9.0 %**. It beats the PR #28 toss on shape stability, not on motion fidelity.
- **Arm 2 (Blender-driven) was not run for round 2.** The PR #28 Arm 2 driving video came from the human fighter's Blender v3 rig with per-clip hand-keyed walk/attack animation; there is no Blender beetle model or keyframes, and a different clip cannot reuse the human keys. Skipped as required.
- **FLUX-3 hi-res beetle reference: not used (optional, $0.041/image skipped).** Reference used = the existing x4 master `~/hd-exp/sprite-pilot/seqvsframe/masters/beetle/attack/dir{0,2}/frame/frame_000.png`, keyed on white at 82 % height (same placement as PR #28's reference).

## 1. Human attack variants A3/A5 — extraction, composites, trajectories

- Script `pipeline/sprite_attack_variants.py`: loads `CDMB1A3.BAM`+`WQLAXA3.BAM` (backslash) and `CDMB1A5.BAM`+`WQLAXA5.BAM` (jab) from `~/.local/share/iwd2r/game` (read-only), extracts all 9 BAM cycles × 14 frames to `~/hd-exp/sprite-pilot/motion-transfer-2/samples/variants/` (PNG+IDX+palette), composites body over body / weapon over body at the shared anchor on the union canvas, renders the runtime `hmf_l` review strips and measures per-frame weapon-body gap (same code as `sprite_anim_study.py`). Note: `extract_sprite_frames.py`'s byte-identical BAM/BAMC round-trip assertion rejects `WQLAXA5.BAM` (re-encoded bytes differ); the variant script parses the BAM directly, which decodes all 14 frames × 9 cycles cleanly (`WQLAXA5` has one all-transparent placeholder frame: cycle 0 / frame 7, like `WQLAXA1` in back/north views).
- "Weapon detached" rule: nearest weapon-to-body opaque pixel gap **> 4 px** (in-hand/adjacent frames measure 1–3 px; gap is min Euclidean distance in 1× source px).

| attack pair | variant | max weapon-body gap (px) | frames with gap > 4 px, per dir (d0..d8) | selected dir0 S detached frames | selected dir4 W detached frames |
|---|---|---:|---|---|---|
| `CDMB1A1`+`WQLAXA1` | slash / axe-toss (PR #28 sample) | 23.77 | 10, 10, 11, 10, 9, 11, 10, 9, 7 | f2–f6, f9–f12 (toss + recovery) | f2–f6, f9–f12 |
| `CDMB1A3`+`WQLAXA3` | backslash | 18.97 | 9, 8, 8, 9, 9, 11, 12, 10, 9 | f3–f6, f8–f12 | f1–f2, f5–f11 |
| `CDMB1A5`+`WQLAXA5` | jab | 14.42 | 5, 7, 10, 10, 10, 11, 11, 8, 6 | f2–f6 (f7 blank placeholder) | f3–f12 |

- Visual read of the review strips (`human_attack_variants_backslash_dir0_S_x4.png`, `..._dir4_W_x4.png`, and `..._jab_*`): **A3 backslash** = guard, raises/tosses the axe overhead (f4–f5 axe ~19 px clear above the head), swings it down across the body f7–f8, then the axe arcs around his right side f9–f12 → another airborne-toss attack. **A5 jab** = axe lifts overhead f2–f6 (max ~14 px gap at f4), then drives down/forward in front of the body f8–f12 (dir0) or thrusts at arm's length in profile f7–f12 (dir4, ~7–9 px gap) — a thrusting/jabbing variant, not a clean held swing.
- Conclusion: none of A1/A3/A5 is a clean held-weapon human attack. The human melee class simply uses this detached-weapon art style; if a humanoid normal attack is required, the source animation set has to be extended (or the axe handled as the engine's separate weapon layer) rather than picked from A1/A3/A5.

## 2. Beetle attack — what ran

- **Source:** `beetle` `attack` (`MBETA1`, 13 frames, single layer, 5 BAM cycles; S = dir0, W = dir2). Union canvases 62×62 (dir0) and 87×52 (dir2). Source composites from `~/hd-exp/sprite-pilot/seqvsframe/frames/beetle/attack/dir{0,2}/frame_NN.png` (non-shadow true colour, shadow masks excluded).
- **Reference:** `seqvsframe/masters/beetle/attack/dir{0,2}/frame/frame_000.png` (x4 master RGBA 248² / 348×208), composited on flat white 384² at 82 % height bottom-centre.
- **Arm 1 driving:** source non-shadow frames on white, fixed union bbox, **NEAREST** upscale to 82 % height (`inputs/arm1/attack_dir{0,2}/f00..f12.png`) — the PR #21 / PR #28 Arm 1 recipe.
- **Model run:** local ComfyUI 0.49.0 on 127.0.0.1:8188 (server already up from w48a, pid 86335), `WanAnimate2ToVideo` + `WanAnimate2Cache`, `wan_animate_2_int8_convrot.safetensors` + LightX2V 4-step LoRA, umt5 fp8_scaled, clip_vision_h, Wan2.1 VAE, 384×384, 13 frames (length 13 = 4k+1, no padding), 6 steps lcm/simple, shift 5, cfg 1, seed 12345, pose/reference strength 1.0. Prompts: look-only positive (black horned beetle, dark chitin, orange-brown highlights, white background), quality negative, and a beetle-attack motion sentence for `positive_pose` (full strings in metrics `meta.model.prompts` and `run-log.json`).
- **No fresh weight load / download**: server resident; peak RSS 10.54 GB per clip. Wall-clock **48.53 s** (attack dir0 S) and **40.67 s** (attack dir2 W), total 89.2 s.

## 3. Pack pass + scoring (beetle)

- Per-frame foreground key (`sprite_motion_transfer.segment_generated`: border-median flat white background, border-connected + enclosed ≥30 px background components, 1 px binary opening, min component filter) → PR #20 `composite_area_box` scale normalisation against the source non-shadow silhouette → `g_1x_mode`-style palette-first quantise to the beetle's **fixed real-colour palette** `MBETA1.pal` (nearest CIE-Lab over palette indices 2..255, modal palette index per 1× logical pixel, NEAREST ×4) → runtime render = palette RGB (no SetRange ranges, fixed palette) → exact palette membership check.
- No canonical-head anchor and no face/head stability metrics: the beetle has no human face/hair/skin ranges; silhouette consistency replaces them. The human walk control numbers come from PR #28.

### 3.1 Motion & shape

| metric | beetle attack d0 (S) | beetle attack d2 (W) | PR #28 Arm 1 human attack d0 | PR #28 Arm 1 human attack d4 | PR #28 Arm 1 human walk d0 | PR #28 Arm 1 human walk d4 |
|---|---:|---:|---:|---:|---:|---:|
| silhouette IoU mean / min vs source | 0.522 / 0.426 | 0.399 / 0.325 | 0.455 / 0.323 | 0.302 / 0.056 | 0.555 / 0.462 | 0.485 / 0.318 |
| centroid err mean / max (px) | 4.04 / 8.25 | 7.73 / 9.47 | 5.05 / 10.4 | 5.66 / 12.2 | 2.05 / 3.6 | 2.79 / 5.99 |
| gen / source silhouette area rel std (scale flicker) | 0.034 / 0.038 | 0.015 / 0.010 | 0.103 / 0.103 | 0.134 / 0.132 | 0.086 / 0.051 | 0.050 / 0.061 |
| consecutive silhouette IoU gen / source | 0.624 / 0.838 | 0.749 / 0.768 | 0.465 / 0.725 | 0.335 / 0.651 | 0.663 / 0.784 | 0.465 / 0.668 |
| **raw-frame bbox aspect ratio rel std** (before pack pass) | **0.063** (range 0.178) | **0.030** (range 0.201) | 0.240 (range 0.708) | 0.224 (range 0.695) | 0.129 (range 0.344) | 0.065 (range 0.186) |
| raw-frame height / width rel std | 0.050 / 0.031 | 0.034 / 0.026 | 0.101 / 0.151 | 0.100 / 0.110 | 0.093 / 0.093 | 0.032 / 0.080 |
| clipping x4 px total / max frame | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

*(Human columns are PR #28 Arm 1 numbers for context; Arm 2 raw aspect rel std was 0.059/0.075 walk d0/d4 and 0.176/0.345 attack d0/d4 — same pattern.)*

Silhouette consistency (RGB MAD % full scale / luma correlation over common opaque silhouette pixels; all-pairs and consecutive incl. loop wrap):

| clip | generated all-pairs MAD / corr | source all-pairs MAD / corr | generated consec MAD / corr | source consec MAD / corr |
|---|---:|---:|---:|---:|
| beetle attack d0 | 12.08 % / 0.179 | 7.35 % / 0.539 | 10.67 % / 0.240 | 4.80 % / 0.706 |
| beetle attack d2 | 10.81 % / 0.257 | 11.65 % / 0.359 | 9.26 % / 0.366 | 8.99 % / 0.556 |

Reading: the generated beetle keeps its form — area and bbox aspect stay near-constant, clearly unlike the human toss raw frames where the aspect ratio swings ~2–12× more — and its texture/colour consistency is in the same band as the source animation (dir2 slightly better than source on all-pairs MAD). Motion is approximated at body level: the horn/leg beats are looser than the source (lower consecutive silhouette IoU on dir0, lateral offset ~7 px on dir2, bbox x trajectory correlation 0.40/0.97).

### 3.2 Palette / style / cost

| check | beetle arm1 |
|---|---:|
| frames / opaque x4 px | 26 / 526,832 |
| membership / transparent / shadow-index violations | 0 / 0 / 0 |
| SetRange changed-outside / missed | n/a fixed real-colour palette (0 by construction) |
| clipped x4 px total / max | 0 / 0 |
| unique indexed palette colours per frame mean (min–max) | d0 107.5 (61–139) / d2 124.6 (106–141) |
| wall-clock per clip (s): attack d0 / d2 | 48.53 / 40.67 |
| mean / total | 44.60 s / 89.2 s |
| peak server RSS (GB) | 10.54 per clip |
| $ per clip / total | $0.00 / $0.00 (self-hosted MPS, existing weights) |
| model download | 0 GB (PR #28 25.64 GB weights reused) |

## 4. Walk control (PR #28 Arm 1) — what the sheets show

- `motion-transfer/strip_walk_dir0_x4.png` and `strip_walk_dir4_x4.png`: the generated human is a coherent armoured bearded fighter across the clip; axe stays in the right hand; stride, arm swing and carried axe are readable. No rubber body stretch.
- Raw frames: dir0 f00–f01 show a small detached pale axe-blade smear beside the figure; dir4 f00–f01 show a smeared limb/axe start artifact. f02–f09 are clean in both facings. Numbers agree: walk d0/d4 body MAD 6.70/7.49 % (arm1), generated-head corr 0.412/0.196 (arm1) and 0.668/0.429 (arm2), silhouette IoU 0.555/0.485 (arm1) — all better than the toss attack (8.86/7.09 % body MAD, gen-head corr 0.157/−0.005, IoU 0.455/0.302).
- Contrast with `motion-transfer/strip_attack_dir0_x4.png` / `strip_attack_dir4_x4.png` and raw frames: during the toss the torso/arms elongate and shift into thin/blobby silhouettes (dir0 f02–f07, dir4 f05–f09); the head is distorted/small on several frames; that is the "body horror". Direct control supports the owner's diagnosis: the airborne axe animation is the trigger; a clean clip (walk or beetle attack) does not reproduce it.

## 5. Honest gaps

- **1× palette read:** generated beetle frames quantise to the fixed palette's bright cream entries (palette has 19 entries with luma > 180; e.g. frame 06 has ~2.1 % of x4 opaque pixels on bright entries = 400 x4 px). Visually that is bright confetti around the legs at 1×/1.5×, analogous to PR #28's residual steel specks. Raw 384² frames have no such specks; a better key/edge-halo strip or restricting the quantiser to locally dominant source palette entries would remove most. Not a final production sprite.
- **Motion fidelity is approximate:** IoU 0.52/0.40, centroid err 4.0/7.7 px, consecutive silhouette IoU 0.62/0.75 vs source 0.84/0.77; the beetle's horn/lunge is only loosely followed (the model keeps a calm upright beetle and shifts legs/horns). Not frame-exact.
- **Pilot scope:** 2 facings, 1 seed, 384², 6 steps, 13-frame clip, no other directions, no in-engine replay, no FLUX-3 hi-res reference (skipped, optional), no seed/step sweep.
- **Human conclusion is indirect:** the beetle has no weapon and no face; this round shows a clean non-weapon clip avoids rubber stretch, not that a human held-weapon attack works. A3/A5 showed no clean human held-weapon clip exists in this sample's attack art; the engine's separate body+weapon BAM layering remains the recommended route for the human axe.
- **WQLAXA5:** `extract_sprite_frames.py`'s BAM/BAMC byte-roundtrip assertion fails on this resource; variant extraction parsed it directly (frames decode fine). The committed exported sample (`CDMB1A1`+`WQLAXA1`) is untouched.

## 6. Reproduce

```sh
# 1) human attack variants A3/A5 study (extract + composite strips + gap summary)
~/hd-exp/venv/bin/python pipeline/sprite_attack_variants.py \
  --scratch ~/hd-exp/sprite-pilot/motion-transfer-2 \
  --pack-review-dir pack/review/sprite-pilot-1/motion-transfer-2

# 2) beetle attack Wan-Animate-2 Arm 1 (ComfyUI already up on 127.0.0.1:8188)
~/hd-exp/venv/bin/python pipeline/sprite_motion_transfer_2.py \
  --poses attack:0,attack:2 --arms arm1 --res 384 --steps 6 --seed 12345 \
  --out-dir ~/hd-exp/sprite-pilot/motion-transfer-2 \
  --out ~/hd-exp/sprite-pilot/motion-transfer-2-metrics.json \
  --review-dir ~/hd-exp/sprite-pilot/motion-transfer-2/sheets \
  --pack-review-dir pack/review/sprite-pilot-1/motion-transfer-2
# --stage prep | run | post | all; --force re-runs a clip
```

Part of issue #6. PR #28 files/sheets untouched; prior pilot arms untouched.
