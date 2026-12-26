# HD-pack sprite — PST:EE Forever upscaled Icewind Dale creatures test: cyclops `MCYC` (issue #30)

**Date:** 2026-12-26 · **Issue:** thierbig/iwd2r-hd-pack#30 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `creatures/pst-ee-forever-test` (off upstream/main `a9cf601`) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Script (repo):** `pipeline/pst_ee_forever.py` (HDS decoder, MCYC audit, palette/I2C/flicker metrics, review sheets, test I2C writer)
**Metrics (repo):** `pipeline/experiments/pst-ee-forever-metrics.json` (scratch copy: `~/hd-exp/pst-ee-forever-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/pst-ee-forever/` — 9 PNGs + `sheets.json` (22 MB, derived game art for review only)
**Scratch (product, not git):** `~/hd-exp/pst-ee-forever/` — `hds/MCYC*.HDS` (24 files, 208.4 MB, from `b5635/pst-ee-forever-assets` `stash/pst-encounters-hd-sprites`), `i2c_test/{MCYCWK,MCYCWKE,MCYCA1,MCYCA1E}.I2C`, `audit.json`, `metrics.json`

## Verdict

- **The `.HDS` format is understood and decodes cleanly.** It is a `HDS1` container (`<4sHBBHHIIIII` header, frame table `<HHhhII`, cycle table `<HH`, u16 lookup) whose per-frame streams are zstd-compressed **DXT5 x4 RGBA** images followed by an x1 RGBA low-pass. Each HDS frame stores the original 1x BAM frame's width/height/centre; the HD canvas is `(w+2*margin)*scale × (h+2*margin)*scale` with `scale=4`, `margin=1`, anti-aliased alpha and **no shadow index** (the low-pass confirms it is the body only: 99.7 % of source body pixels alpha>127, 1.5 % of shadow pixels).
- **Geometry and tables line up for the cyclops walk and attack.** `MCYCWK`, `MCYCWKE`, `MCYCA1`, `MCYCA1E` have frame tables, cycle tables and LUTs **identical** to the game's BAMs (150/90 frames, 5/8 cycles, 150/90 lookup entries; 8 stored directions = base cycles 0–4 + E cycles 5–7, 30 frames each). Every frame's width, height and centre equals the BAM's. All 480 decoded frames (walk 240 + attack_1 240) align: 1x silhouette IoU **0.9942 mean / 0.9902 min**, area ratio **1.0046** (0.46 % larger), centroid drift **0.087 px mean / 0.274 max**, bbox drift **≤ 1 px**. 4x IoU is 0.784 mean because the HDS edge is anti-aliased against blocky nearest x4 source pixels, not because of a placement error.
- **Colour is true-colour and fits the BAM's own palette closely.** On source body pixels the raw HDS block mean differs from the source palette colour by **9.59/255 RGB Euclidean mean** (median 8, p95 22; channel MAE R 6.01, G 3.95, B 4.24; signed drift +1.15 R, +0.34 G, −1.13 B = slightly warm). Every MCYC BAM has its own 256-colour fixed palette (base and E share one; palettes differ per animation). Re-indexing every opaque HDS pixel to the **nearest of that BAM's palette entries 2..255** gives a distance of **4.38/255 mean, 4 median, 9 p95** — visually very close to the raw DXT5 frame (see the 8x detail sheets) and it produces **no new colours** because the output is palette indices. The issue's recolouring worry does **not** apply to these 18: all 454 IWD2 resources across the 18 prefixes are `palette_model: fixed` in the baseline inventory; MCYC's animation ID `0xE100` runs in `CGameAnimationTypeMonsterIcewind`, whose constructor sets `m_falseColor = FALSE` and never calls `SetRange`.
- **The big caveat is temporal noise / flicker on static pixels.** On source pixels where consecutive frames are identical body pixels (541,339 px over 464 transitions), the raw HDS frames still change by **3.62/255 per channel** on average (walk 3.57, attack 3.67); raw frame-to-frame motion energy is 1.08× walk / 1.04× attack the source's (slightly more change than source). After palette re-indexing this noise is amplified by the dense per-animation palette: **93.3 %** of static source pixels have at least one of their 16 HD x4 pixels flip palette index between frames (**72.2 %** of HD pixels change index; transparency flips 1.3 % walk / 2.2 % attack of blocks; static-transparent silhouette flips 0.25 %). The rendered palette-colour change on those static pixels has **max-channel MAE 9.16/255, p95 25, 15.2 % of pixels >16, 3.0 % >32**. At 1x display the 30-frame contact strips look steady, but at 4x in motion one should expect subtle shimmer; this needs a temporal-stabilising quantiser (or temporal median/hysteresis on unchanged pixels) before the I2C pack would pass the policy's static-source flicker alarm. The EPX baseline has 0 flicker by construction.
- **Shadow is not in the .HDS.** The raw HDS sheets show the cyclops without ground shadow. Restoring the source BAM's index-1 shadow mask (nearest x4) in the I2C test keeps the original shadow exactly 4× in pixel count; EPX-upscaling the shadow mask instead would match the baseline's shadow edge shape. A pack conversion must restore index 1 because the game draws it with the frame.
- **The inert `.I2C` route works with the HDS canvas.** Test I2C files for `MCYCWK`, `MCYCWKE`, `MCYCA1`, `MCYCA1E` were written in `pack_creatures.py`'s `I2C1` layout and read back with **0 issues**: header `I2C1`, frame count 150/90/150/90, scale 4, transparent 0; each record keeps the BAM's original width/height/centre, sets the pack image to the HDS padded canvas `(w+2)*4 × (h+2)*4` with centre `(cx+1)*4, (cy+1)*4`, and the zlib payload matches the quantised+shadow indexed image. This is the format's "image larger than 4× with own centre" case. No engine loader for I2C is present in the local iwd2r source checkout, so this is a file-contract test, not a live draw test.
- **Cost:** the HDS → I2C files compress worse than EPX despite larger canvases, because the true-colour-derived palette indices are noisy: `MCYCWK` 10.24 MB vs 3.62 MB EPX I2C (2.83×), `MCYCWKE` 5.99 vs 2.13 MB (2.81×), `MCYCA1` 10.87 vs 3.68 MB (2.95×), `MCYCA1E` 6.83 vs 2.31 MB (2.96×). The 20 MCYC baseline I2Cs total 39.6 MB; extrapolating the ~2.9× ratio to all 20 MCYC resources is ~115 MB (zlib 6, no dedupe across files).
- **Verdict: usable in principle for the 18 (all fixed-palette) creatures, but not pack-ready as-is.** Permission from the author is still required (issue #30: "keep these files out of the pack until the author has said yes"); the art is true-colour and needs the palette + temporal pass; MCYC's walk/attack and most animations map exactly, but `MCYCSD/SDE` (head_turn) do not (frame count and hold timing differ). If permission and a stabilising quantiser land, this is a strong candidate for the big fixed-palette monsters (cyclops first) on top of the baseline, not a replacement for the baseline route. Only MCYC headers were decoded; the other 17 need the same table audit before claiming them.

## 1. `.HDS` format (worked out from the author's repo)

Source: `tools/site/render.py` (`class Hds`, `dds_rgba`), `tools/packing.py` (`slots`, `unpack`), `tools/catalog.py` (frame-size check). Confirmed against the 24 `MCYC*.HDS` files (208.4 MB).

```text
header (32 B, little endian) <4sHBBHHIIIII:
  0  "HDS1"   4 version (1)   6 u8 scale (4)   7 u8 margin (1)
  8  u16 frame count          10 u16 cycle count
  12 u32 frame table offset   16 u32 cycle table offset
  20 u32 lookup offset        24 u32 lookup length (u16 entries)   28 u32 crc
frame table at o_frames, 16 B each <HHhhII:
  u16 width, u16 height, s16 centre_x, s16 centre_y (the ORIGINAL 1x BAM frame's)
  u32 stream offset, u32 stream size
cycle table at o_cycles, 4 B each <HH:
  u16 frame count, u16 lookup start
lookup at o_lookup: u16 frame-entry indices
each frame stream (zstd 28 b5 2f fd; older files zlib):
  DXT5 block data for (w+2*margin)*scale x (h+2*margin)*scale RGBA
  then fw*fh*4 bytes of x1 RGBA low-pass (fw=w+2*margin, fh=h+2*margin)
```

- MCYC files are `version 1, scale 4, margin 1`; all 24 MCYC streams are zstd. HD canvas sizes are e.g. 480×628 for a 118×155 source frame (source ×4 = 472×620 plus a 4 px border).
- HD alpha is anti-aliased (249 distinct alpha values on frame 0) and carries DXT5 block-compression colour bleed; it is not an indexed palette image and has no shadow entry. The x1 low-pass is a blurred RGBA companion (on frame 0 its 1x body mask vs source opaque IoU 0.989, but its colours are 13.8/255 Euclidean from source vs 8.1 for the HD block mean — overall HD vs source is 9.59), so the HD x4 DXT5 stream is the one to keep.
- `stash/pst-encounters-hd-sprites` holds **545 `.HDS` files** matching the 18 IWD2 prefixes; the stage site just renders selected assets with before/after sliders.

## 2. Files for the 18 prefixes and MCYC vs IWD2 tables

### 2.1 File inventory (PST stash vs IWD2 baseline inventory)

454 IWD2 resources exist across the 18 prefixes (from `~/hd-exp/sprite-baseline/inventory.json`); 545 PST `.HDS` files match; **452 common (99.6 % of IWD2 resources), 2 missing, 91 extra**. Only `MELWTW`/`MELWTWE` are missing. Extras are cast/spell `CA/CAE/SP/SPE` pairs (IWD2 has no such resources for most monsters), plus `MGFI` weapon/`S` variants (12), `MLI2` variants (16) and `MUMB` G1/G2 blocks (13). All 454 IWD2 resources across the 18 prefixes use fixed real-colour palettes (no false-colour ranges).

| Prefix | Creature | IWD2 resources | PST files | Common | Missing | Extra | IWD2 palette model |
|---|---|---:|---:|---:|---:|---:|---|
| MBBM | Black beetle | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MBET | Copper beetle | 18 | 22 | 18 | 0 | 4 | fixed 18 |
| MBFI | Fire beetle | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MBRH | Rhinoceros beetle | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MCYC | Cyclops | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MELE | Earth elemental | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MELF | Fire elemental | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MELW | Water elemental | 20 | 22 | 18 | 2 | 4 | fixed 20 |
| MGFI | Fire giant | 52 | 64 | 52 | 0 | 12 | fixed 52 |
| MGFR | Frost giant | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MGIR | Iron golem | 26 | 26 | 26 | 0 | 0 | fixed 26 |
| MGVE | Verbeeg | 20 | 24 | 20 | 0 | 4 | fixed 20 |
| MHAR | Harpy | 24 | 24 | 24 | 0 | 0 | fixed 24 |
| MHIS | Histachii | 22 | 26 | 22 | 0 | 4 | fixed 22 |
| MLI2 | Lizard man | 68 | 84 | 68 | 0 | 16 | fixed 68 |
| MREM | Remorhaz | 18 | 22 | 18 | 0 | 4 | fixed 18 |
| MUMB | Elder umber hulk | 24 | 37 | 24 | 0 | 13 | fixed 24 |
| MYET | Tundra yeti | 22 | 26 | 22 | 0 | 4 | fixed 22 |
| **Total** | | **454** | **545** | **452** | **2** | **91** | **all fixed** |

`missing_in_pst`: MELW `MELWTW`, `MELWTWE`. Extras by prefix are in `metrics.json` → `audit.prefixes`.

### 2.2 MCYC `.HDS` header/table audit vs the game's BAMs

| Resource | HDS frames/cycles/lookup | BAM frames/cycles/lookup | Frames order + sizes/centres | Cycle table | LUT |
|---|---|---|---|---|---|
| MCYCWK | 150 / 5 / 150 | 150 / 5 / 150 | equal | equal | equal |
| MCYCWKE | 90 / 8 / 90 | 90 / 8 / 90 | equal | equal | equal |
| MCYCA1 | 150 / 5 / 150 | 150 / 5 / 150 | equal | equal | equal |
| MCYCA1E | 90 / 8 / 90 | 90 / 8 / 90 | equal | equal | equal |
| MCYCA2 | 150 / 8 / 153 | 150 / 5 / 150 | equal | +3 one-frame placeholder cycles | differs only there |
| MCYCA2E | 90 / 8 / 95 | 90 / 8 / 90 | equal | empty E cycles become 1-frame | differs only there |
| MCYCSC | 75 / 8 / 78 | 75 / 5 / 75 | equal | +3 one-frame placeholder cycles | differs only there |
| MCYCSCE | 45 / 8 / 50 | 45 / 8 / 45 | equal | empty E cycles become 1-frame | differs only there |
| MCYCDE/DEE, GH/GHE, GU/GUE, SL/SLE, TW/TWE | — | — | equal | equal | equal |
| **MCYCSD** | **145 / 8 / 148** | **150 / 5 / 370** | **not equal** | **29-frame cycles vs 74** | **flattened** |
| **MCYCSDE** | **87 / 8 / 92** | **90 / 8 / 222** | **not equal** | **29-frame cycles vs 74** | **flattened** |
| MCYCCA/CAE, MCYCSP/SPE | 150/90, 75/45 | no IWD2 BAM | — | — | — |

- **Head turn is genuinely different, not just placeholder noise.** IWD2 `MCYCSD` has 5 cycles of 74 LUT slots: frames 0..28 (29 motion frames) + frame 29 held 45 times. The HDS has 5 cycles of 29 frames (frames 0..28; the held pose is dropped) and no hold slots. `MCYCSDE` is the same for the E directions (29 vs 74). The walk/attack (and DE/GH/GU/SL/TW) files are drop-in table matches; `A2`/`SC` differ only in unused placeholder cycles and are engine-fine; **`SD`/`SDE` cannot be used without rebuilding the IWD2 cycle LUT with the hold frame or excluding head_turn.** `CA`/`SP` are extras not present in IWD2; `MCYC` animation ID `0xE100` has bit 0 clear so engine `SetSequence` cases 2/3 do not use them.
- **Direction mapping:** both the base 5 cycles and the `*E` 3 extension cycles match the engine's `CGameAnimationTypeMonsterIcewind` 8-slot block: base cycles 0–4 and E cycles 5–7, selected by `ChangeDirection` (`dir/2`, mirrored with `MIRROR_BAM=1` default; E used when `MIRROR_BAM=0`). The HDS base/E files carry the same split.

## 3. MCYC walk + attack test (480 frames, 8 stored directions each)

### 3.1 Geometry / silhouette / centres

| Metric (480 frames) | mean | min | max |
|---|---:|---:|---:|
| 1x silhouette IoU vs source body (HDS alpha block mean >127.5) | **0.9942** | 0.9902 | 0.9987 |
| 1x area ratio HDS/source body | **1.0046** | 1.0005 | 1.0089 |
| 4x silhouette IoU vs nearest x4 source (anti-aliased edge vs blocks) | 0.7841 | 0.6553 | 0.8532 |
| centroid drift (1x px) | **0.087** | 0.0058 | 0.2735 |
| bbox drift (1x px) | 0.040 | 0 | 1 |
| frame width/height/centre vs BAM | exact on all 480 | | |

Per direction summary (walk dir0 0.9937 IoU, attack dir0 0.9944; all dirs 0.9936–0.9947; area ratio 1.0026–1.0057; centroid drift max per direction ≤0.273 px; bbox drift ≤1 px) is in `metrics.json` → `sequences.<seq>.dirs.<dir>.summary`.

HDS canvas placement: pack top-left is at `(-(cx+margin)*4, -(cy+margin)*4)` from the anchor, i.e. the original frame rect at `(-cx*4, -cy*4)` plus a 4 px border on all sides; centres in `metrics.json` are `(cx+1)*4, (cy+1)*4`. No alignment offset or rescale was needed beyond the documented margin.

### 3.2 Colour, palette fit and the engine's behaviour

- MCYC palettes are **fixed real-colour** (20/20 resources in the baseline manifest; `CGameAnimationTypeMonsterIcewind` constructor line 13 `m_falseColor = FALSE`; `SetRange/SetColorRange` are no-ops when false; `0xE100` is the cyclops animation ID in `CGameAnimationTypeMonsterIcewind.cpp` case `0x100`). So the engine does not recolour MCYC and a palette-indexed I2C image preserves exact engine behaviour. (All 18 prefixes are fixed in the baseline inventory — the issue's recolouring question is moot for this set.)
- Every MCYC BAM has its own 256-entry palette (palette SHA differs per animation; base and E match); palettes are dense.
- Raw HDS x4 vs source palette on body pixels: RGB Euclidean mean **9.59/255** (median 8, p95 22; 3,760,184 source body pixels), channel MAE 6.01 / 3.95 / 4.24, signed drift +1.15 / +0.34 / −1.13 (warm bias).
- Nearest-palette re-index (entries 2..255) over 60,657,796 opaque HD pixels: distance mean **4.38/255**, median 4, p95 9; every opaque HDS pixel maps to a valid palette entry (0 new colours; 0/1 reserved for transparent/shadow). The 8x detail sheets show the palette-indexed I2C column preserving the sharper eyes/skin/torso detail from HDS with slightly flatter shading than raw DXT5.
- Shadow: HDS stores none; the I2C test restores source index 1 by nearest x4 of the BAM's shadow mask. Shadow/body/transparent counts are in `metrics.json` → `i2c_test`.

### 3.3 Temporal / steady-frame check (464 transitions: 29 per direction × 8 dirs × 2 sequences)

| Metric | walk | attack_1 | overall |
|---|---:|---:|---:|
| transitions | 232 | 232 | 464 |
| static source body pixels (same index in t,t+1) | 290,133 | 251,206 | 541,339 |
| raw HDS temporal change on static body (RGB MAE/255) | 3.568 | 3.673 | **3.617** |
| raw motion-energy ratio HDS/source (mean) | 1.0835 | 1.0419 | — |
| palette-quantised motion-energy ratio (mean) | 0.9987 | 1.0145 | — |
| static 1x pixels with ≥1/16 HD pixels changing palette index | 92.54 % | 94.12 % | **93.27 %** |
| static HD x4 pixels changing palette index | 72.17 % | 72.17 % | **72.17 %** |
| static body transparency flips (blocks with 0↔opaque) | 1.29 % | 2.20 % | — |
| static-transparent silhouette flips | 0.216 % | 0.288 % | 0.251 % |
| rendered palette RGB change on static HD pixels (max-channel MAE) | 8.886 | 9.438 | **9.162** |
| rendered change >8 / >16 / >32 of 255 (max channel) | 39.48 / 14.40 / 2.60 % | 40.49 / 15.99 / 3.36 % | **39.99 / 15.19 / 2.98 %** |
| rendered change p95 max-channel | 25 | 25 | 25 |

- The geometry is rock steady (silhouette drift ≤0.27 px, area ratio within 0.9 %); the noise is in pixel colour. Raw HDS has only ~3.6/255 frame-to-frame drift on pixels the source never changes, but the per-animation palette is dense enough that this crosses cell boundaries; 72 % of static HD pixels change palette index and 15 % change rendered colour by >16/255.
- The 30-frame contact sheets (`frames_walk_dir0_all30.png`, `frames_attack_1_dir0_all30.png`) show no gross pose pops or missing frames at 1x display; the SSE above is the quantitative warning for 4× motion. A stabilising quantiser (temporal median / hysteresis on pixels the source keeps unchanged, or quantising from a temporal average) is the concrete fix before shipping.

### 3.4 Inert `.I2C` pack route test

Test files under `~/hd-exp/pst-ee-forever/i2c_test/` (not committed) written with `pipeline/pst_ee_forever.py:write_hds_i2c` in `pack_creatures.py`'s layout and read back with `verify_hds_i2c`:

| File | frames | I2C bytes | EPX I2C bytes | ratio | read-back issues | shadow px | body px | transparent px |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| MCYCWK.I2C | 150 | 10,236,613 | 3,619,896 | 2.83× | **0** | 4,357,806 | 18,932,757 | 26,324,173 |
| MCYCWKE.I2C | 90 | 5,985,557 | 2,132,724 | 2.81× | **0** | 2,779,396 | 10,987,219 | 15,313,769 |
| MCYCA1.I2C | 150 | 10,869,740 | 3,680,315 | 2.95× | **0** | 5,604,290 | 18,837,722 | 26,299,636 |
| MCYCA1E.I2C | 90 | 6,829,226 | 2,310,059 | 2.96× | **0** | 2,915,471 | 11,900,098 | 14,903,647 |

- Header `("I2C1", 150/90, 4, 0)` and every record's original `(w,h,cx,cy)` match the BAM; pack `(w,h,cx,cy)` = `((w+2)*4, (h+2)*4, (cx+1)*4, (cy+1)*4)` = HDS canvas and centre; payload round-trips byte-identically through `zlib`.
- The format's larger-than-4× image + own-centre support covers the HDS 1 px margin directly. The still-missing piece for a production route is the redrawn `.idx` → `.I2C` writer as a maintained pack tool (this script's `write_hds_i2c` is the prototype) plus an engine-side replay; no I2C loader is in the local `iwd2r` checkout, so the pack route is verified only at the file contract.
- Size: ~2.8–3× the EPX baseline. HDS scores 4 px larger each axis (+~3 % pixels) but compresses much worse because the palette indices are noisy true-colour quantisation; 20 MCYC baselines total 39.6 MB, so the HDS MCYC set would be roughly 115 MB under zlib level 6.

## 4. Review sheets (`pack/review/sprite-pilot-1/pst-ee-forever/`)

All read back through the script (HDS decoded from disk; EPX baseline `.idx` from `~/hd-exp/sprite-baseline`; grey 84 background; derived game art, review only):

- `sheet_walk_dir0_4x.png`, `sheet_attack_1_dir0_4x.png` — rows f00/f08/f15/f23 (walk) and f00/f07/f15/f23 (attack), 4 columns: game 1x nearest display | EPX/Scale2x x4 baseline | PST HDS x4 raw (DXT5, no shadow) | HDS → I2C palette x4 + source shadow.
- `sheet_walk_all_dirs_1p5x.png`, `sheet_attack_1_all_dirs_1p5x.png` — all 8 stored directions at 1.5x display (walk f08, attack f07).
- `detail_walk_f00_8x.png`, `detail_attack_f07_8x.png` — upper-body crop at 8x logical (2× of x4): raw vs palette-quantised vs EPX detail read.
- `frames_walk_dir0_all30.png`, `frames_attack_1_dir0_all30.png` — 30-frame dir0 contact grids per method (1x display) for motion/steady-frame look.
- `sheet_over_tiles_ar1000_4x.png` — walk f00/f15, attack f07/f15 over an upscaled AR1000 tile crop (from `~/hd-exp/areas/ar1000/out4x/AR1000.png`): game 1x over upscaled tiles | EPX x4 | HDS raw | HDS → I2C.
- `sheets.json` — column/row/background notes.

Look: at 4x HDS clearly sharpens the cyclops (eyes, brow, skin, belt texture) while keeping the source silhouette and anchors; palette-indexed I2C closely follows raw with a faint edge rim from DXT5/anti-alias; raw HDS has no shadow so the I2C column is the one to judge as a pack frame.

## 5. What would take the 18 in (or which subset)

1. **Permission first.** Issue #30 says keep these files out of the pack until the author agrees; add credit and check the repo licence (PST:EE Forever's pipeline code is GPL-2.0-or-later; the art derives from IWD/IE rights holders). This PR commits only review sheets and tooling, no HDS/I2C product files.
2. **Conversion writer:** `write_hds_i2c` (this script) is the prototype: decode HDS x4 DXT5 (and x1 low if needed), threshold alpha > 128 (best 1x mask: IoU 0.994, area +0.46 %), re-index each frame to that BAM's own palette entries 2..255 (0 new colours), restore source shadow index 1 (nearest or EPX-upscaled shadow mask), write `I2C1` records with original `(w,h,cx,cy)` and HDS canvas `(w+2)*4,(h+2)*4,(cx+1)*4,(cy+1)*4`. Lift it into `pack_creatures.py` as `--hds-dir`/redrawn writer when approved.
3. **Temporal stabiliser before quantisation:** hysteresis/temporal majority on pixels the source keeps unchanged (or temporal median HDS frame) so static-source flicker drops below the 1 % policy alarm and static palette flips/rendered >16 changes disappear; then re-run the metrics already in this script. Raw HDS noise (3.6/255) alone is subtle; the dense private palette is what amplifies it to 9–15/255.
4. **Table audit per creature (repeat `audit` for the other 17 prefixes):** MCYC walk/attack/DE/GH/GU/SL/TW tables match exactly; `A2`/`SC` differ only by unused 1-frame placeholder cycles; **`MCYCSD`/`MCYCSDE` (head_turn) must be remapped into IWD2's 74-slot cycle with the 45-slot hold pose or excluded** (HDS dropped frame 29 per direction); `CA`/`SP` extras are unused by `MCYC` animation ID 0xE100. Check missing `MELWTW`/`MELWTWE` for the water elemental.
5. **Pack size / compression:** budget ~2.8–3× baseline I2C (~115 MB for MCYC's 20 BAMs vs 39.6 MB); if that matters, a zstd or higher-level repack or palette/temporal dedupe of noisy static pixels is worth doing.
6. **Engine replay:** once iwd2r's I2C loader is available, draw MCYC walk/attack through the real engine path over tiles and confirm palette-indexed 4x canvas/centre, shadow and no fringe; then decide whether to adopt on top of the baseline for the big fixed-palette monsters. Start with `MCYC` if it passes; the 18 are all fixed-palette so there is no false-colour blocker, but only MCYC has been decoded/audited here.

## 6. Reproduce

```sh
cd ~/source/iwd2r-hd-pack-worktrees/s58a
# HDS files + GitHub tree listing are in ~/hd-exp/pst-ee-forever/ (downloaded from b5635/pst-ee-forever-assets)
~/hd-exp/venv/bin/python pipeline/pst_ee_forever.py \
    --hds-dir ~/hd-exp/pst-ee-forever/hds \
    --pst-tree ~/hd-exp/pst-ee-forever/tree.json \
    --out ~/hd-exp/pst-ee-forever
# or --audit-only for tables/file lists, or --no-sheets for metrics + I2C test files
```

Prereqs: `~/hd-exp/venv` with numpy, Pillow, scipy, zstandard (`uv pip install --python ~/hd-exp/venv/bin/python zstandard`; added for this experiment), read-only game at `~/.local/share/iwd2r/game`, baseline at `~/hd-exp/sprite-baseline`, AR1000 upscaled tile for the over-tiles sheet (skipped if absent). Timings on this machine: audit <1 s; full metrics + I2C test files ~98 s; review sheets ~80 s. The script writes derived review art only to `pack/review/` and keeps product/scratch files in `~/hd-exp/pst-ee-forever/`.

## 7. Caveats / open items

1. No permission yet from the PST:EE Forever author; no HDS or converted I2C product files are in git/pack.
2. Only MCYC was decoded and table-audited; the other 17 prefixes have file-list coverage (452/454 common) but not header/frame audits or flicker/palette metrics.
3. Temporal flicker: raw 3.62/255 MAE on static source pixels, palette-quantised static indices flip 72 % of HD pixels, rendered >16 change on 15.2 %; needs stabilisation before pack acceptance.
4. HDS has no shadow index and uses anti-aliased alpha with DXT5 block bleed; shadow restore and alpha threshold >128 are conversion choices (area ratio 1.0046, IoU 0.9942).
5. `MCYCSD`/`MCYCSDE` head_turn has different frame count and cycle timing (145/87 frames, 29-slot cycles vs 150/90, 74-slot cycles with hold); needs remap or exclusion.
6. MCYC `A2`/`SC` carry placeholder 1-frame cycles in HDS E/empty slots (harmless for engine-used cycles); `CA`/`SP` extras are unused.
7. No live engine draw test: I2C route verified only at file-contract level (no I2C loader in the local iwd2r checkout), and the pack size is ~2.8–3× EPX baseline.
