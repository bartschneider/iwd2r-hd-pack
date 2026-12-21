# HD-pack sprite pilot — combined report and recommendation (issue #6)

**Date:** 2026-12-21 · **Machine:** Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3 (26C62)
**Issue:** thierbig/iwd2r-hd-pack#6 — *Sprite pilot: can upscaled creature animations hold up next to HD tiles?*
**Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row) · **Goal:** `~/source/iwd2r/docs/hd-plan.md` § *Sprites: the weak point, piloted first*
**Evidence (five arms):** part 1 frames [PR #8](https://github.com/thierbig/iwd2r-hd-pack/pull/8) · part 2 sequence-vs-frame [PR #9](https://github.com/thierbig/iwd2r-hd-pack/pull/9) · part 3 normals [PR #7](https://github.com/thierbig/iwd2r-hd-pack/pull/7) · part 4 palette-indexed [PR #11](https://github.com/thierbig/iwd2r-hd-pack/pull/11) · part 5 review sheets [PR #10](https://github.com/thierbig/iwd2r-hd-pack/pull/10)

Text only; all game-derived images live under `pack/review/` (PR #10) or scratch `~/hd-exp/sprite-pilot/`.

## Verdict

- **Target: a deliberately lower detail target than the upscaled scenery — sprites do not match it.**
  SeedVR2 x4 sequence output reads correctly at 1× and 1.5× (silhouette, anchor, layer order, axe read all
  preserved, no invented limbs or weapons, no colour halo), but it stays softer than the invented
  cracks/rock texture of the x4 tiles (x4 sharpness 0.82–0.88× frame-by-frame), and the dominant defects —
  12-level palette banding on the humanoid, hard nearest-x4 alpha and an opaque-black shadow blob — are
  structural, not tunable. The HD pack should advertise sprites as *cleaned-up, smoother originals at a
  capped zoom*, not as scenery-matched art.
- **Highest clean zoom-in: 1.5× until memory. Set `Zoom Max` to 1.5× for now.** 1× and 1.5× read
  correctly; 2× exposes the logical pixel grid — the nearest-x4 alpha and opaque-black shadow become hard
  8-screen-px stair-steps against the smooth SeedVR2 background. 2× becomes viable only after alpha and
  shadow are produced with a soft/higher-resolution matte (with that fix, re-run the 2× gate).
- **Lighting: yes, sprites need the simpler model — ambient plus rim light and soft contact shadows,
  not full normal-mapped lighting.** Replace the opaque-black blob with a soft/high-res contact shadow;
  per-animation normal maps are usable only *after* the cyclic temporal filter (it cuts flicker ~63–67 %
  in every direction) and even then are low-relief monocular estimates that need hand retouch before they
  carry torchlight.
- **Pipeline shape:** sequence mode is the throughput default (9.2× faster, 37 min vs 5.6 h per 10k
  frames), plain nearest-within-block indexing is the palette stage (colour-range fidelity is exact), and
  humanoid 12-level banding is accepted as the cost of keeping runtime recolouring — with fixed-block
  palette optimisation as the one pack-side mitigation.

## 1. Creatures and cycles (part 1, PR #8)

Two creatures chosen to exercise both palette models, 361 frames, 28 BAM cycles, 577 extracted 1× frames:

| Creature | Role | Animation (frames/dir) | Directions | Palette model |
|---|---|---|---|---|
| `human_fighter_axe` | humanoid core PC, body + weapon layers | `walk` (10, `CDMB1G11`+`WQLAXG1`); `attack_slash` (14, `CDMB1A1`+`WQLAXA1`) | 9 BAM cycles → 16 facings via mirror | 7 runtime colour ranges (metal, minor_cloth, main_cloth, skin, leather, armor, hair — 12 entries each, indices 4–87) |
| `beetle` (0xE000) | fixed-palette monster contrast | `walk` (16, `MBETWK`); `attack` (13, `MBETA1`) | 5 BAM cycles → 16 facings via mirror | fixed real-colour palette, no `SetRange` |

Facts that matter downstream: frames do not share a canvas (each has its own signed centre; body and axe
share one anchor and the axe draws on top); index 0 is transparent, index 1 is the opaque-black shadow;
humanoid PNGs are in the false-colour key palette until runtime `SetRange`; all six BAMs round-trip
decode→re-encode byte-identically; mirroring flips a normal map's x component. Only the humanoid slash
variant A1 was exported — backslash A3 and jab A5 have the same shape.

## 2. Sequence vs frame-by-frame (part 2, PR #9)

SeedVR2 7B INT8, 1 step, cfg 1.0, seed 959948902156062, lanczos x4, tile 512/128, MPS; same recipe both
arms; 28 sequences / 361 frames.

- **Throughput: 9.2× faster.** 79.2 s sequence vs 724.9 s frame-by-frame (0.22 vs 2.01 s/frame; 5.8–11.8×
  per sequence); peak footprint 14.0 GB both modes (already the installed video path — stock ComfyUI
  0.49.0 SeedVR2 nodes, no custom nodes). Extrapolates to ~37 min vs ~5.6 h per 10k average frames.
- **Shimmer is only modestly reduced, and not universally.** Static-source flicker (x4, source-identical
  opaque pixels) action means, frame → sequence: human walk 7.78 → 5.82 % (−25 %), human attack
  7.14 → 6.15 % (−14 %), beetle walk 1.88 → 1.46 % (−22 %), beetle attack 1.75 → 1.98 % (+13 % worse).
  At 1× delivery the effect flips sign on both attacks (human 4.46 → 5.11 %, beetle 1.19 → 1.37 %).
  Absolute humanoid flicker stays 5–8 %, far above the policy's proposed >1 % alarm, in both arms.
  Sequence mode is not a temporal lock.
- **Detail cost.** 1× SSIM vs source, frame → sequence: human walk 0.955 → 0.867, human attack
  0.985 → 0.962, beetle walk 0.943 → 0.941, beetle attack 0.946 → 0.921. x4 high-pass sharpness falls to
  0.86× / 0.82× / 0.88× / 0.97×. Sequence output is softer on fast humanoid motion (temporal latent
  smoothing, not purely less noise). Beetle attack loop wrap is imperfect: sequence last→first MAD is
  2.5–3.6× source (source closes almost exactly).

## 3. Normal maps per animation (part 3, PR #7)

Depth Anything V2 Small (Apache-2.0, 99 MB, MPS) on human body+axe, all 9 directions; per-animation
cyclic Gaussian filter over normal vectors, σ = 1.0 frame, wrapping the loop seam. Pooled result:

| Action | raw normal Δ | filtered normal Δ | reduction | raw lighting-factor Δ | filtered Δ | reduction | wrap raw → filtered |
|---|---:|---:|---:|---:|---:|---:|---|
| walk (10 f) | 5.93 °/f | 1.97 °/f | −66.8 % | 3.16 % | 1.06 % | −66.6 % | 6.41° → 1.77° |
| attack_slash (14 f) | 8.14 °/f | 3.04 °/f | −62.6 % | 4.44 % | 1.61 % | −63.7 % | 7.05° → 2.77° |

Every direction improves (59.5–69.3 % lower normal delta); the seam no longer pops. On the full shaded
sprite, motion dominates (walk 8.74 → 8.55 %, attack 10.22 → 9.99 %): the filter removes *lighting*
flicker, not pose change. Limits: monocular depth on 33–118 px key-palette sprites gives low-relief
normals (mostly +Z) needing hand retouch; beetle not tested; mirrored facings must flip x.

## 4. Palette-indexed finalisation and colour-range cost (part 4, PR #11)

All 28 sequence-mode x4 masters (361 frames, 5.11 M opaque non-shadow x4 px) indexed back to the creature
palettes by plain nearest within the source index block.

- **Structure: exact.** 0 block-membership, transparent or shadow violations. `SetRange` emulation on all
  216 human frames × 7 ranges changes exactly the source-range pixels (`changed_outside = 0`,
  `missed = 0`) — colour recolouring is preserved exactly. Beetle has no runtime ranges.
- **Cost — humanoid is large.** x4 vs RGB master: walk MAE 21.47/255 (8.42 %), ΔE00 mean 8.73 / p95 30.69,
  luma SSIM 0.575; attack MAE 19.53 (7.66 %), ΔE00 8.07 / 27.02, SSIM 0.615. Flat adjacent pairs jump
  0.99 → 55.91 % (walk) / 2.18 → 56.36 % (attack); ~51 % of master gradient pairs collapse flat. The
  cause is structural: `CVidPalette::SetRange` fixes 12 slots per material range, so the smooth master
  (8–11k colours/frame) can only posterise to 12 shades per range.
- **Cost — beetle is cheap.** Walk MAE 2.71 (1.06 %), ΔE00 1.45, SSIM 0.805; attack 2.82 (1.11 %),
  ΔE00 1.52, SSIM 0.793; new harsh edges negligible (≤0.014 %). 1× MAE 0.55 % / 0.51 %.
- **Variants rejected.** Unconstrained global nearest improves human walk to ΔE00 4.51 / SSIM 0.714 but
  moves 41.6 % of pixels across blocks and 35.6 % of range pixels out of their range — breaks
  recolouring. Ordered dither trades banding for stipple, worse x4 ΔE00/SSIM and more flicker. Indexing
  is neutral on static flicker (inherited from the master, 5.7–6.1 % human).
- **Pack-side headroom:** the ~20 % of humanoid pixels in the fixed block (88–255 + 2–3) can be
  repaletted/reclaimed; the seven 12-entry ranges cannot exceed 12 shades pack-side.

## 5. Review sheets over upscaled tiles (part 5, PR #10)

SeedVR2 x4 AR1000 area crop with sequence-mode x4 masters at their true anchor, whole stack scaled
together to zoom 1× / 1.5× / 2×; committed in `pack/review/sprite-pilot-1/review-sheets/` (PR #10).

- **1× and 1.5× hold.** Anchor, body+axe alignment and shadow-under-feet are correct across directions;
  the axe read survives; no invented limb/weapon; sprite scale does not look pasted on.
- **2× exposes the logical pixel grid.** Nearest-x4 alpha and the opaque-black shadow become hard
  4-px steps (8 screen px at 2×) against the smooth SeedVR2 background. This is the clearest artefact.
- **No colour halo/fringe** at 1×–2×; the edge problem is the binary matte and blocky shadow, not a ring.
- **Shadow is the weak point** over HD tiles: a hard black blob that ignores scene lighting; a
  soft/high-resolution shadow matte (or contact shadow pass) is the first fix for any zoom > 1×.
- **Caveat:** the humanoid was still shown in the raw key palette (green/magenta/cyan), so colour match
  against the muted snow is *not judged* — it waits on the palette-indexed stage and runtime palettes.
  The fixed-palette beetle reads well (bronze shell consistent with tile contrast).

## What the numbers imply

1. **Lower target, not scenery-matched.** The model structurally reconstructs sprites well (identity,
   motion, layering, silhouette preserved) but cannot manufacture scenery-level micro-detail from 27–86 px
   sprites without inventing it, and the engine format caps the humanoid at 12 shades per recolourable
   range. Accepting banding is the price of runtime recolouring; the honest product claim is a smoother,
   higher-res original at capped zoom.
2. **Zoom Max = 1.5×.** 2× is blocked by matte/shadow resolution, not by the RGB upscale. Revisit 2× only
   with a soft alpha/shadow pass.
3. **Sequence mode is a throughput tool, not a quality fix.** Its shimmer gain is 14–25 % on 3 of 4
   actions and reverses on beetle attack; the >1 % flicker alarm is tripped in both arms. Ship sequence
   as default for the full pass and manage temporal noise with the normal filter + review, not with the
   video model alone.
4. **Normal filter is worth keeping** (~2/3 flicker cut, wrap seam fixed), but normals are candidate
   maps for retouch, not final art — consistent with choosing a simpler sprite lighting model.
5. **Palette stage is solved structurally, costly visually on humanoids.** Exact `SetRange` fidelity is
   non-negotiable under the policy; 12-level banding on humans is accepted, fixed-block repalette is the
   only cheap improvement.

## Recommendation

- **Sprite detail target:** deliberately lower than the upscaled scenery. Sequence-mode x4 master,
  palette-indexed plain nearest-within-block, delivered at 1× native density; do not market sprites as
  matching HD tiles.
- **`Zoom Max`: 1.5×** (candidate). 1× and 1.5× approved on this evidence; 2× rejected until alpha and
  shadow have a soft/higher-resolution matte.
- **Lighting:** simpler sprite model — ambient + rim light + soft contact shadows replacing the
  black index-1 blob. Normal maps: adopt the per-animation cyclic σ=1.0 temporal filter as the candidate
  layer, hand-retouch low-relief maps, and do *not* commit to full normal-mapped sprite lighting yet
  (validate on the beetle palette case and in-engine first).
- **Full pass pipeline:** sequence mode throughput default, palette-indexed stage mandatory, per-animation
  normal map + temporal filter, soft shadow matte, review gates per zoom.

**Caveats:** humanoid colour was judged on the key palette, not runtime palettes (pre-recolour); no
in-engine replay yet; attack tested on slash A1 only; mirrored facings reuse exported cycles; beetle not
tested for normals; scratch master has a known `weapon_axe` role-check bug affecting 20 weapon pixels on
3 human attack frames (fix before regenerating masters); all timings on one M5 Max with warm server.

## What the full pass would change

- **Palette-indexed path:** replace plain nearest with fixed-block (88–255 + 2–3) palette
  optimisation first; per-creature palette build; verify under ≥6 runtime palettes plus tint/fade before
  sign-off; fix the `weapon_axe` role check in frame preparation.
- **Sequence-mode throughput:** batch direction cycles, remove the ~1.4–1.7 s fixed per-sequence
  overhead where possible; estimate ~37 min per 10k frames at current sizes; loop-seam fix or review for
  beetle attack; consider frame-by-frame or x2 for hero directions if the softness is rejected in review.
- **Per-animation normals:** extend the cyclic filter to the beetle and all creature palettes; retouch
  low-relief maps; bake x-flip for mirrored facings; define normal-map delivery format with the engine.
- **Review gates per zoom:** freeze 1×/1.5× gates on real runtime palettes and motion loops; gate 2×
  behind the soft alpha/shadow matte; run blind review and per-resource ledger entries under
  `pipeline/fidelity.md`.

## Open questions for thierbig

1. Do you accept a deliberately lower sprite target (marketed as cleaner originals at 1.5× zoom), or
   should the pack try to match scenery detail with x2/hand retouch on hero creatures?
2. Is `Zoom Max` = 1.5× acceptable for phase 2, with 2× deferred behind a soft alpha/shadow engine path?
3. Are you willing to keep runtime recolouring at 12 shades per range (humanoid banding), or consider a
   pack/engine-side palette or sidecar route to recover gradient detail?
4. Sprite lighting: ambient + rim light and soft contact shadows as the default, with per-animation
   normals opt-in after retouch — or mandatory normals for all sprites?
5. Full pass scope: all three humanoid attack variants (slash/backslash/jab), or A1 as representative?
6. Does the engine need a soft/higher-res shadow matte format from the pack to unlock zoom > 1.5×?

## Reproduce

- Frames: `pipeline/extract_sprite_frames.py` (`pipeline/experiments/sprite-frames.json`)
- Sequence vs frame: `pipeline/seedvr2/run_sequence.py` (`pipeline/experiments/sprite-seqvsframe.md` in PR #9)
- Normals: `pipeline/sprite_normals.py` (`pipeline/experiments/sprite-normals.md` in PR #7)
- Palette stage: `pipeline/sprite_palette.py` (`pipeline/experiments/sprite-palette-indexed.md`, `sprite-palette-indexed-metrics.json` in PR #11)
- Review sheets: `pipeline/sprite_review_sheets.py` (`pack/review/sprite-pilot-1/review-sheets/` in PR #10)
- Scratch copies: `~/hd-exp/sprite-pilot/{frames,seqvsframe,normals,palette-indexed,review-sheets,final-report}.md`
