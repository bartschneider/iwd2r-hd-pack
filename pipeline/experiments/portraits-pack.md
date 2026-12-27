# HD portrait pack — all 83 (Beamdog IWD:EE 59, artist 10, SeedVR2 14)

**Date:** 2026-12-26 (edge fix 2026-12-27) · **Issue:** thierbig/iwd2r-hd-pack#31, #43
**Branch:** `portraits/all-83` (off upstream/main `a9cf601`) · **PR:** [thierbig/iwd2r-hd-pack#41](https://github.com/thierbig/iwd2r-hd-pack/pull/41)
**Edge fix branch:** `portraits/edge-fix` (off upstream/main `4515eb5`) · **PR:** [thierbig/iwd2r-hd-pack#48](https://github.com/thierbig/iwd2r-hd-pack/pull/48) (see below)
**Script (repo):** `pipeline/portrait_pack.py` (`upscale`, `build`, `sheets`)
**Metrics (repo):** `pipeline/experiments/portraits-pack-metrics.json`
**Manifest (repo):** `pack/portraits/manifest.json` (per-portrait id, source, url, transform, sha256)
**Pack assets (repo):** `pack/portraits/` — 83 `_L.BMP` (420×660 24-bit) + 83 `_S.BMP` (42×42 24-bit) + `README.md` / `CREDITS.md`
**Review sheets (repo):** `pack/review/portraits/`
**Scratch (not in git):** `~/hd-exp/portraits/` (`sources/higher_resolution/`, `work/inputs/`, `work/seedvr2/`, `work/upscale.log`)

## Verdict

- **All 83 portraits are delivered at 420×660** as 24-bit uncompressed BMPs under `pack/portraits/<ID>_L.BMP`, keyed by the original `ARTport.bif` resource names.
- **By source: 59 Beamdog / IWD:EE + 10 artist higher-resolution + 14 SeedVR2.** The 13 portraits with no higher-res source in the community inventory were upscaled with SeedVR2 7B INT8 + `pst`, and **`2MHUM4` fell through from step 2 to step 3** (the justinsweet.com file is a different version of the painting: two extra helmets absent from the game portrait, different crop/tone). Final counts: **59 + 10 + 14 = 83**.
- **Step 1 (Beamdog 59):** all 59 420×660 24-bit BMPs from the community collection match the game portrait's artwork (SIFT inliers 68–826, scale 0.979–1.012). They are shipped byte-for-byte (no processing). 11 are reframed slightly vs the 210×330 game crop, and EMF2 also has a colour/brightness shift; all are the official Beamdog IWD:EE art and are accepted as such.
- **Step 2 (artist 10):** 10 of the 11 proposed artist files match the game portrait (same face, outfit, pose and composition; Pearson r 0.994–0.9995, SSIM 0.860–0.993; 2FDEF1/2MDEF1 are the artist's contrastier originals). Each was brought to 420×660 by an exact uniform-scale crop/resample (transforms below and in `manifest.json`). **`2MHUM4` was rejected** and moved to step 3.
- **Step 3 (SeedVR2 14):** 13 unresolved + `2MHUM4`. Recipe unchanged from the pilot: SeedVR2 7B INT8 x4 (seed `959948902156062`, euler/simple 1 step, cfg 1.0, denoise 1.0, tile 512/128) → `pst` `true_colours` (sigma 2.0 source px) → BOX ×2 to 420×660. At 1× BOX vs the 210×330 originals: MAE 1.57–3.02, PSNR 34.64–40.84 dB, SSIM 0.959–0.979, Pearson r 0.992–0.999; channel-mean drift 0.79–1.00 levels. Review of `step3_*` sheets: identity, outfit, pose and tone are preserved on all 14; added fine detail is generative as in the pilot (e.g. armour filigree and cloth folds), and `2MHUM4` has no extra helmets (matches the original composition).
- **`_S` choice:** `pack/portraits/<ID>_S.BMP` (42×42) carries the **original IWD2 sidebar crop unchanged**. The IWD2 L and S crops differ (S is its own crop, not a resize of L), 42×42 is already native, and the ledger's guidance is to keep the original S unless a candidate preserves readability and identity; no S upscale was attempted. All 166 files are present and keyed by resource name.
  - **Replaced on 2026-12-26:** the small picture is a crop of the large one after all (correlation 0.94 to 1.00 at one place and size, median 0.997), so `_S` is now 168×168, cut from `_L` by `pipeline/portrait_small.py`.
- **Not done:** the six Will Scarlett Ohara new-character extras (optional later; add beside the originals, never replace; the 83 came first). Noted in `manifest.json`.

## Sources acquired (2026-12-26)

The sources were community research and nothing was preloaded on this machine. The Beamdog forum thread's inline imgur images turned out to be **210×330 IWD2 originals** (their `h` imgur variants are smooth upscales, PSNR 44.9 dB vs plain 2× Lanczos; not hi-res sources). The thread's author (ineth) publishes a public collection on Yandex Disk containing the actual hi-res files; that collection was fetched via the Yandex public API on 2026-12-26.

| source group | original URL (checked 2026-12-26) | what the mirror provided | credit |
|---|---|---|---|
| Beamdog / IWD:EE | [Beamdog forum thread 62178](https://forums.beamdog.com/discussion/62178/original-portraits-from-icewind-dale-2) | `from_iwdee/`: 59 `_L.BMP` at 420×660 (53 inherited + 6 IWD2 additions), plus M files (not used) | Beamdog — Icewind Dale: Enhanced Edition |
| Justin Sweet site | `http://justinsweet.com/?page_id=515` (live, but no longer hosts the gallery images) | `from_justinsweet.com/`: 4 JPEGs (2FDEF1+2MDEF1 combined sheet 1348×1000, 2MDEF2 689×1000, 2MDWF1 642×1000, 2MHUM4 670×1000) | Justin Sweet |
| Justin Sweet old gallery | `http://www.justinsweet.com/GALLERY/` (404 today) | `from_old_justinsweet.com/`: 8 JPEGs ~386×580; used only 2FELF3 and 2MDWF2 (the other six are lower-res duplicates of better sources) | Justin Sweet |
| GOG Artworks bonus | GOG Icewind Dale II "Artworks" bonus (requires a GOG purchase) | `from_gog.com/`: 7 JPEGs 400×600 or 440×660; used 2FELF1, 2FELF2, 2MGNM1 (others are lower-res duplicates/superseded) | GOG.com |
| press.icewinddale.com | `http://press.icewinddale.com/` (does not resolve today) | `from_press.icewinddale.com/`: 2 PNGs — `2MPAL1_L.png` 3200×4800 (used) and `2FORC1_L.png` 2064×3190 (superseded by Beamdog) | Beamdog press page |
| SeedVR2 | no external source; local IWD2 original | 14 portraits (13 unresolved + 2MHUM4 fall-through) | derived game art |

- Community mirror: `https://yadi.sk/d/gX6aN2iWy7ak8` (ineth's collection), `higher_resolution.zip`, **64,484,340 B**, SHA-256 `6bbb9dfdf9d68b5e2844c60f2566a0ec9455703877375a6b51f279d42cead47c`.
- Every portrait's manifest entry records `url`, `original_source`, `source_file`, `source_sha256`, `transform`, and the deliverable `sha256`.

## Verification and transforms

Method: compare each candidate to the game's 210×330 `_L` BMP (crop, colours, version). Beamdog ones were aligned with SIFT → RANSAC similarity; artist ones were fitted with SIFT + Nelder-Mead normalised-correlation alignment and then resampled with Pillow Lanczos. Collection metrics are on the 1× BOX-downsampled 420×660 deliverable vs the 210×330 original (MAE in 0–255 levels, PSNR dB, SSIM, Pearson r, RGB mean delta). `pipeline/portrait_pack.py build` recomputes them into `portraits-pack-metrics.json` and the manifest.

### Step 1 — Beamdog / IWD:EE (59, identity)

All 59 files are 420×660 24-bit BMPs, 831,654–831,656 B, distinct SHA-256s, copied byte-for-byte to `pack/portraits/<ID>_L.BMP`. SIFT vs the game original: inliers **68–826** (min EMT 68, max HMF5 826), scale **0.97871–1.01226**. 1× BOX vs original: MAE 0.48–16.11 (median 1.56), SSIM 0.494–0.997 (median 0.980). The 11 that differ in framing by >1 px or >0.2 % scale, plus EMF2's colour shift, are recorded:

| id | SIFT scale | tx | ty | inliers | MAE | SSIM | note |
|---|---:|---:|---:|---:|---:|---:|---|
| EFW2 | 1.01226 | 10.03 | 0.47 | 277 | 16.11 | 0.494 | EE is slightly tighter/shifted |
| HFW3 | 0.98608 | -2.24 | 7.41 | 331 | 10.88 | 0.654 | slight reframing (rot -0.87°) |
| HMF4 | 0.98870 | 9.25 | 3.66 | 332 | 9.81 | 0.644 | slight reframing |
| HMW4 | 0.98995 | 3.09 | 7.12 | 241 | 8.63 | 0.717 | slight reframing |
| HMC3 | 0.97871 | 3.43 | 5.46 | 443 | 7.53 | 0.689 | EE framed wider |
| EMF2 | 1.00054 | 0.13 | -0.00 | 277 | 6.64 | 0.946 | same framing; warmer/brighter colour |
| HMF6 | 1.00063 | -1.87 | -2.01 | 543 | 6.34 | 0.841 | small shift |
| 2FORC1 | 1.00041 | 2.22 | -0.07 | 419 | 6.19 | 0.832 | small shift |
| HMF7 | 1.00000 | -8.10 | 0.30 | 132 | 5.31 | 0.697 | small horizontal shift |
| HMC2 | 1.00143 | 1.88 | -1.27 | 468 | 3.52 | 0.938 | small shift |
| EMT | 1.00117 | -0.28 | 0.23 | 68 | 3.37 | 0.915 | fewer features (dark portrait) |

No Beamdog file was rejected; all face/outfit/pose content matches the originals.

### Step 2 — artist sources (11 proposed → 10 accepted, 1 fall-through)

Transform is `x_out = s*x_src + tx`, `y_out = s*y_src + ty` (uniform scale + translation from source pixels to the 420×660 output); output is a single Pillow Lanczos resize of the source crop box to 420×660. No colour transform was applied (2FDEF1/2MDEF1 are the artist's own contrastier versions; numbers include their raw colour delta).

| id | source group | source file | scale s | tx | ty | source crop box (px) | MAE | SSIM | r | Δcolour |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|
| 2FDEF1 | justinsweet.com | 2FDEF1_and_2MDEF1.jpg (right half) | 0.689471 | -481.814 | -13.430 | 698.8, 19.5, 1308.0, 976.7 | 9.05 | 0.860 | 0.9968 | 3.38 |
| 2MDEF1 | justinsweet.com | 2FDEF1_and_2MDEF1.jpg (left half) | 0.686694 | -26.323 | -11.248 | 38.3, 16.4, 650.0, 977.5 | 8.17 | 0.936 | 0.9993 | 6.49 |
| 2MDEF2 | justinsweet.com | 2MDEF2.jpg | 0.786423 | -60.107 | -125.979 | 76.4, 160.2, 610.5, 999.4 | 1.72 | 0.989 | 0.9992 | 0.80 |
| 2MDWF1 | justinsweet.com | 2MDWF1.jpg | 0.695804 | -0.263 | -15.580 | 0.4, 22.4, 604.0, 970.9 | 1.15 | 0.987 | 0.9967 | 0.63 |
| 2FELF3 | old gallery | 2FELF3_L.jpg (386×580) | 1.138194 | -9.715 | 0.000 | 8.5, 0.0, 377.5, 579.9 | 2.58 | 0.964 | 0.9992 | 1.26 |
| 2MDWF2 | old gallery | 2MDWF2_L.jpg (386×580) | 1.138211 | -9.416 | 0.255 | 8.3, -0.2, 377.3, 579.6 | 1.98 | 0.960 | 0.9936 | 1.21 |
| 2FELF1 | GOG Artworks | 2FELF1_L.jpg (440×660) | 1.000104 | -0.068 | 0.052 | 0.1, -0.1, 420.0, 659.9 | 1.34 | 0.977 | 0.9991 | 0.36 |
| 2FELF2 | GOG Artworks | 2FELF2_L.jpg (400×600) | 1.345072 | -43.653 | -42.992 | 32.5, 32.0, 344.7, 522.6 | 1.27 | 0.982 | 0.9990 | 0.46 |
| 2MGNM1 | GOG Artworks | 2MGNM1_L.jpg (400×600) | 1.100066 | -19.949 | 0.062 | 18.1, -0.1, 399.9, 599.9 | 1.51 | 0.977 | 0.9988 | 0.56 |
| 2MPAL1 | press.icewinddale.com | 2MPAL1_L.png (3200×4800) | 0.144273 | -29.733 | -32.355 | 206.1, 224.3, 3117.2, 4798.9 | 1.18 | 0.993 | 0.9995 | 0.47 |

- **Rejected — `2MHUM4` (justinsweet.com `2MHUM4.jpg`, 670×1000):** the website file is a different version of the painting — it has a hanging helmet at top-left and a golden helmet at bottom-right that are absent from the game's portrait, plus a different crop and much stronger contrast. SIFT gives 252/316 inliers, but template correlation is only 0.85–0.91 (vs 0.99+ for the accepted files) and SSIM is 0.512 (0.595 after a per-channel colour fit). The extra objects cannot be cropped out without cutting the figure, so it fails the "same face, outfit, pose; different art/version" check and falls through to step 3. Review comparison: `pack/review/portraits/step2_rejected_2MHUM4.png`.

## Step 3 — SeedVR2 7B INT8 + PST (14: 13 unresolved + 2MHUM4)

Recipe (`pipeline/experiments/seedvr2.md`), with the issue #43 edge fix: input is the game's 210×330 `_L` BMP **mirror-padded by 16 px on all sides** (242×362 RGB PNG; `pipeline/portrait_pack.py upscale`, `SEEDVR2_MIRROR_PAD = 16`); ComfyUI 0.49.0 native on MPS, `seedvr2_7b_int8_convrot.safetensors` + `seedvr2_ema_vae_fp16.safetensors`; `LoadImage → ResizeImageMaskNode(lanczos x4) → SeedVR2Preprocess → VAEEncodeTiled 512/128 → SeedVR2Conditioning → KSampler(euler/simple, 1 step, cfg 1.0, denoise 1.0, seed 959948902156062) → VAEDecodeTiled 512/128 → SeedVR2PostProcessing(none) → SaveImage`; then `pst` = `postproc.true_colours(raw_4x, padded_1x, sigma=2.0)`; then crop the 64 px (16 source px × 4) padded border from each side (968×1448 → 840×1320); then BOX downsample ×2 (840×1320 → 420×660). No face enhancer, no repaint. The first run (2026-12-26, no padding) is superseded by the edge fix below.

`pipeline/portrait_pack.py upscale` was run for the 14 IDs; it shares the ComfyUI queue with the other workers. All 14 raw outputs were 840×1320 RGB; per-run timings, raw paths and final PNG SHA-256 are in `~/hd-exp/portraits/seedvr2/metrics.json` (full per-portrait metrics also in `pipeline/experiments/portraits-pack-metrics.json`).

| id | 1× MAE | PSNR | SSIM | r | Δcolour | mean out RGB | mean game RGB |
|---|---:|---:|---:|---:|---:|---|---|
| 2FGNM1 | 1.96 | 37.35 | 0.9753 | 0.9986 | 0.99 | 173.21, 161.13, 129.75 | 172.22, 160.15, 128.76 |
| 2FHUM1 | 2.75 | 34.64 | 0.9654 | 0.9928 | 0.97 | 79.46, 59.61, 38.19 | 78.48, 58.64, 37.23 |
| 2FHUM2 | 1.98 | 37.46 | 0.9723 | 0.9926 | 0.90 | 55.35, 31.33, 17.28 | 54.42, 30.46, 16.37 |
| 2FHUM3 | 2.70 | 35.37 | 0.9604 | 0.9972 | 0.97 | 140.38, 109.26, 65.54 | 139.41, 108.30, 64.56 |
| 2FTIF1 | 1.88 | 37.99 | 0.9729 | 0.9988 | 0.89 | 80.73, 75.50, 70.85 | 79.82, 74.61, 69.99 |
| 2MAAS1 | 2.18 | 36.69 | 0.9705 | 0.9963 | 0.94 | 62.81, 47.79, 20.67 | 61.83, 46.82, 19.81 |
| 2MELF1 | 1.92 | 38.30 | 0.9651 | 0.9988 | 0.91 | 55.75, 50.13, 52.84 | 54.80, 49.22, 51.96 |
| 2MHAF1 | 1.95 | 38.21 | 0.9793 | 0.9990 | 0.98 | 80.48, 75.88, 77.11 | 79.50, 74.91, 76.12 |
| 2MHUM2 | 1.57 | 40.84 | 0.9782 | 0.9994 | 0.95 | 85.54, 75.37, 51.15 | 84.58, 74.43, 50.18 |
| 2MHUM3 | 1.58 | 37.99 | 0.9739 | 0.9919 | 0.79 | 47.16, 28.87, 11.26 | 46.34, 28.12, 10.45 |
| 2MHUM4 | 2.08 | 37.82 | 0.9606 | 0.9947 | 0.96 | 54.70, 44.55, 22.94 | 53.74, 43.60, 21.98 |
| 2MHUM5 | 1.82 | 38.30 | 0.9767 | 0.9992 | 0.92 | 122.60, 111.77, 99.07 | 121.69, 110.87, 98.14 |
| 2MHUM6 | 3.02 | 35.32 | 0.9589 | 0.9977 | 1.00 | 82.20, 116.18, 103.51 | 81.20, 115.18, 102.49 |
| 2MHUM7 | 2.21 | 36.88 | 0.9738 | 0.9978 | 0.92 | 75.78, 70.08, 61.24 | 74.86, 69.18, 60.31 |

Visual review: `pack/review/portraits/step3_seedvr2.png` (all 14, original next to new) and `step3_seedvr2_details_1.png` / `_2.png` (native 420×660 pixels, original nearest ×2 next to new). I inspected all 14 pairs: same face, expression, outfit, pose, props and framing; no repainting visible; `pst` keeps the channel means within ~1 level while sharpening armour/cloth/skin detail. Generative additions are of the pilot kind (armour engraving, cloth folds, hair strands, background texture) and still need the human identity/invention sign-off required by `pipeline/fidelity.md`.

### Edge fix (issue #43, 2026-12-27)

thierbig's note in #43: the last 2 right columns and last 1–2 bottom rows of the 14 SeedVR2 portraits are off (a thin bright line beside an off-by-one dark edge; visible best on `2FGNM1`, `2MHUM5`, `2FTIF1`). Cause: SeedVR2's x4 output has a border artefact in the last source pixel at the right/bottom of the canvas. Fix: mirror-pad the 210×330 original by **16 px on all sides** (`np.pad(..., mode="reflect")`), run the identical SeedVR2 recipe on the padded 242×362 input (raw 968×1448), compute PST `true_colours` on the padded pair, crop the 64 px (×4) padded border off, then BOX ×2 to 420×660. Code: `pipeline/portrait_pack.py` (`SEEDVR2_MIRROR_PAD`, `mirror_pad`, `cmd_upscale`; `--pad` defaults to 16), manifest transform type `seedvr2_mirrorpad_pst_box` with `mirror_pad_px: 16`.

Edge-line metric: mean absolute luminance difference (0–255 levels) across the whole edge between the last column (or row) and its neighbour; the old artefact is a bright second-last column/row next to a dark last column/row. All 14 re-upscaled; before/after:

| id | last-col vs prev | last-row vs prev | new MAE | PSNR | SSIM | r | Δcolour |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2FGNM1 | 82.48 → 0.91 | 53.38 → 1.67 | 1.68 | 39.31 | 0.9797 | 0.9991 | 0.96 |
| 2FHUM1 | 8.72 → 4.68 | 16.93 → 1.13 | 2.68 | 34.57 | 0.9666 | 0.9928 | 0.94 |
| 2FHUM2 | 5.46 → 1.95 | 6.90 → 1.38 | 2.01 | 36.82 | 0.9707 | 0.9914 | 0.86 |
| 2FHUM3 | 46.36 → 1.89 | 39.82 → 0.77 | 2.57 | 35.49 | 0.9611 | 0.9973 | 0.92 |
| 2FTIF1 | 55.18 → 0.92 | 4.65 → 1.46 | 1.71 | 38.92 | 0.9762 | 0.9991 | 0.86 |
| 2MAAS1 | 28.72 → 10.30 | 2.68 → 1.04 | 2.17 | 36.14 | 0.9706 | 0.9958 | 0.89 |
| 2MELF1 | 15.07 → 1.32 | 6.37 → 1.95 | 1.85 | 38.44 | 0.9672 | 0.9988 | 0.89 |
| 2MHAF1 | 46.83 → 2.18 | 13.64 → 1.96 | 1.81 | 38.77 | 0.9809 | 0.9992 | 0.93 |
| 2MHUM2 | 18.62 → 0.57 | 7.20 → 1.05 | 1.50 | 40.90 | 0.9782 | 0.9994 | 0.90 |
| 2MHUM3 | 8.33 → 0.41 | 8.24 → 0.17 | 1.44 | 38.32 | 0.9770 | 0.9925 | 0.72 |
| 2MHUM4 | 7.61 → 0.85 | 7.99 → 2.14 | 2.02 | 37.55 | 0.9606 | 0.9942 | 0.90 |
| 2MHUM5 | 62.21 → 3.63 | 38.13 → 0.81 | 1.56 | 40.10 | 0.9798 | 0.9995 | 0.86 |
| 2MHUM6 | 35.68 → 3.18 | 24.42 → 10.83 | 3.06 | 35.07 | 0.9563 | 0.9976 | 0.97 |
| 2MHUM7 | 43.18 → 0.44 | 4.90 → 1.50 | 2.00 | 37.44 | 0.9769 | 0.9981 | 0.83 |

- Three worst: `2FGNM1` last-column delta **82.48 → 0.91**, last-row **53.38 → 1.67**; `2MHUM5` **62.21 → 3.63** / **38.13 → 0.81**; `2FTIF1` **55.18 → 0.92** / **4.65 → 1.46**.
- Residual new values above ~5 (2MAAS1 col 10.3, 2MHUM6 row 10.8) are real image content at the border, not artefacts: the original's own adjacent-pixel difference there is 9.8 (2MAAS1 last cols) and 15.0 (2MHUM6 last rows), and the new 1× BOX downsample matches the game original within ≤3.2 mean levels in the last 4 columns/rows (old had −11 to −24 spikes).
- Otherwise the same pictures: same face/outfit/pose/composition and channel means (Δcolour 0.72–0.97 levels vs 0.79–1.00 before); 1× metrics vs the game original are equal or slightly better on every id (e.g. 2FGNM1 SSIM 0.9753 → 0.9797). Per-pixel generative fine detail re-rolled slightly because the canvas size changed (old-vs-new SSIM 0.94–0.96, not a regression; the upscale itself is seed-fixed but latent geometry differs with the padded canvas). Stats per id: `~/hd-exp/portraits/seedvr2/edge_fix_metrics.json`, old outputs kept in `~/hd-exp/portraits/seedvr2/pre_edgefix/`.
- Changed files: 14 `pack/portraits/<ID>_L.BMP` (updated sha256 in manifest), their 14 `pack/portraits/<ID>_S.BMP` (168×168 cut from the new L by `pipeline/portrait_small.py`; the other 69 `_S.BMP` and all 69 other `_L.BMP` are byte-identical — only 28 BMPs differ in git), `pack/portraits/manifest.json` (14 entries: `transform`, `sha256`, `files.L`, `verification`; S entry refreshed), `pipeline/experiments/portraits-pack-metrics.json`, review sheets `step3_seedvr2.png`, `step3_seedvr2_details_1.png`, `_2.png`, `all83_original_next_to_new.png`, this report, `pipeline/portrait_pack.py`. `portrait_pack.py sheets` gained `--only` to rebuild just `step3`+`all83`.

## Pack layout and format

- `pack/portraits/<ID>_L.BMP` — 420×660, 24-bit uncompressed BMP, 831,654 B each (Pillow writes standard bottom-up 24-bit BMP; Beamdog files copied byte-for-byte). Keys are original `ARTport.bif` resource names (`<ID>_L`, `<ID>_S`), matching the pack rule "keyed by original resource name".
- `pack/portraits/<ID>_S.BMP` — 42×42, 24-bit BMP, 5,432 B, **original IWD2 sidebar crop copied byte-for-byte** (see Verdict for why). Original L/S crops differ; deriving S from the new L would change identity/framing without resolution gain, and the ledger procedure says to review S separately and keep the original if no candidate preserves readability/identity.
- `pack/portraits/manifest.json` — schema_version 1; top-level `summary`, `sources`, `rejected_sources`, `portraits` (one entry per ID with `id`, `source` ∈ beamdog/artist/seedvr2, `source_group`, `credit`, `url`, `original_source`, `source_file`, `source_sha256`, `transform`, `sha256`, `files.L/S` with size/bytes/sha256, `verification` metrics/alignment).
- `pack/portraits/README.md` and `CREDITS.md` — layout, credits, source table, note that the 6 Will Scarlett Ohara extras are not done.
- `pipeline/experiments/portraits-pack-metrics.json` — full generated metrics/transforms per portrait.
- **No images in `pipeline/`.** Sources and SeedVR2 intermediates stay in `~/hd-exp/portraits/`; only pack outputs and review sheets are under `pack/`.

### Review sheets (`pack/review/portraits/`)

- `step1_beamdog_1.png` … `step1_beamdog_3.png` — all 59 Beamdog portraits, original 210×330 next to new 420×660 (shown at 1×).
- `step2a_justin_sweet_site.png`, `step2b_justin_sweet_old_gallery.png`, `step2c_gog_artworks.png`, `step2d_press_icewinddale.png` — the 10 accepted artist sources, original next to new.
- `step2_rejected_2MHUM4.png` — original, rejected justinsweet.com crop/full painting, and delivered SeedVR2 result.
- `step3_seedvr2.png` — all 14 SeedVR2 portraits, original next to new; `step3_seedvr2_details_1.png`, `_2.png` — native-size pairs.
- `all83_original_next_to_new.png` — all 83 combined overview.
- `s_original_kept.png` — the unchanged 42×42 sidebar crops (all 83, 3× nearest).

## Timings and environment

- Machine: Apple M5 Max, 18 cores, 128 GB; macOS 27.3; ComfyUI 0.49.0 on 127.0.0.1:8188; `~/hd-exp/seedvr2/venv` Python 3.12.13 (Pillow 13, numpy 2.5.5, scipy 1.18.1, scikit-image 0.26.0, opencv 5.1.0).
- Source acquisition: Yandex public API redirect + download of `higher_resolution.zip` (64.5 MB) — 2026-12-26.
- SeedVR2: 12 of 14 prompts completed in **8.31–12.25 s** each (sum 112.98 s; PST + PNG save adds ~0.5–1.0 s each). Two queued behind the other worker's long movie prompt: `2FGNM1` 365.88 s and `2MHUM7` 5507.40 s. Sum of recorded elapsed time = **5986.3 s** (sum wall 5996.4 s, ≈1 h 40 min), almost all of it shared-queue waiting, not portrait inference. All 14 raw outputs were 840×1320 RGB. (The `peak_footprint_gb` field in the scratch per-run JSON is from the shared `footprint` sampler and is not meaningful here; ignore it.)
- GPU queue was shared with the movie worker (s56a); the 14 portrait prompts queued behind its running prompt and completed in sequence.

## Reproduce

```sh
# 1. acquire the community mirror (public Yandex API, no auth):
#    GET https://cloud-api.yandex.net/v1/disk/public/resources/download?public_key=https%3A%2F%2Fyadi.sk%2Fd%2FgX6aN2iWy7ak8&path=%2Fhigher_resolution
#    -> unzip higher_resolution.zip into ~/hd-exp/portraits/sources/
# 2. SeedVR2 for the 14 fall-throughs (needs ComfyUI on 127.0.0.1:8188):
~/hd-exp/venv/bin/python pipeline/portrait_pack.py upscale
# 3. verify all sources, write pack/portraits + manifest + metrics:
~/hd-exp/venv/bin/python pipeline/portrait_pack.py build
# 4. review sheets:
~/hd-exp/venv/bin/python pipeline/portrait_pack.py sheets
```

## Open issues / limits

- Beamdog's 420×660 IWD:EE art is taken as supplied; 11 differ slightly in framing from the IWD2 210×330 originals and EMF2 is warmer/brighter (listed above). The target asks for 420×660 matching art, not a re-crop of Beamdog's art.
- 2FDEF1 and 2MDEF1 artist files are higher-contrast originals; no colour matching was applied (the brief says minimal processing / no repainting).
- SeedVR2 adds invented fine detail (same face/outfit/pose and `pst`-preserved tone, but not recovered pixels); human identity/invention review remains required before shipping, as in `seedvr2.md`.
- The 6 Will Scarlett Ohara new-character portraits are **not done** (optional extras; permission with credit; add beside originals, never replace).
- The `_S` files are the original 42×42 IWD2 crops unchanged; no 42×42 improvement was attempted.
