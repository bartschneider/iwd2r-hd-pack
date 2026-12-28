# HD areas — chapter 1 (AR2000–AR2002, AR2100–AR2102) at 4x

**Date:** 2026-12-28 · **Issue:** thierbig/iwd2r-hd-pack#43 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (area art row)
**Branch:** `areas/chapter1` (off upstream/main `c1ff0ff`) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Scripts (repo):** `pipeline/area_upscale_seedvr2.py` (unchanged) · `pipeline/pack_areas.py` (unchanged) · `pipeline/area_review_sheets.py` (unchanged) · `pipeline/dedot.py` (unchanged, run on the 4x maps for the dedot check only) · `pipeline/seedvr2/seedvr_client.py` (client timeout 7200 → 43200 s, see *Script delta*)
**Metrics (repo):** `pipeline/experiments/area-chapter1-metrics.json` (compact per-area recipe, grid, timing, QA, hashes, pack and dedot numbers)
**Review sheets (repo):** `pack/review/area/<area>/`
**Products (not in git):** 6 GitHub releases on the fork, one per area, tag `area-arXXXX-hd`, each with `ARXXXX.png` and (where the area has alternate tiles) `ARXXXX-alt.png`. Local: `~/hd-exp/areas/<area>/out4x/` (11 PNGs).
**Packed checks (not shipped):** `~/hd-exp/areas/<area>/pack_raw/<AREA>.HDT` (raw 4x maps) and `pack_dedot/<AREA>.HDT` (dedot applied), per area.

## Verdict

- **All 6 chapter 1 areas are done at exactly 4x, 8-bit RGB, no tint or fog**, same recipe and seed as AR1000/Targos (SeedVR2 7B INT8 + `pst` true_colours, 1024² crops, 128 px overlap, seed `959948902156062`). 11 maps: AR2000, AR2001, AR2100, AR2101, AR2102 carry an `-alt` map; AR2002 has no alternate cells (single map).
- **Every area round-trips through `pack_areas.py pack` with every tile present**: raw 4x maps differ from the original by 1.04–5.46 levels at 1x (base) and 3.85–5.47 (alt). All QA maps report `ok: true`.
- **Alternates behave like Targos**: in every area with alternate cells, every non-alt cell of `-alt.png` is byte-identical to the base map (`alt_nonalt_cells_identical_to_base: true`).
- **dedot check (not on the release)**: `pipeline/dedot.py` treats 0.15–3.23 % of each 4x map (share of the map where the dot mesh dominates); packing the dedotted maps moves the 1x distance by +0.00 to +0.01 levels. The released PNGs stay **raw** (as they come out of the upscaler), per thierbig's request.
- **Cost on this Mac:** 89 fresh 1024² crops across 112 grid slots (11 maps), 65027 s inference; sum of per-area wall (upscale + packs + dedot + sheets) = 65599 s = 18.2 h. Elapsed wall from first start (2026-12-27 18:18:47) to finish (2026-12-28 19:17:19) is longer: it includes the lost 8030 s AR2001 attempt (client timeout while queued behind the intro movie) and a 33-minute outage when the driver's session died, plus queue waits behind the intro-movie job (w67a) on the shared GPU.
- **Caveat unchanged from AR1000 — generative detail.** SeedVR2 invents masonry, plank and snow detail rather than recovering it. Review sheets are spots only; a human pass over the full 4x maps is still needed before shipping the HDTs. No depth/normal maps or animated overlays are produced (out of scope for #43; see `fidelity.md`).

## Area list

| area | alt cells | 1x px | 4x px | tiles |
|---|---:|---:|---:|---|
| AR2000 | 92 | 3328×2880 | 13312×11520 | 52×45 |
| AR2001 | 47 | 3072×2112 | 12288×8448 | 48×33 |
| AR2002 | 0 | 3840×2880 | 15360×11520 | 60×45 |
| AR2100 | 6 | 2176×1600 | 8704×6400 | 34×25 |
| AR2101 | 215 | 2624×1728 | 10496×6912 | 41×27 |
| AR2102 | 37 | 2688×1728 | 10752×6912 | 42×27 |

## Per-area results

`grid` is crops/map at 1024² / 128 px overlap; `fresh` is unique crops actually inferred across base+alt (alt crops identical to base reuse the cache). `dist raw` is `pack_areas.py pack` mean |Δ| in 8-bit levels at 1x on the raw maps (base / alt); `dedot` is the share of the 4x map where `pipeline/dedot.py` took the mesh out; `dist dedot` is the same pack distance after dedot. `wall` is the upscale script's `total_wall_s`.

| area | 1x px | 4x px | grid | fresh | inference s | wall s | pack raw | dist raw base / alt | dedot share (base / alt) | pack dedot | dist dedot base / alt |
|---|---:|---:|---:|---:|---:|---:|---|---|---:|---|---|
| AR2000 | 3328×2880 | 13312×11520 | 16 | 25 | 37817 | 37924 | 2432/2432 tiles, 273 MB | 5.46 / 5.469 | 2.3283% / 2.317% | 2432/2432 tiles, 273 MB | 5.47 / 5.478 |
| AR2001 | 3072×2112 | 12288×8448 | 12 | 14 | 13050 | 13148 | 1631/1631 tiles, 174 MB | 4.25 / 4.259 | 1.3921% / 1.3914% | 1631/1631 tiles, 174 MB | 4.26 / 4.269 |
| AR2002 | 3840×2880 | 15360×11520 | 20 | 20 | 2272 | 2312 | 2700/2700 tiles, 103 MB | 1.04 | 0.1502% | 2700/2700 tiles, 103 MB | 1.04 |
| AR2100 | 2176×1600 | 8704×6400 | 6 | 10 | 1000 | 1023 | 856/856 tiles, 100 MB | 5.38 / 5.381 | 0.9279% / 0.9284% | 856/856 tiles, 100 MB | 5.38 / 5.386 |
| AR2101 | 2624×1728 | 10496×6912 | 6 | 12 | 3537 | 3563 | 1322/1322 tiles, 139 MB | 3.87 / 3.845 | 3.0589% / 3.2331% | 1322/1322 tiles, 139 MB | 3.88 / 3.853 |
| AR2102 | 2688×1728 | 10752×6912 | 6 | 8 | 7352 | 7392 | 1171/1171 tiles, 130 MB | 4.35 / 4.333 | 0.6455% / 0.6971% | 1171/1171 tiles, 130 MB | 4.36 / 4.338 |
| **total** | | | **112 slots** | **89** | **65027** | **65362** | | | | | |

- Wall times are the upscale script's `total_wall_s` per area (inference + PST + PNG save + QA), including queue waits behind the intro-movie job on the shared ComfyUI. Pack raw, dedot, pack dedot and sheets add ~1 min per area (see `area-chapter1-metrics.json`).
- The raw 1x distances sit in the Targos band: dark/small interiors stay low, bright exteriors sit higher on generative grain/texture, not moved geometry. `pack_areas.py pack` and the 1x BOX MAE agree to 3 dp in every area.
- **Alt crop reuse:** alt maps share the crop cache by SHA-256 of the crop RGB; non-alt cells are copied verbatim from the base 4x map.

## Dedot check

`pipeline/dedot.py` was run on every 4x map (scratch wrapper `~/hd-exp/areas/dedot_exact.py`, same `dedot()` function, prints 4-decimal shares). Per thierbig: the mesh on dark even floors is filtered where it dominates; the **released PNGs are the raw upscaler output** and are not dedotted. Numbers with and without dedot are in the table above and in `area-chapter1-metrics.json` (`pack_raw`, `dedot_shares`, `pack_dedot`).

## Releases (fork `bartschneider/iwd2r-hd-pack`)

Same format as `area-ar1000-hd`: one release per area, `ARXXXX.png` + `ARXXXX-alt.png` where the area has alternate tiles (8-bit RGB PNG, not in git). Each release body carries the per-file SHA-256 and byte size; full hashes are in `area-chapter1-metrics.json` under `areas.<AREA>.outputs`.

| area | release tag |
|---|---|
| AR2000 | [area-ar2000-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar2000-hd) |
| AR2001 | [area-ar2001-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar2001-hd) |
| AR2002 | [area-ar2002-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar2002-hd) |
| AR2100 | [area-ar2100-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar2100-hd) |
| AR2101 | [area-ar2101-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar2101-hd) |
| AR2102 | [area-ar2102-hd](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar2102-hd) |

## Recipe and settings (identical to AR1000 / Targos)

| item | value |
|---|---|
| model / VAE | `seedvr2_7b_int8_convrot.safetensors` / `seedvr2_ema_vae_fp16.safetensors` |
| node recipe | `LoadImage → ResizeImageMaskNode(lanczos x4) → SeedVR2Preprocess → VAEEncodeTiled 512/128 → SeedVR2Conditioning → KSampler → VAEDecodeTiled 512/128 → SeedVR2PostProcessing(none) → SaveImage` |
| sampler | `euler` / `simple`, steps **1**, cfg **1.0**, denoise **1.0**, **seed 959948902156062** |
| device | MPS, ComfyUI 0.49.0 native, INT8 convrot bf16 manual cast |
| crop grid | **1024 × 1024 source px**, **128 px overlap** minimum; `grid_positions` per map size (e.g. AR2000: xs `[0,768,1536,2304]`, ys `[0,619,1237,1856]` → 16 crops/map) |
| blending | linear edge feather (`min(distance to crop edge) / 128`, clipped to [1e-3, 1]), weight broadcast at 4x, weighted average |
| colour correction | **`pst`** = `postproc.true_colours(assembled_4x, source_1x, sigma=2.0)` once on the blended full map |
| alternates | same seed/grid/recipe; crop inference cached by SHA-256 of crop RGB + recipe; non-alt cells copied verbatim from `ARXXXX.png` |
| output | 8-bit RGB PNG (`Image.fromarray(..., "RGB")`), exact 4x, no alpha, no tint/fog |

## Script delta

- **`pipeline/seedvr2/seedvr_client.py`** — `run_image(..., timeout=7200)` raised to **43200 s**. With the intro-movie job (w67a) sharing the GPU, a single crop can sit in the ComfyUI queue for more than 30 min; the 7200 s client timeout killed the first AR2001 attempt. No effect on pixels, prompts or seed.
- `pipeline/area_upscale_seedvr2.py`, `pipeline/pack_areas.py`, `pipeline/area_review_sheets.py`: **no changes**.
- `pipeline/dedot.py`: **no changes**.

## Review sheets (`pack/review/area/<area>/`)

- **AR2000**: `ar2000_alt_1x2x.png`, `ar2000_detail_4x.png`, `ar2000_full_compare.png`, `ar2000_seam_1x2x.png`
- **AR2001**: `ar2001_alt_1x2x.png`, `ar2001_detail_4x.png`, `ar2001_full_compare.png`, `ar2001_seam_1x2x.png`
- **AR2002**: `ar2002_center_1x2x.png`, `ar2002_detail_4x.png`, `ar2002_full_compare.png`, `ar2002_seam_1x2x.png`
- **AR2100**: `ar2100_alt_1x2x.png`, `ar2100_detail_4x.png`, `ar2100_full_compare.png`, `ar2100_seam_1x2x.png`
- **AR2101**: `ar2101_alt_1x2x.png`, `ar2101_detail_4x.png`, `ar2101_full_compare.png`, `ar2101_seam_1x2x.png`
- **AR2102**: `ar2102_alt_1x2x.png`, `ar2102_detail_4x.png`, `ar2102_full_compare.png`, `ar2102_seam_1x2x.png`

24 PNGs. They contain derived game art for review only.

## Scratch layout and reproduction

`~/hd-exp/areas/<area>/{in,work/raw,work/inputs,out4x,out4x_dedot,pack_raw,pack_dedot,run.log}`. Raw crops cached in `work/raw/` by crop hash; an interrupted run resumes. Driver (scratch, not in git): `~/hd-exp/areas/run_chapter1.py`; per-area summary `~/hd-exp/areas/chapter1-summary.json`; log `~/hd-exp/areas/chapter1-status.log`.

```sh
# per area (AREA = AR2000 ... AR2102)
python3 pipeline/pack_areas.py export --game ~/.local/share/iwd2r/game \
    --out ~/hd-exp/areas/ar2000/in AR2000
python3 pipeline/area_upscale_seedvr2.py --in ~/hd-exp/areas/ar2000/in \
    --out ~/hd-exp/areas/ar2000/out4x --work ~/hd-exp/areas/ar2000/work \
    --area AR2000 --crop 1024 --overlap 128 --seed 959948902156062 --sigma 2.0
python3 pipeline/pack_areas.py pack --game ~/.local/share/iwd2r/game \
    --maps ~/hd-exp/areas/ar2000/out4x --out ~/hd-exp/areas/ar2000/pack_raw AR2000
python3 pipeline/dedot.py --maps ~/hd-exp/areas/ar2000/out4x \
    --out ~/hd-exp/areas/ar2000/out4x_dedot AR2000
python3 pipeline/pack_areas.py pack --game ~/.local/share/iwd2r/game \
    --maps ~/hd-exp/areas/ar2000/out4x_dedot --out ~/hd-exp/areas/ar2000/pack_dedot AR2000
python3 pipeline/area_review_sheets.py --in ~/hd-exp/areas/ar2000/in \
    --out4x ~/hd-exp/areas/ar2000/out4x --sheets pack/review/area/ar2000 --area AR2000
```

## Files changed

- `pipeline/seedvr2/seedvr_client.py` (client timeout 7200 → 43200 s)
- `pipeline/experiments/area-chapter1.md`, `pipeline/experiments/area-chapter1-metrics.json`
- `pack/review/area/ar{2000,2001,2002,2100,2101,2102}/*.png` (24 sheets)

## Licence / handling notes

Outputs derive from IWD2 game art (fan-work, non-commercial, player owns the game); game art, raw crops and the 4x PNGs stay out of git. SeedVR2 weights are not bundled. The upscale is generative: added masonry, plank and snow detail is synthetic, not recovered original art.
