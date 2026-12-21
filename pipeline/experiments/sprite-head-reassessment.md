# HD-pack sprite pilot follow-up — runtime-palette reassessment of the canonical head + portrait-anchored head test

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-head-reassessment` (off `main` at 8701fbf, after PR #14) · **Script (repo):** `pipeline/sprite_head_reassessment.py`
**Metrics:** `~/hd-exp/sprite-pilot/head-reassessment-metrics.json` (repo copy `pipeline/experiments/sprite-head-reassessment-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/head-reassessment/` — `canonical_head_sheet_runtime.png`, `canonical_head_sheet_runtime_seedvr2.png`, `canonical_head_key_vs_runtime.png`, `source_head_sheet_runtime.png`, `head_contact_walk_runtime.png`, `head_contact_attack_runtime.png`, `canonical_head_recolour_runtime.png`, `runtime_palette_swatches.png`, `portrait_head_test.png`, `portrait_head_fit.png`. Scratch copies in `~/hd-exp/sprite-pilot/head-reassessment/sheets/`; extracted portrait copies in `~/hd-exp/sprite-pilot/head-reassessment/portrait/` (`HMF_L.png`, `HMF_S.png`, `HMF_L_face_crop.png`).
**Inputs (scratch, not committed):** PR #14 canonical assets (`~/hd-exp/sprite-pilot/head-canon/{assets,seedvr2_canon}/`), source frames + palettes (`~/hd-exp/sprite-pilot/samples/human_fighter_axe/`), x4 sequence masters (`~/hd-exp/sprite-pilot/seqvsframe/masters/`), and the read-only game install (`~/.local/share/iwd2r/game`: `MPALETTE.BMP`, `PORTCOLR` 2DA, `HMF_L.BMP`, `HMF_S.BMP`).

## Verdict

- **The PR #14 sheets were judged in the wrong colours.** They rendered the raw BAM false-colour key palette (`green` hair/beard, `yellow` face, magenta/cyan/blue cloth and metal). The engine palette for the male human fighter with the `HMF_L` portrait is **`[30, 27, 66, 84, 23, 30, 0]`** = metal `METAL_IRON` 30, minor_cloth `METAL_SILVER` 27, main_cloth `CLOTH_BLACK` 66, skin `SKIN_HARDY` 84, leather `LEATHER_DK_BROWN` 23, armor `METAL_IRON` 30, hair `HAIR_BLACK` 0 — derived from `CScreenCreateChar::ResetColorsPanel` + the `PORTCOLR` row `HMF_L` (`SKIN 84, HAIR 0, MAJOR 66, MINOR 27`) and the `MPALETTE.BMP` master ramps. In that palette the source and deterministic **lanczos** canonical heads read as a **normal small warrior**: grey-brown hair/beard, tan face, iron/silver armour, dark tunic/leather. Neon pixel share drops from **59.7 %** (key palette) to **3.2 %** (runtime) over the 18 canonical head cores. `runtime_palette_swatches.png` and `canonical_head_key_vs_runtime.png` show the correction.
- **The SeedVR2 variant really is off-model, even in runtime colour.** Its invented grinning mask/hollow skull/ring-eye features survive the runtime palette (now skin-toned/brown instead of neon yellow-green): walk S and attack S show a wide toothy grin, walk SSW/SW a large round eye/mask, profile/back facings a gem-like highlight ring. Keep it **rejected as a default**; it would need manual repaint of all 18 heads before any use. The owner's "horror clowns" criticism stands for SeedVR2; the "neon blobs" criticism was a review-palette artefact for source/lanczos.
- **A second PR #14 statement is wrong: entries 88–255 are not "fixed" colours.** `CVidPalette::CalculateSubRanges` (CVidPalette.cpp:617) regenerates entries 88–255 as pairwise averages of the runtime range columns whenever a range changes. The script verifies the engine formula reproduces the raw BAM palette's precomputed entries 88–255 within **±1 per channel** (78/168 exact; 168/168 within ±1). Only entries 0–3 are fixed; all of 4..255 follow the 7 ranges. `canonical_head_recolour_runtime.png` shows single-range test ramps also recolouring the derived blends.
- **Honest source-head reassessment.** Across the 18 canonical source heads the head core (`hair 76–87 | skin 40–51 | derived ≥88` in the hair bbox + 1 px) is **7–13 px wide × 9–17 px tall** (mean 11.1 × 13.2), **55–119 px** (mean 90.8), with **14–46 distinct palette indices** (mean 31.2; same count of distinct runtime colours). Per head on average: **52.6 hair-range px** (top hair + beard/hair lower mass), only **7.4 skin-range px** (face, range 1–14), **30.8 derived-subrange px** (shading/edge blends). Front walk d0 (k7): core 109 px in a 9×17 bbox — 48 hair, 14 skin, 47 derived; the skin face is a 5-row block with only **4/1/5/3/1 skin px per row** and two single hair-range pixels inside it (brow/eye-like and mouth/beard-like cues). There is **no eye pair or mouth shape ≥2 px, no portrait-specific feature** (no receding hairline, no goatee shape, no red scarf); it is a generic tiny head. In runtime colour it **does read as a normal face at 1×/1.5× in the full sprite** (tan face inside a grey-brown hair/beard cap); at the 3× asset zoom it is a soft blob, not a portrait likeness.
- **What the canonical-head claim can honestly be.** PR #14's mechanical claim stands (one fixed head per facing × pose, pixel-identical core, high all-pairs consistency; palette choice does not change those numbers) and the deterministic lanczos head is still the sane default. What must be withdrawn/reworded: (a) the visual description "reads as the original fighter (green hood/hair, yellow face, green beard)" — those were false-colour keys, never the game's colours; (b) "fixed face details stay fixed" — entries ≥88 are derived subranges; (c) any implication that the head carries a recognisable character identity beyond a generic bearded/haired head. The honest claim is: *a consistent, source-faithful tiny head that reads as a normal generic humanoid face in runtime colours.*
- **Portrait-anchored head test fails as an automatic authoring route.** Downscaling `HMF_L`'s face (or the 42×42 `HMF_S` head) to the sprite head-core bbox gives a decent portrait read only as unquantised RGB; mapped to the game palette it becomes a **gaunt/skull-like mask** (stark dark eye sockets, pale cheek highlight, dark-red scarf patches) at ~9×17 logical px. At 1×/1.5× full-sprite fit the candidates read as a dark hooded/gaunt stranger, not as this character's face, and fit worse than the source head (source remains the cleaner normal face). Luma correlation of the raw downscale vs source runtime head is only **0.34–0.45** (MAE 19–20 %); palette-mapped candidates have **ΔE00 8.4–9.4** quantisation error vs the raw downscale and luma correlation 0.22–0.46 vs source. A tone-compressed repaint variant flattens to 9 colours (sepia blob with dark eye dots). **Deterministic cost is negligible (all sheets + metrics ~3 s CPU), but the result fails the read/fit gate, so it is not feasible as an automatic step for hundreds of creatures.** A workable AI img2img route with portrait identity conditioning was not available/used (the local ComfyUI route is SeedVR2 restoration/upscale, not portrait-reference generation).

## 1. Runtime palette derivation (facts)

Source anchors (iwd2r `src/`, read-only):

| Step | Engine anchor | What it does |
|---|---|---|
| Master ramps | `CInfGame.cpp:729` `m_rgbMasterBitmap(CResRef("MPALETTE"), FALSE, 24)`; `CInfGame.cpp:12224` `GetMasterBitmap()` | `MPALETTE.BMP` (key: `data/ARTpal.bif`, 12×120 24-bit, SHA-256 `9e65c15e6504ddc44fd0b40a2e426c40600efdb24b767862371a9464936e1f3c`) is a 12-column × 120-row colour table: row = range value 0..119, column 0..11 = light→dark ramp. |
| Range mapping | `CVidPalette.cpp:841` `SetRange(nRange, nValue, bmpMasterPalette)` | `m_pPalette + 12*nRange + 4`: entries `4+12r .. 15+12r` are replaced by master pixels `(x=nIndex 0..11, y=nValue)`. `CVidPalette.h:10-17` order: metal 0, minor_cloth 1, main_cloth 2, skin 3, leather 4, armor 5, hair 6. |
| Sub-ranges | `CVidPalette.cpp:617` `CalculateSubRanges()` | Entries 88..255 = integer averages `(rangeA[col] + rangeB[col]) / 2` for every pair of ranges (columns 2..9), regenerated in `RealizeRange` when ranges were set / effects active. They are derived colours, not fixed art. |
| Character defaults | `CScreenCreateChar.cpp:4431-4437` | Fallback defaults `m_colors = {30, 39, 41, 12, 23, 30, 0}`. |
| Portrait colours | `CScreenCreateChar.cpp:1545-1600` `ResetColorsPanel` + `PORTCOLR` 2DA (key type 1012, SHA-256 `6424facc2c1b0ab4ec93a12649bf18231735b3f7c8f5d9ec24716d3b30a45a7e`, 83 rows) | `metal=30`, `minor_cloth = portcolr MINOR`, `main_cloth = portcolr MAJOR`, `skin = portcolr SKIN`, `leather=23`, `armor=30`, `hair = portcolr HAIR`. Row `HMF_L` = `SKIN 84, HAIR 0, MAJOR 66, MINOR 27`. |

Resulting palettes (range values in order metal, minor_cloth, main_cloth, skin, leather, armor, hair):

| Palette | Values | Notes |
|---|---|---|
| **`hmf_l` (primary)** | **`[30, 27, 66, 84, 23, 30, 0]`** = `METAL_IRON, METAL_SILVER, CLOTH_BLACK, SKIN_HARDY, LEATHER_DK_BROWN, METAL_IRON, HAIR_BLACK` | `HMF_L` portrait row + CScreenCreateChar defaults; this is the character creation palette for a human male fighter using `HMF_L` (the portrait pilot 1 used). |
| `default_fallback` | `[30, 39, 41, 12, 23, 30, 0]` = `METAL_IRON, CLOTH_DK_BROWN_1, CLOTH_DK_BROWN_2, SKIN_PINK, LEATHER_DK_BROWN, METAL_IRON, HAIR_BLACK` | What the creation screen uses if no `PORTCOLR` row matches; shown as a secondary row on every runtime sheet. |

Example ramps (light→dark 12 entries, RGB): skin `SKIN_HARDY` `(242,213,197) → (63,40,26)`; hair `HAIR_BLACK` `(217,216,216) → (22,0,0)`; main cloth `CLOTH_BLACK` `(92,95,92) → (3,5,1)`; iron `(252,253,253) → (30,33,34)`. Derived subrange 224..231 (skin+hair blends, the "face detail" block in PR #14) becomes warm mid-browns `(193,173,150) … (83,48,27)` in `hmf_l` — not the raw key-palette yellow/green it had before.

`runtime_palette_swatches.png` displays the key false-colour ramps, both runtime palettes and the 168 derived sub-ranges for `hmf_l`. `neon_colour_stats`: over the 26,144 x4 core pixels of the 18 lanczos canonical heads (canvas-coverage, alpha>0), HSV saturation ≥ 0.6 and value ≥ 0.5: **key 59.7 %**, mean sat 0.85 / value 0.73; **runtime hmf_l 3.2 %**, mean sat 0.41 / value 0.35.

## 2. Re-rendered PR #14 sheets

The script rebuilds the PR #14 lanczos and SeedVR2 canonical assets in memory from the same inputs and verifies the reconstruction: **36/36 asset alpha masks match, 36/36 indexed colour maps match** the saved PR #14 assets. It then renders the palette-indexed `q4` assets through the runtime palettes (`calculate_subranges` included) and renders runtime contact strips by quantising the SeedVR2 sequence masters within source blocks and pasting the canonical `q4` core (weapon preserved).

| Sheet | Content |
|---|---|
| `canonical_head_sheet_runtime.png` | Lanczos canonical heads, 9 facings, 4 rows: walk/attack × runtime `hmf_l` / runtime `fallback`, masked head core, 3× zoom. |
| `canonical_head_sheet_runtime_seedvr2.png` | SeedVR2 canonical heads, same 4-row layout and runtime palettes. |
| `canonical_head_key_vs_runtime.png` | Lanczos: walk/attack key false-colour vs runtime `hmf_l` side by side — shows the palette artefact directly. |
| `source_head_sheet_runtime.png` | Source nearest-x4 head core in runtime `hmf_l`, walk + attack, all 9 dirs — the honest 1× anatomy. |
| `head_contact_walk_runtime.png`, `head_contact_attack_runtime.png` | Per-frame contact strips (dirs 0/2/4/7 walk, 0/2/4/8 attack): source x4 (runtime) \| sequence base (indexed + runtime) \| canonical lanczos (runtime) \| canonical SeedVR2 (runtime). |
| `canonical_head_recolour_runtime.png` | Runtime `hmf_l` base + one range replaced at a time by a synthetic ramp, with derived sub-ranges recalculated (`CalculateSubRanges`): proves range membership and that derived blends recolour too. |
| `runtime_palette_swatches.png` | Key vs runtime `hmf_l` vs fallback ramps + derived sub-range grid. |
| `portrait_head_test.png`, `portrait_head_fit.png` | Portrait-anchored head test (see §4). |

Visual read (runtime `hmf_l`):

- **Source / lanczos:** a tiny grey-brown-haired, tan-faced warrior with a dark beard/hair mass below the face, iron/silver armour plates and dark-brown tunic/leather. At 1×/1.5× in the full sprite it reads as a normal small humanoid. At the 3× asset zoom the face is soft/blocky; no green hood, no yellow face, no magenta cloth. The fallback palette shows pink skin and warm-brown cloth/armour (also normal, just a different tint set).
- **SeedVR2:** clearer eyes/brow/hood/rim, but invents anatomy — walk S and attack S: wide toothy grin; walk SSW/SW: big round eye / mask; attack W/NW: skull/hollow-socket look; profile/back: white gem/ring highlight. Runtime palette turns them brown/skin-toned but they still read as masks/ghouls, especially next to the source row. **Not ship-quality without repaint.**
- **Runtime contact strips:** the quantised SeedVR2 sequence master itself shows plausible tiny warrior faces (more detailed than the source head), the canonical lanczos row holds a fixed smoother head, and the SeedVR2 canonical row visibly repeats the grinning mask. This lets a reviewer judge the head in the actual game palette at 1× frame crop, as requested in PR #14.

## 3. Honest head reassessment

### 3.1 Source facts (body-layer canonical frame, 1× palette indices)

| Metric (18 canonical heads: 9 dirs × walk/attack) | Min | Max | Mean |
|---|---:|---:|---:|
| Head-core bbox width (px) | 7 | 13 | 11.1 |
| Head-core bbox height (px) | 9 | 17 | 13.2 |
| Head-core area (px) | 55 | 119 | 90.8 |
| Hair range 76–87 px | 48 | 60 | 52.6 |
| Skin range 40–51 px | 1 | 14 | 7.4 |
| Derived subrange ≥88 px | 1 | 60 | 30.8 |
| Distinct palette indices | 14 | 46 | 31.2 |
| Distinct runtime `hmf_l` RGB colours | 14 | 46 | 31.2 |

Front walk dir0 k7 audit: core **109 px** in a **9×17** bbox = 48 hair-range px (top hair rows + lower hair/beard), **14 skin-range px**, 47 derived-subrange px; **38 distinct indices / 38 distinct runtime colours**. Skin pixels per face row: **4 / 1 / 5 / 3 / 1** across five rows (face patch ~5–6 px wide), with two single hair-range pixels inside the face block and derived blends for shading/edges. No eye pair, no mouth shape, no nose line; the "face" is a tan patch under a hair cap. Across all 18 heads the skin face is 1–14 px (mean 7.4) — the smaller/profile/back views have almost no skin at all (1–5 px).

### 3.2 Does it look like anything a player would read as a face?

- **In runtime palette, source/lanczos: yes, as a generic tiny face** — at 1×/1.5× full sprite it reads as a normal bearded/hooded human head (tan face, grey-brown hair/beard, dark eyes/shadow implied by 1 px hair/dark-blend pixels). It is not a horror face. At the 3× character-sheet zoom (12× logical pixels) it is visibly a soft blob; there is no expression or character likeness.
- **Source facts limit what any head can claim:** 9×17 px front head with ~14 skin px cannot encode an eye pair plus mouth plus nose; the source itself does not have those shapes. A "normal face" at this scale is carried by silhouette + skin/hair contrast, not by anatomy.
- **SeedVR2:** no — the runtime palette removes the neon but the invented toothy grin/hollow sockets/ring highlights remain; the owner's horror-clown critique applies to SeedVR2.

### 3.3 What the canonical-head claim can honestly be

- **Stands:** one canonical head per character × facing × pose; fixed core pasted across the cycle; pixel-identical core; consistency/fidelity metrics of PR #14; deterministic lanczos default; optional SeedVR2 needs repaint.
- **Corrected:** the PR #14 colour description (green hood/yellow face/green beard) was the false-colour key palette, never the in-game look; the claim that indices ≥88 are fixed colours is wrong (they are `CalculateSubRanges` derived blends and recolour with the ranges); the head does not carry a portrait-specific identity, only a generic source-faithful tiny humanoid head.
- **Recommendation:** keep the deterministic lanczos canonical-head mechanism as the consistency default, but review all sprite sheets in a runtime palette from now on (add runtime-palette rendering to the review-sheet/palette code). Do not ship the SeedVR2 canonical heads without a manual repaint pass. Do not describe the head as "the original fighter's look" beyond "reads as a small bearded humanoid in runtime colours".

## 4. Portrait-anchored head test

### 4.1 Inputs and method

- **Portrait resources (game install, read-only):** `HMF_L.BMP` 210×330 24-bit, raw SHA-256 `ce9b3684544097a9d379c724330dcba6fba78c3e716b8ef8d75e2efde255e628` (matches `pipeline/experiments/pilot1-hashes.md`), face crop `(90,5)-(139,60)` = 49×55 px (hair + face + beard, small red-scarf edge); `HMF_S.BMP` 42×42 24-bit, SHA-256 `217945b76ed958378905b01b517e489d932b32f104ff6ad7d671c8b4a78170b0`, head crop `(6,2)-(34,28)` = 28×26 px. Scratch copies saved.
- **Downscale target:** for each (action, dir) the portrait crop is resized LANCZOS to that facing's canonical head-core bbox in the 80×80 x4 asset window (walk d0 / attack d0: 36×68 x4 = 9×17 logical px; walk d2: 52×64 = 13×16; walk d4: 52×56 = 13×14).
- **Candidates:** (1) `cand1_hmf_l`: block-restricted palette mapping — each pixel is mapped to the nearest runtime-`hmf_l` colour within the **source pixel's own block** (skin 40–51 / hair 76–87 / derived 88–255), so SetRange block membership is preserved; rendered with runtime `hmf_l`. (2) `cand2_hmf_s`: same using the 42×42 `HMF_S` head crop. (3) `cand3_tone`: `HMF_S` crop tone-compressed 0.5 around its mean then semantic warm/hair palette mapping (deterministic "repaint" attempt). Raw `portrait downscale (RGB)` is shown as the palette-free reference; it is not runtime-valid.
- **AI route:** not used. The existing local ComfyUI pipeline is SeedVR2 restoration/upscale (conditioned on the input pixels, no portrait-identity reference); no workable local img2img-with-portrait-reference route was available during this task. The deterministic route avoids invented detail, matching `fidelity.md`'s preference against face generators, but §4.2 is why it still fails.

### 4.2 Results (front-ish facings; `~/hd-exp/sprite-pilot/head-reassessment-metrics.json`)

| Row | core bbox x4 | downscale RGB vs source runtime (MAE % / luma corr) | cand1 ΔE00 vs downscale / vs source (corr) | cand2 ΔE00 vs downscale / vs source (corr) | cand3 ΔE00 vs downscale / vs source (corr) |
|---|---|---:|---|---|---|
| walk d0 k7 | 36×68 (9×17) | 20.44 / 0.450 | 9.28 / 17.92 (0.459) | 8.87 / 18.34 (0.240) | 11.27 / 20.68 (0.218) |
| walk d2 k6 | 52×64 (13×16) | 19.77 / 0.345 | 9.25 / 17.76 (0.364) | 8.70 / 18.00 (0.228) | 11.55 / 19.69 (0.129) |
| attack d0 k10 | 36×68 (9×17) | 19.04 / 0.385 | 8.61 / 16.77 (0.360) | 8.41 / 16.69 (0.252) | 11.44 / 18.95 (0.198) |
| walk d4 k3 (profile) | 52×56 (13×14) | 19.57 / 0.342 | 9.43 / 18.11 (0.414) | 9.31 / 17.35 (0.330) | 11.61 / 19.61 (0.133) |

- **Reads as this character's face? No.** The RGB downscale (`portrait_head_test.png` column 3) reads as the dark-haired, bearded `HMF_L` face at full zoom, but the portrait's lighting is high-contrast (deep eye sockets, bright cheek/forehead highlight) and the palette quantisation (12 entries per range, ΔE00 ~8–9) turns it into a gaunt mask: black eye holes and a pale ridge. `HMF_S` is the same face at 42 px and gives the same skull-like result. `cand3` compresses contrast but flattens to 9 colours — a brown blob with dark eye dots. None looks like a normal face at 1×.
- **Fits the sprite at 1×/1.5×? No.** In `portrait_head_fit.png` the source runtime head (column 1) sits in the sprite as a normal tiny face with the sprite's own grey-brown hair/beard and outfit; cand1/cand2 replace that with a dark red-brown mass (portrait scarf/hair bleeding into neck/head blocks) and a hollow-eyed mask read, so the character reads as a hooded/undead stranger rather than the portrait's clean warrior. cand3 is a flat brown head. At 1× the heads are only 9–13 × 9–17 px; the portrait detail is simply not representable in 12-level ramps without an artist.
- **Source vs portrait geometry:** the sprite's head core includes hair-range pixels down the lower head/neck (52.6 px mean hair-range vs 7.4 skin-range), while the portrait crop is a tall realistic head; forcing the crop into the narrow core bbox stretches/misaligns hair vs skin blocks, and the red scarf lands on derived blocks as red-brown patches. This is not a fixable palette tweak; the sprite head is a different stylisation.

### 4.3 Cost / feasibility for hundreds of creatures

- **Deterministic portrait downscale + palette mapping:** negligible compute (the whole script — 10 sheets, 36 rebuilt assets, contact strips, four portrait rows, metrics — runs in ~3 s CPU); **but it fails the read/fit gate**, so saving milliseconds does not make it useful as an automatic production step.
- **Manual route:** a portrait-derived canonical head can only work if an artist repaints one head per character × facing (or per facing × pose) at sprite scale and checks palette blocks; IWD2 has 83 portrait IDs (`portraits.json`), many creatures share portraits or have none (monsters have no portrait), and the front portrait gives no profile/back information without invented rotation. For hundreds of creatures (200 × 9 facings ≈ 1,800 heads; more with poses) this is a substantial manual art pass, not automation.
- **AI img2img route (not available here):** identity-conditioned generation from the portrait would still be generative detail (fidelity policy: disclose, never auto-accept; portrait row forbids face enhancers and requires human identity review) and would need a local model route that does not currently exist in this pipeline; even then one still needs per-head human approval across thousands of heads. Not recommended for the bulk pass.
- **Practical recommendation:** use the runtime palette for all review/judgement; keep the deterministic lanczos canonical-head mechanism for consistency; accept the source-scale generic face *or* fund hand-painted canonical head sheets only for characters where portrait identity matters (PC/hero types, party companions). Do not auto-replace source heads with naive portrait downscales.

## Caveats

- Only `human_fighter_axe` (`CDMB1G11`/`WQLAXG1` walk, `CDMB1A1`/`WQLAXA1` attack slash), 9 directions, 216 frames; no beetle, no other characters. Runtime palettes are derived from the IWD2 engine source + game data (`MPALETTE.BMP`, `PORTCOLR`), not from a running engine screenshot; `CalculateSubRanges` matches the raw BAM palette within ±1/channel. Item/equipment colour overrides (`EquipArmor` etc.) and in-game lighting/tint/fade effects are not applied; these are the character-creation colour-range palettes.
- Runtime contact strips show the quantised SeedVR2 sequence master rendered through the runtime palette (indexing path same as `sprite_palette.py`); this is a review visual, not a new acceptance run of the sequence arm.
- Portrait test uses four facings/metrics rows; visual judgement is on committed PNG sheets at the given zoom. HMF_S is a 42×42 thumbnail of the same portrait (not a separate identity source).
- `MPALETTE.BMP` row/column orientation was verified against known ramps (`METAL_IRON` grey, `SKIN_HARDY` tan/pink, `CLOTH_BLACK` dark cloth).

## Reproduce

```sh
~/hd-exp/venv/bin/python pipeline/sprite_head_reassessment.py \
    --out ~/hd-exp/sprite-pilot/head-reassessment-metrics.json \
    --scratch-dir ~/hd-exp/sprite-pilot/head-reassessment \
    --pack-review-dir pack/review/sprite-pilot-1/head-reassessment
cp ~/hd-exp/sprite-pilot/head-reassessment-metrics.json pipeline/experiments/sprite-head-reassessment-metrics.json
```

Runtime ~3 s CPU (no inference); deterministic; reads only the game install and `~/hd-exp` scratch inputs, writes only the metrics JSON and review sheets.
