# HD area — AR1000 Targos docks, full map at 4x (12800 x 9216) with SeedVR2 7B INT8 + `pst`

**Date:** 2026-12-26 · **Issue:** thierbig/iwd2r-hd-pack#36 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (area art row)
**Branch:** `areas/ar1000-hd` (off upstream/main `a9cf601` = PR #35/#37 merged) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Scripts (repo):** `pipeline/area_upscale_seedvr2.py` (grid, client calls, crop cache, feather blend, `pst` correction, alt-cell copy, QA/metrics) · `pipeline/area_review_sheets.py` (review sheets)
**Metrics (repo):** `pipeline/experiments/area-ar1000-metrics.json` (scratch copy: `~/hd-exp/areas/ar1000/out4x/metrics.json`)
**Review sheets (repo):** `pack/review/area/ar1000/` — 6 PNGs, 4.8 MB
**Products (not in git; 402 MB):** GitHub release on the fork, tag [`area-ar1000-hd`](https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/area-ar1000-hd): `AR1000.png` (201,564,436 B, sha256 `b5059985…7de43dc`) and `AR1000-alt.png` (201,818,794 B, sha256 `5b19479a…87bf28e43`). Local: `~/hd-exp/areas/ar1000/out4x/`.
**Packed check (not shipped):** `~/hd-exp/areas/ar1000/pack/AR1000.HDT` (190 MB) — `1845 of 1845 tiles`, **differs from the original by 4.57 levels at 1x**.

## Verdict

- **Both full-map PNGs are done at exactly 4x: 12800 x 9216, 8-bit RGB, no tint or fog.** `AR1000.png` is the whole map with each cell's primary tile; `AR1000-alt.png` is the same map with the alternate tile in the 45 cells that have one. The export's maps have no day/night tint or fog and the upscale adds none (channel means old `[62.62, 67.01, 79.68]` → new `[62.63, 67.03, 79.69]`).
- **Geometry stays put and the map survives the shrink back.** `pack_areas.py pack` accepts both maps and reports **4.57 levels** mean |Δ| at 1x (alt: 4.58); 1x BOX MAE **4.569** / PSNR **31.23** / SSIM **0.8947** (alt 4.578 / 31.22 / 0.8944). Per-cell 1x MAE: min 0.31, median 4.10, p95 8.48, max 13.82 levels — photometric drift from the generative detail, not a moved tile; the ship, doors and wall-edge sheets line up old next to new. For scale, the pilot's single 512² AR1000 crop measured 6.25 MAE / 28.86 PSNR / 0.873 SSIM with `none`; this run uses `pst` across the whole map.
- **Alternate file is exact where the game does not read it.** All **1755 non-alt cells** of `AR1000-alt.png` are byte-identical to `AR1000.png` (`alt_nonalt_cells_identical_to_base: true`). The alt file differs only inside the 45 alt cells (32 of them actually differ in the 1x export; 13 have an alternate tile identical to the primary). Same seed and crop grid; 4 of the 12 alt crops were pixel-identical to base crops and reused the cached inference instead of re-running.
- **Cost on this Mac:** **53 min 16 s wall** total for both maps (`total_wall_s = 3196.2`), of which **3144 s** was fresh inference across **20 unique 1024² crops** (24 crop slots; 4 reused), plus ~0.3 min PST + PNG encode per map (~0.6 min both). **Nominal is ~37 min** per 3200×2304 area for both files at ~110 s/crop: one crop (`base 725,1280`) stalled at **996 s**, a 9× outlier (likely host/thermal stall — all other 19 crops ran 89.6–187.2 s, median 110.2 s, mean 113.0 s). Peak server footprint **31 GB** of 128 GB on the M5 Max.
- **Caveat — generative detail.** SeedVR2 adds masonry grain, plank texture and snow/ice filigree that is invented, not recovered. Review sheets show only spots; a human pass over the full 4x map is still needed before shipping the HDT. No depth/normal maps or animated overlays are produced here (out of scope for #36; see `fidelity.md`).

## Recipe and settings

Unchanged from the pilot (`pipeline/experiments/seedvr2.md`) except the crop grid and post-hoc `pst`:

| item | value |
|---|---|
| model / VAE | `seedvr2_7b_int8_convrot.safetensors` / `seedvr2_ema_vae_fp16.safetensors` (hashes in `pipeline/seedvr2/hashes.md`) |
| node recipe | `LoadImage → ResizeImageMaskNode(lanczos x4) → SeedVR2Preprocess → VAEEncodeTiled 512/128 → SeedVR2Conditioning → KSampler → VAEDecodeTiled 512/128 → SeedVR2PostProcessing(none) → SaveImage` |
| sampler | `euler` / `simple`, steps **1**, cfg **1.0**, denoise **1.0**, **seed 959948902156062** |
| device | MPS, ComfyUI 0.49.0 native, INT8 convrot bf16 manual cast |
| crop grid | **1024 × 1024 source px**, **128 px overlap** minimum; evenly spaced starts `xs = [0, 725, 1451, 2176]`, `ys = [0, 640, 1280]` → **12 crops/map** (step 725/640, so actual overlap 299/384 px — more than the 128 minimum; crop coverage 2.84× map area) |
| blending | linear edge feather (`min(distance to crop edge) / 128`, clipped to [1e-3, 1]), weight broadcast at 4x, weighted average |
| colour correction | **`pst`** = `postproc.true_colours(assembled_4x, source_1x, sigma=2.0)` (Gaussian σ = 2 source px low-frequency difference added back), applied once to the blended full map |
| alternates | same seed/grid/recipe; crop inference cached by SHA-256 of crop RGB + recipe (4 identical crops reused); non-alt cells overwritten from `AR1000.png` |
| output | 8-bit RGB PNG (`Image.fromarray(..., "RGB")`), 12800 × 9216, no alpha |

Scratch layout: `~/hd-exp/areas/ar1000/{in,work/raw,work/inputs,out4x,pack,run.log}`; raw per-crop outputs are cached in `work/raw/` keyed by crop hash so a rerun resumes.

```sh
# 1. export the two 1x maps (3200x2304)
python3 pipeline/pack_areas.py export --game ~/.local/share/iwd2r/game \
    --out ~/hd-exp/areas/ar1000/in AR1000
# 2. upscale both to 12800x9216 (~53 min observed incl. one host stall, ~37 min nominal)
python3 pipeline/area_upscale_seedvr2.py --in ~/hd-exp/areas/ar1000/in \
    --out ~/hd-exp/areas/ar1000/out4x --work ~/hd-exp/areas/ar1000/work \
    --area AR1000 --crop 1024 --overlap 128 --seed 959948902156062 --sigma 2.0
# 3. verify and pack for the game
python3 pipeline/pack_areas.py pack --game ~/.local/share/iwd2r/game \
    --maps ~/hd-exp/areas/ar1000/out4x --out ~/hd-exp/areas/ar1000/pack AR1000
# 4. review sheets
python3 pipeline/area_review_sheets.py --in ~/hd-exp/areas/ar1000/in \
    --out4x ~/hd-exp/areas/ar1000/out4x --sheets pack/review/area/ar1000 --area AR1000
```

## Timings (M5 Max, 18 cores, 128 GB, 2026-12-26)

| phase | fresh crops | sum | mean | median | range | wall |
|---|---:|---:|---:|---:|---|---:|
| base `AR1000.png` | 12 | 2273.2 s | 189.4 s | 108.1 s | 95.8–996.0 s (one outlier; other 11: 95.8–187.2 s, mean 116.1 s) | 2293.2 s (PST 3.5 s + PNG save) |
| alt `AR1000-alt.png` | 8 (4 cached) | 870.8 s | 108.9 s | 111.3 s | 89.6–118.6 s | 887.3 s (PST 2.9 s + PNG save) |
| **both (observed)** | **20** | **3144.0 s** | **157.2 s** | **110.2 s** | **89.6–996.0 s** | **3196.2 s = 53 min 16 s** |
| **both (excluding the 996 s outlier)** | 19 | 2147.9 s | **113.0 s** | 109.1 s | 89.6–187.2 s | nominal **~37 min** |

- Warm single-crop calibration before the run: 512² → 2048² 36.5 s, 1024² → 4096² 143.5 s (≈ linear in source pixels, ~7.2–7.3 k px/s); during the run speeds improved to ~9–11 k px/s on most crops (24 fresh slots / 3144 s = **6.7 k source px/s** including the outlier; ~9.3 k px/s without it).
- Server footprint peak: **31 GB** (sampled `phys_footprint`), same as the 1024² benchmark; 128 GB machine had headroom. Disk: 20 raw 4096² PNGs in `work/raw/` (~5 GB), two 12800² RGB PNGs 402 MB, HDT 190 MB.

## Per-area extrapolation

- A 3200×2304 map at this grid is **12 base crops + 8 alt-touching crops = 20 unique crops** (if alt cells are spread like AR1000; fewer alt areas cost less, and base/alt overlap is cached automatically). At the normal ~110 s/crop that is **~37 min wall per area for both PNGs**, plus ~1 min PST/PNG per map (~0.6 min here), and ~400 MB PNG output (~190 MB HDT). The observed 53 min includes one host stall; budget ~45–55 min per similar area for planning.
- Larger maps scale with the number of 1024² crops on the same grid (coverage ≈ 2.8× map area at this map size, because 128 px overlap + even spacing); smaller maps and areas with no alternate tiles do correspondingly fewer crops. Whole 1× area maps in IWD2 range from this size upward; at ~37 min per 7.4 Mpx map, 100 Mpx of area art is ~8 hours of inference on one MPS process.

## Verification numbers

| check | result |
|---|---|
| export | 3200×2304 RGB; AR1000 45 cells with alternate tile; 32 cells differ in pixels from primary; 23,698 unique colours |
| output size / mode | `AR1000.png`: 12800×9216 RGB (192.2 MiB); `AR1000-alt.png`: 12800×9216 RGB (192.5 MiB) |
| `pack_areas.py pack` | **1845 of 1845 tiles**, 199 MB HDT; **differs from the original by 4.57 levels at 1x** (alt map: 4.58) |
| 1x BOX metrics | base MAE 4.569, PSNR 31.23 dB, SSIM 0.8947; alt MAE 4.578, PSNR 31.22 dB, SSIM 0.8944 |
| per-cell 1x MAE | min 0.31 / median 4.10 / p95 8.48 / max 13.82 (levels) |
| alt file | 1755 non-alt cells byte-identical to base (`true`); 45 alt cells present, 32 change pixels at 1x |
| tint / fog | none added: output channel means `[62.63, 67.03, 79.69]` vs source `[62.62, 67.01, 79.68]`; export has neither |
| QA | finite, std 53.49, 1.39 % near-black, 0 % white, ok; no blank/NaN outputs |

`qa_stats` in `pipeline/seedvr2/postproc.py` uses a float32 mean over the whole map and loses precision on a 118 MP array (reported a bogus grey mean); `area_upscale_seedvr2.py` uses a chunked float64 `qa_map` for the report numbers. The saved PNGs themselves are unaffected (channel means above match NumPy float64).

## Review sheets (`pack/review/area/ar1000/`)

| file | size | contents |
|---|---:|---|
| `ar1000_ship_1x2x.png` | 582 KB | ship and docks, box (1728,944)-(1968,1104): old 1x / new 1x / old 2x nearest / new 2x BOX |
| `ar1000_door_alt_1x2x.png` | 892 KB | door cells (7,14)-(8,15), box (832,416)-(1088,576): primary base old/new at 1x+2x plus alt old/new at 2x (door visible in alt) |
| `ar1000_wall_edge_1x2x.png` | 548 KB | front wall / snow line of the upper-left building, box (544,40)-(784,200), 1x+2x |
| `ar1000_seam_1x2x.png` | 391 KB | crop seam: box (1360,560)-(1560,720) crosses crop boundaries x=1451 and y=640, 1x+2x — no join visible |
| `ar1000_ship_4x_detail.png` | 604 KB | ship 4x detail at 100 % (160×112 source px): old nearest x4 vs new x4 |
| `ar1000_full_compare.png` | 1.76 MB | whole map old vs new at 0.25x (no movement, same framing) |

## Files changed

- `pipeline/area_upscale_seedvr2.py`, `pipeline/area_review_sheets.py`
- `pipeline/experiments/area-ar1000.md`, `pipeline/experiments/area-ar1000-metrics.json`
- `pack/review/area/ar1000/*.png` (6 sheets)
- `pipeline/README.md` layout lines
- Products: GitHub release `bartschneider/iwd2r-hd-pack` tag `area-ar1000-hd` (2 PNGs, not in git); local `~/hd-exp/areas/ar1000/`.

## Licence / handling notes

Outputs derive from IWD2 game art (fan-work, non-commercial, player owns the game); game art, raw crops and the 12800² PNGs stay out of git. SeedVR2 weights are not bundled. The upscale is generative: added masonry, plank and snow detail is synthetic, not recovered original art.
