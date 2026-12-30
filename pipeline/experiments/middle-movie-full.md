# MIDDLE movie — full SeedVR2 1080p upscale (issue #38)

**Date:** 2026-12-30 02:14 → 2026-12-30 05:51 · **Machine:** Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3
**Branch / PR:** `movie/middle-full` → https://github.com/thierbig/iwd2r-hd-pack/pull/PRNUMBER
**Issue:** thierbig/iwd2r-hd-pack#38 · **Model:** SeedVR2 7B INT8 (`seedvr2_7b_int8_convrot.safetensors`) + `seedvr2_ema_vae_fp16.safetensors`, ComfyUI 0.49.0 native video path on MPS
**Release (fork):** https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/movie-middle-hd (`middle_1920x1080_seedvr2.mp4`)
**Review sheets:** `pack/review/movie/middle/middle_full_*.png` · **Metrics:** `pipeline/experiments/middle-movie-full-metrics.json`
**Scratch (not committed):** `~/hd-exp/movies/middle/full/`
**Recipe:** same as the END delivery ([end-movie-full.md](end-movie-full.md), PR #62) and the intro ([intro-movie-full.md](intro-movie-full.md), PR #61): 853×480 lossless extraction → 150-frame chunks → edge-replicate 864×496 → SeedVR2 7B INT8 + PST `true_colours` → crossfaded h264 CRF 14.

## Verdict

- **Done — the whole MIDDLE movie is upscaled.** `middle_1920x1080_seedvr2.mp4` is 1920×1080, 2997/100 fps, **1,944 frames**, 64.86 s, h264/yuv420p, one stream (no audio), 168,945,750 B, sha256 `4d230b7c150f6a8d8706c5f30f6c30ffedac6f60e9e1100b65b77de3de22f109` — matches the source frame-for-frame.
- **Edge fix holds across the whole movie.** 11 sampled output frames (35…1882) have right-3-columns / bottom-3-rows luma equal to the source within ~1 level wherever the source is not black (e.g. frame 1512 right 77.0 vs source 77.4; frame 774 right 78.7 vs 78.9). Frame 1882 is black in the source and stays 0.0. Zero edge failures.
- **No visible source damage, seams or frame drift.** SeedVR2 output is **1.50× sharper** than a 1080p lanczos scale of the 853×480 extraction; colour mean shift −0.32/−0.32/−0.35 levels; downscaled fidelity MAE 4.08 / PSNR 33.5 dB / SSIM 0.939. Temporal MAD is 1.079× the old 1080p baseline; none of the 13 chunk seams spikes above 1.5× both local context and the source's own motion (effective max 1.12×, mean 0.87×).
- **Runtime, honestly:** **pure compute 12,709.8 s = 3 h 31 min 50 s** (inference 12,298.3 s = 3 h 24 min 58 s; PST 411.4 s = 6 min 51 s) + **assembly 139.3 s = 2 min 19 s**. **Wall clock from extraction (12-30 02:14) to mp4 (12-30 05:51) was 13,044.7 s = 3 h 37 min 25 s**, one continuous session, no idle gaps.
- **Generative caveat:** as in the intro and end, SeedVR2 invents fine texture (book paper, ink strokes, carpet fibre). Derived game art; review-gated.

## Source, chunks and settings

- **Source:** fixed `MIDDLE.wbm` · sha256 `7b6cdacb14f0bb9108d95938ba3adf44c6ac0c233b7cf830a617f8c2c6354f28` · 78,611,691 B (size + sha verified at run start) — VP8 + Vorbis, 1920×1080, 2997/100 fps, 1,944 frames, 64.887 s.
- **Extraction:** lossless `full_853x480.mkv` (ffv1 yuv444p, 853×480, area scale, 1,944 frames, no audio).
- **Chunks:** **14 × 150 frames**, starts at 0, 138, 276, …, 1794; adjacent overlaps **12 frames** each (156 extra frames, 2,100 processed = 1.080× the movie), linearly crossfaded in assembly. `blended_frames` in the summary is 0 (no fallback blends).
- **Per-chunk recipe:** edge-replicate 853×480 → 864×496, SeedVR2 7B INT8 video (one latent per 150-frame chunk), crop back to 853×480 and rescale to 1920×1080, PST `true_colours`, h264/yuv420p CRF 14.
- **Assembly:** 1,944 frames streamed in order into one h264/yuv420p CRF 14 mp4 (29.97 fps, no audio, `+faststart`), then verified against the source.
- **Framing:** black in 0–31, book pages (spreads, globe, drawn figures) 32–1879, fade to black to black 1880–1943 — same as the source; no trimming, exact 1,944 frames.

## Output and timings

| Item | Value |
|---|---|
| Asset | `middle_1920x1080_seedvr2.mp4` — 168,945,750 B |
| SHA-256 | `4d230b7c150f6a8d8706c5f30f6c30ffedac6f60e9e1100b65b77de3de22f109` |
| Probe | h264, yuv420p, 1920×1080, 2997/100 fps, 1,944 frames, 64.864865 s, 1 stream (no audio), ~20.8 Mb/s |
| Inference (sum of 14 chunks) | 12,298.3 s = 3 h 24 min 58 s |
| PST `true_colours` (sum) | 411.4 s = 6 min 51 s |
| Chunks total | 12,709.8 s = 3 h 31 min 50 s |
| Assembly (crossfade + encode) | 139.3 s = 2 min 19 s |
| Wall (`wall_s_incl_extract_assemble`, 12-30 02:14 → 05:51) | 13,044.7 s = 3 h 37 min 25 s |
| Peak footprint (sampled) | 138.0 GB |
| Effective rate | 6.7 s per output frame all-in (includes overlap frames and extraction/assembly); normal ~150-frame chunk = ~886–930 s (~5.9–6.2 s/frame) |

Chunk outliers (>2,000 s inference): none. All 14 chunks ran steady: 13 at 857–886 s inference, `chunk_000` slightly slower at 1,001.1 s (1,030 s total); the rest of the log is within a few percent of one another. No memory-pressure episodes this run.

## Quality checks (`middle-movie-full-metrics.json`)

- **Probe match:** output vs source — 1,944 frames each, 2997/100 fps, 1920×1080, 0 audio streams.
- **Sampled quality (82 frames, every 25th + extras):**
  - Sharpness (luma high-pass σ=2): old 1080p lanczos 6.114 → SeedVR2 9.157 (**1.498×**).
  - Colour mean RGB Δ: **−0.324, −0.322, −0.347** levels.
  - Fidelity at source resolution (downscale back): MAE 4.078, PSNR 33.49 dB, SSIM 0.9394 (every 4th sampled frame).
- **Temporal wire (320×180 gray, whole movie):** mean consecutive-frame MAD 2.4273 % (old) → 2.6181 % (SeedVR2), ratio **1.079×**.
- **Chunk seams (13):** raw seam/context MAD ratio max **1.189** at seam `5->6` (frames 828–839), mean **0.876**; compared against the larger of local output context and source seam motion, effective ratio max **1.121**, mean **0.866**, zero spikes >1.5×. The three inspected seams (2→3, 6→7, 10→11) show no jump in `middle_full_seams.png`.
- **Edge fix:** all 11 sampled frames pass (`--edge-frames 35,220,404,589,774,958,1143,1327,1512,1697,1882`); last 3 columns and last 3 rows match source luma within ~1 level on every non-black frame (frame 35 is the fade-in, ~12 vs source ~12; frame 1882 is black in both). See `middle_full_edges.png` (frame 1512 bottom-right 1:1 crop).
- **Frames inspected:** `middle_full_overview.png` — 60 (2.00 s, two-page spread with the man and globe sketches), 500 (16.68 s, closer globe/face spread), 1000 (33.37 s, dark-lit globe and white figures), 1500 (50.05 s, white figures page); old vs new side by side. No drift in letterforms, face profile or book layout; ink strokes, paper and carpet texture clearly crisper.

## Scripts / reproduce

- `pipeline/movie_upscale_seedvr2.py` — edge-pad/crop support (`--edge-pad-to 864x496`, `--cleanup-intermediate`), duration-free APNG writer.
- `pipeline/movie_full_seedvr2.py` — extract → chunk plan → per-chunk SeedVR2 (resumable) → crossfade assembly → verify; writes manifest + summary JSON.
- `pipeline/movie_review_full_seedvr2.py` — probe/temporal/seam/quality/edge checks + review sheets (unchanged from main; generalized in PR #62: `--prefix/--label` for sheet names/title, explicit `--overview-frames/--edge-frames/--edge-sheet-frames/--seam-k`, seam spike check compares against source motion as well as local context).

```sh
cd ~/source/iwd2r-hd-pack-worktrees/s72a && \
  env -u PYTHONPATH ~/hd-exp/seedvr2/venv/bin/python pipeline/movie_full_seedvr2.py \
    ~/hd-exp/movies/middle/fixed/MIDDLE.wbm \
    ~/hd-exp/movies/middle/full/middle_1920x1080_seedvr2.mp4 \
    --scratch ~/hd-exp/movies/middle/full \
    --expected-sha256 7b6cdacb14f0bb9108d95938ba3adf44c6ac0c233b7cf830a617f8c2c6354f28 \
    --expected-size 78611691 --expected-frames 1944

env -u PYTHONPATH ~/hd-exp/seedvr2/venv/bin/python pipeline/movie_review_full_seedvr2.py \
  --source ~/hd-exp/movies/middle/fixed/MIDDLE.wbm \
  --full-clip ~/hd-exp/movies/middle/full/clips/full_853x480.mkv \
  --out ~/hd-exp/movies/middle/full/middle_1920x1080_seedvr2.mp4 \
  --scratch ~/hd-exp/movies/middle/full \
  --review-dir pack/review/movie/middle \
  --metrics-out pipeline/experiments/middle-movie-full-metrics.json \
  --prefix middle --label MIDDLE \
  --overview-frames 60,500,1000,1500 \
  --edge-frames 35,220,404,589,774,958,1143,1327,1512,1697,1882 \
  --edge-sheet-frames 1512 --seam-k 2,6,10
```

## Handling

The mp4 lives on the fork release (`movie-middle-hd`) and under `~/hd-exp/movies/middle/full/`; git carries only the small review stills, metrics and code. Derived from Icewind Dale II game art (fan-work, non-commercial). SeedVR2 weights are Apache-2.0 per Comfy docs and are not bundled.
