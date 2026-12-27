# HD interface — second batch: the rest of `1-world` and `2-screens` at 4x (SeedVR2 7B INT8 + `pst`)

**Date:** 2026-12-27 · **Issue:** thierbig/iwd2r-hd-pack#46 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (UI chrome row)
**Branch:** `ui/interface-second-batch` (off upstream/main `d8c4dd7`) · **PR:** [thierbig/iwd2r-hd-pack#52](https://github.com/thierbig/iwd2r-hd-pack/pull/52)
**Script (repo):** `pipeline/ui_second_batch_seedvr2.py` (`upscale`, `sheets`), reusing helpers from `pipeline/ui_upscale_seedvr2.py`
**Metrics (repo):** `pipeline/experiments/ui-second-batch-metrics.json` (scratch copy: `~/hd-exp/ui/work2/metrics_summary.json`)
**Pack assets (repo):** `pack/ui/` — 173 new files (55 `.HDM` + 118 `.HDB`), 363 MB; batch 1's 20 files untouched
**Review sheets (repo):** `pack/review/ui/` — 18 new `b2_*.png` PNGs, 63.9 MB; batch 1's 17 PNGs untouched
**Scratch (not in git):** `~/hd-exp/ui/` (`1x/`, `4x/`, `work2/raw`, `work2/inputs`, `work2/runs.json`, `work2/metrics_summary.json`, `work2/pack2/`, `work2/pack_all/`, `run.log`, `run2.log`); summary copy `~/hd-exp/ui2.md`

## Verdict

- **All 1,249 pictures of the second batch are done at exactly 4x**, same names. `pack_ui.py pack` accepts everything: second batch alone **`1249 of 4564 pictures in 173 files, 363 MB`**; together with batch 1 **`1411 of 4564 pictures in 193 files, 475 MB`**, no wrong sizes or names. 173 new files = 54 canonical panels/screens → 55 `.HDM` (`GUIERR2B` is also `GUIERR1B.MOS`) + 1,195 BAM pictures → 118 `.HDB` (the shared `GBTNOPT3` pictures also fill `TOGGLE` and `GBTNPERM`).
- **Scope matches the issue:** 1,249 pictures / **13.249 MP at 1x** (thierbig estimated ~1,250 pictures / 13 MP). 54 MOS panels/screens (10.824 MP) + 1,195 BAM pictures (2.425 MP).
- **Colours and brightness are kept.** `pst` (sigma 2.0 source px) holds **panel** mean per-channel drift to ≤ **1.44 levels** (median 0.01; all but `GUISLDR` ≤ 0.11) and SeedVR2 **BAM** pictures to ≤ **4.85 levels** (median 0.01 on the main button groups; the 4.85 is `TOOLTIP-001`, a 3x32 line). At 1x BOX, panels differ by **MAE 0.86–7.95 (median 3.59), PSNR 25.09–39.82 dB (median 33.79)**.
- **Transparent backgrounds keep clean edges, no rim.** `CURSORS`, `GCOMMBTN`, `CGEAR`, the spell-school `*CG` animations and every other `holes=yes` sprite are padded per picture with **their own edge colour** (median RGB of the opacity boundary ring), not the hole colour, then mirror-padded as sheet cells; RGB under holes is the extractor's nearest-colour fill. All 8 RGBA panels and every RGBA sprite (750 hole-bearing pictures in total) keep silhouette **IoU 1.0000**. Panels: alpha MAE ≤ 0.0011, coverage drift 0.0000. Sparse 10–130 px sprites: alpha MAE ≤ 0.138 and coverage drift ≤ 5.6% (bicubic x4 of 1-pixel binary masks; see caveats).
- **Button state groups match:** all frames of one BAM set are in the **same sheet, in frame order, side by side** (11 sheets, 1,144 SeedVR2 BAM pictures; sets never split across sheets). Sheet cells mirror-padded 8 px, sheets mirror-padded 16 px.
- **Outlier fix — bitmap fonts are exact, not AI.** First pass lacked only the tiny bitmap-font glyphs: `NUMFONT-055` 50.9, `-050` 50.6, `-053` 47.3, `-052` 46.7, `-056` 44.4, and `NUMBER`/`NUMBER2`/`NUMBER3`/`CAROT` 16–42 levels. They are 2–13 px, 1-px-stroke bitmap glyphs (some black/white masks); SeedVR2 smeared them into grey noise with up to 16.9 levels of colour drift, which violates `fidelity.md`'s UI-chrome hard gate ("no AI text"). **Fixed:** the 51 font pictures (`NUMFONT` 17, `NUMBER`/`NUMBER2`/`NUMBER3` 11 each, `CAROT` 1; 49 with holes) now render as **exact 4x nearest** (alpha nearest x4), pack_diff **0.0**. Only sheets 04 and 10 were re-laid and re-run (2 fresh prompts, 80.8 s). No other picture was dropped or re-run.
- **Remaining "moved furthest" are de-dithered pixel icons, not colour drift:** `STATES2-124 25.0`, `MAPICONS-007 22.9`, `STATES2-033 21.6`, `MAPICONS-001 20.8`, `STATES2-040 20.4` (10–18 px dithered icons; SeedVR2 turns 1-px dither into smooth icon shading; drift ≤ 2.3 levels; `b2_status_icons_2x.png` shows clean shapes, same designs). Kept whole sets consistent (not mixed blocky/smooth frames). Worst panel `GUISLDR` 7.95 (tiny 149x25 bar, MAE over a thin silhouette; drift 1.44).
- **Caveat — generative detail.** SeedVR2 adds stone/metal grain, scratches and relief that are invented; dither removal on 10–18 px pixel icons and the globe's latitude grid (`CGEAR`) are generative smoothing/definition. No text was AI-regenerated (font sets are exact). Human in-game review is still required before release.

## What was extracted / selected (step 1)

From `~/hd-exp/ui/1x/ui.csv`, the rest of folders `1-world` and `2-screens` excluding the 162 first-batch pictures (`STON10*`, `GCOMM008/108`, `GACTN008/108`, `GUWBTP38`, `GUCONTB8`, `GUIINV08`, `GUIREC08`, `GUISPL08`, `GUIMAPAB`, `GUIJRNL`, `STONEOPT`, `GUISTBSB`, `START`, `GBTNMED-000..015`, `GUIBTACT-000..111`/`-224..-239`):

| kind | pictures | 1x megapixels | notes |
|---|---:|---:|---|
| MOS panels/screens | 54 | 10.824 | 800x433/800x600/1024x284/555x433/509x485/513x481/493x600/429x446/309x486/307x443/299x386/294x358/309x406/278x264...279x152/262x238/280x140/149x25/.../32x15; 8 have holes (`GUIMAPWC`, `GUISTMPB`, `GUISTBBB`, `GUISTDRB`, `GUISTIDB`, `GUISTROB`, `GUWBTP18`, `GUISLDR`) |
| BAM frames | 1,195 | 2.425 | 119 BAM sets: slots `STONSLOT` 35; `CURSORS` 42; `CURSARW` 120; `CGEAR` 32; `GCOMMBTN` 22; `GUISTBBC` 21; `GBTNLRG`/`GBTNLRG2`/`GBTNMED2`/`GBTNBFRM`/`GBTNSTD`/`GBTNSPB1`/`GBTNSPB2`/`GBTNRECB`; `GBTNSCRL`/`GCOMMSB`/`GBTNUPDN`/`GBTNOPT1`/`GBTNOPT3`/`GUICTRL`/`INVBUT2`/`INVBUT3`; `CONT*` 11 + `CONTBACK` 2; spell schools `ABJURCG`/`ALTERCG`/`CONJUCG`/`DIVINCG`/`ENCHACG`/`ILLUSCG`/`INVOCCG`/`NECROCG` 242 frames; `STATES` 134, `STATES2` 132, `FLAG1` 24, `MAPICONS` 23, `NUMBER*`/`NUMFONT`/`CAROT`, `FORM*`/`STON*`/`SPIN*`, `ROOM*`, `GUIMAPWC` BAM, ... |
| **second batch total** | **1,249** | **13.249** | matches issue estimate ~1,250 / 13 MP |

(Figures in `ui.csv` counts are unique pictures; BAM frames that share identical pixels are counted once there, as in `pack_ui.py`.)

## Recipe

Same as batch 1 (`pipeline/experiments/ui-first-batch.md`), extended to sheets:

| item | value |
|---|---|
| model / VAE | `seedvr2_7b_int8_convrot.safetensors` / `seedvr2_ema_vae_fp16.safetensors`; MPS, ComfyUI 0.49.0 |
| node recipe | `LoadImage → ResizeImageMaskNode(lanczos x4) → SeedVR2Preprocess → VAEEncodeTiled 512/128 → SeedVR2Conditioning → KSampler → VAEDecodeTiled 512/128 → SeedVR2PostProcessing(none) → SaveImage` |
| sampler | euler / simple, 1 step, cfg 1.0, denoise 1.0, seed `959948902156062` |
| colour | `postproc.true_colours` (PST:EE `true_colours`, Gaussian sigma **2.0 source px**) on the padded pair, once, before cropping |
| panels (54 MOS) | mirror-pad **16 px** (`reflect`) all sides; grid/feather machinery as batch 1, **crop 1152 / overlap 128** (raised from 1024 so the 1024-px-wide panels run as one crop; padded max is 1056x632 = smaller area than batch 1's 832x632 panels; larger pictures would split into overlapping feather-blended crops). All 54 ran as single crops |
| BAM sheets (1,144 SeedVR2 pictures) | each frame cell mirror-padded **8 px**; sets kept whole in frame order and shelf-packed into **11 sheets** (992 px max content width, ≤0.55 MP content), sheet mirror-padded **16 px** and upscaled once; cells sliced at 8 x 4 px inside each cell; PST on the padded sheet before slicing |
| holes=yes cells | RGB input = extractor's nearest-colour fill under holes; the cell's outer padding is flat **own edge colour** = median RGB of the opaque pixels on the sprite's alpha boundary ring (not the hole/background colour, so no rim); alpha = 1x 0/255 mask resized x4 with Pillow **bicubic**, saved RGBA |
| bitmap fonts | `NUMFONT`/`NUMBER`/`NUMBER2`/`NUMBER3`/`CAROT` (51 pictures): exact **4x nearest** RGB, nearest alpha x4 if holes; no SeedVR2 |
| outputs | 4x PNG at `~/hd-exp/ui/4x/NAME.png`; pack into `pack/ui/NAME.HDM/.HDB` |
| caching | raw inference outputs in `work2/raw/<sha256[:20]>.png`; a rerun resumes; panels were re-emitted from cached raw in the outlier-fix pass |

## Results per group (SeedVR2 pictures; font sets exact)

Detailed per-picture numbers are in `pipeline/experiments/ui-second-batch-metrics.json`. `MAE`/`PSNR` are 1x BOX against the extracted source over black (premultiplied for RGBA); `drift` = max |mean channel difference| (levels of 255); alpha metrics over all RGBA pictures in the group.

| group | pictures | holes | MAE 1x min / med / max | PSNR dB min / med / max | drift max | alpha (RGBA pictures) |
|---|---:|---:|---|---|---:|---|
| slots (`STONSLOT`) | 35 | 3 | 1.88 / 3.35 / 4.37 | 30.37 / 32.77 / 36.50 | 1.23 | alpha MAE max 0.0210; IoU min 1.0000; coverage drift max 0.0003 |
| round menu + globe (`GCOMMBTN`, `CGEAR`) | 54 | 54 | 3.60 / 4.56 / 6.66 | 27.85 / 31.17 / 32.99 | 0.35 | alpha MAE max 0.0213; IoU min 1.0000; coverage drift max 0.0009 |
| pointers + arrows (`CURSORS`, `CURSARW`, `WMDAG`, `GUIPFC`) | 165 | 165 | 0.61 / 5.46 / 18.79 | 20.87 / 27.53 / 40.42 | 3.89 | alpha MAE max 0.0482; IoU min 1.0000; coverage drift max 0.0044 |
| scroll bars + small buttons | 101 | 6 | 1.39 / 4.19 / 16.03 | 22.35 / 32.84 / 40.63 | 4.85 | alpha MAE max 0.0396; IoU min 1.0000; coverage drift max 0.0020 |
| larger buttons + store (`GBTN*`, `GUISTBBC`) | 148 | 12 | 2.72 / 3.95 / 6.19 | 27.69 / 33.50 / 37.13 | 1.36 | alpha MAE max 0.0129; IoU min 1.0000; coverage drift max 0.0001 |
| containers (`CONT*`) | 13 | 2 | 1.42 / 3.96 / 7.93 | 27.15 / 32.81 / 41.60 | 0.07 | alpha MAE max 0.0147; IoU min 1.0000; coverage drift max 0.0004 |
| spell school animations (`*CG`) | 242 | 242 | 0.24 / 2.76 / 10.21 | 26.07 / 35.03 / 42.69 | 3.28 | alpha MAE max 0.1003; IoU min 1.0000; coverage drift max 0.0507 |
| status icons + map icons (`STATES*`, `FLAG1`, `MAPICONS`) | 313 | 160 | 0.05 / 8.76 / 24.97 | 18.03 / 25.32 / 63.72 | 3.64 | alpha MAE max 0.1382; IoU min 1.0000; coverage drift max 0.0563 |
| small icons + misc (`FORM*`, `STON*`, `SPIN*`, `COLGRAD`…) | 59 | 49 | 1.17 / 2.87 / 10.61 | 24.59 / 33.56 / 40.39 | 1.44 | alpha MAE max 0.0693; IoU min 1.0000; coverage drift max 0.0078 |
| rooms + map markers (`ROOM*`, `GUIMAPWC` BAM) | 14 | 0 | 2.26 / 3.73 / 5.91 | 30.48 / 33.91 / 37.92 | 0.16 | — |
| bitmap font glyphs (`NUMFONT`, `NUMBER`, `NUMBER2`, `NUMBER3`, `CAROT`) | 51 | 49 | 0.00 / 0.00 / 0.00 | 99.00 | 0.00 | exact 4x nearest; alpha nearest x4; pack_diff 0.0 |
| **all BAM pictures** | **1,195** | **742** | — | — | — | — |
| **panels (MOS)** | **54** | **8** | **0.86 / 3.59 / 7.95** | **25.09 / 33.79 / 39.82** | **1.44** | panels: alpha MAE max 0.0011; IoU min 1.0000; coverage drift 0.0000 |

Worst SeedVR2 buttons by pack_diff (all `STATES2`/`MAPICONS`/`STATES` de-dithered pixel icons except the thin `CURSARW-060`/`TOOLTIP-001` bars): `STATES2-124 24.97`, `MAPICONS-007 22.92`, `STATES2-033 21.60`, `MAPICONS-001 20.83`, `STATES2-040 20.37`, `STATES-124 20.18`, `STATES2-030 19.96`, `MAPICONS-015 19.77`, `STATES2-006 19.62`, `MAPICONS-005 19.41`.

Hole panels (RGBA, all silhouette IoU 1.0000): `GUIMAPWC` 800x600 alpha MAE 0.0007; `GUISTMPB` 800x600 0.0007; `GUISTBBB`/`GUISTDRB`/`GUISTIDB`/`GUISTROB` 800x433 0.0004; `GUWBTP18` 800x32 0.0005; `GUISLDR` 149x25 0.0011; coverage drift all 0.0000.

## Panel table

`wall s` = observed wall per panel on the first pass (one prompt each, GPU idle); `pack_diff` = exact value `pack_ui.py pack` screens by.

| picture | 1x | 4x | mode | MAE 1x | PSNR dB | pack_diff | drift | wall s | notes |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| GUIMAPWC | 800x600 | 3200x2400 | RGBA | 2.20 | 35.51 | 2.20 | 0.01 | 62 | alpha hole panel |
| GUISTMPB | 800x600 | 3200x2400 | RGBA | 0.98 | 39.58 | 0.98 | 0.01 | 62 | alpha hole panel |
| GUICPORB | 493x600 | 1972x2400 | RGB | 3.52 | 33.70 | 3.52 | 0.02 | 42 | |
| GUIRGEN | 309x486 | 1236x1944 | RGB | 3.52 | 33.32 | 3.52 | 0.00 | 19 | |
| GUISTATS | 509x485 | 2036x1940 | RGB | 3.89 | 33.06 | 3.89 | 0.01 | 29 | |
| GIITMH08 | 513x481 | 2052x1924 | RGB | 3.36 | 34.20 | 3.36 | 0.01 | 34 | |
| GUISPLHB | 429x446 | 1716x1784 | RGB | 3.52 | 33.25 | 3.52 | 0.01 | 25 | |
| GUIAPB2 | 307x443 | 1228x1772 | RGB | 3.73 | 33.45 | 3.73 | 0.04 | 18 | |
| GOPFBKB1 | 800x433 | 3200x1732 | RGB | 3.57 | 34.23 | 3.57 | 0.01 | 42 | options page |
| GOPFBKB2 | 800x433 | 3200x1732 | RGB | 3.59 | 34.21 | 3.59 | 0.01 | 42 | options page |
| GOPGAMB | 800x433 | 3200x1732 | RGB | 3.62 | 34.08 | 3.62 | 0.01 | 42 | options page |
| GOPPAUB | 800x433 | 3200x1732 | RGB | 3.45 | 34.60 | 3.45 | 0.01 | 40 | options page |
| GOPSNDB | 800x433 | 3200x1732 | RGB | 3.68 | 34.00 | 3.68 | 0.01 | 40 | options page |
| GOPSNDSB | 800x433 | 3200x1732 | RGB | 3.50 | 34.58 | 3.50 | 0.01 | 40 | options page |
| GUIHELP | 800x433 | 3200x1732 | RGB | 3.18 | 34.77 | 3.18 | 0.02 | 40 | help |
| GUIMAPWB | 800x433 | 3200x1732 | RGB | 2.60 | 34.34 | 2.60 | 0.03 | 40 | world map panel |
| GUISTBBB | 800x433 | 3200x1732 | RGBA | 0.86 | 39.82 | 0.86 | 0.01 | 40 | store, alpha hole panel |
| GUISTDRB | 800x433 | 3200x1732 | RGBA | 2.92 | 35.12 | 2.92 | 0.01 | 40 | store, alpha hole panel |
| GUISTIDB | 800x433 | 3200x1732 | RGBA | 2.90 | 34.88 | 2.90 | 0.01 | 40 | store, alpha hole panel |
| GUISTROB | 800x433 | 3200x1732 | RGBA | 2.84 | 35.08 | 2.84 | 0.01 | 40 | store, alpha hole panel |
| GUIRLVL1 | 555x433 | 2220x1732 | RGB | 3.56 | 34.00 | 3.56 | 0.01 | 28 | level-up |
| GUIRLVL2 | 555x433 | 2220x1732 | RGB | 3.62 | 34.15 | 3.62 | 0.01 | 29 | level-up |
| GUIRLVL3 | 555x433 | 2220x1732 | RGB | 3.54 | 33.82 | 3.54 | 0.01 | 29 | level-up |
| GUIRLVL4 | 555x433 | 2220x1732 | RGB | 3.54 | 33.74 | 3.54 | 0.01 | 29 | level-up |
| GUIRLVL5 | 555x433 | 2220x1732 | RGB | 3.59 | 34.25 | 3.59 | 0.01 | 28 | level-up |
| GUIRLVL6 | 555x433 | 2220x1732 | RGB | 3.56 | 34.21 | 3.56 | 0.00 | 28 | level-up |
| GUIRLVL7 | 555x433 | 2220x1732 | RGB | 3.63 | 34.09 | 3.63 | 0.01 | 28 | level-up |
| GUICHISB | 309x406 | 1236x1624 | RGB | 3.74 | 32.89 | 3.74 | 0.01 | 16 | character info |
| GUIINVAB | 299x386 | 1196x1544 | RGB | 4.15 | 32.60 | 4.15 | 0.01 | 16 | inventory |
| GUICUSTB | 294x358 | 1176x1432 | RGB | 4.49 | 32.37 | 4.49 | 0.06 | 14 | custom |
| GMWDMMB0 | 1024x284 | 4096x1136 | RGB | 3.56 | 33.93 | 3.56 | 0.02 | 26 | world map bar 1024 |
| GMWDSLB0 | 1024x284 | 4096x1136 | RGB | 3.63 | 33.71 | 3.63 | 0.02 | 30 | world map bar 1024 |
| GUWBTP30 | 1024x284 | 4096x1136 | RGB | 3.48 | 34.21 | 3.48 | 0.02 | 39 | world bar 1024 |
| GMWDMMB8 | 800x284 | 3200x1136 | RGB | 3.50 | 33.76 | 3.50 | 0.01 | 18 | world map bar 800 |
| GMWDSLB8 | 800x284 | 3200x1136 | RGB | 3.60 | 33.41 | 3.60 | 0.01 | 21 | world map bar 800 |
| COLOR | 203x265 | 812x1060 | RGB | 4.38 | 32.49 | 4.38 | 0.01 | 8 | colour picker |
| GUIMAPGM | 278x264 | 1112x1056 | RGB | 3.76 | 33.52 | 3.76 | 0.01 | 10 | map |
| GUIERR3B | 278x238 | 1112x952 | RGB | 3.99 | 32.78 | 3.99 | 0.03 | 9 | error box |
| REST | 262x238 | 1048x952 | RGB | 4.41 | 31.97 | 4.41 | 0.01 | 9 | rest button |
| GUIERR2B | 278x152 | 1112x608 | RGB | 4.12 | 32.60 | 4.12 | 0.01 | 7 | error box (also GUIERR1B.MOS) |
| GUIINVRB | 280x140 | 1120x560 | RGB | 4.30 | 33.03 | 4.30 | 0.04 | 6 | inventory |
| GUDEATH0 | 1024x139 | 4096x556 | RGB | 5.50 | 30.68 | 5.50 | 0.04 | 27 | death bar 1024 |
| GUDEATH8 | 800x139 | 3200x556 | RGB | 4.97 | 31.50 | 4.97 | 0.05 | 23 | death bar 800 |
| GUCONTB0 | 1024x124 | 4096x496 | RGB | 5.08 | 31.43 | 5.08 | 0.07 | 24 | container bar 1024 |
| GCOMM118 | 1024x107 | 4096x428 | RGB | 3.80 | 33.05 | 3.80 | 0.02 | 22 | dialogue bar 1024 |
| GCOMM128 | 1024x107 | 4096x428 | RGB | 3.96 | 32.69 | 3.96 | 0.04 | 22 | dialogue bar 1024 |
| GACTN118 | 1024x60 | 4096x240 | RGB | 4.66 | 32.07 | 4.66 | 0.06 | 12 | action bar 1024 |
| GUWCHTB8 | 800x45 | 3200x180 | RGB | 4.80 | 31.64 | 4.80 | 0.09 | 8 | chat bar |
| GUWBTP18 | 800x32 | 3200x128 | RGBA | 4.20 | 32.17 | 4.20 | 0.11 | 8 | alpha hole strip |
| GUISLDR | 149x25 | 596x100 | RGBA | 7.95 | 25.09 | 7.95 | 1.44 | 2 | slider, tiny RGBA bar; worst panel, still IoU 1.0000 |
| GUIWCHTF | 555x16 | 2220x64 | RGB | 2.03 | 39.44 | 2.03 | 0.01 | 5 | chat frame |
| GUISTMPF | 500x16 | 2000x64 | RGB | 2.91 | 35.77 | 2.91 | 0.40 | 5 | store frame |
| GUIEXPE | 273x16 | 1092x64 | RGB | 2.23 | 39.05 | 2.23 | 0.04 | 3 | exp bar |
| GUIINVRE | 32x15 | 128x60 | RGB | 2.27 | 38.64 | 2.27 | 0.08 | 2 | inventory button |

## Pack result and colour check (step 3)

Second-batch art alone:

```
python3 pipeline/pack_ui.py pack --game ~/.local/share/iwd2r/game \
    --art ~/hd-exp/ui/work2/art2 --out ~/hd-exp/ui/work2/pack2
.../pack2: 1249 of 4564 pictures in 173 files, 363 MB
least like the original at 1x: STATES2-124 25.0, MAPICONS-007 22.9, STATES2-033 21.6, MAPICONS-001 20.8, STATES2-040 20.4 (levels of 255)
```

With batch 1 (`--art ~/hd-exp/ui/4x --out ~/hd-exp/ui/work2/pack_all`):

```
.../pack_all: 1411 of 4564 pictures in 193 files, 475 MB
least like the original at 1x: STATES2-124 25.0, MAPICONS-007 22.9, STATES2-033 21.6, MAPICONS-001 20.8, STATES2-040 20.4 (levels of 255)
```

- No sizes/names refused. The 20 batch-1 files emitted by the combined run are byte-identical to `pack/ui/` (checked with `cmp`), so only the 173 new `.HDM`/`.HDB` were copied into `pack/ui/`; batch-1 files were not touched.
- 55 `.HDM`: 54 second-batch panels + `GUIERR1B.HDM` generated from the shared `GUIERR2B` picture (`GUIERR2B.MOS` + `GUIERR1B.MOS` in `ui.csv`). 118 `.HDB`: 115 BAM base names in the batch plus `TOGGLE.HDB`/`GBTNPERM.HDB` from the shared `GBTNOPT3` pictures (`GUIMAPWC`/`GUISLDR` contribute both an `.HDM` and an `.HDB`).
- Outliers fixed: 51 bitmap-font pictures fell back to exact 4x nearest (pack_diff 0.0); see Verdict. Remaining worst five are `STATES2`/`MAPICONS` dithered pixel icons (drift ≤ 2.3), visually clean in `b2_status_icons_2x.png`; no picture dropped.

## Review sheets (`pack/review/ui/`, 18 new `b2_*.png`, 63.9 MB)

- `b2_slots_2x.png` — all 35 `STONSLOT` frames at 2x logical on checker (incl. the 3 with alpha holes), old nearest | new BOX.
- `b2_roundmenu_globe_2x.png` — 22 `GCOMMBTN` + 32 `CGEAR` transparent pictures at 2x on checker (edge/rim check).
- `b2_pointers_2x.png` — 42 `CURSORS`, 120 `CURSARW` at 2x; `WMDAG`/`GUIPFC`/`CAROT` at 4x.
- `b2_small_controls_2x.png` — `GBTNSCRL`, `GCOMMSB`, `GBTNUPDN`, `GBTNOPT1/3`, `GUICTRL`, `GUIBTBUT`, `INVBUT2/3`, `GBTNSPB3`, `GBTNMINS`, `GBTNPLUS`, `GBTNJBTN`, `CLIK2CON`, `TOOLTIP`, `GUIHITPT`.
- `b2_buttons_2x_large.png` — `GBTNLRG`, `GBTNLRG2`, `GBTNBFRM`, `GBTNMED2` (all frames in set order, side by side).
- `b2_buttons_2x_small.png` — `GBTNSTD`, `GBTNSPB1`, `GBTNSPB2`, `GBTNRECB`.
- `b2_store_buttons_2x.png` — all 21 `GUISTBBC` store icons.
- `b2_containers_2x.png` — all 11 `CONT*` + 2 `CONTBACK` loot container pictures.
- `b2_spells_2x.png` — all 242 frames of the 8 spell-school `*CG` animations on checker.
- `b2_status_icons_2x.png` — all `STATES`, `STATES2`, `FLAG1`, `MAPICONS` frames/pictures.
- `b2_numbers_2x.png` — `NUMBER`, `NUMBER2`, `NUMBER3`, `NUMFONT`, `COLGRAD` (bitmap fonts now exact x4 nearest).
- `b2_misc_sprites_2x.png` — `FORM*`, 16 `STON*`, `STORTIN*`, `SPIN*`, `SPLBUT`, `GBTNPOR`, `GUIRSPOR`, `GUISTMSC`, `HIGHLGHT`.
- `b2_panels_1x_pairs.png` — all 54 panels/screens at actual 1x, old next to new 1x BOX.
- `b2_panels_2x_crops.png` — 14 representative rectangles of the big panels at 2x logical (options, store, map, level-up, stats, world bars, death bar, spellbook).
- `b2_details_4x.png` — native 4x 1:1 crops (old x4 nearest | new 4x): 12 panel details + 23 sprite details (slots, pointers, globe, hook menu, store buttons, containers, spell blast, status icons, font).
- `b2_edges.png` — all 54 panels, 24x24 source-px snippet at the middle of each of L/R/T/B edges, old x4 nearest | new 4x (edge-line check).
- `b2_holes_panels.png` — all 8 RGBA panels: composite on checker old 1x vs new 1x, plus alpha old vs new 1x.
- `b2_holes_sprites.png` — 18 hole-bearing sprites at native 4x on checker (pointers, globe, hook menu, slot holes, spell blast, `INVBUT2`, `STATES`, `FORM0`, `STONITEM`, `MAPICONS`).

Visual review: slots keep their coloured frames and empty-slot shapes; round menu and globe keep designs (globe gains a clearer latitude grid — generative); pointers/arrows have clean silhouettes without a rim; scroll bars/buttons stay aligned; button state ordering matches; `CONT*` container art keeps wood/chest/grain; options/store/level-up/map panels keep frames and carved labels in place and gain stone/metal grain. Bitmap fonts are exact pixel blocks. Hole panels/sprites keep their silhouettes; sparse tiny masks show the bicubic-alpha smoothing noted below.

## Timings and environment

- Machine: Apple M5 Max, 18 cores, 128 GB; macOS; ComfyUI 0.49.0 on 127.0.0.1:8188; `~/hd-exp/venv` Python 3.12; GPU idle (no other worker).
- **First pass:** 65 prompts (54 panel crops + 11 sheets), wall **2008.7 s = 33 min 29 s**; summed inference `elapsed_s` **1957.2 s**, mean **30.1 s** (panels 1.5–61.4 s; sheets 39–65 s; largest padded input 1020x587).
- **Outlier-fix pass:** re-emitted 54 panels from cached raw and re-laid/re-ran sheets 04 + 10 (2 fresh prompts, **80.8 s** inference), wall **116.5 s**.
- **Totals:** final used prompts 65, used inference **1922.3 s**, mean **29.6 s**; GPU fresh across both passes **2038.1 s** (67 fresh prompts); total wall **2125.2 s = 35 min 25 s**. Extraction ~seconds; pack 1,411 pictures in 193 files took ~55 s (`pack_ui.py pack --jobs 8`).
- **Raw assets:** 67 raw PNGs in `work2/raw/` (65 keys used by the final batch + the 2 superseded first-pass sheet keys for sheets 04 and 10); 1,249 final PNGs in `~/hd-exp/ui/4x/`; packed second batch 363 MB; new review sheets 63.9 MB.

## Reproduce

```sh
# 1. extract the game's interface art (1x; already done for batch 1)
~/hd-exp/venv/bin/python pipeline/pack_ui.py extract \
    --game ~/.local/share/iwd2r/game --out ~/hd-exp/ui/1x
# 2. upscale the second batch (54 panels + 11 BAM sheets + 51 exact fonts)
~/hd-exp/venv/bin/python pipeline/ui_second_batch_seedvr2.py upscale \
    --in ~/hd-exp/ui/1x --out ~/hd-exp/ui/4x --work ~/hd-exp/ui/work2 \
    --crop 1152 --overlap 128 --pad 16 --sigma 2.0
# 3. pack for the game (second batch alone / combined with batch 1)
~/hd-exp/venv/bin/python pipeline/pack_ui.py pack \
    --game ~/.local/share/iwd2r/game --art ~/hd-exp/ui/work2/art2 --out ~/hd-exp/ui/work2/pack2
~/hd-exp/venv/bin/python pipeline/pack_ui.py pack \
    --game ~/.local/share/iwd2r/game --art ~/hd-exp/ui/4x --out ~/hd-exp/ui/work2/pack_all
# 4. review sheets (b2_*.png -> pack/review/ui/, batch-1 sheets untouched)
~/hd-exp/venv/bin/python pipeline/ui_second_batch_seedvr2.py sheets \
    --in ~/hd-exp/ui/1x --out4x ~/hd-exp/ui/4x --sheets pack/review/ui
```

(`art2/` is a folder of symlinks to the 1,249 second-batch 4x PNGs.)

## Open issues / limits

- SeedVR2's added stone/metal grain, scratches, globe grid lines and removal of 1-px dither on 10–18 px pixel icons are generative; `fidelity.md` requires human review of UI chrome at actual game size and in engine. Review sheets are provided; no in-game screenshot was captured here.
- Remaining pack outliers are `STATES2`/`MAPICONS` dithered icons (MAE up to 25 at 1x because 1-px dither became smooth shading; colour drift ≤ 2.3 levels). They are visually clean in `b2_status_icons_2x.png`; kept as SeedVR2 so animation/icon sets stay consistent.
- Alpha for sparse tiny RGBA sprites is bicubic x4 of the 1x binary mask (same as batch 1): silhouette IoU is 1.0000 everywhere, but coverage drift reaches 5.6% on 10–13 px masks (`STATES2`, spell particles) versus 0.0000 on panels; if a future edit prefers exact coverage, nearest-alpha would give 0 drift at the cost of hard 4x pixels.
- Bitmap font glyphs (`NUMFONT`, `NUMBER*`, `CAROT`) are exact 4x nearest by design, not SeedVR2; they will look blockier than the neural-upscaled chrome around them (fidelity hard gate: no AI text).
- 1,411 of 4,564 interface pictures are now done (batches 1+2). Next per the issue: `4-items`, `3-start`, `7-loading`, then the movies; `8-rest` skipped.
