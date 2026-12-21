# HD-pack sprite pilot — part 4: palette-indexed finalisation + colour-range cost

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** `pipeline/fidelity.md` (creature/equipment animation row)
**Branch:** `sprite/pilot-palette-indexed` · **Script (repo):** `pipeline/sprite_palette.py`
**Metrics:** `~/hd-exp/sprite-pilot/palette-indexed-metrics.json` (repo copy `pipeline/experiments/sprite-palette-indexed-metrics.json`)
**Inputs (scratch, not committed):** s28b sequence-mode x4 masters `~/hd-exp/sprite-pilot/seqvsframe/masters/<creature>/<action>/dir<d>/sequence/` (all 28 sequences / 361 frames; human walk 10f × 9 dirs, human attack_slash 14f × 9 dirs, beetle walk 16f × 5 dirs, beetle attack 13f × 5 dirs), source composites + `meta.json` at `~/hd-exp/sprite-pilot/seqvsframe/frames/`, source `.idx` + palettes at `~/hd-exp/sprite-pilot/samples/`.
**Review sheets (scratch only):** `~/hd-exp/sprite-pilot/palette-indexed/sheets/` (source x4 | RGB master | indexed nearest | indexed ordered dither | ranged runtime recolour; dir0 mid frame per action).

## Verdict

- **Block-constrained indexing works structurally.** All 361 frames / 5,109,072 opaque non-shadow x4 pixels map back to the creature palettes with **0 block-membership violations**, 0 transparent violations and 0 shadow violations. Source index 0 stays transparent, index 1 stays shadow; every pixel whose source index is in a runtime range maps to an index inside that same 12-entry range. The `SetRange` test passes on all 216 human frames × 7 ranges: replacing a range changes exactly the source range's pixels and nothing else (`changed_outside=0`, `missed=0`; both nearest and dithered variants). Beetle is a fixed palette with no runtime ranges (test n/a).
- **The humanoid indexing cost is large.** The sequence RGB master is continuous/off-key (8.2–8.6k unique colours/frame); snapping it to the key palette's **12 levels per range** gives, at x4 over opaque non-shadow pixels: walk **MAE 21.47/255 (8.42%)**, per-channel R/G/B **24.96 / 18.60 / 20.86**, **ΔE00 mean 8.73** (median 4.98, p95 30.69), luma **SSIM 0.575**; attack **MAE 19.53 (7.66%)** [24.38 / 15.10 / 19.09], **ΔE00 8.07** (4.58 / 27.02), **SSIM 0.615**. Flat adjacent pairs jump from **0.99% → 55.91%** (walk) and **2.18% → 56.36%** (attack); ~51% of pairs that had a real master gradient collapse flat (banding), and harsh edges (>48/255 max-channel jump) rise 14.16%→19.40% (3.37% newly created) / 12.72%→18.55% (2.94% new). At 1× BOX the error is still MAE 6.22% / 5.72% and ΔE00 6.97 / 6.42.
- **The beetle's fixed palette is cheap.** Walk **MAE 2.71 (1.06%)** [2.54 / 2.46 / 3.13], **ΔE00 1.45** (1.29 / 3.27), **SSIM 0.805**; attack **MAE 2.82 (1.11%)** [2.70 / 2.59 / 3.17], **ΔE00 1.52** (1.32 / 3.35), **SSIM 0.793**. 1× MAE 0.55% / 0.51%. Flat pairs still rise 6.05%→41.24% / 4.22%→34.62% (22.4% / 19.5% of master-gradient pairs collapse), but new harsh edges are negligible (0.003% / 0.014%).
- **The range constraint roughly doubles the humanoid cost, and dropping it breaks recolouring.** Unconstrained global nearest (ignoring blocks) improves human walk to MAE 11.94 / ΔE00 4.51 / SSIM 0.714, but **41.6%** of walk pixels (38.3% attack) land in a different source block; **35.6% / 32.4%** of range pixels leave their range (so `SetRange` would miss them), and **47.4% / 46.4%** of fixed pixels land inside a runtime range (so recolouring would alter the wrong regions). Not acceptable for the policy's "separate runtime material/index behaviour".
- **Dithering is a bad trade here.** Ordered 4×4 Bayer dither between the two nearest in-block entries breaks some banding (flat pairs 55.9→44.1% walk, 56.4→45.9% attack; 41.2→32.4% / 34.6→25.7% beetle) and improves 1× BOX MAE only marginally (6.22→6.16% walk), but makes x4 quality worse (ΔE00 8.73→9.05 walk, 8.07→8.39 attack; SSIM 0.575→0.551) and adds stipple noise (harsh edges 19.4→21.3%, adjacent-gradient mean 26.8→31.3) plus temporal flicker (walk 5.73→6.20%, attack 5.83→6.25%; beetle 1.45→1.54%, 2.07→2.13%).
- **Static-source flicker is inherited from the master, not fixed by indexing.** Nearest indexing is roughly neutral: human walk 5.816→5.728%, attack 6.145→5.831%; beetle walk 1.463→1.448%, attack 1.976→2.065% (+4.5%). All remain far above the policy's proposed >1% alarm, as s28b found.
- **Recommendation:** ship the pilot's palette stage as **plain nearest within the source index block** (no dithering default), and treat the humanoid's 12-level banding/SSIM loss as the real cost of keeping runtime recolouring in a plain 8-bit indexed BAM. Practical mitigations, in order: (1) for the ~20% of humanoid pixels in the **fixed** block (88–255 + 2–3), repalette/reclaim the 168 fixed entries (and the duplicate entries 2/3, 156=204=220) against the master's fixed-material colours — this cannot touch the seven 12-entry ranges because `CVidPalette::SetRange` hard-codes 12 slots per range; (2) hand-retouch indices on hero frames / verify under the ≥6 runtime palettes; (3) engine/pack-side detail or sidecar route if the RGB master's gradient detail must be kept — a pack-only palette change cannot exceed 12 shades per runtime range; (4) dithering only if banding is judged worse than stipple, with its measured flicker/harsh-edge cost; restrict it to static areas or drop it. Do not ship unconstrained mapping.

## Indexing cost vs RGB x4 master (nearest within source block)

Per-action means of per-direction values over the x4 opaque non-shadow mask (`alpha>127`, source index ≠ 1). `human_fighter_axe` uses the one shared `CDMB1G11`/`WQLAXG1`/`CDMB1A1`/`WQLAXA1` palette (SHA-256 `959dff6f…`); beetle walk uses `MBETWK` (`59cd6d5e…`) and attack uses `MBETA1` (`09e4fe96…`). 1× columns are after 4×4 BOX average of master and reconstruction.

| Creature / action | Frames | x4 MAE (R/G/B) | x4 MAE% | x4 RMSE | x4 PSNR | ΔE00 mean / median / p95 / p99 | x4 luma SSIM | 1× MAE% | 1× ΔE00 mean / p95 | unique colours/frame master → indexed |
|---|---:|---|---:|---:|---:|---|---:|---:|---|---|
| human_fighter_axe walk | 90 | 21.47 (24.96 / 18.60 / 20.86) | 8.42% | 37.93 | 16.57 dB | 8.73 / 4.98 / 30.69 / 46.34 | 0.575 | 6.22% | 6.97 / 25.56 | 8594 → 206 |
| human_fighter_axe attack | 126 | 19.53 (24.38 / 15.10 / 19.09) | 7.66% | 35.48 | 17.16 dB | 8.07 / 4.58 / 27.02 / 44.38 | 0.615 | 5.72% | 6.42 / 24.02 | 8249 → 211 |
| beetle walk | 80 | 2.71 (2.54 / 2.46 / 3.13) | 1.06% | 4.48 | 35.11 dB | 1.45 / 1.29 / 3.27 / 6.51 | 0.805 | 0.55% | 0.71 / 2.02 | 10921 → 239 |
| beetle attack | 65 | 2.82 (2.70 / 2.59 / 3.17) | 1.11% | 4.45 | 35.18 dB | 1.52 / 1.32 / 3.35 / 6.99 | 0.793 | 0.51% | 0.67 / 1.81 | 11195 → 245 |

ΔE00 is CIEDE2000 on the x4 pixels; SSIM is luma with a 7×7 window, mask-mean per frame. Per-direction rows are in the metrics JSON (`variants.nearest.by_sequence`).

## Banding and harsh edges (x4, nearest)

4-neighbour pairs with both endpoints in the opaque non-shadow mask. `flat` = identical RGB; `banding flat` = master had a gradient (max-channel diff ≥ 2) but indexed became flat; `harsh` = max-channel diff > 48/255; `new harsh` = master diff ≤ 16 but indexed > 48.

| Creature / action | flat % master → indexed | banding flat % | harsh % master → indexed | new harsh % | adjacent mean gradient master → indexed |
|---|---:|---:|---|---:|---:|
| human_fighter_axe walk | 0.99 → 55.91 | 50.87 | 14.16 → 19.40 | 3.37 | 23.47 → 26.80 |
| human_fighter_axe attack | 2.18 → 56.36 | 50.88 | 12.72 → 18.55 | 2.94 | 22.74 → 25.25 |
| beetle walk | 6.05 → 41.24 | 22.45 | 3.34 → 3.78 | 0.003 | 9.27 → 9.43 |
| beetle attack | 4.22 → 34.62 | 19.51 | 4.00 → 4.42 | 0.014 | 10.60 → 10.85 |

The humanoid posterisation is the dominant visible defect: more than half of all adjacent opaque pairs are flat after indexing, and a third to half of master gradients become flat. The average adjacent gradient also rises because palette jumps are larger than the master's smooth steps at material boundaries.

## Variants: nearest vs ordered dither vs unconstrained

| Creature / action | Variant | x4 MAE | ΔE00 mean / p95 | x4 SSIM | 1× MAE% | flat indexed % | banding flat % | new harsh % | static flicker % | block mismatches |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| human walk | nearest | 21.47 | 8.73 / 30.69 | 0.575 | 6.22 | 55.91 | 50.87 | 3.37 | 5.73 | 0 |
| human walk | ordered | 22.32 | 9.05 / 30.77 | 0.551 | 6.16 | 44.05 | 40.82 | 4.44 | 6.20 | 0 |
| human walk | unconstrained | 11.94 | 4.51 / 11.35 | 0.714 | 2.64 | 49.42 | 44.31 | 2.27 | — | 41.6% |
| human attack | nearest | 19.53 | 8.07 / 27.02 | 0.615 | 5.72 | 56.36 | 50.88 | 2.94 | 5.83 | 0 |
| human attack | ordered | 20.38 | 8.39 / 27.11 | 0.592 | 5.70 | 45.95 | 41.79 | 4.01 | 6.25 | 0 |
| human attack | unconstrained | 11.44 | 4.27 / 10.88 | 0.723 | 2.49 | 50.19 | 44.59 | 2.51 | — | 38.3% |
| beetle walk | nearest | 2.71 | 1.45 / 3.27 | 0.805 | 0.55 | 41.24 | 22.45 | 0.003 | 1.45 | 0 |
| beetle walk | ordered | 2.98 | 1.58 / 3.51 | 0.797 | 0.58 | 32.42 | 18.21 | 0.005 | 1.54 | 0 |
| beetle attack | nearest | 2.82 | 1.52 / 3.35 | 0.793 | 0.51 | 34.62 | 19.51 | 0.014 | 2.07 | 0 |
| beetle attack | ordered | 3.15 | 1.66 / 3.62 | 0.784 | 0.52 | 25.68 | 15.60 | 0.016 | 2.13 | 0 |

Unconstrained mapping (human only; identical to nearest for the fixed beetle palette): walk block mismatch 350,417 / 842,160 primary px (41.6%), range pixels mapped outside their range 241,101 / 676,448 (35.6%), fixed-block pixels mapped into ranges 78,479 / 165,712 (47.4%); attack 476,322 / 1,243,552 (38.3%), 326,171 / 1,007,600 (32.4%), 109,516 / 235,952 (46.4%). Static flicker is not reported for unconstrained because those modes are already rejected on membership.

Static-source flicker action means (x4, consecutive source-identical opaque non-shadow pixels; master → nearest → ordered): human walk 5.816 → 5.728 → 6.199%; human attack 6.145 → 5.831 → 6.247%; beetle walk 1.463 → 1.448 → 1.537%; beetle attack 1.976 → 2.065 → 2.125%. Master values match the s28b `seqvsframe` static-flicker means (5.82 / 6.15 / 1.46 / 1.98) as a sanity check.

## Colour-range recolouring test (human)

Emulated `CVidPalette::SetRange(range, value, masterBitmap)` (`CVidPalette.cpp:841-857`: `pTmpPalette = m_pPalette + 12*nRange + 4`, 12 entries replaced). For each test, a distinct 12-step synthetic ramp replaces **one** range and the indexed frame is rendered with the runtime palette. The changed-pixel mask is compared with the source composite range mask (all directions, 90 walk + 126 attack = 216 frames per range). Test ramps are synthetic (metal→gold, minor_cloth→sky, main_cloth→crimson, skin→pale green, leather→brown, armor→green, hair→violet), not extracted game palettes; the membership check is independent of the ramp colours.

| Range | Indices | walk 1× px (x4) | attack 1× px (x4) | frames mask exact | changed outside / missed |
|---:|---|---:|---:|---:|---:|
| 0 metal | 4–15 | 3511 (56176) | 5934 (94944) | 216/216 | 0 / 0 |
| 1 minor_cloth | 16–27 | 3319 (53104) | 4197 (67152) | 216/216 | 0 / 0 |
| 2 main_cloth | 28–39 | 14981 (239696) | 21654 (346464) | 216/216 | 0 / 0 |
| 3 skin | 40–51 | 4006 (64096) | 6504 (104064) | 216/216 | 0 / 0 |
| 4 leather | 52–63 | 10226 (163616) | 16130 (258080) | 216/216 | 0 / 0 |
| 5 armor | 64–75 | 1625 (26000) | 2393 (38288) | 216/216 | 0 / 0 |
| 6 hair | 76–87 | 4610 (73760) | 6163 (98608) | 216/216 | 0 / 0 |

`membership_violations = 0` for both nearest and ordered (ordered indices stay in the same range); x4 counts are exactly 16× the 1× source counts. Armor pixels are on the axe/weapon in this sample (frames.md index usage: body armor = 0), so the armor recolour changes the axe head/blade, while main_cloth/skin/leather/hair recolour body regions; the scratch review sheets show the recoloured range pass (transparent/shadow/fixed pixels unchanged). Beetle: fixed real-colour palette, `m_falseColor = FALSE`, `CGameAnimationTypeMonsterIcewind` does not call `SetRange`; no runtime range test applies.

## What breaks / caveats

- **Humanoid 12-level banding and SSIM loss are real.** `SetRange` fixes 12 shades per material range; the sequence master has smooth gradients (8–11k colours/frame), so nearest indexing produces ~51% flat-gradient pairs and ΔE00 up to 46 (p99). This is not a bug in the mapping; it is the palette resolution the engine format exposes. Fixed-block pixels (~19–20% of human opaque non-shadow pixels) could be improved by repaletting entries 88–255, but the seven runtime ranges cannot exceed 12 entries pack-side.
- **The master is already off the source key palette.** SeedVR2 sequence mode reshapes key-palette blocks into continuous, partly desaturated gradients; the constrained nearest index therefore often sits off the master's hue (visible as the indexed panel looking crunchier/posterised next to the RGB master). Quantisation incidentally pulls per-pixel colour slightly back toward the source key palette (scratch check: human walk master-vs-source ΔE00 15.5 vs indexed-vs-source 12.8; beetle walk 4.8 vs 4.6), but neither is a fidelity win over the source image. Metrics here are indexed-vs-RGB-master as the brief asks.
- **Input master shadow bug (s28b scratch, not this arm):** `~/hd-exp/work/s28b/prepare_frames.py` tests `role == 'weapon'` but the manifest role is `weapon_axe`, so 20 source weapon pixels that sit over the body shadow blob in 3 human attack frames were restored black in the master. This script rebuilds source index membership from the raw `.idx` (correct scope), so those 3 frames' weapon-range pixels are still range members; quantisation maps the black master pixels to the darkest shade of their weapon range. Fix the role check if masters are regenerated. Beetle masters also have pure-black pixels at source index 5/dark shades (master black primary px 46,447 across both creatures); these map to the nearest dark palette entries.
- **Dithering** is ordered 4×4 Bayer between the two nearest block entries only; Floyd–Steinberg/error diffusion was not run (sequential, likely similar temporal noise cost). Dithering cannot fix the dominant off-ramp hue error; it trades some flat banding for pointwise error, harsh stipple and more flicker.
- **Scope:** only x4 sequence-mode masters were indexed; frame-by-frame masters and mirror directions were not separately processed (mirrored facings reuse the same indexed cycles). No BAM re-encode/pack deliverable is produced by this arm; this is the cost/feasibility measurement plus the reusable script. All game-derived images remain under `~/hd-exp`; the repo commit is text/code/json only.
- **Definitions:** action/overall rows are means of per-direction values; per-sequence values, `master_black_primary_px`, palette hashes and every metric are in the JSON. The JSON is deterministic from the s28b masters + s28a samples.

## Reproduce

```sh
~/hd-exp/venv/bin/python pipeline/sprite_palette.py \
    --masters ~/hd-exp/sprite-pilot/seqvsframe/masters \
    --frames ~/hd-exp/sprite-pilot/seqvsframe/frames \
    --samples ~/hd-exp/sprite-pilot/samples \
    --out ~/hd-exp/sprite-pilot/palette-indexed-metrics.json \
    --review-dir ~/hd-exp/sprite-pilot/palette-indexed/sheets
```

Runtime ~33 s, CPU-only, deterministic. `--mode frame` selects the other s28b master arm; `--review-dir` is scratch-only output (sheets are never written under `pipeline/`).
