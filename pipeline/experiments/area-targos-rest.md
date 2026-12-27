# HD areas — the rest of Targos (AR1001–AR1007, AR1100 + interiors, AR1200 + AR1201) at 4x

**Date:** 2026-12-27 · **Issue:** thierbig/iwd2r-hd-pack#43 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (area art row)
**Branch:** `areas/targos-rest` (off upstream/main `4515eb5`) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Scripts (repo):** `pipeline/area_upscale_seedvr2.py` (unchanged from AR1000) · `pipeline/pack_areas.py` (unchanged) · `pipeline/area_review_sheets.py` (generalised from AR1000-only boxes to any area — see *Script delta*)
**Metrics (repo):** `pipeline/experiments/area-targos-rest-metrics.json` (compact per-area recipe, grid, timing, QA, hashes, pack output)
**Review sheets (repo):** `pack/review/area/<area>/` — 56 PNGs across 17 areas, 33 MB total
**Products (not in git):** 17 GitHub releases on the fork, one per area, tag `area-arXXXX-hd`, each with `ARXXXX.png` and (where the area has alternate tiles) `ARXXXX-alt.png`. Local: `~/hd-exp/areas/<area>/out4x/` (25 PNGs, 1.2 GB).
**Packed checks (not shipped):** `~/hd-exp/areas/<area>/pack/<TILESET>.HDT` for every area.

## Verdict

- **All 17 remaining Targos areas are done at exactly 4x, 8-bit RGB, no tint or fog**, same recipe and seed as AR1000 (SeedVR2 7B INT8 + `pst` true_colours, 1024² crops, 128 px overlap, seed `959948902156062`). AR1000 itself was merged in PR #39 and was not redone.
- **Every area round-trips through `pack_areas.py pack` with every tile present and the 1x distance reported below**: base maps differ from the original by 1.03–5.10 levels at 1x; alt maps by 1.31–5.16. All QA maps report `ok: true` (finite, non-blank, no white-out).
- **Alternates behave like AR1000**: in the 8 areas with alternate tiles, every non-alt cell of `-alt.png` is byte-identical to the base map (`alt_nonalt_cells_identical_to_base: true`). AR1003 and AR1004 have one alternate cell whose tile is pixel-identical to its primary, so their `-alt.png` equals the base map (`alt_cells_changed_1x: 0`); the file is still shipped to match `pack_areas.py export`.
- **Cost on this Mac:** the whole batch ran sequentially in **3 h 23 min 12 s wall** (`12192 s`, 10:56–14:19), including a 22-minute wait for another worker's ComfyUI job on the shared host. **94 fresh 1024²-equivalent crops** across 25 maps (`101` grid slots; 7 alt crops reused the base cache), **11,939 s** inference wall, ~8.3 k source px/s. Excluding the one 1303 s queue-wait crop, inference is ~2 h 57 min — in line with the issue's ~3 h estimate.
- **Caveat unchanged from AR1000 — generative detail.** SeedVR2 invents masonry, plank and snow detail rather than recovering it. Review sheets are spots only; a human pass over the full 4x maps is still needed before shipping the HDTs. No depth/normal maps or animated overlays are produced (out of scope for #43; see `fidelity.md`).

## Area list (exact IDs from the game data)

Enumerated from `CHITIN.KEY` (`AR*.WED` + `AR*.ARE`) and `AREALOAD.2DA` (load-screen / map-icon grouping): AR1001–AR1007 share AR1000's map icon, AR1101–AR1107 share AR1100's, and AR1201 shares AR1200's. Scope: the issue's AR1001–AR1007, AR1100 and its interiors AR1101–AR1107, AR1200, plus **AR1201** (AR1200's interior in the same `AREALOAD` group). AR1000 (done in #39) is excluded.

| area | role in group | map (tiles) | 1x px | 4x px | alt map |
|---|---|---|---:|---:|---|
| AR1001 | AR1000 group | 22×17 | 1408×1088 | 5632×4352 | no |
| AR1002 | AR1000 group | 22×17 | 1408×1088 | 5632×4352 | yes (6 cells) |
| AR1003 | AR1000 group | 16×9 | 1024×576 | 4096×2304 | yes (1 cell, identical tile) |
| AR1004 | AR1000 group | 10×8 | 640×512 | 2560×2048 | yes (1 cell, identical tile) |
| AR1005 | AR1000 group | 10×8 | 640×512 | 2560×2048 | no |
| AR1006 | AR1000 group | 10×8 | 640×512 | 2560×2048 | no |
| AR1007 | AR1000 group | 46×18 | 2944×1152 | 11776×4608 | no |
| AR1100 | AR1100 | 45×33 | 2880×2112 | 11520×8448 | yes (236 cells) |
| AR1101 | AR1100 interior | 16×12 | 1024×768 | 4096×3072 | yes (16 cells) |
| AR1102 | AR1100 interior | 15×12 | 960×768 | 3840×3072 | no |
| AR1103 | AR1100 interior | 13×11 | 832×704 | 3328×2816 | no |
| AR1104 | AR1100 interior | 14×12 | 896×768 | 3584×3072 | yes (16 cells) |
| AR1105 | AR1100 interior | 14×13 | 896×832 | 3584×3328 | yes (33 cells) |
| AR1106 | AR1100 interior | 13×9 | 832×576 | 3328×2304 | no |
| AR1107 | AR1100 interior | 12×9 | 768×576 | 3072×2304 | no |
| AR1200 | AR1200 | 60×45 | 3840×2880 | 15360×11520 | yes (235 cells) |
| AR1201 | AR1200 interior | 14×10 | 896×640 | 3584×2560 | no |

## Per-area results

`grid` is crops/map at 1024² / 128 px overlap; `fresh` is unique crops actually inferred across base+alt (alt crops identical to base reuse the cache). `dist` is `pack_areas.py pack` / `metrics.json` mean |Δ| in 8-bit levels at 1x (base / alt). `tiles` is from `pack_areas.py pack`.

| area | 1x px | 4x px | grid | fresh | inference s | wall s | pack | dist 1x base / alt | alt cells (changed) |
|---|---:|---:|---:|---:|---:|---:|---|---|---:|
| AR1001 | 1408×1088 | 5632×4352 | 4 | 4 | 1665 | 1673 | 374/374 tiles, 23 MB | 1.56 | — |
| AR1002 | 1408×1088 | 5632×4352 | 4 | 8 | 985 | 998 | 380/380 tiles, 23 MB | 1.39 / 1.39 | 6 (6) |
| AR1003 | 1024×576 | 4096×2304 | 1 | 1 | 63 | 66 | 145/145 tiles, 8 MB | 1.31 / 1.31 | 1 (0) |
| AR1004 | 640×512 | 2560×2048 | 1 | 1 | 34 | 36 | 81/81 tiles, 5 MB | 1.45 / 1.45 | 1 (0) |
| AR1005 | 640×512 | 2560×2048 | 1 | 1 | 36 | 37 | 80/80 tiles, 4 MB | 1.26 | — |
| AR1006 | 640×512 | 2560×2048 | 1 | 1 | 36 | 37 | 80/80 tiles, 4 MB | 1.14 | — |
| AR1007 | 2944×1152 | 11776×4608 | 8 | 8 | 944 | 957 | 828/828 tiles, 38 MB | 1.41 | — |
| AR1100 | 2880×2112 | 11520×8448 | 12 | 24 | 2890 | 2935 | 1721/1721 tiles, 212 MB | 5.10 / 5.16 | 236 (230) |
| AR1101 | 1024×768 | 4096×3072 | 1 | 2 | 183 | 189 | 208/208 tiles, 14 MB | 1.90 / 1.91 | 16 (16) |
| AR1102 | 960×768 | 3840×3072 | 1 | 1 | 127 | 129 | 180/180 tiles, 10 MB | 1.26 | — |
| AR1103 | 832×704 | 3328×2816 | 1 | 1 | 70 | 73 | 143/143 tiles, 9 MB | 1.94 | — |
| AR1104 | 896×768 | 3584×3072 | 1 | 2 | 161 | 165 | 184/184 tiles, 12 MB | 1.47 / 1.47 | 16 (10) |
| AR1105 | 896×832 | 3584×3328 | 1 | 2 | 175 | 180 | 215/215 tiles, 14 MB | 1.45 / 1.43 | 33 (24) |
| AR1106 | 832×576 | 3328×2304 | 1 | 1 | 55 | 57 | 117/117 tiles, 6 MB | 1.37 | — |
| AR1107 | 768×576 | 3072×2304 | 1 | 1 | 60 | 62 | 108/108 tiles, 6 MB | 1.59 | — |
| AR1200 | 3840×2880 | 15360×11520 | 20 | 35 | 4413 | 4500 | 2935/2935 tiles, 306 MB | 4.06 / 4.07 | 235 (231) |
| AR1201 | 896×640 | 3584×2560 | 1 | 1 | 40 | 42 | 140/140 tiles, 6 MB | 1.03 | — |
| **total** | | | **60 base + 41 alt slots** | **94** | **11,939** | **12,136** | | **1.03–5.16** | |

- Wall times are the upscale script's `total_wall_s` per area (inference + PST + PNG save + QA). Sum over areas = 12,136 s; full batch wall including packs/sheets = 12,192 s.
- **Why the distances split into two bands:** the darker/smaller interiors land at 1.03–1.94 levels at 1x, while the bright snow exteriors AR1100 / AR1200 (and AR1000 at 4.57) sit at 4.06–5.16 — the same generative grain/texture behaviour seen on AR1000, not moved geometry. `pack_areas.py pack` and the 1x BOX MAE agree (`base_diff_1x_mean_abs == base_1x_box_mae` to 3 dp in every area).
- **Crop timings:** 94 fresh crops, median 119.5 s, p90 139.6 s, p95 159.0 s, max 178.5 s (excluding the queue wait), consistent with AR1000's ~110 s/crop warm calibration. The one outlier is `AR1001.png` crop (0,0) at **1303.1 s** — it waited behind another worker's ComfyUI movie prompt on the shared host (first crop started 10:56, next began 11:18). Excluding it, inference is 10,636 s (~2 h 57 min) for 93 crops; the whole batch still finished in 3 h 23 min.
- **Alt crop reuse:** 101 grid slots over 25 maps produced 94 unique inferences. AR1003/AR1004 `-alt` crops were byte-identical to base (their single alternate tile is identical), so cached. AR1200 alt reused 5 base crops and inferred 15 fresh.

## Releases (fork `bartschneider/iwd2r-hd-pack`)

Same format as `area-ar1000-hd`: one release per area, `ARXXXX.png` + `ARXXXX-alt.png` (8-bit RGB PNG, not in git). Each release body carries the per-file SHA-256 and byte size; full hashes are in `area-targos-rest-metrics.json` under `areas.<AREA>.outputs`.

| area | release tag |
|---|---|
| AR1001 | [area-ar1001-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1001-hd) |
| AR1002 | [area-ar1002-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1002-hd) |
| AR1003 | [area-ar1003-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1003-hd) |
| AR1004 | [area-ar1004-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1004-hd) |
| AR1005 | [area-ar1005-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1005-hd) |
| AR1006 | [area-ar1006-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1006-hd) |
| AR1007 | [area-ar1007-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1007-hd) |
| AR1100 | [area-ar1100-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1100-hd) |
| AR1101 | [area-ar1101-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1101-hd) |
| AR1102 | [area-ar1102-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1102-hd) |
| AR1103 | [area-ar1103-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1103-hd) |
| AR1104 | [area-ar1104-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1104-hd) |
| AR1105 | [area-ar1105-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1105-hd) |
| AR1106 | [area-ar1106-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1106-hd) |
| AR1107 | [area-ar1107-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1107-hd) |
| AR1200 | [area-ar1200-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1200-hd) |
| AR1201 | [area-ar1201-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1201-hd) |

## Recipe and settings (identical to AR1000)

| item | value |
|---|---|
| model / VAE | `seedvr2_7b_int8_convrot.safetensors` / `seedvr2_ema_vae_fp16.safetensors` |
| node recipe | `LoadImage → ResizeImageMaskNode(lanczos x4) → SeedVR2Preprocess → VAEEncodeTiled 512/128 → SeedVR2Conditioning → KSampler → VAEDecodeTiled 512/128 → SeedVR2PostProcessing(none) → SaveImage` |
| sampler | `euler` / `simple`, steps **1**, cfg **1.0**, denoise **1.0**, **seed 959948902156062** |
| device | MPS, ComfyUI 0.49.0 native, INT8 convrot bf16 manual cast |
| crop grid | **1024 × 1024 source px**, **128 px overlap** minimum; `grid_positions` per map size (e.g. AR1200: xs `[0,704,1408,2112,2816]`, ys `[0,619,1237,1856]` → 20 crops/map; AR1100: xs `[0,619,1237,1856]`, ys `[0,544,1088]` → 12 crops/map) |
| blending | linear edge feather (`min(distance to crop edge) / 128`, clipped to [1e-3, 1]), weight broadcast at 4x, weighted average |
| colour correction | **`pst`** = `postproc.true_colours(assembled_4x, source_1x, sigma=2.0)` once on the blended full map |
| alternates | same seed/grid/recipe; crop inference cached by SHA-256 of crop RGB + recipe; non-alt cells copied verbatim from `ARXXXX.png` |
| output | 8-bit RGB PNG (`Image.fromarray(..., "RGB")`), exact 4x, no alpha, no tint/fog |

## Script delta

- **`pipeline/area_review_sheets.py`** — generalised from AR1000's hard-coded landmarks to any area. Deterministic spot selection: `_full_compare.png` (whole map, ≤800 px wide), `_alt_1x2x.png` when a cell differs in the alt map (primary + alt 2x; otherwise `_center_1x2x.png` at the map centre), `_seam_1x2x.png` when the 1024 px grid has a seam (box around the first crop-overlap centre), and `_detail_4x.png` (160×112 source px at 100 % nearest x4 vs new x4). AR1000's committed sheets are unchanged. All 17 new areas ran through the same script with the same contact-sheet style.
- `pipeline/area_upscale_seedvr2.py` and `pipeline/pack_areas.py`: **no changes**.

## Review sheets (`pack/review/area/<area>/`)

Each area has `arXXXX_full_compare.png` and `arXXXX_detail_4x.png`, plus:
- `arXXXX_alt_1x2x.png` for the 6 areas with differing alternate pixels (AR1002, AR1100, AR1101, AR1104, AR1105, AR1200); AR1003/AR1004 (identical alt tile) use `_center_1x2x.png`;
- `arXXXX_seam_1x2x.png` for the 5 multi-crop areas (AR1001, AR1002, AR1007, AR1100, AR1200);
- `arXXXX_center_1x2x.png` for the 11 areas with no differing alt tile (AR1001, AR1003, AR1004, AR1005, AR1006, AR1007, AR1102, AR1103, AR1106, AR1107, AR1201).

56 new PNGs, 33 MB total. They contain derived game art for review only.

## Scratch layout and reproduction

`~/hd-exp/areas/<area>/{in,work/raw,work/inputs,out4x,pack,run.log}`. Raw crops cached in `work/raw/` by crop hash; an interrupted run resumes. Driver (scratch, not in git): `~/hd-exp/areas/run_targos_rest.py`; per-area summary `~/hd-exp/areas/targos-rest-summary.json`; log `~/hd-exp/areas/targos-rest-status.log`.

```sh
# per area (AREA = AR1001 ... AR1201)
python3 pipeline/pack_areas.py export --game ~/.local/share/iwd2r/game \
    --out ~/hd-exp/areas/ar1001/in AR1001
python3 pipeline/area_upscale_seedvr2.py --in ~/hd-exp/areas/ar1001/in \
    --out ~/hd-exp/areas/ar1001/out4x --work ~/hd-exp/areas/ar1001/work \
    --area AR1001 --crop 1024 --overlap 128 --seed 959948902156062 --sigma 2.0
python3 pipeline/pack_areas.py pack --game ~/.local/share/iwd2r/game \
    --maps ~/hd-exp/areas/ar1001/out4x --out ~/hd-exp/areas/ar1001/pack AR1001
python3 pipeline/area_review_sheets.py --in ~/hd-exp/areas/ar1001/in \
    --out4x ~/hd-exp/areas/ar1001/out4x --sheets pack/review/area/ar1001 --area AR1001
```

## Files changed

- `pipeline/area_review_sheets.py` (generalised for any area)
- `pipeline/experiments/area-targos-rest.md`, `pipeline/experiments/area-targos-rest-metrics.json`
- `pack/review/area/ar{1001..1007,1100..1107,1200,1201}/*.png` (56 sheets)

## Licence / handling notes

Outputs derive from IWD2 game art (fan-work, non-commercial, player owns the game); game art, raw crops and the 4x PNGs stay out of git. SeedVR2 weights are not bundled. The upscale is generative: added masonry, plank and snow detail is synthetic, not recovered original art.
