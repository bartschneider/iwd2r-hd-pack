# HD-pack sprite pilot — part 5: review sheets over upscaled tiles at zoom 1× / 1.5× / 2× (s29b)

**Date:** 2026-12-21 · **Machine:** Apple M5 Max · **Issue:** thierbig/iwd2r-hd-pack#6
**Branch:** `sprite/pilot-review-sheets` (off upstream/main 55fbd32) · **Policy:** `pipeline/fidelity.md` (creature/equipment animation row)
**Script (repo):** `pipeline/sprite_review_sheets.py` · **Sheets (repo):** `pack/review/sprite-pilot-1/review-sheets/` (~25 MB, 8 PNG)

## What was composed

A real area background plus the sequence-mode x4 sprite master at the frame's true
anchor, rendered at engine zoom 1×, 1.5× and 2×.

| Layer | Input | Notes |
|---|---|---|
| Background (x4) | `~/hd-exp/out/seedvr2/x4/AR1000/area_crop.png` (2048×2048) | SeedVR2 7B INT8 x4 of the pilot-1 512×512 AR1000 crop; **ready-made from pilot 1** — no new SeedVR2 run needed |
| Background (1× baseline) | `~/hd-exp/samples/AR1000/area_crop.png` (512×512) | original 1× crop |
| Sprite (x4) | `~/hd-exp/sprite-pilot/seqvsframe/masters/<creature>/<action>/dir<d>/sequence/frame_NNN.png` | s28b **sequence-mode** masters (body+axe composited on the per-direction union canvas) |
| Sprite (1× baseline) | `~/hd-exp/sprite-pilot/seqvsframe/frames/<creature>/<action>/dir<d>/frame_NN.png` | 1× source composite |
| Anchor / canvas | `~/hd-exp/sprite-pilot/seqvsframe/frames/meta.json` | per-direction `canvas` + `origin` (anchor position in the union canvas); frame top-left = `anchor - origin` (×4 for masters) |

- **Sprite anchor:** x4 `(340, 1800)` = 1× `(85, 450)`, on the clear snow patch left/below
  the AR1000 tower. Same anchor for every tile.
- **Scene window:** 110×110 logical px (`440×440` x4 px) around the anchor,
  `(-220, -328, +220, +112)` x4 px relative to the anchor; covers every sprite
  extent in the sheets (the widest, humanoid attack W, reaches 200 px left and
  304 px above the anchor). Same scene window at all three zoom levels.
- **Zoom convention:** zoom 1× = native x4 HD pixel density (one logical pixel = 4 px);
  zoom 1.5× / 2× = the **whole stack** (background + sprite) resized ×1.5 / ×2 with
  bilinear (approximates GPU linear texture magnification; no Lanczos ringing added).
- **Mirroring:** horizontal flip of the W direction master with the origin mirrored
  (`origin_x' = canvas_w - origin_x`): humanoid `dir 4 W → E`, beetle `dir 2 W → E`.
  This is the engine's mirror rule for NE/E/SE.
- **Pixel formats / files:** PNG RGB, optimised. Sizes 0.8–5.4 MB per sheet; pilot-1
  review sheets are 0.03–7.4 MB each (27 MB total across `pack/review/pilot-1/`), so
  this set (25 MB) is in the same range.

### Committed sheets (`pack/review/sprite-pilot-1/review-sheets/`)

| File | Contents |
|---|---|
| `zoom_human_walk.png` | human fighter `walk`, frame 04, dirs S / SW / W / W→E mirrored × zoom 1× / 1.5× / 2× (4×3 grid) |
| `zoom_human_attack.png` | human fighter `attack_slash`, frame 07 (mid-swing), dirs S / SW / W / W→E mirrored × zoom 1× / 1.5× / 2× (4×3 grid) |
| `zoom_beetle.png` | beetle `walk` dir S & dir W & dir W→E mirrored (frame 08), `attack` dir SW (frame 06) × zoom 1× / 1.5× / 2× (4×3 grid) |
| `strip_human_walk.png` | zoom 1× frame strip: human `walk` dir S and dir SW, frames 0,2,4,6,8 |
| `strip_human_attack.png` | zoom 1× frame strip: human `attack_slash` dir W and W→E mirrored, frames 0,2,5,7,9,12 |
| `strip_beetle.png` | zoom 1× frame strip: beetle `walk` S and W (frames 0,2,4,6,8) and `attack` SW (frames 0,2,4,6,8,10) |
| `contact_sheet.png` | small summary: all 12 creature/action/direction rows × 3 zoom columns (36 thumbnails), each labelled with creature, action, direction and zoom |
| `baseline_original_vs_hd.png` | optional baseline: original 1× sprite over original 1× AR1000 (nearest ×4 display) next to the HD x4 stack at zoom 1×, same window, for human walk S, human attack W and beetle walk W |

## Findings

- **Anchor and layer read are correct.** With `meta.json` origins, body+axe and the
  beetle sit on the snow at the intended foot point across the frames and directions;
  the shadow blob sits under the feet, nothing floats or clips in the window. The axe
  read (weapon length/angle) survives the sequence arm in all sampled frames/directions;
  no invented limb or weapon is visible.
- **Humanoid colour is still the key palette.** The humanoid tiles show s28a's raw
  false-colour palette (green/magenta/cyan), not runtime colours, so colour match
  against the muted blue-grey snow cannot be judged yet — that waits on the
  palette-indexed stage (policy hard gate). The beetle (fixed real-colour palette) is
  judged as-is and reads well: bronze shell over snow/rock, consistent with the tile
  contrast.
- **Zoom 1× and 1.5× hold up; 2× exposes the logical pixel grid.** The sprite alpha and
  shadow are nearest-x4 masks (and the shadow is opaque black), so silhouette and
  shadow edges are hard 4-px stair-steps: 4 screen px per logical step at 1×, 6 px at
  1.5×, **8 px at 2×**. Against the smoothly upscaled SeedVR2 background, at 2× the
  sprite outline and shadow look blocky while the rock/snow detail stays soft-continuous.
  This is the clearest artefact in the set.
- **No colour halo found.** Against the snow there is no visible dark/green fringe
  around the x4 sprite at 1×–2× (the edge problem is the binary nearest-x4 matte and
  blocky shadow, not a colour ring). The sprite interior is also softer than the
  background's invented cracks/rock texture (consistent with s28b's sequence/frame
  sharpness 0.82–0.88×), most visible at 1.5×–2×.
- **Shadow is the weak point over HD tiles.** The pure-black hard-edged blob does not
  participate in the scene lighting and its staircase is more conspicuous the more the
  stack is magnified; a soft/high-resolution shadow matte (or ambient + rim/contact
  shadow pass) is the first fix for zoom > 1×.
- **Baseline (original 1× vs HD x4 at zoom 1×):** the HD stack clearly adds tile detail
  and smoother sprite shading; the original nearest pixels are crisper at the sprite
  silhouette but blockier overall. At zoom 1× the HD sprite does not look pasted on
  scale-wise; at 2× its effective 8× logical blocks break the illusion more than the
  original's 8× blocks because the background around it is no longer blocky.
- **Recommendation for issue #6 (zoom cap):** on this evidence sprites look acceptable
  at zoom 1× and plausibly up to **1.5×**; **2× is not clean** until alpha/shadow are
  produced at higher/soft resolution (or the engine stops upscaling sprite mattes
  nearest). Also repeat the colour judgement with runtime palettes before any sign-off.

## Reproduce

```sh
~/hd-exp/venv/bin/python pipeline/sprite_review_sheets.py
# optional: --out <dir> (default pack/review/sprite-pilot-1/review-sheets)
```

All game-derived images are under `pack/review/sprite-pilot-1/review-sheets/` (never
`pipeline/`); raw masters/backgrounds stay in scratch under `~/hd-exp/`.
