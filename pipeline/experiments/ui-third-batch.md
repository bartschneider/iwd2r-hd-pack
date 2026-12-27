# HD interface — third (last) batch: `3-start`, `7-loading`, `4-items`, `5-spells` + `WMAP1`–`WMAP3` at 4x (SeedVR2 7B INT8 + `pst`)

**Date:** 2026-12-27 · **Issue:** thierbig/iwd2r-hd-pack#46 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (UI chrome row)
**Branch:** `ui/interface-third-batch` (off upstream/main `4b37d64`) · **PR:** [thierbig/iwd2r-hd-pack#53](https://github.com/thierbig/iwd2r-hd-pack/pull/53)
**Script (repo):** `pipeline/ui_third_batch_seedvr2.py` (`upscale`, `sheets`), reusing helpers from `pipeline/ui_upscale_seedvr2.py` and `pipeline/ui_second_batch_seedvr2.py`
**Metrics (repo):** `pipeline/experiments/ui-third-batch-metrics.json` (scratch copy: `~/hd-exp/ui/work3/metrics_summary.json`)
**Pack assets (repo):** `pack/ui/` — 2077 new files (81 `.HDM` + 1996 `.HDB`), 633 MB; batch 1+2's 193 files untouched
**Review sheets (repo):** `pack/review/ui/` — 20 new `b3_*.png` PNGs, 80.3 MB; batches 1+2's 35 PNGs untouched
**Scratch (not in git):** `~/hd-exp/ui/` (`1x/`, `4x/`, `work3/raw`, `work3/inputs`, `work3/runs.json`, `work3/metrics_summary.json`, `work3/sheets.json`, `work3/art3/`, `work3/pack3/`, `work3/pack_all/`, `run3.log`); summary copy `~/hd-exp/ui3.md`

## Verdict

- **All 2,993 new pictures of the third batch are done at exactly 4x**, same names. `pack_ui.py pack` accepts everything: third batch alone **`2993 of 4564 pictures in 2077 files, 633 MB`**; together with batches 1+2 **`4404 of 4564 pictures in 2270 files, 1108 MB`**, no wrong sizes or names. 2077 new files = 81 `.HDM` + 1996 `.HDB`; all 193 batch 1+2 files are byte-identical to the combined pack, untouched.
- **Scope matches the issue:** the folders total **103 / 11.369 MP** (`3-start`), **34 / 5.298 MP** (`7-loading`), **2,469 / 5.985 MP** (`4-items`), **385 / 0.394 MP** (`5-spells`) plus **3 / 0.741 MP** (`WMAP1`–`WMAP3`), exactly thierbig's table (103 / 11.4; 34 / 5.3; 2,469 / 6.0; 385 / 0.4; + 3 maps). `3-start/START.png` (800x600, 0.48 MP) was already done in batch 1 (`pack/ui/START.HDM`), so it is left untouched and the new batch is **2,993 pictures / 23.307 MP at 1x** (102 + 34 + 2469 + 385 + 3). `8-rest` (56 pictures) and the other 104 `6-maps` pictures are left out.
- **Colours and brightness are kept.** `pst` (sigma 2.0 source px) holds screen/panel mean per-channel drift to ≤ **0.12 levels** (start), ≤ **0.81** (loading), ≤ **0.01** (world maps); item sheet cells ≤ **5.87** (median 0.15; only `GRING01-000`, a 12x11 px pixel icon), spells ≤ **1.59** (median 0.12), start buttons/frames ≤ **0.99**. At 1x BOX, start panels differ by **MAE 1.74–5.14 (median 3.35), PSNR 30.37–40.67 dB (median 34.02)**; loading panels **2.25–11.89 (median 3.91), PSNR 22.95–38.83**; world maps **4.21–4.74, PSNR 31.15–32.66**; items **0.37–24.98 (median 2.56), PSNR 17.33–46.17 (median 32.72)**; spells **1.26–9.66 (median 4.73), PSNR 24.63–41.38 (median 30.28)**.
- **Transparent backgrounds keep clean edges, no rim.** Every `holes=yes` picture is padded with **its own edge colour** (median RGB of the opacity boundary ring), not a shared hole colour, then mirror-padded as sheet cells; RGB under holes is the extractor's nearest-colour fill. All 2,546 RGBA pictures of the batch keep silhouette **IoU 1.0000**. Panels: 11 RGBA start screens alpha MAE 0.0006, coverage drift 0.0000; loading RGBA panels 0.0194–0.0703 (tiny 5x5 `GTRSPCAP`), coverage drift ≤ 0.0051; sheet cells alpha MAE ≤ 0.0764 and coverage drift ≤ 0.0230 (tiny item/spell pixel art, bicubic x4 of 1x binary masks).
- **Item pairs match:** the two pictures of each item — bag `-000` and dragged `-001` — are one set and stay in **ONE sheet** (1,192 bag+dragged pairs + 85 single-frame items = 1,277 sets on 24 sheets); 2,469 item pictures all accepted. All 1,665 BAM sets (items + spells + start/loading) are kept whole in one sheet, in frame order.
- **Button/state and animation sets stay together:** `GBTNLRG3` 24 frames (3-start) and `MMTRCHB` 30 frames, `SKULANIM` 6 frames + `GTREAS02` (7-loading), `IMISC84` 2 frames (5-spells) — each set in its own sheet, frame order preserved.
- **No outlier re-run was needed.** The worst `pack_ui.py` "least like the original" entries are tiny pixel icons where 1-px dither/outline changes count heavily in the mean over a 10–36 px picture: `GRING01-000 25.0` (12x11), `GGEM01-000 22.2` (10x10), `GAMUL02-000 22.0` (18x18), `GTREAS02-000 20.8` (36x27), `GDAGG01-000 20.6` (15x13), plus the earlier `STATES2-124 25.0` and `MAPICONS-007 22.9` from batch 2. Their colour drift is small (`GRING01-000` max 5.87 levels, blue down 5.87; next `GGEM01-000` 3.73; the rest ≤ 3.14) and `b3_items_holes_4x.png` / `b3_loading_holes_sprites.png` show the same designs, colours and silhouettes. No picture was dropped or re-run.
- **Caveat — generative detail.** SeedVR2 adds stone/metal grain, scratches, painterly relief and smooths 1-px pixel dither on the small icons (items, spells, loading bars); it also invents sharper terrain detail in the world maps (`b3_world_maps_details.png`). That is generative, not recovered. No text-bearing pictures are in this batch; human in-game review is still required before release, as for batches 1+2.

## What was extracted / selected (step 1)

From `~/hd-exp/ui/1x/ui.csv` (already extracted: 4,564 pictures, 49.06 MP at 1x):

| folder | thierbig table | in ui.csv | 1x MP | done in this batch | notes |
|---|---|---:|---:|---:|---|
| `3-start` | 103 / 11.4 MP | 103 | 11.369 | **102** (10.889 MP) | 49 MOS panels (48 new + `START` done in batch 1) + 54 BAM pictures (`GBTNLRG3` 24, `MMTRCHB` 30); 41 holes (11 RGBA panels + 30 `MMTRCHB`) |
| `7-loading` | 34 / 5.3 MP | 34 | 5.298 | **34** (5.298 MP) | 27 MOS panels (2x 800x600, 16x 764x394 LOAD screens, 9 small bars/icons) + BAM `SKULANIM` 6, `GTREAS02` 1; 13 holes |
| `4-items` | 2,469 / 6.0 MP | 2,469 | 5.985 | **2,469** (5.985 MP) | 1,277 BAM sets: 1,192 bag (`-000`, 32x32) + dragged (`-001`, 64x64/other) pairs + 85 single-frame items (one `-001` single `IMMMETE-001`); 2,468 holes (only `SPWI115B-000` is RGB) |
| `5-spells` | 385 / 0.4 MP | 385 | 0.394 | **385** (0.394 MP) | 384 BAM sets: 383 single-frame + `IMISC84` pair; 166 `SPWI`, 155 `SPPR`, 54 `SPIN`, 6 `SPLN`, 2 `IMISC`, `IHUM`, `IMOON`; 24 holes |
| `6-maps` `WMAP1`–`WMAP3` | + 3 maps | 3 | 0.741 | **3** (0.741 MP) | 630x392 each, RGB; other 104 `6-maps` (overview maps) excluded |
| **total** | | **2,994** | **23.787** | **2,993 new** (23.307 MP) | `8-rest` (56) excluded |

## Recipe

Same as batch 1+2 (`pipeline/experiments/ui-first-batch.md`, `ui-second-batch.md`), same recipe values:

| item | value |
|---|---|
| model / VAE | `seedvr2_7b_int8_convrot.safetensors` / `seedvr2_ema_vae_fp16.safetensors`; MPS, ComfyUI 0.49.0 |
| node recipe | `LoadImage → ResizeImageMaskNode(lanczos x4) → SeedVR2Preprocess → VAEEncodeTiled 512/128 → SeedVR2Conditioning → KSampler → VAEDecodeTiled 512/128 → SeedVR2PostProcessing(none) → SaveImage` |
| sampler | euler / simple, 1 step, cfg 1.0, denoise 1.0, seed `959948902156062` |
| colour | `postproc.true_colours` (PST:EE `true_colours`, Gaussian sigma **2.0 source px**) on the padded pair, once, before cropping/slicing |
| panels (78: 48 start + 27 loading + 3 maps) | mirror-pad **16 px** (`reflect`) all sides; grid/feather machinery as batch 1, **crop 1152 / overlap 128**; all 78 ran as single crops (largest padded 832x632) |
| BAM sheets (2,915 SeedVR2 pictures) | each frame cell padded **8 px** (holes=yes: flat **own edge colour** = median RGB of the opacity boundary ring; RGB: mirror pad); whole sets kept together in frame order and shelf-packed into **28 sheets** (992 px max content width, ≤0.55 MP content; items 24, spells 2, start 1, loading 1); sheet mirror-padded **16 px** and upscaled once; cells sliced 8 x 4 px inside each cell; PST on the padded sheet before slicing |
| holes=yes | RGB input = extractor's nearest-colour fill under holes; alpha = 1x 0/255 mask resized x4 with Pillow **bicubic**, saved RGBA |
| bitmap fonts | none in this batch (no `NUMFONT`/`NUMBER`/`CAROT`; text-free pictures) |
| outputs | 4x PNG at `~/hd-exp/ui/4x/NAME.png`; pack into `pack/ui/NAME.HDM/.HDB` |
| caching | raw inference outputs in `work3/raw/<sha256[:20]>.png`; a rerun resumes |

## Results per group (all SeedVR2)

Detailed per-picture numbers are in `pipeline/experiments/ui-third-batch-metrics.json`. `MAE`/`PSNR` are 1x BOX against the extracted source over black (premultiplied for RGBA); `drift` = max |mean channel difference| (levels of 255); alpha metrics over all RGBA pictures in the group.

| group | pictures | holes | MAE 1x min / med / max | PSNR dB min / med / max | drift max | alpha (RGBA pictures) |
|---|---:|---:|---|---|---:|---|
| start panels (3-start MOS, 48) | 48 | 11 | 1.74 / 3.35 / 5.14 | 30.37 / 34.02 / 40.67 | 0.12 | alpha MAE max 0.0006; IoU 1.0000; coverage drift 0.0000 |
| start sheets (GBTNLRG3 24 + MMTRCHB 30) | 54 | 30 | 2.01 / 2.10 / 5.03 | 30.61 / 36.97 / 37.54 | 0.99 | alpha MAE max 0.0113; IoU 1.0000; coverage drift 0.0000 |
| loading panels (7-loading MOS, 27) | 27 | 6 | 2.25 / 3.91 / 11.89 | 22.95 / 33.32 / 38.83 | 0.81 | alpha MAE max 0.0703; IoU 1.0000; coverage drift 0.0051 |
| loading sheets (SKULANIM 6 + GTREAS02 1) | 7 | 7 | 3.61 / 4.70 / 20.82 | 17.88 / 29.88 / 32.24 | 0.68 | alpha MAE max 0.0231; IoU 1.0000; coverage drift 0.0013 |
| items, all sheets (4-items) | 2,469 | 2,468 | 0.37 / 2.56 / 24.98 | 17.33 / 32.72 / 46.17 | 5.87 | alpha MAE max 0.0764; IoU 1.0000; coverage drift 0.0230 |
| — bag/dragged pair `-000` 32x32 (899) | 899 | 899 | med 2.44 (max 10.36) | — | 0.81 | — |
| — dragged `-001` 64x64 (804) | 804 | 804 | med 1.48 (max 7.48) | — | 0.35 | — |
| spells, all sheets (5-spells) | 385 | 24 | 1.26 / 4.73 / 9.66 | 24.63 / 30.28 / 41.38 | 1.59 | alpha MAE max 0.0395; IoU 1.0000; coverage drift 0.0028 |
| world maps (WMAP1–3) | 3 | 0 | 4.21 / 4.23 / 4.74 | 31.15 / 32.49 / 32.66 | 0.01 | — |
| **all new pictures** | **2,993** | **2,546** | — | — | **5.87** | all silhouette IoU 1.0000 |

Worst SeedVR2 "least like the original" (exact `pack_ui.py` values): `GRING01-000 24.98` (12x11 item bag icon), `GGEM01-000 22.21`, `GAMUL02-000 21.96`, `GTREAS02-000 20.82` (36x27 loading chest), `GDAGG01-000 20.55`, `GSHLD08-000 18.42`, `GMISC62-000 18.26`, `GBELT01-000 18.09`, `IMISC58-000 17.81`, `GBOOK01-000 17.60`. Worst spells: `SPWI108B-000 9.66`, `SPWI601B-000 9.09`, `SPWI614B-000 8.59`, `IMISC84-000 8.51`. Worst start panels: `GUICNAME 5.14`, `GMPNCGMB 4.71`; worst loading: `GTRSPCAP 11.89` (5x5), `GTRBPCAP 8.59` (8x8), `GTRBPSK2 7.17`, `GTRSPSK2 6.60`; maps `WMAP2 4.74`.

## Panel table

`wall s` = observed wall per panel on the pass (one prompt each, GPU idle); `pack_diff` = exact value `pack_ui.py pack` screens by.

| picture | 1x | 4x | mode | MAE 1x | PSNR dB | pack_diff | drift | wall s | notes |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| GUISRSVB | 800x600 | 3200x2400 | RGB | 3.92 | 33.18 | 3.92 | 0.01 | 40.52 |  |
| GCGPARTY | 800x600 | 3200x2400 | RGB | 3.68 | 33.30 | 3.68 | 0.02 | 50.38 |  |
| GPMO10 | 800x600 | 3200x2400 | RGB | 3.89 | 33.51 | 3.89 | 0.00 | 51.66 |  |
| GUICARBB | 800x600 | 3200x2400 | RGB | 3.32 | 35.27 | 3.32 | 0.01 | 62.79 |  |
| GUICGB | 800x600 | 3200x2400 | RGB | 3.78 | 33.52 | 3.78 | 0.02 | 58.15 |  |
| GUICHP0B | 800x600 | 3200x2400 | RGB | 3.21 | 34.91 | 3.21 | 0.02 | 56.71 |  |
| GUICHP1B | 800x600 | 3200x2400 | RGB | 3.27 | 34.69 | 3.27 | 0.02 | 55.18 |  |
| GUICHP2B | 800x600 | 3200x2400 | RGB | 3.46 | 34.27 | 3.46 | 0.02 | 51.71 |  |
| GUICHP3B | 800x600 | 3200x2400 | RGB | 3.17 | 35.03 | 3.17 | 0.02 | 51.39 |  |
| GUICHP4B | 800x600 | 3200x2400 | RGB | 3.17 | 35.02 | 3.17 | 0.02 | 49.55 |  |
| GUICHP5B | 800x600 | 3200x2400 | RGB | 2.77 | 35.54 | 2.77 | 0.01 | 49.65 |  |
| GUICHP6B | 800x600 | 3200x2400 | RGB | 3.10 | 35.25 | 3.10 | 0.02 | 50.61 |  |
| GUIMOVB | 800x433 | 3200x1732 | RGB | 3.63 | 34.14 | 3.63 | 0.01 | 38.25 |  |
| GMPVCHRB | 549x467 | 2196x1868 | RGB | 3.31 | 33.25 | 3.31 | 0.02 | 27.58 |  |
| GUIABB | 530x465 | 2120x1860 | RGBA | 3.10 | 34.58 | 3.10 | 0.02 | 26.65 | alpha hole panel |
| GUIAPB | 530x465 | 2120x1860 | RGBA | 2.79 | 35.25 | 2.79 | 0.03 | 26.92 | alpha hole panel |
| GUICEXP | 530x465 | 2120x1860 | RGBA | 2.83 | 34.81 | 2.83 | 0.03 | 26.86 | alpha hole panel |
| GUICLST | 530x465 | 2120x1860 | RGBA | 2.83 | 34.92 | 2.83 | 0.03 | 27.55 | alpha hole panel |
| GUICRACE | 530x465 | 2120x1860 | RGBA | 3.44 | 33.83 | 3.44 | 0.03 | 27.34 | alpha hole panel |
| GUIFEAT | 530x465 | 2120x1860 | RGBA | 3.12 | 34.06 | 3.12 | 0.02 | 26.71 | alpha hole panel |
| GUIFEAT2 | 530x465 | 2120x1860 | RGBA | 3.18 | 33.77 | 3.18 | 0.02 | 27.22 | alpha hole panel |
| GUIGDB | 530x465 | 2120x1860 | RGBA | 3.45 | 33.91 | 3.45 | 0.03 | 27.87 | alpha hole panel |
| GUIHSB | 530x465 | 2120x1860 | RGBA | 3.09 | 34.46 | 3.09 | 0.03 | 27.13 | alpha hole panel |
| GUISEX | 530x465 | 2120x1860 | RGBA | 3.29 | 33.98 | 3.29 | 0.03 | 26.4 | alpha hole panel |
| GUISPL2 | 530x465 | 2120x1860 | RGBA | 3.37 | 34.17 | 3.37 | 0.02 | 27.27 | alpha hole panel |
| STARTN | 800x600 | 3200x2400 | RGB | 2.94 | 35.88 | 2.94 | 0.01 | 49.85 |  |
| GMPNCGMB | 310x455 | 1240x1820 | RGB | 4.71 | 31.28 | 4.71 | 0.01 | 17.21 |  |
| GMPNIPXB | 309x396 | 1236x1584 | RGB | 3.46 | 33.72 | 3.46 | 0.01 | 15.2 | also feeds GMPNMODB.MOS |
| GMPNSERB | 309x388 | 1236x1552 | RGB | 4.47 | 32.64 | 4.47 | 0.02 | 14.94 |  |
| GUIVERB | 281x193 | 1124x772 | RGB | 3.87 | 32.95 | 3.87 | 0.02 | 7.73 |  |
| GMPNPNMB | 309x309 | 1236x1236 | RGB | 3.87 | 32.82 | 3.87 | 0.01 | 11.89 |  |
| GMPNLOBB | 282x302 | 1128x1208 | RGB | 4.22 | 32.15 | 4.22 | 0.04 | 10.53 | also feeds GUIGATYP.MOS |
| GUIERR0B | 253x97 | 1012x388 | RGB | 4.54 | 31.33 | 4.54 | 0.06 | 4.6 |  |
| GMPNTCPB | 291x241 | 1164x964 | RGB | 3.75 | 33.50 | 3.75 | 0.01 | 9.11 |  |
| GUIBLAH | 280x239 | 1120x956 | RGB | 3.77 | 33.52 | 3.77 | 0.02 | 8.45 |  |
| GMPNPRTB | 204x283 | 816x1132 | RGB | 4.57 | 32.28 | 4.57 | 0.03 | 7.7 |  |
| GUISRRQB | 325x161 | 1300x644 | RGB | 4.53 | 32.22 | 4.53 | 0.03 | 7.44 |  |
| GMPMCHRB | 278x162 | 1112x648 | RGB | 4.19 | 33.22 | 4.19 | 0.01 | 6.32 |  |
| GMPNPHOB | 291x130 | 1164x520 | RGB | 4.18 | 33.15 | 4.18 | 0.06 | 6.37 |  |
| GUICNAME | 278x132 | 1112x528 | RGB | 5.14 | 30.37 | 5.14 | 0.04 | 5.87 |  |
| GMPNJGMB | 280x130 | 1120x520 | RGB | 4.26 | 32.72 | 4.26 | 0.04 | 5.94 |  |
| GUISRSVE | 280x16 | 1120x64 | RGB | 2.12 | 39.35 | 2.12 | 0.03 | 2.81 |  |
| GUINME | 210x20 | 840x80 | RGB | 2.04 | 39.58 | 2.04 | 0.08 | 2.97 |  |
| GMPNCGE1 | 198x17 | 792x68 | RGB | 2.09 | 39.14 | 2.09 | 0.12 | 2.44 |  |
| GMPNCGE2 | 198x17 | 792x68 | RGB | 2.59 | 38.27 | 2.59 | 0.08 | 2.46 |  |
| GMPNCGE3 | 198x17 | 792x68 | RGB | 2.21 | 39.02 | 2.21 | 0.07 | 3.08 |  |
| GMPNJGME | 194x16 | 776x64 | RGB | 2.09 | 39.47 | 2.09 | 0.03 | 2.37 |  |
| GMPNTCPE | 115x17 | 460x68 | RGB | 1.74 | 40.67 | 1.74 | 0.06 | 2.31 |  |
| GPROGBAR | 800x600 | 3200x2400 | RGB | 4.07 | 33.32 | 4.07 | 0.02 | 48.54 | also feeds GTRSCRN.MOS |
| GTRCDBG | 800x600 | 3200x2400 | RGB | 3.65 | 33.41 | 3.65 | 0.01 | 51.43 |  |
| LOAD1000 | 764x394 | 3056x1576 | RGB | 2.78 | 36.39 | 2.78 | 0.00 | 32.23 |  |
| LOAD2000 | 764x394 | 3056x1576 | RGB | 4.24 | 32.74 | 4.24 | 0.00 | 32.84 |  |
| LOAD3000 | 764x394 | 3056x1576 | RGB | 3.91 | 32.71 | 3.91 | 0.01 | 31.79 |  |
| LOAD4000 | 764x394 | 3056x1576 | RGB | 2.93 | 35.28 | 2.93 | 0.02 | 32.77 |  |
| LOAD4100 | 764x394 | 3056x1576 | RGB | 2.42 | 38.09 | 2.42 | 0.00 | 31.86 |  |
| LOAD5000 | 764x394 | 3056x1576 | RGB | 2.52 | 37.80 | 2.52 | 0.00 | 32.64 |  |
| LOAD5100 | 764x394 | 3056x1576 | RGB | 2.70 | 36.34 | 2.70 | 0.02 | 32.63 |  |
| LOAD5200 | 764x394 | 3056x1576 | RGB | 4.01 | 32.76 | 4.01 | 0.01 | 32.13 |  |
| LOAD5300 | 764x394 | 3056x1576 | RGB | 2.25 | 38.83 | 2.25 | 0.01 | 33.5 |  |
| LOAD6000 | 764x394 | 3056x1576 | RGB | 3.08 | 34.92 | 3.08 | 0.01 | 32.58 |  |
| LOAD6050 | 764x394 | 3056x1576 | RGB | 3.46 | 34.47 | 3.46 | 0.00 | 31.91 |  |
| LOAD6100 | 764x394 | 3056x1576 | RGB | 2.51 | 37.45 | 2.51 | 0.00 | 32.95 |  |
| LOAD6200 | 764x394 | 3056x1576 | RGB | 3.28 | 34.34 | 3.28 | 0.00 | 31.58 |  |
| LOAD6300 | 764x394 | 3056x1576 | RGB | 2.62 | 36.67 | 2.62 | 0.01 | 33.08 |  |
| GTRBPBG | 640x60 | 2560x240 | RGB | 5.29 | 31.31 | 5.29 | 0.20 | 6.16 |  |
| GTRCDREQ | 240x143 | 960x572 | RGB | 4.20 | 31.85 | 4.20 | 0.01 | 5.61 |  |
| GTRBPBAR | 595x22 | 2380x88 | RGBA | 2.42 | 34.71 | 2.42 | 0.22 | 3.91 | alpha hole panel |
| GTRSPBG | 155x70 | 620x280 | RGB | 5.58 | 30.50 | 5.58 | 0.10 | 3.38 |  |
| GTRBPSK | 54x54 | 216x216 | RGB | 6.34 | 29.18 | 6.34 | 0.03 | 2.66 |  |
| GTRBPSK2 | 54x54 | 216x216 | RGB | 7.17 | 28.07 | 7.17 | 0.02 | 2.1 |  |
| GTRSPBAR | 87x12 | 348x48 | RGBA | 6.27 | 26.79 | 6.27 | 0.14 | 1.73 | alpha hole panel |
| GTRSPSK | 30x30 | 120x120 | RGBA | 4.84 | 29.38 | 4.84 | 0.29 | 2.11 | alpha hole panel |
| GTRSPSK2 | 30x30 | 120x120 | RGBA | 6.60 | 26.79 | 6.60 | 0.34 | 2.11 | alpha hole panel |
| GTRBPCAP | 8x8 | 32x32 | RGBA | 8.59 | 27.16 | 8.59 | 0.66 | 2.13 | alpha hole panel |
| GTRSPCAP | 5x5 | 20x20 | RGBA | 11.89 | 22.95 | 11.89 | 0.81 | 2.04 | alpha hole panel |
| WMAP1 | 630x392 | 2520x1568 | RGB | 4.23 | 32.66 | 4.23 | 0.01 | 28.02 |  |
| WMAP2 | 630x392 | 2520x1568 | RGB | 4.74 | 31.15 | 4.74 | 0.01 | 30.93 |  |
| WMAP3 | 630x392 | 2520x1568 | RGB | 4.21 | 32.49 | 4.21 | 0.01 | 29.58 |  |


## Pack result and colour check (step 3)

Third-batch art alone (`work3/art3/` = symlinks to the 2,993 new 4x PNGs):

```
python3 pipeline/pack_ui.py pack --game ~/.local/share/iwd2r/game \
    --art ~/hd-exp/ui/work3/art3 --out ~/hd-exp/ui/work3/pack3
.../pack3: 2993 of 4564 pictures in 2077 files, 633 MB
least like the original at 1x: GRING01-000 25.0, GGEM01-000 22.2, GAMUL02-000 22.0, GTREAS02-000 20.8, GDAGG01-000 20.6 (levels of 255)
```

With batches 1+2 (`--art ~/hd-exp/ui/4x --out ~/hd-exp/ui/work3/pack_all`):

```
.../pack_all: 4404 of 4564 pictures in 2270 files, 1108 MB
least like the original at 1x: GRING01-000 25.0, STATES2-124 25.0, MAPICONS-007 22.9, GGEM01-000 22.2, GAMUL02-000 22.0 (levels of 255)
```

- No sizes/names refused. Existing 193 batch 1+2 files emitted by the combined run are byte-identical to `pack/ui/`; only the 2,077 new `.HDM`/`.HDB` were copied into `pack/ui/`. `pack3` and `pack_all` new files are byte-identical.
- 81 `.HDM`: 50 from `3-start` (48 new panels + shared `GMPNMODB.HDM` from `GMPNIPXB` and `GUIGATYP.HDM` from `GMPNLOBB`), 28 from `7-loading` (27 panels + shared `GTRSCRN.HDM` from `GPROGBAR`), 3 world maps `WMAP1`–`WMAP3`.
- 1,996 `.HDB`: 1,281 item BAM files (1,277 item sets + shared `GBULL03`/`ISLNGM1`/`IXBOWL06`), 710 spell BAM files (384 picture sets + shared `B`/`C` spell BAM names), 2 start (`GBTNLRG3`, `MMTRCHB`), 3 loading (`SKULANIM`, `GTREAS02`, `GTREAS03`).
- `~/hd-exp/ui/4x/` now holds all 4,404 done pictures; batches 1+2 outputs were not re-run or changed.
- Outliers: no picture re-run (see Verdict); all top `pack_diff` values are tiny pixel icons (10–36 px) with small colour drift, reviewed in `b3_items_holes_4x.png` and `b3_loading_holes_sprites.png`; shapes/colours match the originals.

## Review sheets (`pack/review/ui/`, 20 new `b3_*.png`, 80.3 MB)

- `b3_start_screens_1x_pairs.png` — all 48 new `3-start` panels at actual 1x, old next to new 1x BOX.
- `b3_start_2x_crops.png` — 12 representative rectangles of the start screens at 2x logical (party/portrait/options/character panes), old nearest x2 | new 4x->2x BOX.
- `b3_start_holes_panels.png` — all 11 RGBA start panels: composite on checker old 1x vs new 1x, plus alpha old vs new 1x.
- `b3_start_buttons_2x.png` — all 24 `GBTNLRG3` button-state frames and all 30 `MMTRCHB` movie-character frames at 2x (set order; `MMTRCHB` on checker).
- `b3_loading_screens_1x_pairs.png` — all 27 loading panels at actual 1x, old | new 1x BOX.
- `b3_loading_2x_crops.png` — 12 representative loading rectangles at 2x logical (`GPROGBAR`, `GTRCDBG`, LOAD screens, bars, frames).
- `b3_loading_holes_sprites.png` — RGBA loading bars/caps and `SKULANIM` 6 frames + `GTREAS02` on checker at 1x/2x/4x.
- `b3_items_pairs_4x.png` — 12 selected bag+dragged pairs side by side at native 4x (old x4 | new 4x), showing pair matching.
- `b3_items_weapons_2x.png` — weapon item sets (bag+dragged kept together) at 2x logical.
- `b3_items_armor_2x.png` — armor, clothing, shields, rings, amulets, belts, boots, helmets at 2x logical.
- `b3_items_misc_2x.png` — potions, scrolls, wands, books, gems, bags and misc/item-spell copies at 2x logical.
- `b3_items_singles_2x.png` — all 85 single-frame item pictures at 2x logical.
- `b3_items_holes_4x.png` — 24 item pictures at native 4x on checker (edge/hole check, incl. tiny icons and RGB `SPWI115B-000`).
- `b3_spells_wizard_2x.png` — all 166 `SPWI` wizard spell pictures at 2x logical on checker.
- `b3_spells_priest_2x.png` — all 155 `SPPR` priest spell pictures at 2x logical on checker.
- `b3_spells_innate_misc_2x.png` — all 64 `SPIN`/`SPLN`/`IMISC`/`IHUM`/`IMOON` pictures at 2x logical (incl. `IMISC84` pair).
- `b3_spells_details_4x.png` — 18 spell detail crops at native 4x (incl. hole sprites on checker).
- `b3_world_maps_1x_pairs.png` — `WMAP1`–`WMAP3` at actual 1x, old | new 1x BOX.
- `b3_world_maps_details.png` — 2x logical crops and native 4x crops of `WMAP1`–`WMAP3`.
- `b3_edges.png` — all 78 batch-3 panels, 24x24 source-px snippet at the middle of each of L/R/T/B edges, old x4 nearest | new 4x.

Visual review: start screens keep frames, carved labels and character art; the 11 RGBA creation panes keep their silhouettes and alpha; `GBTNLRG3` state rows stay aligned and `MMTRCHB` frames keep the design; loading screens show faithful log/stone frames with cleaner line art and the `LOAD*` region pictures are smooth; `SKULANIM`/`GTREAS02` silhouettes are clean without a rim; item bag+dragged pairs keep identical designs and colours across both sizes, and the 24x4 review shows icons, potions, weapons and armor recognisably unchanged; spell icons keep their artwork and the 24 RGBA ones keep clean edges; the three world maps gain sharper terrain and coastline detail without colour shift.

## Timings and environment

- Machine: Apple M5 Max, 18 cores, 128 GB; macOS; ComfyUI 0.49.0 on 127.0.0.1:8188; `~/hd-exp/venv` Python 3.12; GPU idle (no other worker).
- Single pass, **106 fresh prompts** (78 panels + 28 sheets): wall **3454.7 s = 57 min 35 s**; summed inference `elapsed_s` **3351.8 s**, mean **31.6 s** (panels 2.0–62.8 s; sheets 11.0–56.9 s; largest padded input 1008x592, an item sheet).
- Extraction already done for batches 1+2 (no re-extract). Pack (`pack_ui.py pack --jobs 8`): third batch 2,993 pictures → 2,077 files, 633 MB; combined 4,404 pictures → 2,270 files, 1108 MB.
- **Raw assets:** 106 raw PNGs in `work3/raw/`; 2,993 new final PNGs in `~/hd-exp/ui/4x/` (4,404 total with batches 1+2); packed third batch 633 MB; new review sheets 80.3 MB.

## Reproduce

```sh
# 1. extract the game's interface art (1x; already done for batches 1+2)
~/hd-exp/venv/bin/python pipeline/pack_ui.py extract \
    --game ~/.local/share/iwd2r/game --out ~/hd-exp/ui/1x
# 2. upscale the third batch (78 panels + 28 BAM sheets; START skipped, done in batch 1)
~/hd-exp/venv/bin/python pipeline/ui_third_batch_seedvr2.py upscale \
    --in ~/hd-exp/ui/1x --out ~/hd-exp/ui/4x --work ~/hd-exp/ui/work3 \
    --crop 1152 --overlap 128 --pad 16 --sigma 2.0
# 3. pack for the game (third batch alone / combined with batches 1+2)
~/hd-exp/venv/bin/python pipeline/pack_ui.py pack \
    --game ~/.local/share/iwd2r/game --art ~/hd-exp/ui/work3/art3 --out ~/hd-exp/ui/work3/pack3
~/hd-exp/venv/bin/python pipeline/pack_ui.py pack \
    --game ~/.local/share/iwd2r/game --art ~/hd-exp/ui/4x --out ~/hd-exp/ui/work3/pack_all
# 4. review sheets (b3_*.png -> pack/review/ui/, batch 1+2 sheets untouched)
~/hd-exp/venv/bin/python pipeline/ui_third_batch_seedvr2.py sheets \
    --in ~/hd-exp/ui/1x --out4x ~/hd-exp/ui/4x --sheets pack/review/ui
```

(`work3/art3/` is a folder of symlinks to the 2,993 third-batch 4x PNGs.)

## Open issues / limits

- SeedVR2's added stone/metal grain, scratches, painterly relief, smoothing of 1-px dither on item/spell pixel icons, and sharpened terrain detail on `WMAP1`–`WMAP3` are generative; `fidelity.md` requires human review of UI chrome at actual game size and in engine. Review sheets are provided; no in-game screenshot was captured here.
- Remaining pack outliers are tiny 10–36 px pixel icons (`GRING01-000` 25.0, `GGEM01-000` 22.2, `GAMUL02-000` 22.0, `GTREAS02-000` 20.8, `GDAGG01-000` 20.6): high MAE at 1x because smoothing/cleaned dither changes a few pixels strongly on a tiny area; colour drift ≤ 5.87 levels (`GRING01-000`) and ≤ 3.73 for all others. Kept as SeedVR2 so item sets stay consistent and pair frames match; visually clean in `b3_items_holes_4x.png` / `b3_loading_holes_sprites.png`.
- Alpha for sparse/tiny RGBA sprites is bicubic x4 of the 1x binary mask (same as batches 1+2): silhouette IoU is 1.0000 everywhere, but coverage drift reaches 2.3% on items and 7.0% alpha MAE on a 5x5 loading cap (`GTRSPCAP`); larger screens/panels are 0.0006 MAE or better. If a future edit prefers exact coverage, nearest-alpha would give 0 drift at the cost of hard 4x pixels.
- 4,404 of 4,564 interface pictures are now done (batches 1+2+3, 96.5%): the remaining 160 are the other 104 `6-maps` overview maps (can be shrunk from HD areas later) and 56 `8-rest` pictures (left out per #46).
