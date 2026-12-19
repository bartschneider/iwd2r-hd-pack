# HD-pack pilot 1 — lossless extractor, controls, Real-ESRGAN baseline

**Date:** 2026-12-19
**Issue:** thierbig/iwd2r#336 / thierbig/iwd2r-hd-pack
**Scope:** research §6 arms 1–2 (controls + Real-ESRGAN general x4), lossless KEY/BIFF/BAM/TIS/WED/BMP extraction and BAMC round-trip. SeedVR2 (arm 3) is the parallel w19b lane and is not covered here.
**Work dirs (outside git):** `~/hd-exp/samples/`, `~/hd-exp/out/`, `~/hd-exp/models/`, `~/hd-exp/venv/`, `~/hd-exp/tools/`
**Code:** `~/source/iwd2r-hd-pack` branch `pipeline/pilot1` (PR to `thierbig/iwd2r-hd-pack`).

## 1. Bottom line

- **Extractor works and is verified.** All five sample BAMs decode and re-encode to **byte-identical BAMC**, and the full KEY inventory round-trips: **11,366 BAM resources**, **11,160 byte-identical**, **206 byte-different but semantically identical** (non-canonical RLE run grouping or unreferenced trailing bytes in the source; decoded indices/palette/centres/cycles/LUT match exactly). No game directory writes.
- **Sample set is READY** at `~/hd-exp/samples/` (PNG RGBA + `meta.json` + `README.txt`; `READY` written last for w19b).
- **Arms 1–2 ran cleanly on M5 Max/MPS.** 80 images per arm (UI 12 frames, portrait, body+axe 10+10 cycle-0 frames, spell 30 entries, area animation 16 entries, one 512×512 AR1000 crop). Real-ESRGAN general x4 (FP32, MPS, tile 256 / overlap 16) took **6.8 s** for the whole sample set (including the 512×512 crop, 4 tiles in 1.16 s), peak MPS driver allocation **~2.28 GB** (torch allocated ~181 MB; process max RSS ~1.59 GB), weights hash verified and cross-checked against the official ncnn binary (corr 0.9915, MAE 3.9/255 on a UI frame).
- **Scope vs the pack README:** this pilot measures only the **"Upscaled art" (sharp-art)** layer of the README's Pillars of Eternity II target; **depth/normal maps** for area art and sprites, **animated overlays** (water/foliage/fog), hand retouch, whole-area day/night/door variants and the `override/hd/` pack contract are not implemented yet (§1.1). No arm meets the Deadfire bar on its own; PST:EE Forever and BG2 HD Visual Project set the bar, SeedVR 7B (w19b) is the direct challenger to compare before choosing a model.
- **Recommendation per class:**
  - **UI chrome (GBTNSTD):** **reject Real-ESRGAN**, keep nearest/xBRZ; Real-ESRGAN distorts borders/texture and shifts colours (MAE 8.8, SSIM 0.861 mean, worst SSIM 0.825; visible mottling, frame 004 recoloured).
  - **Portrait (HMF_L):** Real-ESRGAN is the strongest arm visually (smoother skin/armour, identity not obviously changed at pilot inspection; MAE 2.29, SSIM 0.954) but it is waxy/airbrushed and adds minor hair/cheek texture; treat as a candidate pending SeedVR2/PBRify and human identity review, never auto-accept.
  - **Character + axe (CDMB1G11 + WQLAXG1):** deterministic controls (xBRZ/Scale2x) retain crisp pixel edges; Real-ESRGAN at x4 gives plastic smoothing, shape changes and **fails the intent** (13.3/16.1 MAE, SSIM 0.883/0.872; temporal static flicker 53%/82% on body/axe). Do **not** ship RGB Real-ESRGAN for remappable sprites; use the index/material + detail route (b2) after palette-aware work, and test x2 BOX for sprites.
  - **Spell (FIREBAX):** Real-ESRGAN is visually close (MAE 3.99, SSIM 0.957, no alpha blowout; IoU 1.0) with slight smoothing of flame filaments; acceptable as a baseline, but check additive blending and loop shimmer; controls are tighter on fidelity.
  - **Area crop (AR1000):** Real-ESRGAN is the only arm that adds convincing detail and is usable as an area baseline (MAE 7.96, SSIM 0.838 at 1×, good visual detail in zoom sheet). No elevated TIS-grid seam error measured for whole-crop or per-64px-tile inference on this crop (see §6); keep whole-area processing anyway.
  - **Area animation (1000MS1):** Real-ESRGAN OK (MAE 2.88, SSIM 0.976, temporal ratio 0.982), frames look clean on the tower context; the 1000MS1 index-1 pixels (574 total, scattered dark outline pixels) were treated as ordinary dark pixels (not shadow) — audit item.

### 1.1 Alignment with the pack README (Deadfire visual target and prior art)

Read `README.md` (upstream main, `thierbig/iwd2r-hd-pack@7fde69d`) before finalising this report. Its bar is **Pillars of Eternity II: Deadfire's look, not just a sharper original**:
`Upscaled art` (UI, portraits, area tiles, creature animations), **depth and normal maps** for area art and sprites (AI depth/normal estimation touched up by hand, so iwd2r's lighting reaches the scene and characters), and **animated overlays** where scenery should move (water, foliage, fog). Characters stay 2D, lit through their normal maps; true 3D is out of scope. Its **Prior art** names PST:EE Forever (compare page, frame-by-frame raw sprites/effect pipeline, SeedVR 7B), BG2 HD Visual Project (4× maps, animated scenery, reworked sprites), and SeedVR 7B.

**Scope caveat: pilot 1 covers only the first layer ("Upscaled art" / sharp-art baseline) of that target.** No arm here produces depth/normal maps, animated overlays, hand retouch, or an in-engine lighting replay. Nothing in arms 1–2 is a complete answer to the Deadfire bar; these are inputs (and negative results) for the larger pipeline.

| README reference / target | What it sets as the bar | Where arms 1–2 stand against it |
|---|---|---|
| **Visual target — Upscaled art** | Sharper source art for UI, portraits, area tiles, creature animations; not the final look by itself | Real-ESRGAN is a conventional-SR baseline for this layer only; nearest/xBRZ/Scale2x are the fidelity/deterministic controls. UI and tiny characters do not reach even this layer cleanly. |
| **Visual target — Depth and normal maps** | AI depth/normal estimation for area art **and sprites**, touched up by hand; what makes the Deadfire lighting work | **Not implemented, not measured.** The extractor preserves signed centres, cycles/LUT and fixed-anchor geometry (needed for frame-aligned maps) and emits neutral transparent PNGs, but no depth/normal estimator or map export exists yet. |
| **Visual target — Animated overlays** | Living scenery: water, foliage, fog (engine/pack stage) | **Not implemented, not measured.** 1000MS1 is a BAM bell swing on the AR1000 tower, not a scenery overlay; upscaling existing BAMs does not create these layers. |
| **Prior art — PST:EE Forever** | Vanilla-vs-mod compare page; SeedVR2 for areas/creatures/effects; frame-by-frame raw sprites; one latent per frame to avoid smearing, low-frequency colour correction, 128 px area overlap, separately rebuilt mattes, fixed cells/anchors | Our BAM/matte path matches the structural half: BAM/BAMC lossless round-trip, separate alpha/shadow masks, fixed-anchor cycle canvases, body+axe composite at original centres, BOX x2 for sprites. Arms 1–2 do **not** use SeedVR2 (that is w19b's arm 3, the direct PST-style challenger), have **no** temporal latent context and **no** PST low-frequency colour correction; Real-ESRGAN's tiny-sprite/UI results are clearly below what PST's compare page demonstrates. |
| **Prior art — BG2 HD Visual Project** | SeedVR2 7B ×4 maps with 128 px overlapping crops, separate day/night/doors, per-frame RGB/alpha, custom runtime for recolourable sprites; x2+BOX selected for characters | Adopted: x4 masters + BOX-downsample to x2 for sprite comparison, original-centre body+axe composites, palette/index semantics retained in extraction. Missing: whole-area day/night/door variants (pilot has one 512×512 base-layer crop), runtime recolour/index+detail representation (b2 still to build), frame-by-frame human approval ledger. |
| **Prior art — SeedVR 7B** | The open restoration model PST:EE Forever settled on for upscaling; runs locally on a GPU | **Not run in arms 1–2.** Real-ESRGAN general x4 is the measured conventional-SR baseline *under* that bar; arm 3 (w19b, same `~/hd-exp/samples/`) is the SeedVR2 evaluation. Do not pick a final model before that comparison, especially for portraits and areas. |

Per-class standing against the README target:

| Class | README target / reference used for judgement | Pilot 1 standing vs that bar |
|---|---|---|
| UI (`GBTNSTD`) | "Upscaled art" UI; exact chrome; text stays on scalable-text path | Real-ESRGAN below the bar (border/texture/colour drift); nearest/xBRZ usable for exact UI chrome only. No depth/normal maps expected for UI. |
| Portrait (`HMF_L`) | Upscaled portrait sharp layer; PST/BG2HD portrait/compare quality | Real-ESRGAN is a clean baseline (SSIM 0.954) but waxy/airbrushed; not yet at the PST/BG2HD bar until SeedVR2/PBRify comparison and human identity review. |
| Character + equipment (`CDMB1G11` + `WQLAXG1`) | "The hard part" in README: creature animations with palettes/shadows/transparency surviving; sprites stay 2D and are lit through normal maps; recolourable via runtime (BG2HD custom runtime, PST raw sprites) | Below the bar: RGB Real-ESRGAN plasticises tiny sprites and would destroy palette semantics. Extraction keeps indices/centres/cycles/shadow; still missing index+detail (b2), runtime palette tests, frame-aligned normal maps, and temporal stability. |
| Spell (`FIREBAX`) | Upscaled effects sharp layer; PST effect-pipeline comparison | Plausible baseline (SSIM 0.957, alpha IoU 1.0); additive/blend modes and loop review against a PST-style reference are still open. |
| Area animation (`1000MS1`) + area (`AR1000`) | Upscaled area tiles; BG2HD whole-area 4× maps / 128 px overlap / day-night-door variants; PST SeedVR2 compare page; plus depth/normal maps and animated overlays | Real-ESRGAN adds convincing detail on one 512×512 base-layer crop (SSIM 0.838, no measured tile-boundary seam penalty on PyTorch/MPS) but is only the sharp-art layer: no whole-WED/day-night/door processing, no SeedVR2 comparison, no depth/normal maps, no animated overlays. |

**What the pipeline must add beyond upscaling to meet the README target**

1. **Depth and normal maps** for area art and sprites (AI depth/normal estimation + hand retouch); for sprites they must stay aligned to frame centres/cycles, so they need the fixed-anchor canvases this extractor now provides. Nothing in pilot 1 generates them.
2. **Animated overlays** for water/foliage/fog — an authoring/overlay pipeline layer, separate from BAM upscaling and the pack format.
3. **Whole-area processing and variants:** assemble WED/TIS (and MOS UI backgrounds) whole, process day/night/door/secondary variants consistently, keep search/height/light maps at 1×; the pilot only exercised one base-layer AR1000 crop.
4. **Palette-aware character output:** index/material zones + AI detail + separate shadow alpha (spike b2), runtime recolour/tint/light/fade tests, and normal maps for 2D-lit sprites.
5. **Human review and ledger:** per-asset accept/reject with recipe version, light/dark/checkerboard sheets, looping review files, in-engine replay; metrics are review-target finders, not acceptance.
6. **Pack contract (`override/hd/`)** agreed with engine work: resource key, scale, logical rect/centre, texture rect, RGBA vs index+detail, alpha/shadow/blend semantics, mipmaps, fallback. `pack/` stays empty until then.
7. **SeedVR2 / PBRify challengers** on the same samples (w19b + follow-up), with colour-correction and temporal recipes from PST:EE Forever; Real-ESRGAN is only the baseline row.

## 2. What ran

### 2.1 Environment

| Item | Value |
|---|---|
| Hardware | Apple M5 Max, 128 GB, macOS 27.3 arm64 |
| Python | 3.12.13 (`uv venv` at `~/hd-exp/venv`) |
| Torch / device | 2.16.0, MPS available/built, dtype float32 |
| Imaging | Pillow 13.0.0, NumPy 2.5.5, SciPy 1.18.1, scikit-image 0.26.0, OpenCV 5.1.0 |
| Model | `RealESRGAN_x4plus.pth` (67,040,989 B), SHA-256 `4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1` |
| Weights URL | https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth |
| Invocation | RRDBNet 23 blocks / 64 feat / 32 grow, `conv_first → 23×RRDB → conv_body → ×2 nearest + conv_up1 → ×2 nearest + conv_up2 → conv_hr → conv_last`; **no face enhancement**, RGB only, deterministic (seed N/A) |
| Tiling | explicit core tile **256**, overlap **16** px context per side, margin discarded (no blend), replicate pad to multiple of 16 |
| Input RGB | transparent pixels filled from nearest opaque pixel; for `character_body` the index-1 shadow pixels are excluded from inference; alpha and shadow reconstructed separately (Lanczos-upscaled masks at 4×; shadow composited as black with union alpha) |
| Controls | nearest = NumPy integer replication; xBRZ = external GPL-3.0 `xbrzraw` built from T1T4N/xBRZ-cli `8e1220d` (`~/hd-exp/tools/xbrz_raw/xbrzraw`, binary SHA-256 `01d96cda…`); Scale2x = brew `scale2x` 4.0 `scalex -k 4` (GPL-2.0, SHA-256 `7da74109…`) — invoked as separate processes |
| Independent check | official `realesrgan-ncnn-vulkan` 20220424 macOS package (zip SHA-256 `e0ad0558…`) run on `GBTNSTD/frame_000`: ncnn vs our PyTorch×4 agreement corr 0.9915 / MAE 3.91 (0–255); both differ from source at 1× similarly (ncnn MAE 8.09 vs PyTorch 8.68) |

Model load 0.21 s. Elapsed/memory recorded in `~/hd-exp/out/run_info.json`:

| Arm | Total (80 images) | Peak memory |
|---|---:|---|
| nearest | 0.59 s | — |
| xBRZ | 4.02 s | — |
| Scale2x | 2.33 s | — |
| Real-ESRGAN general x4 (MPS, FP32) | **6.78 s** (UI 1.20 s, portrait 0.45 s, body 0.22 s, axe 0.18 s, spell 1.45 s/29 tiles, area anim 0.59 s, area crop 1.16 s/4 tiles) | MPS driver peak **2276 MB**, torch allocated peak 181 MB, process max RSS 1587 MB |

### 2.2 Sample bundles exported (`~/hd-exp/samples/`)

| Bundle | Resource | Facts | Exported |
|---|---|---|---|
| UI | `GBTNSTD.BAM` | 12 frames, 3 cycles of 4, all 117×25, transparent index 0 | 12 PNG RGBA (`GBTNSTD/frame_000..011.png`), all cycles |
| Portrait | `HMF_L.BMP` | 210×330, 24-bit, 0 pure-green keyed pixels | `HMF_L.png` RGBA opaque |
| Character body | `CDMB1G11.BAM` | 846 frame entries (756 are 1×1 placeholders), 99 cycles; cycle 0 = 10 real frames (entries 43–52); shadow index 1 active (palette[1] black, 15,595 index-1 px across all frames) | cycle 0 only (`CDMB1G11/frame_043..052.png`); all 99 cycles listed in meta |
| Equipment | `WQLAXG1.BAM` | 846 entries, 99 cycles; cycle 0 = 10 real frames (entries 84–93, same direction); no index-1 pixels | cycle 0 only (`WQLAXG1/frame_084..093.png`); composite `CDMB1G11_WQLAXG1/composite_00..09.png` at original centres |
| Spell | `FIREBAX.BAM` | 30 frame entries, 1 cycle with 28 LUT entries (0–27); entries 28 (11×43, 2 opaque px) and 29 (300×244, 0 opaque px) are unreferenced | 30 PNGs `FIREBAX/frame_000..029.png` |
| Area animation | `1000MS1.BAM` | 16 entries, 1 cycle of 54 LUT entries (each frame twice then frame 15 held); anchor (2583,1953) from AR1000.ARE | 16 PNGs `1000MS1/frame_000..015.png` |
| Area context | AR1000 WED/TIS | WED V1.3 layer 0 50×36 tiles = 1800 cells; TIS 1845 fixed 5120-byte tiles (45 extra variants unused by base cells); assembled 3200×2304 | `AR1000/area.png`, `AR1000/area_crop.png` = 512×512 crop rect `[2327,1697,512,512]` centred on the 1000MS1 anchor |

Palette/shadow conventions are in `samples/README.txt` and `samples/meta.json`. BAM transparent index 0 → alpha 0; all other indices opaque from the BAM's own RGBQUAD palette. Character/axe palettes are the engine's false-colour runtime-remapped key palettes (7×12-entry ranges from index 4), so those PNGs are not final in-game colours. No bitmap text is in the sample set; fonts are excluded and must stay on the scalable-text/nearest path.

### 2.3 Extraction verification

- **BAMC round-trip test** (`pipeline/tests/test_roundtrip.py`, 7 tests pass in 0.44 s):
  decode → re-encode (canonical RLE from decoded indices, layout preserved) → BAMC zlib level 1 gives **byte-identical** output for all five sample BAMs (`bamc_roundtrip_byte_identical: true` in `meta.json`). A canonical-layout re-encode also decodes to identical indices, palette, dimensions, signed centres, cycles and LUT.
- **Full inventory `verify_inventory.py`** over all 11,366 base BAM resources (BIFC-aware, Override not applied in base pass; 104.1 s): **11,366 resources / 1,559,658 frame entries / 802,279 unique frame-data offsets checked; 11,160 byte-identical BAMC; 206 byte-different; 11,366 semantic-identical; 0 errors.** Mismatch classes: 116 trailing/gap bytes, 90 RLE/layout. (Counts match the research inventory: 1,559,658 frame entries, 802,279 unique offsets.)
  The 206 byte-different resources still decode/re-encode with identical indices/palette/centres/cycles/LUT; byte differences are (a) the game's encoder occasionally splitting one transparent run into two adjacent runs (e.g. `CDMB1G14` frame 402 splits a 7-px run into 2+5, adding 2 bytes) and (b) unreferenced trailing bytes after the last frame (e.g. `ALANCET`, `CEFC4SS`). Our canonical encoder does not fuse/split to match those quirks, so **byte-identical round-trip is guaranteed for canonical files (including the pilot samples) and semantic round-trip for all**. If byte-exact re-encoding of every file is required later, preserve the original frame stream for non-canonical RLE and copy opaque tail bytes.
- WED/TIS assembly confirmed visually (AR1000 = Targos docks); 1000MS1 placement (2583,1953) lands on the lighthouse belfry in the assembled area.
- `AR1000.ARE` is V9.1; its area-animation records are 76 bytes each with the resref repeated at +0 and +40 and packed location words at +32 (x=2583, y=1953) for 1000MS1. Two resref occurrences exist; the table sits near EOF after 16 SMOKESML records. Worth re-checking against the engine parser when the engine gains animation replay.

## 3. Metrics — arms 1–2

### 3.1 Definitions (find `metrics.csv` / `metrics.json` under `~/hd-exp/out/`)

- Every arm produced an **x4 RGBA master** (saved in `out/masters/<arm>/<bundle>/`) and a **x2 BOX downsample** (saved in `out/x2/<arm>/<bundle>/`; alpha-aware premultiplied BOX). Controls operated on the source RGBA directly; Real-ESRGAN RGB output had alpha/shadow reconstructed from separately upscaled masks.
- Fidelity: x4 master → **BOX down to 1×**; composite over neutral grey #808080; compute **MAE** (0–255) and **SSIM** (`skimage`, adaptive window, 3 px min; `None` for frames with a dimension <3, e.g. axe entry 89 2×2) against the source 1× RGBA. Metrics deliberately measure **fidelity/regression**, not high-frequency quality; there is no HR ground truth and they cannot detect invented detail.
- Alpha: coverage = mean alpha; `Δcoverage = out − src`; alpha IoU at threshold 0.5; alpha MAE. All arms except controls reconstruct alpha from masks.
- Temporal: frames are aligned on a fixed cycle canvas around the signed centres (sprite dimensions vary), composited over grey; consecutive frame diffs including loop wrap (last→first); **static flicker** = pixels identical in source consecutive frames where arm changes by >8/255.
- Seam: on the AR1000 crop, gradient discontinuity across 64 px TIS grid lines vs interior, plus per-64px-tile inference vs whole-crop inference; model tile-join measured on frames wider than 256 px.

### 3.2 Per-bundle fidelity (means over frames; worst outliers in §3.3)

| bundle (n) | arm | MAE mean | MAE max | SSIM mean | SSIM min | alpha Δcov mean | alpha IoU |
|---|---|---:|---:|---:|---:|---:|---:|
| ui (12) | nearest | 0.00 | 0.00 | 1.000 | 1.000 | 0.000 | 1.000 |
| ui | xBRZ | 0.956 | 1.089 | 0.991 | 0.990 | 0.000 | 1.000 |
| ui | Scale2x | 0.356 | 0.449 | 0.995 | 0.994 | 0.000 | 1.000 |
| ui | **Real-ESRGAN** | **8.803** | **11.438** | **0.861** | **0.825** | 0.000 | 1.000 |
| portrait (1) | nearest / xBRZ / Scale2x | 0 / 0.401 / 0.027 | — | 1 / 0.997 / 1.000 | — | 0 | 1 |
| portrait | **Real-ESRGAN** | **2.291** | — | **0.954** | — | 0 | 1 |
| character_body (10) | xBRZ / Scale2x | 4.131 / 2.727 | 4.753 / 3.038 | 0.983 / 0.984 | 0.981 / 0.982 | 0.0008 / 0.0069 | 1 / 1 |
| character_body | **Real-ESRGAN** | **13.300** | **15.397** | **0.883** | **0.860** | 0.0044 | 1.000 |
| character_axe (10) | xBRZ / Scale2x | 3.454 / 0.898 | 5.031 / 2.255 | 0.982 / 0.994 | 0.966 / 0.980 | 0.0083 / 0.0061 | 1 / 1 |
| character_axe | **Real-ESRGAN** | **16.086** | **18.754** | **0.872** | **0.841** | 0.0096 | 1.000 |
| spell (30) | xBRZ / Scale2x | 1.837 / 1.011 | 2.516 / 2.052 | 0.986 / 0.989 | 0.980 / 0.981 | 0.0012 / 0.0076 | 0.9997 / 1.000 |
| spell | **Real-ESRGAN** | **3.989** | **5.512** | **0.957** | **0.920** | 0.0013 | 1.000 |
| area_animation (16) | xBRZ / Scale2x | 1.377 / 0.983 | 1.814 / 1.431 | 0.988 / 0.989 | 0.984 / 0.985 | 0.0002 / 0.0026 | 0.9997 / 1.000 |
| area_animation | **Real-ESRGAN** | **2.883** | **4.347** | **0.976** | **0.968** | 0.0004 | 1.000 |
| area_crop (1) | xBRZ / Scale2x | 2.232 / 0.515 | — | 0.978 / 0.992 | — | 0 | 1 |
| area_crop | **Real-ESRGAN** | **7.956** | — | **0.838** | — | 0 | 1 |

Nearest has exactly 0 MAE/1.0 SSIM by construction (it is the reference control; box-downsampling nearest 4× returns the source).

### 3.3 Outliers worth reviewing (worst MAE frames per arm)

- **UI / Real-ESRGAN:** frames 009 (MAE 11.44, SSIM 0.825), 001 (11.34, 0.826), 005 (11.02, 0.833), 004 (9.48, 0.861), 007 (9.35, 0.836). 12/12 frames worse than all controls; visible border/texture change (sheet `ui_x4_sheet.png`).
- **Character body / Real-ESRGAN:** frames 048 (15.40, 0.860), 049 (14.37, 0.881), 050 (14.23, 0.875); **axe:** 087 (18.75, 0.843), 089 (18.33, SSIM N/A 2×2), 086 (17.79). Body/axe frames 0–9 (cycle 0) all show plastic smoothing; false-colour key palette makes exact colour judgement invalid until remapped.
- **Spell / Real-ESRGAN:** frame 000 (5.51, 0.966), 022 (5.14, 0.960), 001 (5.12, 0.953), 006 (5.07, 0.930), 005 (4.95, 0.923). Controls' worst is xBRZ frame 000 (2.52).
- **Portrait:** Real-ESRGAN MAE 2.29/SSIM 0.954 vs xBRZ 0.40/0.997, Scale2x 0.03/1.000. Controls are fidelity-preserving but add no real detail; Real-ESRGAN adds plausible detail.
- **Area animation / Real-ESRGAN:** frames 008 (4.35, 0.968), 009 (3.75, 0.970), 007 (3.38, 0.971), 012 (3.15, 0.975), 000 (3.11, 0.973).
- **Area crop / Real-ESRGAN:** MAE 7.96, SSIM 0.838.

### 3.4 Temporal diagnostics (cycle canvas; `temporal.json`)

| cycle | arm | src Δ | arm Δ | ratio | static flicker >8 | loop wrap src/arm |
|---|---|---:|---:|---:|---:|---|
| ui cycle 0 | xBRZ / Scale2x | 22.92 | 22.71 / 22.92 | 0.99 / 1.00 | 0.06% / 0% | 30.99 / 30.88 / 31.00 |
| ui cycle 0 | **Real-ESRGAN** | 22.92 | 25.57 | **1.12** | **30.7%** | 30.99 / **33.65** |
| character_body c0 | xBRZ / Scale2x | 23.57 | 22.37 / 22.93 | 0.95 / 0.97 | 22.7% / 15.1% | 27.52 / 26.22 / 26.92 |
| character_body c0 | **Real-ESRGAN** | 23.57 | 19.57 | 0.83 | **52.9%** | 27.52 / 22.68 |
| character_axe c0 | xBRZ / Scale2x | 17.34 | 17.06 / 17.20 | 0.98 / 0.99 | 53.6% / 10.7% | 25.40 / 24.58 / 24.88 |
| character_axe c0 | **Real-ESRGAN** | 17.34 | 16.23 | 0.94 | **82.1%** | 25.40 / 24.18 |
| spell c0 | xBRZ / Scale2x | 14.60 | 14.07 / 14.27 | 0.96 / 0.98 | 4.9% / 3.6% | 1.96 / 1.93 / 1.88 |
| spell c0 | **Real-ESRGAN** | 14.60 | 13.87 | 0.95 | **14.1%** | 1.96 / 2.02 |
| area_anim c0 | xBRZ / Scale2x | 2.81 | 2.78 / 2.77 | 0.99 / 0.99 | 0.4% / 0.4% | 8.95 / 8.98 / 8.89 |
| area_anim c0 | **Real-ESRGAN** | 2.81 | 2.76 | 0.98 | **0.66%** | 8.95 / 9.08 |

UI cycles 1 and 2 are consistent with cycle 0 (Real-ESRGAN static flicker 33%/32%, delta ratio 1.10/1.12). The high static-flicker fractions on tiny character sprites mean deterministic frame-independent inference does not keep unchanged source pixels identical on the model's output (expected for a GAN); it is a shimmer risk that must be reviewed as a loop. Static-flicker on the axe (82%) is partly due to small canvas + very few identical-pixel pairs — inspect the loop rather than trusting one number. Loop wrap matches source within ~2% for area animation and xBRZ/Scale2x; Real-ESRGAN loop wrap differs more on UI (33.65 vs 30.99) and spell (2.02 vs 1.96).

### 3.5 Seam diagnostics (AR1000 crop; `seam.json`)

Source gradient seam ratio (TIS 64-px grid boundary vs interior): 0.931.

| arm | MAE 1× | TIS grid boundary vs interior MAE (ratio) | gradient seam ratio (× vs src) |
|---|---:|---|---|
| nearest | 0.000 | 0.000 / 0.000 (—) | 0.931 (×1.00) |
| xBRZ | 2.232 | 2.060 / 2.243 (0.918) | 0.942 (×1.01) |
| Scale2x | 0.515 | 0.401 / 0.523 (0.767) | 0.952 (×1.02) |
| Real-ESRGAN whole crop | 7.956 | 7.633 / 7.977 (0.957) | 0.948 (×1.02) |
| Real-ESRGAN per-64px-tile (64 tiles, 1.46 s) | 8.048 | 7.768 / 8.067 (0.963) | 0.936 (×1.005) |

Model tile-join (core 256 + overlap 16 on the 512 crop): join MAE 8.50 vs interior 7.98 (×1.07) — small and likely content-driven, not a seam step; no gradient spike. No frame with content wider than 256 px besides empty `spell/frame_029` (width 300, zero opaque pixels), so no join measurement there.
**Honest note:** on this precision/crop we did **not** reproduce the 2026-10-13 spike's ~3× per-tile seam penalty (ncnn/WSL-era measurement). Our PyTorch RRDBNet output is barely affected by 64-px tile boundaries. That is not permission to tile areas in production: whole-area inference is simpler, cheaper to reason about, and should be the default; re-measure with SeedVR2's much larger 128 px overlap before any per-tile area path.

## 4. Visual review notes (per class; what looks good / bad)

Review sheets are in `pack/review/pilot-1/experiments/sheets/` (committed):
- `ui_x2_sheet.png`, `ui_x4_sheet.png` — source-nearest / nearest / xBRZ / Scale2x / Real-ESRGAN at identical logical size.
- `portrait_x2_sheet.png` — 210×330 at 2× logical.
- `character_composite_x2_sheet{,_light,_dark}.png` and `character_composite_x4_sheet.png` — body+axe composited using original signed centres on checker/light/dark; also `out/masters|out/x2` per-frame masters.
- `spell_x2_sheet.png` — 30 frames at 2× logical.
- `area_animation_x2_sheet.png` — 16 frames at 2× logical.
- `area_crop_x1_sheet.png` and `area_crop_x4_zoom_sheet.png` — 1× crop and 4× detail (includes per-64px-tile Real-ESRGAN variant).

Observations from those sheets:

- **UI:** nearest and xBRZ keep the 1-px gold border and mottled dark texture intact; Scale2x is very close to source; Real-ESRGAN **regenerates** the dark fill texture (streaks in frames 001/002 etc.), softens border corners and in frame 004 shifts the gold to a flat brown/bright patch. This is the clearest reject: AI is not clearly better than nearest/xBRZ at any display size.
- **Portrait:** Real-ESRGAN gives a clean, readable portrait with smoother skin/hair and more defined sword and scarf; at the face crop it keeps eye sockets/brow and general identity, but skin becomes airbrushed and a few hair/cheek specks appear (possible invented texture). xBRZ slightly cleans diagonals; Scale2x nearly reproduces source. No face enhancer was used. Do not accept without side-by-side human identity review; compare SeedVR2/PBRify and consider a higher-resolution source painting or careful hand retouch.
- **Character + axe:** at 4× Real-ESRGAN turns the tiny 32×44 body/axe into glossy, rounded shapes, loses the crisp pixel staircase and blurs the black shadow into a soft blob; because the palette is the false-colour runtime key palette, any colour drift is misleading anyway. Controls keep edges crisp: xBRZ is cleaner on diagonals but adds edge blends; Scale2x preserves source colours hard-blocky. The composite sheets confirm the original centres align body+axe across all 10 frames. For shipping, use the b2 index/material+detail route (separate shadow mask, runtime palette), not RGB. x2 (BOX of x4) looks slightly more tempered than x4 — keep testing both.
- **Spell (fire):** Real-ESRGAN cleans flame edges and keeps the orange/yellow ramp; some thin filaments turn into smoother blobs relative to nearest/xBRZ. Alpha IoU 1.0 and no dark rims in the grey composite; however additive blend modes were not tested in-engine — check on black vs additive background. The two unused frame entries 28/29 are not part of the 28-frame cycle; `frame_029` is empty transparent.
- **Area animation (1000MS1):** all arms preserve the bell silhouette and dark clasp detail in context; Real-ESRGAN adds mild shading smoothness and holds loop structure (loop wrap Δ 9.08 vs 8.95 source). No alpha rectangles or doubled shadow seen. The 1000MS1 anchor placement is visually correct on the tower.
- **Area (AR1000 crop):** Real-ESRGAN x4 produces the most convincing area detail (stone/wood/roof tiles read crisper), with MAE 7.96/SSIM 0.838 at 1× — expected since 1× fidelity penalises added detail. Per-tile vs whole-crop 1× sheets look almost identical; keep whole-crop. Geometry (tower/door/dock) is not visibly changed in the detail crop; still review doors/walkable edges in-engine later.

## 5. Runtime notes

- MPS FP32 is fast enough for the pilot: small sprites ~0.01–0.06 s/frame; 512×512 area crop 1.16 s across 4 tiles (256 core + 16 overlap); 80 images in 6.8 s after 0.21 s model load. Peak MPS driver allocation 2.28 GB; process RSS 1.59 GB. The whole-install extrapolation in research §5.4 remains an estimate; measure per-class atlases later. No MPS NaN/black/blank frames observed; every output was checked by dimension and by metrics (and visually via sheets).
- The ncnn package (v0.2.5.0, 20220424 macOS) also works on this M5 Max through MoltenVK and was used only as an independent parity check. It produces slightly different numbers from PyTorch (see §2.1), so pick one runtime for production and pin it; do not mix.
- A first PyTorch forward bug (missing `conv_up1/conv_up2`) was caught immediately by the metrics (SSIM ~0.3, corr 0.3) and by the ncnn cross-check, then fixed. This is why output verification and an independent check belong in the pipeline.

## 6. Licence caveats (from research §5.5)

- **Real-ESRGAN:** code BSD-3-Clause; upstream does not publish an equally explicit separate grant for the pretrained weights. Record weight SHA-256 and resolve weight distribution/provenance before shipping a pack that depends on it; `RealESRGAN_x4plus.pth` is downloaded as a local tool only, not committed.
- **SeedVR2 (arm 3, w19b):** Apache-2.0 per official docs; record exact checkpoint/hash.
- **PBRify_UpscalerV4:** CC0 declaration on OpenModelDB; archive model card/source before production use.
- **xBRZ / Scale2x / hqx:** GPL-3.0 / GPL-2.0 / LGPL-2.1. This pipeline only invokes xBRZ and Scale2x as external processes (not linked/copied into MIT code); comply with their licences if distributing binaries or output. Do not paste their implementations into MIT modules.
- **OpenModelDB NC/SA models:** not used here; NC/SA terms for derived outputs should not be waved away if considered later.
- **waifu2x, SwinIR, HAT, SPAN:** check code and weight licences before use (SPAN bundles third-party material under other licences).
- **Game art:** derived from IWD2 and not relicensed by any model or pipeline; keep fan-work/non-commercial notice and the requirement for the player's own copy. `pack/` remains empty; no binaries, art or weights in git.
- **Bitmap text:** never AI-upscale text; pilot sample set contains no bitmap font resources. GBTNSTD is a generic button (no text).

## 7. Recommendation and next steps (against the README target)

Pilot 1 is the sharp-art baseline for the README "Upscaled art" layer; the items below keep the rest of the README target (depth/normal maps, animated overlays, hand review) in scope rather than treating an upscaler as the finish line.

1. **Keep the MIT extractor and tests as the pipeline base.** It gives byte-identical BAMC for canonical files and semantic round-trip for all 11,366 BAMs; add the non-canonical RLE/tail handling if exact byte equality on all files is needed.
2. **UI/text:** deterministic only (nearest or xBRZ; hand-edit where needed). Exclude UI chrome from AI upscaling in the pack defaults.
3. **Portrait:** Real-ESRGAN is a usable conservative baseline; **wait for SeedVR2 and PBRify** side-by-side on the same identity crops before choosing. Review face identity, hair/eyes and invented specks by hand; no face enhancer.
4. **Character/equipment:** do not ship RGB real-ESRgan. Implement spike route **b2** (upscaled index/material zones + AI detail + separate shadow alpha) and test at least six normal/extreme runtime palettes + tint/shadow-off; compare x2 BOX vs x4 and check loop shimmer. Both body and axe must share the same recipe.
5. **Spell/area animations:** Real-ESRGAN is acceptable as a baseline with per-cycle review (especially loop wrap and additive/blended rendering on black). Review the full cycle as a looping animation, not only stills.
6. **Areas:** Real-ESRGAN whole-crop is promising; move to whole-area/WED assembly later, keep search/height/light maps at 1×, and re-run seam checks with SeedVR2.
7. **Next experiment:** SeedVR2 (w19b) comparison on the same `~/hd-exp/samples/` inputs, including colour-correction variants (none vs LAB vs PST low-frequency) before any global choice, judged against the PST:EE Forever compare page and BG2HD maps/animated scenery prior art; then agree the future `override/hd/` payload contract with engine work (RGBA vs index+detail, alpha/shadow/blend semantics, mipmaps, fallback).
8. **Start the non-upscaling pipeline stages required by the README target:** (a) depth/normal map estimation for area art and frame-aligned sprite cycles, touched up by hand; (b) animated overlay authoring for water/foliage/fog; (c) whole-WED day/night/door variant processing. None of these is produced or measured by arms 1–2, and none should be claimed as covered by the pilot.

## 8. Open questions

- **RLE non-canonical files (206/11366):** do we need byte-identical round-trip for all, or is semantic equality enough? Where do the odd run splits come from in the game's encoder?
- **1000MS1 index-1 pixels:** engine palette rule reserves entry 1 as shadow when black, but these 574 pixels are scattered dark outline pixels across the bell frames. Audit whether the engine actually renders them darkened; if so, move them to the shadow mask and re-run the animation arm.
- **Area seam measurement:** our PyTorch RRDBNet shows no 3× tile-boundary penalty unlike the spike; confirm with SeedVR2's overlap recipe and with in-engine replay before tiling areas.
- **Character palette/remap:** the sample PNGs carry the false-colour key palette; exact colour comparison for characters needs remapped runtime palettes or the b2 index+detail representation. Test recolour/extreme palettes and shadow-off.
- **Spell additive blending:** FIREBAX is drawn with normal alpha in our composites; verify normal vs brightest/additive behaviour in-engine (black-fill variant may be needed for additive effects).
- **Temporal:** Real-ESRGAN static flicker on tiny sprites (53%/82% for body/axe on identical source pixels) needs a loop review; consider per-frame consistency constraints or temporal model (SeedVR2).
- **Duplicate frames/atlas packing** (research §4.2/§6.3): pilot ran per frame, not packed atlases; measure atlas/apron overhead and throughput on the real corpus before whole-install estimates.
- **Pack payload contract** (`override/hd/`) is still open; exporter is intentionally not written here.

## 9. Artifacts

- Samples: `~/hd-exp/samples/` (`READY`, `meta.json`, `README.txt`, PNGs; 94 files).
- Outputs: `~/hd-exp/out/` — `masters/<arm>/<bundle>/` (x4 RGBA), `x2/<arm>/<bundle>/` (BOX x2), `sheets/` (contact sheets), `metrics.csv`, `metrics.json`, `summary.json`, `summary.md`, `temporal.json`, `seam.json`, `run_info.json`, `inventory_roundtrip.json`, `diagnostics/area_crop_realesrgan_per_tile_x4.png`.
- Report copy in repo: `pipeline/experiments/pilot1.md`; auto tables: `pipeline/experiments/pilot1-autosummary.md`; review contact sheets: `pack/review/pilot-1/experiments/sheets/` (11 PNGs, derived art for review only); hashes manifest: `pipeline/experiments/pilot1-hashes.md`.
- Weight: `~/hd-exp/models/RealESRGAN_x4plus.pth` (not in git). ncnn cross-check package: `~/hd-exp/models/realesrgan-ncnn-vulkan-20220424-macos.zip`.
