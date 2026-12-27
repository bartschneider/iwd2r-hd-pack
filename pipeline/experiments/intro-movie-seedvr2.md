# Intro movie — SeedVR2 10-second sample (issue #38, 4 clips, two sources)

**Date:** 2026-12-26 · **Machine:** Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3 (26C62)
**Branch / PR:** `movie/intro-seedvr2-sample` → thierbig/iwd2r-hd-pack main
**Issue:** thierbig/iwd2r-hd-pack#38 · **Model:** SeedVR2 7B INT8 (`seedvr2_7b_int8_convrot.safetensors`) + `seedvr2_ema_vae_fp16.safetensors`, ComfyUI 0.49.0 native video path on MPS
**Clips (release on the fork):** https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/intro-seedvr2-sample
**Review sheets (repo):** `pack/review/movie/intro/` · **Metrics (repo copy):** `pipeline/experiments/intro-movie-seedvr2-metrics.json`
**Scratch (not committed):** `~/hd-exp/movies/intro/{src,clips,out,review}`
**Follow-up (2026-12-27):** `a1` was redone from smeagolheart's fixed `IWINTRO.wbm` — see "Follow-up: a1 redone from the fixed IWINTRO.wbm" at the end; the `a1` asset/metrics above are from the first (damaged-source) download and are superseded by the fixed run.

## Verdict

- **Yes — the SeedVR2 7B video path is clearly sharper on all four clips, colours are unchanged, and source A is the one to use.** Roof tiles, leaves, grass, rocks and ink pen strokes are visibly crisper at 1080 lines; handwriting, the book drawings and the face keep their original shapes and placement. Per-channel mean colour shift is −0.23 to −0.40 levels (8-bit) after PST `true_colours`.
- **Source A (`IWINTRO.wbm`, fixed 720p WebM) is the recommendation for the full three movies.** It carries the filled-in widescreen sides, scales cleanly to 1920×1080 (16:9) and is directly usable in the pack. Source B (`Intro.mve`, 640×480 4:3) also improves (1.28–1.32× sharpness) but starts from fewer pixels; output was kept 4:3 at **1440×1080**, not letterboxed into 1920×1080.
- **Temporal check:** the whole 150-frame clip went through the SeedVR2 video latent (not per-frame stills). Consecutive-frame luma MAD is 1.15–1.25× the source's, which is mostly the added fine texture; on source-static pixels the new frames move 0.83–1.18 % of full scale vs 0.16–0.30 % for the old source (low-level shimmer in flat areas, highest on B1 at 1.18 %). Visually the consecutive-frame sheet (A2 frames 73–77) is steady; no face/handwriting drift was seen. Worth a motion review on a big screen before committing all three movies.
- **Runtime:** **4 clips, 600 frames total = 8739 s = 2 h 25 min 39 s** (video inference 8571 s = 2 h 22 min 51 s; PST 168 s; mp4 encode excluded). Normal clips ran 14–20 min each (`b2` 865 s, `b1` 1147 s, `a2` 1180 s); `a1` was a 92-minute outlier (5509 s) with the same settings — treat ~20–25 h for all 10,880 frames at the normal rate, and expect memory pressure/swap outliers on this Mac.
- **Generative caveat:** SeedVR2 reconstructs/invents texture (tile crevices, leaf detail, pen-line crispness). This is derived game art; keep it review-gated, not claimed as recovered original detail.

## Sources and clips

| Source | File / SHA-256 | Probe | 5 s clips |
|---|---|---|---|
| **A** — smeagolheart fixed 720p WebM (MediaFire, issue #3 link) | `~/hd-exp/movies/intro/src/IWINTRO.wbm` · `c4810374c2934bdc5b77ef2215df91284ab7708b3c475f501e829a3cba9afa64` · 177,464,695 B | VP8 + Vorbis, 1280×720, 29.97 fps, 186.195 s, **5,579 frames** (matches issue #3) | `a1`: 0:10–0:15 (3D building + garden), `a2`: 1:12–1:17 (ink drawings in the book), both scaled to 853×480 area |
| **B** — game intro movie | `~/.local/share/iwd2r/game/CD2/Data/Intro.mve` · `c6be67d3d37cdc50a57f9154464a2c177664b91736ce8ff5cbbe2bb1d114b77f` · 44,617,664 B | Bink video, 640×480, 29.97 fps, 186.15 s | `b1`, `b2` same times, native 640×480 |

All four extracted clips are `ffv1`, 150 frames, 29.97 fps, no audio, exactly 5.005 s (the commands from #38).

## Recipe

Native ComfyUI video path (no custom nodes; `comfy_extras/nodes_seedvr.py`), all frames of a clip in one lossless APNG `LoadImage` call:

`LoadImage(APNG 150 frames) → ResizeImageMaskNode(lanczos, scale width 1920/1440) → SeedVR2Preprocess (pads 150 → 153) → VAEEncodeTiled(tile 512, overlap 128, temporal 64/8) → SeedVR2TemporalChunk(manual 81 frames, overlap 2 latent) ↔ SeedVR2TemporalMerge → SeedVR2Conditioning → KSampler(euler, simple, 1 step, cfg 1.0, denoise 1.0, seed 959948902156062) → VAEDecodeTiled(512/128, 64/8) → SeedVR2PostProcessing(none) → SaveImage`

- The latent is one 5-D SeedVR2 video latent per clip; `SeedVR2TemporalChunk`/`Merge` only splits it into two overlapping temporal chunks (crossfaded) for MPS memory, not per-frame sampling.
- Input resize: A 853×480 → 1920×1080 (scale width 1920; height auto 1080); B 640×480 → **1440×1080 (4:3)** via scale width 1440. `scale_method=lanczos`.
- Colour: ComfyUI post-processing `none`, then **PST `true_colours`** (Gaussian σ = 2.0 source px low-frequency difference added back) per output frame against the source clip frame; `true_colours` from `pipeline/seedvr2/postproc.py` generalised to the non-integer 2.25× resize via BOX downscale.
- Deliverable encode: h264/yuv420p, CRF 14, preset slow, 29.97 fps, 150 frames, no audio, `+faststart`.

## Outputs and timings

Release assets: https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/intro-seedvr2-sample (also `~/hd-exp/movies/intro/out/`). All four verify as 150 frames, 29.97 fps, 5.005 s, no audio stream.

| Clip | Source → output | Frames | Inference | PST | Total | Peak footprint | MP4 bytes / SHA-256 |
|---|---|---:|---:|---:|---:|---:|---|
| `a1` (building/garden) | A 853×480 → **1920×1080** | 150 | 5508.6 s | 38.5 s | 5547.0 s | 138 GB* | 17,269,411 · `c2611f72488297e51077d8baeb102a074ccfd6b226e84cee4a050422af6a1810` |
| `a2` (ink drawings) | A 853×480 → **1920×1080** | 150 | 1148.8 s | 31.3 s | 1180.1 s | 138 GB* | 15,538,190 · `40fdd3f64fa41b5528d9a48eb65093a80325c33cb91c8d1b96c08fde5de8abb2` |
| `b1` (building/garden) | B 640×480 → **1440×1080** | 150 | 1072.5 s | 74.1 s | 1146.6 s | 80 GB | 18,903,950 · `9c311375f08478d41314460df08e87ddd6eeac4e086756773acf23b89fac9cff` |
| `b2` (ink drawings) | B 640×480 → **1440×1080** | 150 | 841.3 s | 24.0 s | 865.4 s | 138 GB* | 16,725,473 · `b439f09b5268c49035f65c00401e2533247d155f340d437fb2a804ae33801f61` |
| **Total** | | **600** | **8571.2 s** | **167.9 s** | **8739.1 s (2 h 25 min 39 s)** | | |

\*Sampled `footprint` peak of the ComfyUI process; MPS unified-memory accounting is noisy and the `a1` run clearly thrashed (5509 s vs 1149 s for the identical-size `a2`; likely swap after the long session). Do not treat 138 GB as a required allocation.

**Full-movie estimate:** 10,880 frames = 72.5 × 150-frame clips. At the normal observed rate (7.18 s/frame including PST, excluding the `a1` outlier) → **~21.7 h** on this Mac (about 24 h if all at 1920×1080 using `a2`'s 7.9 s/frame). Including the outlier average, ~44 h. The issue's "about 6 minutes" is the footage length; this is the measured upscale cost.

## Look metrics

Old baseline = source clip scaled to the output size with lanczos (what 1080-line playback gets from the current source). New = SeedVR2 PST output. Sharpness = std of luma minus Gaussian σ=2 high-pass (1080p frame). Temporal = mean absolute consecutive-frame luma difference, % of 8-bit. Static flicker = same on pixels where the old 1080p consecutive frames differ by ≤2 levels (0.27–0.38 % of pixels). Fidelity = new downscaled back to source resolution vs source frame.

| Clip | Sharpness old → new (ratio) | Colour mean ΔRGB | Fidelity at src res MAE / PSNR / SSIM | Temporal MAD% old → new (ratio) | Static-pixel flicker% old → new |
|---|---|---:|---|---:|---:|
| `a1` | 4.41 → 6.49 (**1.47×**) | −0.34, −0.35, −0.34 | 3.90 / 31.8 dB / 0.915 | 3.42 → 4.14 (**1.21×**) | 0.30 → 0.83 |
| `a2` | 7.02 → 11.33 (**1.61×**) | −0.35, −0.32, −0.38 | 6.05 / 28.5 dB / 0.912 | 5.06 → 6.32 (**1.25×**) | 0.28 → 0.87 |
| `b1` | 5.29 → 6.99 (**1.32×**) | −0.34, −0.34, −0.36 | 5.72 / 28.8 dB / 0.836 | 3.51 → 4.28 (**1.22×**) | 0.19 → 1.18 |
| `b2` | 8.14 → 10.41 (**1.28×**) | −0.23, −0.31, −0.40 | 7.00 / 27.2 dB / 0.872 | 5.23 → 6.00 (**1.15×**) | 0.16 → 0.86 |

Per-pair temporal series are in `metrics.json` / `pipeline/experiments/intro-movie-seedvr2-metrics.json`. Interpretation: sharpening and colour are unambiguous wins; temporal delta is up ~15–25 % because fine texture moves more between frames, and on the small static-source subset there is low-level shimmer (~0.8–1.2 % of range; B1 is the highest). No catastrophic flicker or frame-to-frame jump is visible on the consecutive-frame sheet; a full-movie motion check on a display is still the right gate.

## Visual review

Committed (review-only derived art):

- `pack/review/movie/intro/intro_overview.png` — all four clips, frame 75, old vs new side by side.
- `pack/review/movie/intro/intro_a1_compare.png`, `intro_a2_compare.png`, `intro_b1_compare.png`, `intro_b2_compare.png` — full frame 75 plus two 1:1 600×420 crops (roof tiles/leaves/pond; handwriting/face/pen lines).
- `pack/review/movie/intro/intro_a2_consecutive_73-77.png` — A2 frames 73–77 handwriting crop, old top row vs new bottom row (temporal steadiness check).

What the sheets show: roof tiles and grass get crisp, readable texture; the ink linework and handwriting become clean pen strokes with the same letterforms; the face profile and drawing layout stay put; sky/paper/stone colours match the old frame (mean shift <0.4 level). Invented detail (extra tile cracks, sharper grass blades) is visible at 1:1.

## Recommendation for the three movies

Use **source A** (`IWINTRO.wbm` / `MIDDLE.wbm` / `IWEND.wbm`, 720p 29.97) scaled to 1920×1080 through this SeedVR2 7B video path with PST `true_colours`. Budget ~22–24 h for the 10,880 frames on this M5 Max at the normal clip rate, and run the clips with checkpointing/resume (the sample script already skips completed clips). Source B is not needed for the pack unless a 4:3 fallback is wanted; its 640×480 source is measurably softer in the result.

## Scripts / reproduce

- `pipeline/movie_upscale_seedvr2.py` — clip → APNG → native SeedVR2 video workflow → raw PNG frames → PST frames → mp4; writes `run.json`; `--chunk-frames 81 --chunk-overlap 2`.
- `pipeline/movie_review_seedvr2.py` — metrics + old-vs-new review sheets.

```sh
~/hd-exp/seedvr2/venv/bin/python pipeline/movie_upscale_seedvr2.py \
  ~/hd-exp/movies/intro/clips/a1.mkv ~/hd-exp/movies/intro/out/a1 \
  --width 1920 --chunk-frames 81 --chunk-overlap 2 \
  --mp4 ~/hd-exp/movies/intro/out/a1_1920x1080_seedvr2.mp4
~/hd-exp/seedvr2/venv/bin/python pipeline/movie_review_seedvr2.py --clips a1,a2,b1,b2
```

## Follow-up: a1 redone from the fixed IWINTRO.wbm (2026-12-27, issue #38)

thierbig's #38 comment: the 720p `IWINTRO.wbm` used above (177,464,695 B, `c4810374…`) was the first version — in the villa shot its right side is damaged (the big boulder is cut off, with a ragged black hole above it) and the upscale sharpens that too. smeagolheart fixed it on 2026-12-25 (MediaFire folder `0v9papy123dc5/iwd2`, `IWINTRO.wbm`, 241,447,128 B). Redone: only `a1` (0:10–0:15), same recipe, same settings, same command.

- **Source used:** fixed `IWINTRO.wbm` · `7f6890267db758b3a602aef967f9dcaac5b30da5d4e98d56d728583591c64ad6` · 241,447,128 B (size + sha256 verified) — VP8 + Vorbis, 1920×1080, 29.97 fps, 186.195 s. Scratch: `~/hd-exp/movies/intro/fixed/`.
- **Clip:** `ffmpeg -ss 10 -t 5 -i IWINTRO.wbm -vf scale=853:480:flags=area -c:v ffv1 -an a1.mkv` → ffv1, 853×480, 150 frames, 29.97 fps, 5.005 s, 25,196,043 B.
- **Run:** SeedVR2 7B INT8 video, width 1920, `--chunk-frames 81 --chunk-overlap 2`, PST `true_colours`, h264/yuv420p CRF 14. **Inference 1232.0 s (20.5 min), PST 53.1 s, total 1285.1 s (21.4 min)**; peak footprint 138 GB; wall including mp4 encode 1305.3 s. Normal clip rate (the 5509 s `a1` outlier above did not recur).
- **Output:** `a1_1920x1080_seedvr2.mp4` — h264/yuv420p, 1920×1080, 150 frames, 29.97 fps, 5.005 s, no audio, 15,450,123 B, sha256 `f0beceed2876578e33d66b2177848855573890ce44db503af5eb0adda0288df2`. Release on the fork: https://github.com/bartschneider/iwd2r-hd-pack/releases/tag/intro-seedvr2-a1-fixed (asset `a1_1920x1080_seedvr2.mp4`; supersedes the old `a1` asset on `intro-seedvr2-sample`).
- **Right side holds up — yes.** Frame 75 old vs new: the ragged black hole is gone, the big boulder is whole with tile-free rock texture and a clean edge on the grass/water; the pond bank, flowers and grass run continuously to the frame edge. Spot-checked frames 0, 37, 75, 112, 149 (the camera pans, so the right side changes content): no black holes, tearing or smearing; SeedVR2 invents only fine rock/leaf texture as elsewhere. Review: `pack/review/movie/intro/intro_a1_fixed_vs_old_right.png` (old damaged a1 vs new fixed a1, frame 75 + two right-side 1:1 crops) and `intro_a1_fixed_compare.png` (fixed clip scaled to 1080p vs new SeedVR2 PST).
- **Metrics (fixed clip as baseline; `pipeline/experiments/intro-movie-seedvr2-a1-fixed-metrics.json`):** sharpness 3.82 → 6.99 (**1.83×**); colour mean ΔRGB −0.33, −0.33, −0.30; fidelity at source res MAE 3.69 / PSNR 31.8 dB / SSIM 0.923; temporal MAD% 3.08 → 3.96 (**1.29×**); static-pixel flicker 0.29 → 0.74 %.
- **For the three movies:** use the fixed `IWINTRO.wbm`, `MIDDLE.wbm`, `IWEND.wbm` (same MediaFire folder) — the fixed 1080p source + 853×480 extraction + SeedVR2 recipe at ~21 min per 5 s clip gives the expected ~22–24 h for 10,880 frames, and the old `a1` damage was source-only, not a recipe problem.

## Handling

Clips/mp4s and raw/PST frame PNGs stay under `~/hd-exp/movies/intro/` and the fork release; git carries only small review stills, metrics and code. Everything is derived from Icewind Dale II game art (fan-work, non-commercial). SeedVR2 weights are Apache-2.0 per Comfy docs and are not bundled.
