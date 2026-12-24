# HD-pack sprite baseline — every creature, palette-exact EPX/Scale2x ×4 (issue #6, route item 1)

**Date:** 2026-12-24 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/baseline-all-creatures` (off upstream/main `cd00258` = PR #29 merged) · **PR target:** `thierbig/iwd2r-hd-pack` `main`
**Owner decision applied (issue #6, 2026-12-21 22:35):** *Baseline for every creature = the cleaned-up originals (palette-exact EPX/Scale2x), so the pack is complete early; Blender renders replace the baseline creature by creature later. This arm is item 1 only.*
**Generator (repo):** `pipeline/sprite_baseline.py` (+ `pipeline/sprite_baseline_review.py` for the review sheets)
**Metrics (repo):** `pipeline/experiments/sprite-baseline-metrics.json` (scratch copies: `~/hd-exp/sprite-baseline.md`, `~/hd-exp/sprite-baseline-metrics.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/baseline/` — `sheet_1x_baseline.png`, `sheet_1p5x_baseline.png`, `sheet_4x_baseline.png`, `random_sample_4x_baseline.png`, `sheets.json`
**Scratch output (product, not git):** `~/hd-exp/sprite-baseline/` — `inventory.json`, `READY`, `bifs/<BIF>/<BIF>.manifest.json`, `bifs/<BIF>/<RESOURCE>/{manifest.json,palette.pal,<sequence>/cycleCC_dirDD/frame_NN.idx}`

## Verdict

- **The baseline is generated for every creature animation in the game data.** 27 creature-animation ANM BIFs (+ `ANMweap` equipment/weapon layers, also covered; `ANMgen` effect art inventoried and excluded) → **8,042 BAMs** processed with **0 failures**, **119,149 engine-visible cycles**, **1,240,073 creature frame slots + 746,531 weapon-layer slots = 1,985,604 frame slots** (924,130 unique frame entries; 1,061,474 duplicate cycle slots are hard-linked). **57.10 GB** of logical indexed ×4 `.idx` data (33.17 GB unique frame bytes; **35 GB physical** including 2.23 GB manifests and 8.2 MB palettes on disk).
- **Output is palette-exact indexed data, not RGB.** Every exported frame passes: **0 palette membership violations, 0 new colours, 0 semi-transparent pixels, 0 missing source indices in 4×4 blocks, transparent index 0 and shadow index 1 intact on all 8,042 resources**. Palettes are copied byte-for-byte from the BAMs (8,042 × 1,024 B), so the seven 12-entry false-colour ranges (indices 4..87) and `CVidPalette::SetRange` remain valid unchanged. 4,234 resources use the false-colour range palette, 3,808 a fixed real-colour palette.
- **EPX / Scale2x ×4 is two ×2 passes on the palette-index map.** No RGB blending, no re-indexing, no new index values. The `BOX`-average RGB roundtrip is *not* bit-identical for EPX by construction (corner pixels are deliberately recoloured); the exact invariants verified per frame are palette membership / source-index presence / index semantics, with sampled BOX RGB MAE **3.61/255 mean** (max 32.18 on outlier small frames) and alpha IoU min **0.933** (typical >0.999; 62,002 edge-pixel mask differences over 1.985 M frames). See §4 for the exact definition and the literal wording caveat.
- **Inventory is larger than the brief's estimate:** there are **29** `ANM*.bif` files (17 in `Data/`, 12 in `CD2/Data/`, **565.2 MB** total), not 18: **27 creature-animation BIFs** (5,790 BAMs, including NPCs/ambients and animated keg objects), **1 weapon/equipment BIF** `ANMweap` (2,252 BAMs: 2,243 equipment layers + 9 projectiles), and **1 effect BIF** `ANMgen` (55 BAMs, skipped). The game's 1,659 CRE files (1,622 in `CRE.bif` + 37 Override; **220 distinct animation IDs**) reference those animations.
- **Review sheets:** human fighter body+axe (walk + attack), beetle, iron golem, fire elemental, skeleton and a dragon layer, source vs EPX ×4 at 1×/1.5×/4×, plus an 8-frame deterministic random sample at 4×. They confirm the expected look: palette-identical corner rounding, no invented detail, human runtime `hmf_l` recolouring applied to the indexed baseline.
- **Route status:** item 1 (this PR) is the complete baseline; item 2 (Blender renders for player characters first, then common monsters, replacing baseline creature by creature) and item 3 (Wan-Animate motion transfer, still an experiment) remain.

## 1. Inventory (step 1)

Read directly from `CHITIN.KEY`/BIF tables via `pipeline/ie/key.py` (game directory read-only; no writes to the game dir). Resource classification:

| Category | BIFs | BAMs | Source file bytes | Baseline frames | Policy |
|---|---:|---:|---:|---:|---|
| `creature_animation` | 27 | 5,790 | 537.86 MB | 1,239,073 slots (610,481 unique) | process all non-empty engine cycles |
| `weapon_layer` (`ANMweap`) | 1 | 2,252 | 26.15 MB | 746,531 slots (313,649 unique) | **covered** — character equipment layers + projectiles |
| `other` (`ANMgen`, effects/ambient) | 1 | 55 | 1.22 MB | — | inventoried, **skipped** (not creature animation) |
| **Total** | **29** | **8,097** | **565.23 MB** | **1,985,604 slots** | |

- **Creatures:** 1,659 CRE files (1,622 from `CRE.bif` + 37 Override) carry **220 distinct animation IDs** (offset `0x28` in IWD2 CRE V2.1/V2.2; 0 parse failures). Class distribution by high nibble: `0xE000` 767 files, `0x6000` 476, `0x7000` 202, `0xC000` 71, `0xF000` 68, `0xA000` 14, `0x8000` 12, `0x5000` 11, `0x9000` 11, `0x1000` 8, `0x4000` 8, `0xB000` 6, `0x2000` 5. Most common IDs: `0x6100` (108 files), `0x6200` (41), `0x6105` (36), `0x6102` (34), `0x6101` (33), `0xE408` (31), `0x6000` (31). BIF-side there are 354 distinct creature resource-family stems (and 267 weapon stems).
- **`ANMgen.bif`** is effect/ambient art (`FIRE_*`, `SMOKE`, `TORCH_*`, `RIPPLES`, `BUBBLES1`, `WISP`, …), not creature animation; it is listed in `inventory.json` with no baseline frames.
- **`ANMweap.bif` decision: covered.** 2,252 BAMs = 2,243 character equipment layers (`WPL/WPM/WPS/WQ*` weapons, shields, armour, helmets; including 99-cycle `G1` layers) + 9 projectile sprites (`ARARROW`, `ARROCK`, `AXE`, `BIGBOLDR`, `BOLT`, `BOULDER`, `DAGGER`, `DART`, `SPEAR`). Player-character body and equipment layers share the anchor and palette; excluding weapon layers would leave every player-character baseline half-drawn. They use the same manifest and palette conventions; 2,245 of 2,252 use the false-colour range palette (7 fixed projectile palettes).
- **`ANMkeg.bif`** (54 BAMs, animated kegs) is classified `creature_animation`: it uses `CGameAnimationTypeMonsterIcewind` animation IDs `0xEF50/0xEF60/0xEF70`.
- **`inventory.json`** contains the full per-BAM index (BIF, resource, category, family stem, sequence code, extension flag, palette/direction model, cycle/frame counts, source/x4 px, logical/unique bytes, manifest path) plus per-BIF summaries, verification totals, oddities and failures.

Per-BIF production (all 27 creature BIFs + ANMweap; ANMgen skipped):

| BIF | BAMs | Cycles exported | Frame slots | ×4 logical GB | Unique GB | Wall (s) |
|---|---:|---:|---:|---:|---:|---:|
| ANMANIM | 143 | 4,240 | 47,630 | 2.01 | 0.89 | 24.2 |
| ANMBARB | 162 | 648 | 11,480 | 0.60 | 0.54 | 5.5 |
| ANMBEET | 98 | 392 | 5,328 | 0.96 | 0.72 | 0.04¹ |
| ANMCHAR | 1,849 | 22,442 | 468,404 | 11.56 | 5.30 | 239.1 |
| ANMCRE | 30 | 1,275 | 13,025 | 0.25 | 0.04 | 7.2 |
| ANMCYCL | 20 | 80 | 2,040 | 0.60 | 0.50 | 2.8 |
| ANMDEMN | 131 | 2,663 | 52,179 | 3.60 | 1.83 | 29.1 |
| ANMDRG2 | 567 | 17,496 | 186,624 | 5.51 | 1.62 | 95.8 |
| ANMELEM | 132 | 3,317 | 52,848 | 2.06 | 1.40 | 27.8 |
| ANMGIAN | 114 | 456 | 8,792 | 2.47 | 2.31 | 12.3 |
| ANMGOBL | 468 | 2,437 | 41,111 | 3.03 | 2.37 | 23.5 |
| ANMGOLM | 92 | 1,605 | 20,949 | 1.41 | 1.19 | 12.2 |
| ANMKEG | 54 | 216 | 528 | 0.02 | 0.01 | 0.04 |
| ANMLIZD | 152 | 608 | 14,672 | 1.35 | 1.10 | 8.1 |
| ANMLYCN | 28 | 368 | 4,628 | 0.32 | 0.15 | 3.0 |
| ANMNPC | 61 | 2,745 | 49,089 | 1.34 | 0.12 | 25.7 |
| ANMSKEL | 178 | 1,036 | 21,890 | 1.02 | 0.71 | 11.2 |
| ANMSPID | 17 | 727 | 7,078 | 0.08 | 0.04 | 3.8 |
| ANMTROL | 80 | 320 | 6,384 | 0.60 | 0.52 | 3.6 |
| ANMUNDD | 216 | 1,204 | 20,614 | 0.95 | 0.69 | 11.2 |
| ANMUNDR | 313 | 3,391 | 65,317 | 2.70 | 1.89 | 31.1 |
| ANMUNI1 | 102 | 408 | 9,104 | 2.39 | 1.89 | 11.3 |
| ANMUNI2 | 171 | 3,229 | 58,296 | 3.67 | 1.66 | 32.1 |
| ANMWDRG | 26 | 104 | 1,064 | 0.54 | 0.54 | 2.7 |
| ANMWEAP | 2,252 | 43,626 | 746,531 | 3.37 | 1.40 | 339.1 |
| ANMWIGT | 92 | 368 | 7,176 | 0.31 | 0.25 | 3.5 |
| ANMWIRD | 280 | 2,892 | 42,927 | 3.05 | 2.49 | 22.9 |
| ANMYUAN | 214 | 856 | 19,896 | 1.32 | 1.02 | 10.3 |

¹ ANMBEET was produced in the smoke test before the full pass (5.8 s with 4 workers) and resumed (`existing`) in the full pass. Unique GB = sum of unique frame-entry bytes (competes with logical slots after hard-linking duplicates). Full-pass wall clock with `--jobs 8`: **1001.2 s**; resume/rebuild run: 11.1 s.

## 2. Engine-visible sequences and cycle selection (step 2)

Selected from the iwd2r source (`~/source/iwd2r/src/CGameAnimationType*.cpp`, `CGameSprite.{h,cpp}`), not from BAM filename guesses alone:

| Animation class family | Direction model | Cycles the engine reads | Facings / mirroring |
|---|---|---|---|
| `CGameAnimationTypeCharacter` (0x5000/0x6000; `C*` bodies in `ANMchar`, equipment in `ANMweap`) | 9 directions per sequence block (`9*n + dir` for facing ≤8, `9*n - dir + 16` for 9..15) | 9 cycles × sequence block; `G1` = 11 blocks ×9 = 99 cycles; `CA` = 8 blocks ×9 = 72; `A1..A9`, `SA/SX/SS`, `W2` = 1 block ×9 | 16 facings via horizontal mirror of stored cycles; `MIRROR_BAM=1` default |
| `CGameAnimationTypeMonsterIcewind` 0xE000, `MonsterIcewindNew` 0xF000, `MonsterLarge` 0x9000, `MonsterLarge16` 0xA000, `MonsterAnkheg` 0x3000, `MonsterLayered` 0x8000, `MonsterLayeredSpell` 0x2000 | 8 cycle slots per sequence; base BAM uses cycles 0..4 (`dir//2` or `((17-dir)%16)//2`), `*E` extension BAM uses cycles 5..7 | base 5 cycles; `*E` extension cycles 5..7 (1,689 resources, flagged `requires_mirror_bam_0: true`) | 16 facings; E BAMs loaded only when `MIRROR_BAM=0` (included for completeness, filterable by flag) |
| Legacy / 9-direction and 8-slot multi-block classes (`CGameAnimationTypeMonster`, `MonsterOld`, `CharacterOld`, `MonsterMulti`, `MonsterQuadrant`, `Ambient`, `AmbientStatic`, `Flying`, …) | 9-dir blocks (3,883 resources), 8-slot blocks (2,670), 5-dir single (1,432), linear/odd-cycle fallback (57) | all non-empty cycles in each block; multi-block BAMs carry several sequence slots (e.g. 40/48/72/99-cycle G1/G2/G3/CA files) | 16 facings; 5-dir/9-dir facing maps recorded per cycle; class-specific maps not fully enumerated for exotic multi-quadrant split BAMs (marked `engine_facings_default_mirror: null` rather than guessing) |

- **Sequence codes** mapped from BAM suffixes: `WK`=walk (SEQ 10), `A1`/`A3`/`A5`=attack slash/backslash/jab (SEQ 11/12/13), `A2`/`A4`/`A6..A9`=other attack variants, `CA`=cast/conjure (SEQ 2/3, 8 blocks: even conjure, odd cast), `SP`=conjure, `SL`=sleep (SEQ 17), `DE`=die (SEQ 5), `GH`=damage (SEQ 4), `GU`=awake (SEQ 1), `SC`=ready/emerge/hide (SEQ 7/14/15), `SD`=head turn (SEQ 6), `TW`=twitch (SEQ 9), `SA/SX/SS`=special attacks; `G1/G2/G3` = stand/sequence group BAMs.
- **Character G1 variant rule (from `CGameAnimationTypeCharacter::SetSequence`):** each 99-cycle `...G1` variant resource is used for specific block(s): `G1`→block 1; `G11`→block 0 (walk); `G12`→block 2; `G13`→block 3; `G14`→block 4; `G15`→block 5; `G16`→block 6; `G17`→block 7; `G18`→block 8; `G19`→blocks 9 and 10. Other 90 slots per file are unused copies for that resource (69,498 skipped slots across 780 body BAMs). Character weapon `G1` layers have no variant digit (one 99-cycle resource covers all 11 blocks) and all blocks are exported.
- **Skipped cycles (86,741):** `empty_cycle` 12,945; `all_lut_entries_null` 4,298; `unused_sequence_slot_in_character_g1_variant` 69,498. Every skipped cycle with its reason/block/offset is in the resource manifest; no BAM failed.
- **Oddities recorded per frame/resource:** 372,787 `placeholder_1x1` (1×1 all-transparent weapon-hidden frames, centre (80,80)), 8,784 all-transparent frames, 4 zero-dimension frames (malformed 2×0 entries 68/69 in `MWY2G22`/`MWYVG22` sharing entry 70's offset; `frame_indices()` re-decodes entry 70's 16×8 payload directly and writes zero-byte `.idx` placeholders for the 2×0 frames), 1,061,474 duplicate frame-entry slots across exported cycles (hard-linked; see §5).
- **ANMgen** effect BAMs were not run; **ANMweap** was run as above.

## 3. EPX/Scale2x ×4 palette-exact baseline (steps 3–4)

**Algorithm:** `epx_x4_idx(src_idx) = epx_scale2x_idx(epx_scale2x_idx(src_idx))` on the 2-D `uint8` BAM index map, `edge` padding; standard Scale2x rules (`C==A & C!=D & A!=B → A`, etc.). Output is `uint8` palette indices of size `4h × 4w`; palette bytes are copied verbatim; no alpha channel exists (transparency is index 0).

**Verification per frame (all 1,985,604 slots, `verification` in every manifest):**

| Check | Result |
|---|---:|
| `palette_membership_violations` (output index not in source frame's used indices) | **0** |
| `new_colours` (new indices vs source) | **0** |
| `semi_transparent_px` (indexed output: n/a, always 0) | **0** |
| `source_index_missing_in_4x4_blocks` (every 4×4 block contains its source index) | **0** |
| `transparent_index_all_ok` / `shadow_index_all_ok` resources | **8,042 / 8,042** |
| `box_alpha_violations` (4×4 BOX mask ≥0.5 vs source opaque mask) | 62,002 edge px over 1.985 M frames; alpha IoU min 0.933, typical >0.999 |
| BOX RGB roundtrip (premultiplied, grey 84 bg; deterministic sample 116,997 frames = first frame per cycle + every 64th) | MAE **3.61/255** mean, 32.18 max (outlier tiny frame) |

**Roundtrip note (honest reading of the brief's "×4 → BOX downscale = source exactly"):** an EPX pass deliberately replaces diagonal corner subpixels with neighbour colours, so a 4×4 *average* cannot equal the source colour bit-for-bit (the previous deterministic-upscale pilot measured the same 2–3/255 MAE). What is exact and verified here is: every output pixel is an original palette index present in the source frame (membership exact, 0 new colours), every 4×4 block still contains the source index, index 0 stays transparent, shadow index 1 stays index 1, and the palette/ranges are byte-identical. Nearest ×4 would be the bit-exact BOX roundtrip but is not EPX. If the pack later demands bit-exact BOX roundtrip, store both (nearest fallback) or use nearest ×4 for that tier.

**Resumability/idempotency:** work directory is per BIF (`bifs/<BIF>/`), resources are written to a temp dir and atomically renamed; a resource manifest whose source `raw_sha256` matches is reused (`existing`) on rerun; `--only ANMbeet` runs one BIF; `--force` recomputes; `--jobs N` parallelises resources inside a BIF. A full resume run over 8,042 resources rebuilt the manifests/inventory in 11.1 s with 0 resource reprocessing.

## 4. Review sheets (step 5)

`pipeline/sprite_baseline_review.py` reads the baseline + source BAMs and writes (selected from baseline, not a new extractor):

- `pack/review/sprite-pilot-1/baseline/sheet_1x_baseline.png`, `sheet_1p5x_baseline.png`, `sheet_4x_baseline.png` — rows: human fighter+Axe walk d0 f04 (`CDMB1G11+WQLAXG1`), human fighter+Axe attack d0 f07 (`CDMB1A1+WQLAXA1`), beetle walk d0 f08 (`MBETWK`), iron golem walk d0 f05 (`MGIRWK`), fire elemental walk d0 f05 (`MELFWK`), skeleton walk d0 f05 (`MSKAAWK`), dragon G1-block d0 f02 (`MDR24100`). Columns: source 1× (nearest display at the sheet zoom) vs EPX/Scale2x ×4 indexed baseline (BOX/area shown at 1×/1.5×, native at 4×), runtime `hmf_l` palette for the false-colour human rows and the fixed BAM palette for the rest, grey 84 background. Human body/weapon layers are composited at the shared anchor for both source and ×4.
- `random_sample_4x_baseline.png` — 8 deterministic random creature BAMs (seed 20261224, fixed-palette creature resources, mid-cycle frame) source vs EPX ×4 at 4×; sanity check matches the roundtrip metrics above (no geometry/alpha/palette anomalies visible).
- `sheets.json` — row list, seed, palette/render notes.

Visual judgement: EPX rounds staircase corners while keeping the original palette blocks/colours; at 1×/1.5× the difference from source is subtle; at 4× it reads as clean scaled pixel art with rounded corners, no invented detail. Full review sheets are derived game art (review only); all baseline frames stay in scratch.

## 5. Output layout, size and proposed pack layout (step 4 / brief layout note)

Current scratch layout (generated by `sprite_baseline.py`, complete and reviewable):

```text
~/hd-exp/sprite-baseline/
  READY                                  written last
  inventory.json                         full BAM inventory + run/verification summary
  ~/hd-exp/sprite-baseline-metrics.json  repo metrics copy
  bifs/<BIF_STEM>/
    <BIF_STEM>.manifest.json             per-BIF counts, verification, resource index
    <RESOURCE>/
      manifest.json                      conventions = pilot sample manifests: cycles/LUT,
                                         frame_entry, 1x centres + center_x4/center_y4,
                                         union_canvas (1x + x4), palette sha256, frame sha256,
                                         verification per frame, flags/oddities
      palette.pal                        raw 1024-byte BGRA BAM palette (byte-identical)
      <sequence>/cycleCC_dirDD/frame_NN.idx  x4 indexed uint8, width_x4*height_x4 bytes
```

- 2,001,718 files / 142,644 directories; **logical `.idx` bytes 57.10 GB** (1,985,604 slots × 16× source px; source slot px 3.569 B), **unique frame-entry bytes 33.17 GB** (924,130 unique entries; duplicate cycle slots within a resource are hard-linked to the first entry), plus 2.23 GB manifests + 8.2 MB palettes; `du -sh ~/hd-exp/sprite-baseline` = **35 GB**; ~161 GiB still free on the volume. No game-derived data is in git.
- **The duplication finding matters for pack sizing:** multi-block and character BAMs reference the same frame entry from many cycle slots (e.g. `CDMB1CA` has 270 entries but 2,196 exported slots; 1,061,474 duplicate slots overall). The generator computes EPX once per entry and hard-links duplicate slot files; manifest paths preserve the per-cycle convention.

**Proposed pack layout (proposal only — `pack/README.md` says no pack format exists yet; not invented as a format in this PR):**

```text
pack/sprites/
  inventory.json                       # BAM/sequence/frame inventory + hashes (self-describing)
  <BIF_STEM>/<RESOURCE>/
    manifest.json                      # cycles/LUT, 1x + x4 centres & union canvas, palette hash,
                                       # frame entry list (idx path + sha256), flags
    palette.pal                        # raw 1024-byte BAM palette
    entries/<frame_entry:05d>.idx      # x4 indexed frame payload, one per unique entry
```
Rationale: keep the manifest+palette+indexed-payload contract already used in scratch, but address payloads by `frame_entry` (not duplicated per cycle slot) so a distributed pack is ~33 GB instead of 57 GB; the engine/pack loader resolves a cycle slot to `(frame_entry, width_x4, height_x4, center_x4, center_y4)` and keeps logical anchors in 1× space (`center_x_x4 = 4 × center_x`, etc.). Clear/transparent rules stay index 0 / index 1; false-colour palettes and the 7×12 ranges are unchanged; a per-creature/override manifest should let Blender render replacements shadow the baseline asset without changing the logical cycles/anchor contract, with provenance/version fields. Open questions for the pack-format owner: whether to deliver indexed blobs (recommended) or re-encode x4 BAM V1 with scaled widths/centres (16-bit fields fine, but engine draw-scale/level will need to understand ×4); mip/BOX presentation choice; fallback-to-1x when a baseline/HD asset is missing.

## 6. What remains (owner route items 2–3 + follow-ups)

1. **Item 2 — Blender renders** for the player characters first, then the most common monsters; each replaces the baseline creature by creature. Baseline stays the complete fallback for every unrendered creature.
2. **Item 3 — Wan-Animate motion transfer** driven by the Blender rig remains an experiment; not part of this baseline.
3. **Pack format + engine/pack loader:** decide the layout above (or BAM re-encode) and implement x4 indexed frame loading, scaled centres/anchors, runtime `SetRange`/palette behaviour, shadow/transparent handling and 1× fallback. This PR reserves `pack/review/sprite-pilot-1/baseline/` only for review sheets.
4. **Runtime/engine acceptance checks:** replay a baseline sprite (e.g. human fighter + axe, beetle) through the actual engine draw path with runtime palettes (`hmf_l` etc.) and BAM-derived cycles; compare canvas/centres/shadow against source; keep the `SetRange` invariant test alongside.
5. **Baseline follow-ups:** optionally baseline `ANMgen` effect BAMs if a later HD effect arm wants the same deterministic layer; review a wider creature sample visually; revisit the BOX-bit-exact roundtrip caveat/pack policy; keep `ANMweap` aligned with character body assets as Blender replacements arrive.

## 7. Reproduction

```sh
cd ~/source/iwd2r-hd-pack-worktrees/s52a
# full creature + weapon-layer baseline (resumable; ~17 min on 8 workers, 35 GB scratch):
~/hd-exp/venv/bin/python pipeline/sprite_baseline.py \
    --game ~/.local/share/iwd2r/game --out ~/hd-exp/sprite-baseline --jobs 8
# one BIF:
~/hd-exp/venv/bin/python pipeline/sprite_baseline.py --only ANMbeet \
    --out ~/hd-exp/sprite-baseline
# review sheets (writes repo pack/review/sprite-pilot-1/baseline/):
~/hd-exp/venv/bin/python pipeline/sprite_baseline_review.py
```

The game directory is read-only. No upscaler or generative model is used; EPX is deterministic NumPy, and `--jobs` only parallelises independent resources. `inventory.json` and per-resource manifests record hashes (`raw_sha256`, `decoded_bam_sha256`, `palette_sha256`, `idx_sha256`, `source_idx_sha256`) so any frame can be regenerated and checked.
