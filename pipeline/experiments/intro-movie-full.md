# Intro movie — full SeedVR2 1080p upscale (issue #38)

**Date:** 2026-12-27 17:04 → 2026-12-28 21:39 · **Machine:** Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3
**Branch / PR:** `movie/intro-full` → https://github.com/thierbig/iwd2r-hd-pack/pull/61
**Issue:** thierbig/iwd2r-hd-pack#38 · **Model:** SeedVR2 7B INT8 (`seedvr2_7b_int8_convrot.safetensors`) + `seedvr2_ema_vae_fp16.safetensors`, ComfyUI 0.49.0 native video path on MPS
**Release (fork):** https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/movie-intro-hd (`intro_1920x1080_seedvr2.mp4`)
**Review sheets:** `pack/review/movie/intro/intro_full_*.png` · **Metrics:** `pipeline/experiments/intro-movie-full-metrics.json`
**Scratch (not committed):** `~/hd-exp/movies/intro/full/`
**Builds on:** [intro-movie-seedvr2.md](intro-movie-seedvr2.md) — the 10 s sample (issue #42/#47) and the fixed-`IWINTRO.wbm` follow-up.

## Verdict

- **Done — the whole intro movie is upscaled.** `intro_1920x1080_seedvr2.mp4` is 1920×1080, 2997/100 fps, **5,579 frames**, 186.15 s, h264/yuv420p, one stream (no audio), 528,809,421 B — matches the source frame-for-frame.
- **Edge fix holds across the whole movie.** Sampled output frames (11 spread across the film) have right-3-columns / bottom-3-rows luma equal to the source within ~1 level (e.g. frame 429 right 56.5–56.6 vs source 56.8–56.9; frame 4600 right 101.6–101.9 vs 102.1–102.2). Zero edge failures. Before the fix the last columns/rows were 7–28 vs 59–77 in the source (sample a1 finding).
- **No visible source damage, seams or frame drift.** SeedVR2 output is ~1.75× sharper than a 1080p lanczos scale of the 853×480 extraction; colour mean shift is −0.31/−0.30/−0.33 levels; downscaled fidelity MAE 5.66 / PSNR 30.1 dB / SSIM 0.912. Temporal MAD is 1.11× the old 1080p baseline; the 38 chunk seams never spike above 1.36× their local context (mean 0.92×).
- **Runtime, honestly:** **pure compute 77,215.1 s = 21 h 27 min** (inference 74,432.4 s = 20 h 40 min; PST 2,782.7 s = 46 min) + **assembly 370.2 s** (6 min 10 s). **Wall clock from extraction (12-27 17:04) to mp4 (12-28 21:39) was ~28 h 35 min**, because the run sat idle between worker restarts and hit several slow chunks (0-based `chunk_026` and `chunk_027` took 7148 s and 6786 s vs ~1050 s normal). The summary's `wall_s_incl_extract_assemble` = 8919.4 s covers only the final resume session (chunks 33–38 + assembly), not the full run.
- **Generative caveat:** as in the sample, SeedVR2 invents fine texture (roof tiles, grass, rock, ink strokes). Derived game art; review-gated.

## Source, chunks and settings

- **Source:** fixed `IWINTRO.wbm` · sha256 `7f6890267db758b3a602aef967f9dcaac5b30da5d4e98d56d728583591c64ad6` · 241,447,128 B (size + sha verified at run start) — VP8 + Vorbis, 1920×1080, 29.97 fps, 186.195 s.
- **Extraction:** lossless `full_853x480.mkv` (ffv1 yuv444p, 853×480, area scale, 5,579 frames, no audio).
- **Chunks:** **39 × 150 frames**, evenly spaced starts; adjacent overlaps 7–8 frames (271 extra frames, 5,850 processed ≈ 1.049× the movie), linearly crossfaded in assembly.
- **Per-chunk recipe:** edge-replicate 853×480 → 864×496, SeedVR2 7B INT8 video (one latent per 150-frame chunk), crop back to 853×480 and rescale to 1920×1080, PST `true_colours`, h264/yuv420p CRF 14.
- **Assembly:** 5,579 frames streamed in order into one h264/yuv420p CRF 14 mp4 (29.97 fps, no audio, `+faststart`), then verified against the source.
- **Drivers:** chunks 0–32 (33 chunks) ran under the w65a driver (12-27 17:04 → 12-28 14:12); chunks 33–38 ran under the direct driver after worker restarts (12-28 19:13 → 21:38).

## Output and timings

| Item | Value |
|---|---|
| Asset | `intro_1920x1080_seedvr2.mp4` — 528,809,421 B |
| SHA-256 | `e7c0debd861b32db6f0c8f7402bdc4c2bc0b40163a33090292e4c6f2df38d688` |
| Probe | h264, yuv420p, 1920×1080, 2997/100 fps, 5,579 frames, 186.152819 s, 1 stream (no audio) |
| Inference (sum of 39 chunks) | 74,432.4 s = 20 h 40 min 32 s |
| PST `true_colours` (sum) | 2,782.7 s = 46 min 23 s |
| Chunks total | 77,215.1 s = 21 h 26 min 55 s |
| Assembly (crossfade + encode) | 370.2 s = 6 min 10 s |
| Final resume session wall (`wall_s_incl_extract_assemble`) | 8,919.4 s = 2 h 28 min 39 s (chunks 33–38 + assembly only) |
| Calendar wall, extraction → mp4 | ~28 h 35 min (includes idle gaps and restarts) |
| Peak footprint (sampled) | 138.0 GB |
| Effective rate | 13.8 s per output frame all-in (includes overlap frames); normal ~150-frame chunk = ~1,050–1,100 s (~7.2 s/frame) |

Chunk outliers (>2,000 s inference, 0-based `chunk_XXX`): 001 (3260 s), 003 (3126 s), 006 (3559 s), 015 (3057 s), 020 (2152 s), 026 (7148 s), 027 (6786 s), 029 (2580 s), 030 (2356 s), 031 (3102 s), 032 (4781 s), 033 (2050 s). Most are memory-pressure/swap episodes on the 128 GB Mac, same as the sample's `a1` outlier; the rest ran a steady ~1,050–1,100 s.

## Quality checks (`intro-movie-full-metrics.json`)

- **Probe match:** output vs source — 5,579 frames each, 2997/100 fps, 1920×1080, 0 audio streams.
- **Sampled quality (231 frames, every 25th + edge frames):**
  - Sharpness (luma high-pass σ=2): old 1080p lanczos 6.392 → SeedVR2 11.172 (**1.748×**).
  - Colour mean RGB Δ: **−0.307, −0.295, −0.334** levels.
  - Fidelity at source resolution (downscale back): MAE 5.655, PSNR 30.1 dB, SSIM 0.9118 (every 4th sampled frame).
- **Temporal wire (320×180 gray, whole movie):** mean consecutive-frame MAD 2.4771 % (old) → 2.7438 % (SeedVR2), ratio **1.108×**.
- **Chunk seams (38):** seam MAD / local context ratio max **1.362**, mean **0.921**, none above 1.5×. The three inspected seams (4→5, 14→15, 26→27) show no jump in `intro_full_seams.png`.
- **Edge fix:** all 11 sampled frames pass; last 3 columns and last 3 rows match source luma within ~1 level wherever the source is non-black (`min_out_*_luma` 0.0 occurs on frame 60, which is black in the source too). See `intro_full_edges.png`.
- **Frames inspected:** `intro_full_overview.png` — 90 (title card), 429 (building/garden, 14.3 s), 2210 (book drawings, 73.7 s), 5400 (book drawings, 180.2 s); old vs new side by side. No drift in letterforms, face profile or book layout; roof/grass/ink detail clearly crisper.

## Comparison with the 10 s sample (fixed `a1`)

| Metric | fixed `a1` sample (150 f) | full movie (5,579 f) |
|---|---|---|
| Inference | 1,232.0 s (8.2 s/f) | 74,432.4 s (13.3 s/f; 20 h 40 min) |
| PST | 53.1 s | 2,782.7 s (46 min) |
| Sharpness | 3.82 → 6.99 (**1.83×**) | 6.392 → 11.172 (**1.75×**) |
| Colour Δ RGB | −0.33, −0.33, −0.30 | −0.31, −0.30, −0.33 |
| Fidelity MAE / PSNR / SSIM | 3.69 / 31.8 dB / 0.923 | 5.655 / 30.1 dB / 0.912 |
| Temporal MAD ratio | 1.29× | 1.108× |

The full-movie numbers are in line with the fixed-`a1` sample: same colour fidelity, slightly lower aggregate sharpness gain (the full movie averages over black/title/dim and static shots), and lower temporal ratio (the 320×180 wire includes many low-motion stretches). The sample's 22–24 h pure-compute estimate for 10,880 frames matches the 21 h 27 min actually spent on the intro's 5,579 frames. Chunking (150-frame chunks with 7–8 frame crossfades) replaces the sample's single 150-frame run and adds negligible cost (~5 % overlap frames).

## Scripts / reproduce

- `pipeline/movie_upscale_seedvr2.py` — edge-pad/crop support (`--edge-pad-to 864x496`, `--cleanup-intermediate`), duration-free APNG writer (Pillow ≥13 duplicate-frame fix).
- `pipeline/movie_full_seedvr2.py` — extract → chunk plan → per-chunk SeedVR2 (resumable) → crossfade assembly → verify; writes manifest + summary JSON.
- `pipeline/movie_review_full_seedvr2.py` — probe/temporal/seam/quality/edge checks + review sheets.

```sh
~/hd-exp/seedvr2/venv/bin/python pipeline/movie_full_seedvr2.py \
  ~/hd-exp/movies/intro/fixed/IWINTRO.wbm \
  ~/hd-exp/movies/intro/full/intro_1920x1080_seedvr2.mp4 \
  --scratch ~/hd-exp/movies/intro/full \
  --expected-sha256 7f6890267db758b3a602aef967f9dcaac5b30da5d4e98d56d728583591c64ad6 \
  --expected-size 241447128 --expected-frames 5579
~/hd-exp/seedvr2/venv/bin/python pipeline/movie_review_full_seedvr2.py \
  --source ~/hd-exp/movies/intro/fixed/IWINTRO.wbm \
  --full-clip ~/hd-exp/movies/intro/full/clips/full_853x480.mkv \
  --out ~/hd-exp/movies/intro/full/intro_1920x1080_seedvr2.mp4 \
  --scratch ~/hd-exp/movies/intro/full \
  --review-dir pack/review/movie/intro \
  --metrics-out pipeline/experiments/intro-movie-full-metrics.json
```

## Handling

The mp4 lives on the fork release (`movie-intro-hd`) and under `~/hd-exp/movies/intro/full/`; git carries only the small review stills, metrics and code. Derived from Icewind Dale II game art (fan-work, non-commercial). SeedVR2 weights are Apache-2.0 per Comfy docs and are not bundled.
