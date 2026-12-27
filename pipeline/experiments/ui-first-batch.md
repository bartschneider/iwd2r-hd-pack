# HD interface — first batch: 18 panels, 2 button sets at 4x (SeedVR2 7B INT8 + `pst`)

**Date:** 2026-12-27 · **Issue:** thierbig/iwd2r-hd-pack#46 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (UI chrome row)
**Branch:** `ui/interface-first-batch` (off upstream/main `7072bf7`, `pack_ui.py` / #46 / #47 / #48 merged) · **PR:** [thierbig/iwd2r-hd-pack#49](https://github.com/thierbig/iwd2r-hd-pack/pull/49)
**Script (repo):** `pipeline/ui_upscale_seedvr2.py` (`upscale`, `sheets`)
**Metrics (repo):** `pipeline/experiments/ui-first-batch-metrics.json` (scratch copy: `~/hd-exp/ui/work/metrics.json`)
**Pack assets (repo):** `pack/ui/` — 18 `.HDM` panels/screens + 2 `.HDB` button sets (112 MB, 162 pictures) + `README.md`
**Review sheets (repo):** `pack/review/ui/` — 17 PNGs, 32.8 MB
**Scratch (not in git):** `~/hd-exp/ui/` (`1x/`, `4x/`, `work/raw`, `work/inputs`, `work/runs.json`, `work/metrics.json`, `pack/ui/`, `run.log`); summary copy `~/hd-exp/ui.md`

## Verdict

- **All 162 pictures of the first batch are done at exactly 4x**, same names, PNG (RGB; RGBA for the two hole-bearing panels). `pack_ui.py pack` accepts everything: **`162 of 4564 pictures in 20 files, 112 MB`**, no wrong sizes.
  18 panels = **18 `.HDM`** files (one per panel/screen; the game cuts them into 64x64 tiles) + **2 `.HDB`** files (`GBTNMED.HDB` 16 frames, `GUIBTACT.HDB` 240 frames from 128 unique pictures — frames 112–223 are identical to 0–111 and share those pictures).
- **Colours and brightness are kept.** `pst` (sigma 2.0 source px) holds every panel's mean per-channel drift to **≤ 0.09 levels** and every button's to **≤ 1.21 levels**. At 1x BOX the panels differ from the originals by **MAE 2.42–5.66 (median 3.76), PSNR 30.08–34.92 dB (median 33.72)**; buttons **MAE 1.79–7.19 (median 4.17), PSNR 27.56–33.84 dB**.
- **Holes stay holes, with smooth 4x alpha.** `GUIINV08` (bottom band, 59,155 hole px at 1x) and `GUISTBSB` (left strip + bottom-right corner, 62,058 hole px) are RGBA; alpha is the 1x coverage mask resized bicubically x4. At 1x: silhouette **IoU 1.0000**, alpha MAE **0.0007 / 0.0004**, coverage drift **0.0000**.
- **Mirror-pad removed the edge-line class of artefact** (16 px `reflect` on all sides before the upscale, crop `pad * 4` after PST, the same fix as PR #48). `edges.png` shows 24x24-source-px snippets at the middle of all four edges of all 18 panels, old x4 nearest next to new 4x: frames, carved borders and bars continue across the boundary; no bright line from the SeedVR2 canvas border.
- **Buttons: sheet beats individual on every sampled metric.** Twelve buttons (4 `GBTNMED`, 8 `GUIBTACT`) were upscaled both ways with the identical recipe/seed: sheet mean MAE **4.53** vs individual **6.44** (PSNR 32.40 vs 29.24 dB; max drift 1.01 vs 1.35 levels), and the sheet output is visually closer to the original (the individual 38x38/156x24 crops get harder, grainier and contrastier). The whole batch uses two mirror-padded sheets (4x4 for the 16 `GBTNMED`, 16x8 for the 128 `GUIBTACT`), so state groups stay mutually consistent (`buttons_gbtnmed.png`, `buttons_guibtact.png`). Sheet cost: 82 s + 84 s observed inference; individual 12-sample run averaged 41.3 s/prompt under the shared queue (1.7–2.7 s when it ran alone).
- **Outliers in pack's "moved furthest" list are high-frequency detail, not colour:** the five named are `GUIBTACT-023 7.19`, `-087 6.73`, `-035 6.51`, `-231 6.43`, `-011 6.36` (all 1x mean |Δ|, levels of 255), then `GBTNMED-000 6.10`, `GACTN008 5.66`. Their mean colour drift is ≤ 1.21 levels; the values sit at p95–max of the button distribution (median 4.17, max 7.19) and the review crops show faithful icons. No picture was dropped or re-run.
- **Recommended start works alone:** packing just `GUIINV08` + the four `STON10*` gives `5 of 4564 pictures in 5 files, 21 MB`; "least like the original": `STON10B 4.5, STON10T 4.2, STON10L 3.7, STON10R 3.6, GUIINV08 3.1` — all good, and `GUIINV08` keeps its holes and smooth alpha.
- **Caveat — generative detail.** SeedVR2 adds stone grain, scratches and metal relief that are invented, not recovered; carved letters and ornaments stay in place (see `detail_*.png` and `edges.png`). `fidelity.md`'s UI-chrome row warns against regenerating text and invented detail: no text was redesigned (titles/letters stay where they were) and no ornament moved, but the added grain is generative and human in-game review is still required before release, as for the area/portrait SeedVR2 outputs.

## First batch: what was extracted (step 1)

`pipeline/pack_ui.py extract --game ~/.local/share/iwd2r/game --out ~/hd-exp/ui/1x`:
**4564 pictures, 49.06 megapixels at 1x (785 MP at 4x)**. `ui.csv` lists all in visibility order; the first batch is present under these names:

| group | files | 1x size | RGBA holes? |
|---|---|---|---|
| Stone frame | `STON10L`, `STON10R` | 112x768 | no |
| | `STON10T`, `STON10B` | 800x84 | no |
| Bottom bar / dialogue | `GCOMM008`, `GCOMM108` | 800x107 | no |
| | `GACTN008`, `GACTN108` | 800x60 | no |
| | `GUWBTP38` | 800x284 | no |
| | `GUCONTB8` | 800x124 | no |
| Inventory / record / spells / map / journal / options / store | `GUIINV08` | 800x525 | **yes** (59155 hole px) |
| | `GUIREC08`, `GUISPL08`, `GUIMAPAB`, `GUIJRNL`, `STONEOPT` | 800x433 | no |
| | `GUISTBSB` | 800x433 | **yes** (62058 hole px) |
| Main menu | `START` | 800x600 | no |
| Buttons | `GBTNMED-000` … `GBTNMED-015` | 156x24 | no |
| Icons | 128 unique `GUIBTACT` pictures: `-000`…`-111`, `-224`…`-239` (240 BAM frames; 112–223 reuse 0–111) | 38x38 | no |

Totals: panels **3,878,432 px = 3.88 MP at 1x** (matches the issue's 3.9 MP); buttons **244,736 px = 0.245 MP**; first batch **4,123,168 px = 4.12 MP at 1x, 66.0 MP at 4x**. All 18 panels and all 144 unique button pictures are RGB except `GUIINV08` and `GUISTBSB` (RGBA).

## Recipe

Unchanged SeedVR2 7B INT8 + PST pilot recipe (`pipeline/experiments/seedvr2.md`, `area-ar1000.md`, `portraits-pack.md`), extended to interface art:

| item | value |
|---|---|
| model / VAE | `seedvr2_7b_int8_convrot.safetensors` / `seedvr2_ema_vae_fp16.safetensors` |
| node recipe | `LoadImage → ResizeImageMaskNode(lanczos x4) → SeedVR2Preprocess → VAEEncodeTiled 512/128 → SeedVR2Conditioning → KSampler → VAEDecodeTiled 512/128 → SeedVR2PostProcessing(none) → SaveImage` |
| sampler | euler / simple, 1 step, cfg 1.0, denoise 1.0, seed `959948902156062`; MPS, ComfyUI 0.49.0 |
| colour | `postproc.true_colours` (PST:EE `true_colours`, Gaussian sigma **2.0 source px**) on the padded pair, once, before cropping |
| panels | mirror-pad **16 px** (`np.pad(..., mode="reflect")`) all sides; grid/feather machinery from `area_upscale_seedvr2.py` (`grid_positions`, `crop_weight`, 1024 px crop / 128 px overlap). Every padded panel is ≤ 832x632, so each panel runs as one 1024-max crop; bigger panels would split into overlapping crops and feather-blend |
| alpha (RGBA) | RGB input = extractor's nearest-colour fill; alpha = 1x 0/255 mask resized x4 with Pillow **bicubic** (smooth edge, no dark rim), saved as RGBA PNG |
| buttons | **sheet mode**: each button mirror-padded 8 px, laid edge-to-edge in a grid (4x4 `GBTNMED`, 16x8 `GUIBTACT`), sheet mirror-padded 16 px, upscaled once, PST, cells cropped (8 x 4 px inside each cell) |
| outputs | 4x RGB/RGBA PNGs at `~/hd-exp/ui/4x/NAME.png`; pack into `PACK/ui/NAME.HDM/.HDB` |
| caching | raw inference outputs cached in `work/raw/<sha256[:20]>.png` (pixel hash + shape + recipe), so a rerun resumes and the sheet inference was reused |

## Results per item (panels)

1x BOX comparison against the extracted source; `pack_diff` is exactly the number `pack_ui.py pack` prints (mean |Δ| per channel over black, levels of 255); drift = max |mean channel difference| (levels). Times are observed wall per picture under the shared GPU queue with worker w59a (area jobs interleaved, so they include queue waiting; see timings).

| picture | 1x | 4x | mode | MAE 1x | PSNR dB | pack_diff | drift | wall s | notes |
|---|---|---|---:|---:|---:|---:|---:|---|
| STON10L | 112x768 | 448x3072 | RGB | 3.72 | 33.94 | 3.72 | 0.01 | 59 | |
| STON10R | 112x768 | 448x3072 | RGB | 3.60 | 34.26 | 3.60 | 0.03 | 63 | |
| STON10T | 800x84 | 3200x336 | RGB | 4.17 | 33.06 | 4.17 | 0.01 | 134 | |
| STON10B | 800x84 | 3200x336 | RGB | 4.51 | 32.23 | 4.51 | 0.09 | 135 | |
| GCOMM008 | 800x107 | 3200x428 | RGB | 3.88 | 32.32 | 3.88 | 0.04 | 137 | |
| GCOMM108 | 800x107 | 3200x428 | RGB | 4.04 | 31.99 | 4.04 | 0.03 | 137 | |
| GACTN008 | 800x60 | 3200x240 | RGB | 5.66 | 30.09 | 5.66 | 0.07 | 132 | highest panel diff (grey carved bar text/ornament) |
| GACTN108 | 800x60 | 3200x240 | RGB | 5.49 | 30.08 | 5.49 | 0.08 | 133 | |
| GUWBTP38 | 800x284 | 3200x1136 | RGB | 3.39 | 34.14 | 3.39 | 0.01 | 156 | |
| GUCONTB8 | 800x124 | 3200x496 | RGB | 4.61 | 32.30 | 4.61 | 0.05 | 140 | |
| GUIINV08 | 800x525 | 3200x2100 | RGBA | 3.06 | 34.89 | 3.06 | 0.01 | 181 | silhouette IoU 1.0000, alpha MAE 0.0007, coverage drift 0.0000 |
| GUIREC08 | 800x433 | 3200x1732 | RGB | 3.18 | 34.92 | 3.18 | 0.01 | 169 | |
| GUISPL08 | 800x433 | 3200x1732 | RGB | 3.83 | 32.86 | 3.83 | 0.01 | 167 | |
| GUIMAPAB | 800x433 | 3200x1732 | RGB | 2.42 | 34.78 | 2.42 | 0.02 | 156 | lowest panel diff |
| GUIJRNL | 800x433 | 3200x1732 | RGB | 3.20 | 34.64 | 3.20 | 0.01 | 148 | |
| STONEOPT | 800x433 | 3200x1732 | RGB | 3.81 | 33.85 | 3.81 | 0.01 | 158 | |
| GUISTBSB | 800x433 | 3200x1732 | RGBA | 2.97 | 34.84 | 2.97 | 0.01 | 161 | silhouette IoU 1.0000, alpha MAE 0.0004, coverage drift 0.0000 |
| START | 800x600 | 3200x2400 | RGB | 3.63 | 33.59 | 3.63 | 0.02 | 173 | |

Panel summary: MAE 2.42–5.66 (median 3.76), PSNR 30.08–34.92 (median 33.72), drift ≤ 0.09 levels.

## Results per item (buttons)

All 144 unique pictures (16 `GBTNMED-000..015` 156x24, 128 `GUIBTACT` 38x38) produced as 624x96 and 152x152 4x PNGs from the two sheets. Full per-picture numbers are in `pipeline/experiments/ui-first-batch-metrics.json`.

| set | pictures | MAE 1x median / min / max | PSNR dB median / min | pack_diff median / max | drift max | worst five by pack_diff |
|---|---:|---|---|---|---:|---|
| `GBTNMED` | 16 | 3.94 / 1.79 / 6.10 | 32.84 / 28.62 | 3.94 / 6.10 | 1.21 | 000 6.10, 008 5.64, 012 5.48, 004 5.45, 014 4.28 |
| `GUIBTACT` | 128 | 4.25 / 2.53 / 7.19 | 32.83 / 27.56 | 4.25 / 7.19 | 0.77 | 023 7.19, 087 6.73, 035 6.51, 231 6.43, 011 6.36 |

Sheet vs individual (same 12 sampled buttons, identical recipe/seed):

| mode | pictures | MAE 1x mean / median / max | PSNR mean / min | drift max | observed inference |
|---|---:|---|---|---:|---|
| **sheet (chosen)** | 144 (all) | 4.534 / 4.250 / 6.104 | 32.40 / 28.62 | 1.01 | 82.17 s (`GBTNMED` sheet) + 84.17 s (`GUIBTACT` sheet) |
| individual sample | 12 | 6.440 / 6.022 / 9.481 | 29.24 / 26.04 | 1.35 | 496.1 s total, mean 41.3 s/prompt (queue shared; 1.7–2.7 s when alone) |

Sampled comparison: every one of the 12 is clearly better on the sheet (e.g. `GUIBTACT-000` MAE 4.57 vs 9.48, PSNR 32.39 vs 26.04; `GBTNMED-001` 3.75 vs 4.52, 34.40 vs 32.62). Visual check: `buttons_guibtact.png`, `buttons_gbtnmed.png`, `buttons_detail_4x.png`; the individual outputs look over-sharpened/contrastier with more grain, while the sheet outputs keep the icons' bevels and frame lines.

## Pack result and colour check (step 3)

```
python3 pipeline/pack_ui.py pack --game ~/.local/share/iwd2r/game --art ~/hd-exp/ui/4x --out ~/hd-exp/ui/pack/ui
/Users/bartschneider/hd-exp/ui/pack/ui: 162 of 4564 pictures in 20 files, 112 MB
least like the original at 1x: GUIBTACT-023 7.2, GUIBTACT-087 6.7, GUIBTACT-035 6.5, GUIBTACT-231 6.4, GUIBTACT-011 6.4 (levels of 255)
```

- **No sizes/names refused**; 162 pictures → 18 `.HDM` + 2 `.HDB`; the remaining 4402 pictures keep the game's own art.
- **Worst five** are all `GUIBTACT` icons at 6.36–7.19 levels; their drift is ≤0.77 levels. These are detailed icons where the added 4x bevel/grain changes the 1x BOX average, not colour/brightness drift. `pack/review/ui/buttons_detail_4x.png` includes 023 and 087 at 1:1: same designs, no invented objects. No outlier re-run was needed.
- **Recommended start** (`GUIINV08` + four `STON10`): 5 of 4564 in 5 files, 21 MB, worst 4.5 levels (`STON10B`); `GUIINV08` keeps its RGBA holes; good first look.
- **Files** in `pack/ui/`: `GACTN008.HDM`, `GACTN108.HDM`, `GBTNMED.HDB`, `GCOMM008.HDM`, `GCOMM108.HDM`, `GUCONTB8.HDM`, `GUIBTACT.HDB`, `GUIINV08.HDM`, `GUIJRNL.HDM`, `GUIMAPAB.HDM`, `GUIREC08.HDM`, `GUISPL08.HDM`, `GUISTBSB.HDM`, `GUWBTP38.HDM`, `START.HDM`, `STON10B.HDM`, `STON10L.HDM`, `STON10R.HDM`, `STON10T.HDM`, `STONEOPT.HDM` (plus `README.md`).

## Review sheets (`pack/review/ui/`, 17 PNGs, 32.8 MB)

- `panels_1x_pairs.png` — all 18 panels at actual 1x, old next to new (BOX 1x), shelf-packed.
- `panels_2x_frames.png` — `STON10L/R/T/B` at 2x logical (old nearest x2 next to new 4x→2x BOX).
- `panels_2x_bars.png` — `GCOMM008`, `GUWBTP38`, `GACTN008` at 2x.
- `panels_2x_screens.png` — `GUIINV08` and `GUISTBSB` at 2x on checkerboard.
- `detail_STON10L/T/B.png`, `detail_GCOMM008.png`, `detail_GUIREC08.png`, `detail_GUIINV08.png`, `detail_GUISTBSB.png`, `detail_START.png` — native 4x 1:1 crops (old x4 nearest next to new 4x); the two hole panels include the transparent edges over a checkerboard.
- `edges.png` — all 18 panels, 24x24-source-px snippet at the middle of each of L/R/T/B edges at 4x 1:1 (old x4 nearest next to new), the edge-line check.
- `holes.png` — `GUIINV08` and `GUISTBSB`: composite on checkerboard old 1x vs new 1x, plus alpha old vs new 1x.
- `buttons_gbtnmed.png` — all 16 `GBTNMED` old x2 next to new 4x→2x.
- `buttons_guibtact.png` — all 128 unique `GUIBTACT` pictures old x2 next to new 4x→2x.
- `buttons_detail_4x.png` — sampled buttons at native 4x 1:1 (old x4 nearest above, new below), including worst-diff `GUIBTACT-023` and `-087`.

Visual review: carved letters/ornaments (e.g. `STON10L` knotwork, `GUIREC08` labels, `START` title/logo area) stay in place; stone/metal acquire finer grain and scratches; hole boundaries align (`detail_GUISTBSB.png`); button icons keep their state colours/order. The `START` main menu is a painted scene, so SeedVR2 sharpens/re-grains it more visibly than the UI chrome panels; structure (mountain, tower, boats, logo) is unchanged.

## Timings and environment

- Machine: Apple M5 Max, 18 cores, 128 GB; macOS; ComfyUI 0.49.0 on 127.0.0.1:8188; `~/hd-exp/venv` Python 3.12; Modal/queue shared with worker w59a (Targos areas), so recorded wall and inference `elapsed_s` include queue waiting.
- **Fresh inference:** 18 panel prompts = **2526.4 s** summed `elapsed_s` (mean **140.4 s**, range **58.6–180.0 s** each, including queue waits) + 2 sheet prompts **166.3 s** (82.17 + 84.17 s, run in the sheet-vs-individual test stage and reused from cache in the final run) = **2692.7 s ≈ 44 min 53 s** of fresh shared-queue time. Full-batch script wall (panels + cached sheets): **2543.7 s = 42 min 24 s**.
- **Raw assets:** 20 raw 4x PNGs in `work/raw/`; 162 final 4x PNGs in `~/hd-exp/ui/4x/` = 105.3 MB; packed `pack/ui/` = 112.3 MB (20 files).
- Extraction ~seconds (`pack_ui.py extract`); packing 162 pictures in 20 files took <10 s (`pack_ui.py pack --jobs 8`).

## Reproduce

```sh
# 1. extract the game's interface art (1x)
~/hd-exp/venv/bin/python pipeline/pack_ui.py extract \
    --game ~/.local/share/iwd2r/game --out ~/hd-exp/ui/1x
# 2. upscale the 18 panels + 2 button sheets (SeedVR2 7B INT8 + PST)
~/hd-exp/venv/bin/python pipeline/ui_upscale_seedvr2.py upscale \
    --in ~/hd-exp/ui/1x --out ~/hd-exp/ui/4x --work ~/hd-exp/ui/work \
    --buttons sheet --pad 16 --sigma 2.0
# 3. pack for the game (accepts all 162 at exactly 4x)
~/hd-exp/venv/bin/python pipeline/pack_ui.py pack \
    --game ~/.local/share/iwd2r/game --art ~/hd-exp/ui/4x --out ~/hd-exp/ui/pack/ui
# 4. review sheets -> pack/review/ui/
~/hd-exp/venv/bin/python pipeline/ui_upscale_seedvr2.py sheets \
    --in ~/hd-exp/ui/1x --out4x ~/hd-exp/ui/4x --sheets pack/review/ui
```

## Open issues / limits

- SeedVR2's added grain/scratches and button bevel detail are generative; `fidelity.md` requires human review of UI chrome at actual game size and in engine. Sheets are provided; no in-game screenshot was captured here.
- 162 of 4564 interface pictures are done in this first batch; the rest of the interface keeps the game's own art until later batches.
- The 128 `GUIBTACT` pictures cover all 240 BAM frames through the pack format's piece reuse; if a future edit changes one picture, its paired frame (e.g. 000 and 112) changes together by design.
