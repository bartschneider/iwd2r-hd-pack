# END movie — full SeedVR2 1080p upscale (issue #38)

**Date:** 2026-12-29 18:16 → 2026-12-30 02:13 · **Machine:** Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3
**Branch / PR:** `movie/end-full` → https://github.com/thierbig/iwd2r-hd-pack/pull/PRNUMBER
**Issue:** thierbig/iwd2r-hd-pack#38 · **Model:** SeedVR2 7B INT8 (`seedvr2_7b_int8_convrot.safetensors`) + `seedvr2_ema_vae_fp16.safetensors`, ComfyUI 0.49.0 native video path on MPS
**Release (fork):** https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/movie-end-hd (`iend_1920x1080_seedvr2.mp4`)
**Review sheets:** `pack/review/movie/end/end_full_*.png` · **Metrics:** `pipeline/experiments/end-movie-full-metrics.json`
**Scratch (not committed):** `~/hd-exp/movies/end/full/`
**Recipe:** same as the intro delivery ([intro-movie-full.md](intro-movie-full.md), PR #61): 853×480 lossless extraction → 150-frame chunks → edge-replicate 864×496 → SeedVR2 7B INT8 + PST `true_colours` → crossfaded h264 CRF 14.

## Verdict

- **Done — the whole END movie is upscaled.** `iend_1920x1080_seedvr2.mp4` is 1920×1080, 2997/100 fps, **3,357 frames**, 112.01 s, h264/yuv420p, one stream (no audio), 310,149,359 B, sha256 `6e4ef90519745c2b071274afb967dca27139fdc02f9e6a6766d2dfde645302b6` — matches the source frame-for-frame.
- **Edge fix holds across the whole movie.** 11 sampled output frames (90…3100) have right-3-columns / bottom-3-rows luma equal to the source within ~1 level (min output right 79.1 / bottom 82.4 vs source 79.6 / 81.9). Zero edge failures.
- **No visible source damage, seams or frame drift.** SeedVR2 output is **1.86× sharper** than a 1080p lanczos scale of the 853×480 extraction; colour mean shift −0.32/−0.32/−0.34 levels; downscaled fidelity MAE 4.81 / PSNR 32.6 dB / SSIM 0.913. Temporal MAD is 1.125× the old 1080p baseline; none of the 23 chunk seams spikes above 1.5× both local context and the source's own motion (effective max 1.12×, mean 0.81×).
- **Runtime, honestly:** **pure compute 27,999.7 s = 7 h 46 min 40 s** (inference 27,290.4 s = 7 h 34 min 50 s; PST 709.3 s = 11 min 49 s) + **assembly 229.0 s = 3 min 49 s**. **Wall clock from extraction (12-29 18:16) to mp4 (12-30 02:13) was 28,622.1 s = 7 h 57 min 2 s**, one continuous session (started manually ahead of the cron), no idle gaps.
- **Generative caveat:** as in the intro, SeedVR2 invents fine texture (book paper, ink strokes, carpet fibre). Derived game art; review-gated.

## Source, chunks and settings

- **Source:** fixed `IWEND.wbm` · sha256 `f823bdf09a99c032bb6c9e7d6f1eb51109fcfebda6c7f9a76dce2579b62a9d5c` · 120,467,041 B (size + sha verified at run start) — VP8 + Vorbis, 1920×1080, 2997/100 fps, 3,357 frames, 112.042 s.
- **Extraction:** lossless `full_853x480.mkv` (ffv1 yuv444p, 853×480, area scale, 3,357 frames, no audio).
- **Chunks:** **24 × 150 frames**, starts at 0, 139, 279, …, 3207; adjacent overlaps **10–11 frames** (243 extra frames, 3,600 processed = 1.072× the movie), linearly crossfaded in assembly. `blended_frames` in the summary is 0 (no fallback blends).
- **Per-chunk recipe:** edge-replicate 853×480 → 864×496, SeedVR2 7B INT8 video (one latent per 150-frame chunk), crop back to 853×480 and rescale to 1920×1080, PST `true_colours`, h264/yuv420p CRF 14.
- **Assembly:** 3,357 frames streamed in order into one h264/yuv420p CRF 14 mp4 (29.97 fps, no audio, `+faststart`), then verified against the source.
- **Framing:** black in 0–~29, book pages ~30–3210, fade to black at 3209–3211, black after — same as the source; no trimming, exact 3,357 frames.

## Output and timings

| Item | Value |
|---|---|
| Asset | `iend_1920x1080_seedvr2.mp4` — 310,149,359 B |
| SHA-256 | `6e4ef90519745c2b071274afb967dca27139fdc02f9e6a6766d2dfde645302b6` |
| Probe | h264, yuv420p, 1920×1080, 2997/100 fps, 3,357 frames, 112.012012 s, 1 stream (no audio), ~22.2 Mb/s |
| Inference (sum of 24 chunks) | 27,290.4 s = 7 h 34 min 50 s |
| PST `true_colours` (sum) | 709.3 s = 11 min 49 s |
| Chunks total | 27,999.7 s = 7 h 46 min 40 s |
| Assembly (crossfade + encode) | 229.0 s = 3 min 49 s |
| Wall (`wall_s_incl_extract_assemble`, 12-29 18:16 → 12-30 02:13) | 28,622.1 s = 7 h 57 min 2 s |
| Peak footprint (sampled) | 138.0 GB |
| Effective rate | 8.5 s per output frame all-in (includes overlap frames and extraction/assembly); normal ~150-frame chunk = ~850–920 s (~6 s/frame), except the 4 outliers below |

Chunk outliers (>2,000 s inference, 0-based `chunk_XXX`): 000 (2,524 s), 003 (2,575 s), 004 (2,264 s), 018 (2,093 s) — memory-pressure episodes on the 128 GB Mac, same as the intro's outliers and the sample's `a1`; the other 20 chunks ran a steady ~842–1,054 s (mostly ~880–900 s).

## Quality checks (`end-movie-full-metrics.json`)

- **Probe match:** output vs source — 3,357 frames each, 2997/100 fps, 1920×1080, 0 audio streams.
- **Sampled quality (141 frames, every 25th + extras):**
  - Sharpness (luma high-pass σ=2): old 1080p lanczos 4.724 → SeedVR2 8.788 (**1.860×**).
  - Colour mean RGB Δ: **−0.319, −0.321, −0.337** levels.
  - Fidelity at source resolution (downscale back): MAE 4.807, PSNR 32.61 dB, SSIM 0.9133 (every 4th sampled frame).
- **Temporal wire (320×180 gray, whole movie):** mean consecutive-frame MAD 2.3410 % (old) → 2.6345 % (SeedVR2), ratio **1.125×**.
- **Chunk seams (23):** raw seam/context MAD ratio max **1.505** at seam `22->23` (frames 3207–3217), which is the source's own fade-to-black cut (source MAD 1.5455 % at 3210→3211 vs output 1.5039 %, near-black scene, so the local context is ~0.20 % and the raw ratio is inflated). Compared against the larger of local output context and source seam motion, the effective ratio max is **1.120**, mean **0.810**, zero spikes >1.5×. The three inspected seams (3→4, 11→12, 19→20) show no jump in `end_full_seams.png`.
- **Edge fix:** all 11 sampled frames pass (`--edge-frames 90,391,692,993,1294,1595,1896,2197,2498,2799,3100`); last 3 columns and last 3 rows match source luma within ~1 level (`min_out_right_3cols_luma` 79.1, `min_out_bottom_3rows_luma` 82.4 vs source 79.6 / 81.9). See `end_full_edges.png` (frame 2799 bottom-right 1:1 crop).
- **Frames inspected:** `end_full_overview.png` — 90 (3.00 s, book pages), 1120 (37.37 s), 2240 (74.74 s), 3000 (100.10 s); old vs new side by side. No drift in pen strokes, book layout or sketches; paper, ink and carpet texture clearly crisper.

## Scripts / reproduce

- `pipeline/movie_upscale_seedvr2.py` — edge-pad/crop support (`--edge-pad-to 864x496`, `--cleanup-intermediate`), duration-free APNG writer.
- `pipeline/movie_full_seedvr2.py` — extract → chunk plan → per-chunk SeedVR2 (resumable) → crossfade assembly → verify; writes manifest + summary JSON.
- `pipeline/movie_review_full_seedvr2.py` — probe/temporal/seam/quality/edge checks + review sheets (generalized this PR: `--prefix/--label` for sheet names/title, explicit `--overview-frames/--edge-frames/--edge-sheet-frames/--seam-k`, seam spike check compares against source motion as well as local context).

```sh
cd ~/source/iwd2r-hd-pack-worktrees/s71a && \
  env -u PYTHONPATH ~/hd-exp/seedvr2/venv/bin/python pipeline/movie_full_seedvr2.py \
    ~/hd-exp/movies/end/fixed/IWEND.wbm \
    ~/hd-exp/movies/end/full/iend_1920x1080_seedvr2.mp4 \
    --scratch ~/hd-exp/movies/end/full \
    --expected-sha256 f823bdf09a99c032bb6c9e7d6f1eb51109fcfebda6c7f9a76dce2579b62a9d5c \
    --expected-size 120467041 --expected-frames 3357

env -u PYTHONPATH ~/hd-exp/seedvr2/venv/bin/python pipeline/movie_review_full_seedvr2.py \
  --source ~/hd-exp/movies/end/fixed/IWEND.wbm \
  --full-clip ~/hd-exp/movies/end/full/clips/full_853x480.mkv \
  --out ~/hd-exp/movies/end/full/iend_1920x1080_seedvr2.mp4 \
  --scratch ~/hd-exp/movies/end/full \
  --review-dir pack/review/movie/end \
  --metrics-out pipeline/experiments/end-movie-full-metrics.json \
  --prefix end --label END \
  --overview-frames 90,1120,2240,3000 \
  --edge-frames 90,391,692,993,1294,1595,1896,2197,2498,2799,3100 \
  --edge-sheet-frames 2799 --seam-k 3,11,19
```

## Handling

The mp4 lives on the fork release (`movie-end-hd`) and under `~/hd-exp/movies/end/full/`; git carries only the small review stills, metrics and code. Derived from Icewind Dale II game art (fan-work, non-commercial). SeedVR2 weights are Apache-2.0 per Comfy docs and are not bundled.
