# HD-pack sprite pilot — frame/cycle inventory (part 1, issue #6)

**Generated:** 2026-12-21T07:33:49.174574+00:00  
**Issue:** thierbig/iwd2r-hd-pack#6 — *Sprite pilot: can upscaled creature animations hold up next to HD tiles?*  
**Branch:** `sprite/pilot-frames`  
**Policy:** `pipeline/fidelity.md` (creature/equipment animation row) and `~/source/iwd2r/docs/hd-plan.md` § *Sprites: the weak point, piloted first*  
**Samples (outside git):** `~/hd-exp/sprite-pilot/samples/`  
**Machine inventory:** `~/hd-exp/sprite-pilot/frames.json` (repo copy `pipeline/experiments/sprite-frames.json`)

**Status:** frame/cycle extraction only. The upscaler has **not** been run; sequencing (w28b) and normal maps (w28c) are the next arms. No game-derived images are in git; only this doc, the JSON inventory and the extractor script are committed.

## 1. Chosen creatures

| Creature | Animation ID | Anim class | Animations (frames/dir) | Directions | Palette |
|---|---|---|---|---|---|
| `human_fighter_axe` — Male human fighter (armor 1) with battle axe | 0x6100 FIGHTER_MALE_HUMAN | CGameAnimationTypeCharacter | walk (10; body + weapon_axe); attack_slash (14; body + weapon_axe) | 9 BAM cycles → 8 compass / 16 facings | 7 runtime colour ranges (false-colour) |
| `beetle` — Beetle (monster animation ID 0xE000) | 0xE000 Beetle | CGameAnimationTypeMonsterIcewind | walk (16; body); attack (13; body) | 5 BAM cycles → 8 compass / 16 facings | fixed real-colour palette |

- **`human_fighter_axe`** — Core player-character humanoid (the pilot sample's CDMB1G11 + WQLAXG1 walk already established the format). Has a full walk (10 frames) and a melee attack (14 frames) in all 9 BAM directions/16 facings, with separate body and axe layers that share one anchor. The palette uses the engine's 7 runtime colour ranges, so it exercises the palette-remap requirement (issue #6: 'keep the result palette-indexed so the colour ranges still work').
- **`beetle`** — Non-humanoid monster contrast to the palette-remapped humanoid: an IWD2-native 'MonsterIcewind' creature with clear 16-frame walk and 13-frame melee attack cycles in all 8 compass directions (5 BAM cycles + horizontal mirror), a single layer, and a fixed real-colour palette with no runtime colour-range substitution. It also tests per-direction frame-size changes (60x60 side-on to 80x45 for the W direction).

## 2. Cycle and direction model (facts from iwd2r source)

**`character`** — 16 engine facings (DIR_S=0, DIR_SW=2, DIR_W=4, DIR_NW=6, DIR_N=8, DIR_NE=10, DIR_E=12, DIR_SE=14, odd facings in between); 9 BAM direction cycles per sequence plus horizontal mirror for dir 9..15 (MIRROR_BAM=1 default).

- Formula: cycle = 9*m_currentBamSequence + dir for dir <= 8; 9*m_currentBamSequence - dir + 16 for dir 9..15 (CGameAnimationTypeCharacter::ChangeDirection, m_extendDirectionTest = DIR_N = 8).
- BAM cycle → compass: 0=S, 1=SSW, 2=SW, 3=SWW, 4=W, 5=NWW, 6=NW, 7=NNW, 8=N
- 8 compass dirs → BAM cycle: S=0, SW=2, W=4, NW=6, N=8, NE=6, E=4, SE=2
- Mirror: NE/E/SE (and NNE/NEE/SEE/SSE) reuse the NW/W/SW/... cycles horizontally mirrored; mirroring flips the x axis, so a normal map's x component flips sign too.

**`icewind_monster`** — 16 engine facings; 5 BAM direction cycles per sequence (S, SW, W, NW, N) plus horizontal mirror for the other half (MIRROR_BAM=1 default).

- Formula: bam_direction = facing // 2 for facing 0..9; (17 - facing) % 16 // 2 for facing 10..15 (CGameAnimationTypeMonsterIcewind::ChangeDirection, m_extendDirectionTest = DIR_NNE = 9). The *E extension BAMs (8 cycles, 0..4 empty) are only loaded when MIRROR_BAM=0 and are not exported.
- BAM cycle → compass: 0=S, 1=SW, 2=W, 3=NW, 4=N
- 8 compass dirs → BAM cycle: S=0, SW=1, W=2, NW=3, N=4, NE=3, E=2, SE=1
- Mirror: NE/E/SE reuse the NW/W/SW cycles horizontally mirrored; mirroring flips the x axis, so a normal map's x component flips sign too.

Source anchors: `CGameAnimationTypeCharacter.cpp` (`SetSequence`, `ChangeDirection`), `CGameAnimationTypeMonsterIcewind.cpp` (`SetSequence`, `ChangeDirection`), `CGameSprite.cpp` (`SEQ_*`, attack variant choice), `CVidPalette.cpp` (`SetRange` = `p + 12*range + 4`), `CVidCell.cpp` (`GetFrame` resets out-of-range sequences to 0 and wraps `nFrames`).

Humanoid attack variants: `CGameSprite::SetSequence(SEQ_ATTACK)` chooses slash/backslash/jab from the weapon probabilities; the three body+weapon pairs are `CDMB1A1`+`WQLAXA1`, `CDMB1A3`+`WQLAXA3`, `CDMB1A5`+`WQLAXA5`. Only the slash pair (A1) is exported here. The beetle (0xE000) has attack bits clear so all three map to `MBETA1`.

## 3. Frame inventory

### `human_fighter_axe` — Male human fighter (armor 1) with battle axe

Sample directory: `~/hd-exp/sprite-pilot/samples/human_fighter_axe/`

**walk** — game sequence `CGAMESPRITE_SEQ_WALK (10)`

CGameAnimationTypeCharacter::SetSequence(10) sets m_currentBamSequence = 0 and the G11 resref; the engine reads cycles 0..8. The walk BAM also carries cycles 9..98 (other sequence slots) which the engine does not use for this file; they are listed but not exported.

- **CDMB1G11** (body) — source `key:data/ANMchar.bif` (BAMC, 47954 B raw / 91990 B decoded BAM, 846 entries, 99 cycles, 90 exported entries, transparent=0, shadow=1)

| BAM cycle | dir | compass | frames | LUT start | LUT entries | frame sizes (w x h) | centre range (x, y) | union canvas |
|---:|---:|---|---:|---:|---|---|---|---|
| 0 | 0 | S | 10 | 0 | 43..52 (0 null) | 27-33 x 39-45 | 14..17, 30..34 | 33x45 @(17,34) |
| 1 | 1 | SSW | 10 | 10 | 137..146 (0 null) | 26-33 x 39-45 | 13..17, 30..34 | 33x45 @(17,34) |
| 2 | 2 | SW | 10 | 20 | 231..240 (0 null) | 22-34 x 39-46 | 11..17, 31..34 | 34x46 @(17,34) |
| 3 | 3 | SWW | 10 | 30 | 325..334 (0 null) | 21-33 x 40-48 | 11..15, 32..35 | 33x48 @(15,35) |
| 4 | 4 | W | 10 | 40 | 419..428 (0 null) | 22-33 x 43-46 | 11..13, 33..35 | 33x47 @(13,35) |
| 5 | 5 | NWW | 10 | 50 | 513..522 (0 null) | 24-34 x 44-48 | 11..14, 34..36 | 35x48 @(14,36) |
| 6 | 6 | NW | 10 | 60 | 607..616 (0 null) | 21-34 x 45-49 | 10..16, 35..37 | 34x50 @(16,37) |
| 7 | 7 | NNW | 10 | 70 | 701..710 (0 null) | 23-35 x 43-52 | 11..17, 36..37 | 35x52 @(17,37) |
| 8 | 8 | N | 10 | 80 | 795..804 (0 null) | 27-33 x 45-53 | 14..16, 36..37 | 33x53 @(16,37) |

  Directory pattern: `CDMB1G11/walk/cycleCC_dirDD/frame_NN.{png,idx}` (CC = BAM cycle 2-digit, DD = BAM direction 2-digit).

- **WQLAXG1** (weapon_axe) — source `key:data/ANMweap.bif` (BAMC, 38188 B raw / 67774 B decoded BAM, 846 entries, 99 cycles, 90 exported entries, transparent=0, shadow=1)
  - drawn over the body at the same anchor (Offset is origin - frame centre for both layers); same 10 frames per cycle as the body walk.

| BAM cycle | dir | compass | frames | LUT start | LUT entries | frame sizes (w x h) | centre range (x, y) | union canvas |
|---:|---:|---|---:|---:|---|---|---|---|
| 0 | 0 | S | 10 | 0 | 84..93 (0 null) | 2-5 x 14-18 | 11..14, 19..25 | 7x22 @(14,25) |
| 1 | 1 | SSW | 10 | 10 | 178..187 (0 null) | 8-13 x 13-20 | 17..22, 22..30 | 17x23 @(22,30) |
| 2 | 2 | SW | 10 | 20 | 272..281 (0 null) | 15-20 x 11-16 | 19..28, 27..29 | 24x17 @(28,29) |
| 3 | 3 | SWW | 10 | 30 | 366..375 (0 null) | 14-25 x 7-11 | 17..30, 28..30 | 28x11 @(30,30) |
| 4 | 4 | W | 10 | 40 | 460..469 (0 null) | 15-25 x 5-7 | 14..28, 29..35 | 38x13 @(28,35) |
| 5 | 5 | NWW | 10 | 50 | 554..563 (0 null) | 13-22 x 5-8 | 8..23, 30..39 | 36x14 @(23,39) |
| 6 | 6 | NW | 10 | 60 | 648..657 (0 null) | 2-17 x 3-15 | -8..15, 26..42 | 29x20 @(15,42) |
| 7 | 7 | NNW | 10 | 70 | 742..751 (0 null) | 2-8 x 2-11 | -7..-5, 29..33 | 8x14 @(-5,33) |
| 8 | 8 | N | 10 | 80 | 836..845 (0 null) | 2-4 x 2-19 | -9..-8, 22..41 | 4x25 @(-8,41) |

  Directory pattern: `WQLAXG1/walk/cycleCC_dirDD/frame_NN.{png,idx}` (CC = BAM cycle 2-digit, DD = BAM direction 2-digit).

**attack_slash** — game sequence `CGAMESPRITE_SEQ_ATTACK_SLASH (11)`

CGameSprite::SetSequence(SEQ_ATTACK) picks slash / backslash / jab randomly from the weapon's attack probabilities; all three have the same shape. Only the slash pair (CDMB1A1 + WQLAXA1) is exported; the alternatives are CDMB1A3+WQLAXA3 (backslash) and CDMB1A5+WQLAXA5 (jab).

- **CDMB1A1** (body) — source `key:data/ANMchar.bif` (BAMC, 62983 B raw / 114394 B decoded BAM, 135 entries, 9 cycles, 126 exported entries, transparent=0, shadow=1)
  - CDMB1A1 has 135 entries in 9 cycles; each cycle's LUT steps by 15 while using 14 entries (one unreferenced placeholder entry between cycles).

| BAM cycle | dir | compass | frames | LUT start | LUT entries | frame sizes (w x h) | centre range (x, y) | union canvas |
|---:|---:|---|---:|---:|---|---|---|---|
| 0 | 0 | S | 14 | 0 | 0..13 (0 null) | 24-32 x 36-55 | 9..20, 21..43 | 40x64 @(20,43) |
| 1 | 1 | SSW | 14 | 14 | 15..28 (0 null) | 20-27 x 39-56 | 11..18, 20..45 | 32x65 @(18,45) |
| 2 | 2 | SW | 14 | 28 | 30..43 (0 null) | 20-28 x 39-56 | 12..21, 20..46 | 30x66 @(21,46) |
| 3 | 3 | SWW | 14 | 42 | 45..58 (0 null) | 20-31 x 38-56 | 12..26, 20..46 | 37x65 @(26,46) |
| 4 | 4 | W | 14 | 56 | 60..73 (0 null) | 23-32 x 35-54 | 14..28, 22..45 | 42x59 @(28,45) |
| 5 | 5 | NWW | 14 | 70 | 75..88 (0 null) | 26-36 x 35-51 | 12..26, 26..43 | 42x53 @(26,43) |
| 6 | 6 | NW | 14 | 84 | 90..103 (0 null) | 26-37 x 35-51 | 12..27, 29..44 | 46x51 @(27,44) |
| 7 | 7 | NNW | 14 | 98 | 105..118 (0 null) | 26-36 x 36-51 | 12..24, 32..45 | 44x54 @(24,45) |
| 8 | 8 | N | 14 | 112 | 120..133 (0 null) | 23-31 x 38-49 | 11..18, 33..44 | 38x55 @(18,44) |

  Directory pattern: `CDMB1A1/attack_slash/cycleCC_dirDD/frame_NN.{png,idx}` (CC = BAM cycle 2-digit, DD = BAM direction 2-digit).

- **WQLAXA1** (weapon_axe) — source `key:data/ANMweap.bif` (BAMC, 7216 B raw / 12003 B decoded BAM, 135 entries, 9 cycles, 126 exported entries, transparent=0, shadow=1)
  - drawn over the body at the same anchor; same 14 frames per cycle as the body attack.

| BAM cycle | dir | compass | frames | LUT start | LUT entries | frame sizes (w x h) | centre range (x, y) | union canvas |
|---:|---:|---|---:|---:|---|---|---|---|
| 0 | 0 | S | 14 | 0 | 0..13 (0 null) | 2-20 x 7-25 | -2..32, -3..71 | 38x96 @(32,71) |
| 1 | 1 | SSW | 14 | 14 | 15..28 (0 null) | 3-23 x 7-26 | 4..31, 2..73 | 41x97 @(31,73) |
| 2 | 2 | SW | 14 | 28 | 30..43 (0 null) | 2-23 x 2-24 | -3..37, 5..75 | 60x91 @(37,75) |
| 3 | 3 | SWW | 14 | 42 | 45..58 (0 null) | 2-25 x 2-24 | -10..48, 11..76 | 81x80 @(48,76) |
| 4 | 4 | W | 14 | 56 | 60..73 (0 null) | 6-28 x 5-24 | -15..50, 11..76 | 89x70 @(50,76) |
| 5 | 5 | NWW | 14 | 70 | 75..88 (0 null) | 5-27 x 6-23 | -18..45, 24..74 | 85x64 @(45,74) |
| 6 | 6 | NW | 14 | 84 | 90..103 (0 null) | 1-25 x 1-25 | -20..80, 29..80 | 73x51 @(35,71) |
| 7 | 7 | NNW | 14 | 98 | 105..118 (0 null) | 1-21 x 1-29 | -18..80, 29..80 | 53x51 @(21,67) |
| 8 | 8 | N | 14 | 112 | 120..133 (0 null) | 1-23 x 1-29 | -16..80, 20..80 | 29x54 @(-4,64) |

  All-transparent placeholder frames (1x1, centre (80,80), weapon hidden this frame; excluded from the union canvas, draw nothing): cycle 6 frame(s) [8], cycle 7 frame(s) [8], cycle 8 frame(s) [7].

  Directory pattern: `WQLAXA1/attack_slash/cycleCC_dirDD/frame_NN.{png,idx}` (CC = BAM cycle 2-digit, DD = BAM direction 2-digit).

### `beetle` — Beetle (monster animation ID 0xE000)

Sample directory: `~/hd-exp/sprite-pilot/samples/beetle/`

**walk** — game sequence `CGAMESPRITE_SEQ_WALK (10)`

MonsterIcewind::SetSequence(10) selects the MBETWK BAM; ChangeDirection sets cycle = dir//2 (or mirror), so cycles 0..4 are the five half-compass directions.

- **MBETWK** (body) — source `key:data/ANMbeet.bif` (BAMC, 89464 B raw / 157331 B decoded BAM, 80 entries, 5 cycles, 80 exported entries, transparent=0, shadow=1)

| BAM cycle | dir | compass | frames | LUT start | LUT entries | frame sizes (w x h) | centre range (x, y) | union canvas |
|---:|---:|---|---:|---:|---|---|---|---|
| 0 | 0 | S | 16 | 0 | 0..15 (0 null) | 59-62 x 59-61 | 29..31, 28..29 | 63x61 @(31,29) |
| 1 | 1 | SW | 16 | 16 | 16..31 (0 null) | 76-81 x 54-60 | 38..40, 28..33 | 82x61 @(40,33) |
| 2 | 2 | W | 16 | 32 | 32..47 (0 null) | 78-86 x 44-47 | 42..45, 23..24 | 86x47 @(45,24) |
| 3 | 3 | NW | 16 | 48 | 48..63 (0 null) | 75-82 x 57-63 | 35..38, 30..32 | 82x63 @(38,32) |
| 4 | 4 | N | 16 | 64 | 64..79 (0 null) | 60-65 x 59-66 | 29..33, 34..37 | 66x67 @(33,37) |

  Directory pattern: `MBETWK/walk/cycleCC_dirDD/frame_NN.{png,idx}` (CC = BAM cycle 2-digit, DD = BAM direction 2-digit).

**attack** — game sequence `CGAMESPRITE_SEQ_ATTACK (0) -> A1`

For animation ID 0xE000 the attack probability bits 2 and 8 are clear, so attack, backslash and jab all resolve to the single MBETA1 BAM.

- **MBETA1** (body) — source `key:data/ANMbeet.bif` (BAMC, 80107 B raw / 131096 B decoded BAM, 65 entries, 5 cycles, 65 exported entries, transparent=0, shadow=1)

| BAM cycle | dir | compass | frames | LUT start | LUT entries | frame sizes (w x h) | centre range (x, y) | union canvas |
|---:|---:|---|---:|---:|---|---|---|---|
| 0 | 0 | S | 13 | 0 | 0..12 (0 null) | 59-61 x 55-62 | 29..30, 28..30 | 62x62 @(30,30) |
| 1 | 1 | SW | 13 | 13 | 13..25 (0 null) | 75-81 x 52-55 | 35..38, 28..29 | 81x55 @(38,29) |
| 2 | 2 | W | 13 | 26 | 26..38 (0 null) | 74-84 x 44-52 | 36..48, 23..29 | 87x52 @(48,29) |
| 3 | 3 | NW | 13 | 39 | 39..51 (0 null) | 71-78 x 53-78 | 32..37, 23..50 | 78x81 @(37,50) |
| 4 | 4 | N | 13 | 52 | 52..64 (0 null) | 61-63 x 55-83 | 31..32, 28..58 | 63x86 @(32,58) |

  Directory pattern: `MBETA1/attack/cycleCC_dirDD/frame_NN.{png,idx}` (CC = BAM cycle 2-digit, DD = BAM direction 2-digit).

## 4. Palettes, colour ranges, shadow

| Resource | Raw SHA-256 | Decoded BAM SHA-256 | Palette SHA-256 | Palette model | Entry 0 (transparent) | Entry 1 (shadow) |
|---|---|---|---|---|---|---|
| `CDMB1G11` | `f852b70c92d8151e6c4376ea208d7fe916451e43201f0126413296e7aeaa63a7` | `102d641f88242e0a1d19e45025a827c1dfff13d8e0c70e5ac475a218cd4839c7` | `959dff6f9f27810a60fb201059132c04db54bc6b6ec06d02ffbce55d3acc79a3` | false_color_ranges | (0, 255, 0) | (0, 0, 0) |
| `WQLAXG1` | `b6f4d9555aeeb9e061104a4a1ba61bff30891cfb8e6837366b9ce82da40efb88` | `17b7633585ef9adc2ae14b99efa9915b8064198bf01c2184557e3b451f5b78a9` | `959dff6f9f27810a60fb201059132c04db54bc6b6ec06d02ffbce55d3acc79a3` | false_color_ranges | (0, 255, 0) | (0, 0, 0) |
| `CDMB1A1` | `22e2b289e8e9b10a6e9b0eccc3b4c935700fda7e4708226b71d82a8c1a56418e` | `da62acca20f775e037a47c9dda339a076c150a2249ca418f00d06483ea926a72` | `959dff6f9f27810a60fb201059132c04db54bc6b6ec06d02ffbce55d3acc79a3` | false_color_ranges | (0, 255, 0) | (0, 0, 0) |
| `WQLAXA1` | `b84f0239e09ad31fb8d452e9ea025eca11315a363dab01aaea8bcbfee1490819` | `aa2b369bf4779bf77456f7f2ccabe93a45c2f7aca36996973eb3400ca7bec61b` | `959dff6f9f27810a60fb201059132c04db54bc6b6ec06d02ffbce55d3acc79a3` | false_color_ranges | (0, 255, 0) | (0, 0, 0) |
| `MBETWK` | `f712a3653939bc51fe8725b60a087948459ff5204f59c5ccf5b520a5a0df9288` | `02cc5c6c9cdb48ff84eac1dbd0213ddef2a25fd55ba139eac0e06e3a6a6eec0a` | `59cd6d5ee21c3913e7d92a1ce090c0146a2ae83642446b3c2ae0dd8cc3876fc4` | fixed | (0, 255, 0) | (0, 0, 0) |
| `MBETA1` | `a277dcef37e3517423d23da420777614873aa1270deab3ffb552214c7ab35809` | `8b036769974982bd6189472713235f3ad88aae84e3b1c25dc0465a625a81accc` | `09e4fe9604851f053dd04cec145fe5cc0062ae306c9158cd148b881013ea0c7a` | fixed | (0, 252, 0) | (0, 0, 0) |

**Humanoid false-colour ranges (`CDMB1G11`, `WQLAXG1`, `CDMB1A1`, `WQLAXA1`).** 256-entry palette; index 0 is transparent (green key), index 1 is the black shadow blob. Indices 4..87 are seven 12-entry ranges whose values are replaced at run time by `CVidPalette::SetRange(range, value, masterBitmap)`:

| Range | Name | Indices |
|---:|---|---|
| 0 | metal | 4..15 |
| 1 | minor_cloth | 16..27 |
| 2 | main_cloth | 28..39 |
| 3 | skin | 40..51 |
| 4 | leather | 52..63 |
| 5 | armor | 64..75 |
| 6 | hair | 76..87 |

The exported PNGs show the raw key palette (white/cyan/magenta/yellow/red/blue/green gradients), **not** final game colours. Indices 2-3 are fixed orange entries; indices 88..255 are fixed palette entries (greys/coloured details) not remapped by the seven ranges.

Index usage over the exported frames (pixel counts):

| Resource | transparent (0) | shadow (1) | fixed 2-3 | ranges 4-87 | metal | minor_cloth | main_cloth | skin | leather | armor | hair | fixed 88-255 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `CDMB1G11` | 50794 | 15595 | 0 | 39946 | 2686 | 3355 | 15038 | 4071 | 10050 | 0 | 4746 | 10122 |
| `WQLAXG1` | 7752 | 0 | 0 | 2734 | 898 | 0 | 0 | 0 | 211 | 1625 | 0 | 403 |
| `CDMB1A1` | 59493 | 17851 | 0 | 58625 | 4178 | 4200 | 21675 | 6562 | 15820 | 0 | 6190 | 14080 |
| `WQLAXA1` | 15918 | 0 | 0 | 4525 | 1799 | 0 | 0 | 0 | 333 | 2393 | 0 | 695 |
| `MBETWK` | 193415 | 29568 | n/a | n/a | — | — | — | — | — | — | — | n/a |
| `MBETA1` | 155234 | 24773 | n/a | n/a | — | — | — | — | — | — | — | n/a |

**Beetle (`MBETWK`, `MBETA1`).** Fixed real-colour 256-entry palette (no runtime colour ranges; `m_falseColor = FALSE` in `CGameAnimationTypeMonsterIcewind`). Entry 0 is the transparent colour (near-green; transparency comes from the header index 0, not a green key); entry 1 is black shadow; entries 2..4 are the dark near-black separators `(1,0,0)`, `(0,1,0)`, `(0,0,1)`.

All six BAMs round-trip decode → re-encode → BAMC byte-identically (`bamc_roundtrip_byte_identical: true`).

## 5. Output layout and file formats

```text
~/hd-exp/sprite-pilot/
  frames.md, frames.json          this inventory
  samples/
    READY                         marker written last
    <creature>/
      manifest.json               cycles/LUT, centres, palettes, hashes
      palettes/<RESOURCE>.pal     raw 1024-byte BGRA BAM palette
      <RESOURCE>/<anim>/cycleCC_dirDD/
        frame_NN.png              RGBA 8-bit, 1x native frame
        frame_NN.idx              raw uint8 palette indices, w*h bytes
```

- `frame_NN` is the Nth frame of the cycle's LUT in playback order; `frame_entry` in the manifest is the BAM frame-table entry index. Within the exported cycles of all six resources, every LUT slot maps to a distinct frame entry (`duplicate_frame_entries_in_exported_cycles: 0`); unused placeholder entries in the BAM tables are not exported.
- `.idx` is row-major `width*height` bytes; frame `width`, `height`, `center_x`, `center_y` are in the manifest and `frames.json`.
- PNG convention matches the pilot-1 samples: transparent index 0 → alpha 0; every other index (including index 1 black shadow) → alpha 255 with the BAM palette RGB; transparent pixel RGB is palette entry 0 (green key). 1× logical pixels.
- Layer alignment: body and axe frames are drawn at the same anchor `(anchor_x - center_x, anchor_y - center_y)`; the weapon is drawn on top. Per-cycle union canvases are given in the table above and in each cycle's `union_canvas` (left/top/right/bottom relative to the anchor; `origin_x = -left`, `origin_y = -top`).
- `sha256` for every frame's `.idx` and `.png`, and for each raw resource / decoded BAM / palette, are in `frames.json` and the per-creature `manifest.json`.

## 6. Open questions for the sequencing and normal-map arms

1. Canvas and centring: frames do NOT share a canvas. Every frame has its own width/height and signed centre; the engine draws it at (anchor_x - centre_x, anchor_y - centre_y). Per-cycle union canvases (origin_x/origin_y = anchor position in the union canvas) are recorded in manifest.json, but the sequencing/normal-map arms must pick one convention (upscale native-size frames then place by centre, or pad each cycle onto its union canvas before inference) and use it identically for RGB, alpha, shadow and normals.
2. Direction count and mirroring: humanoid exports 9 BAM cycles (S..N in 22.5 degree steps, covering all 16 engine facings via mirror) and the beetle exports 5 cycles (S, SW, W, NW, N, covering 16 facings via mirror). NE/E/SE are processed as horizontally flipped copies of NW/W/SW; for normal maps the x component must flip sign on mirrored directions, and any lighting test must respect the mirror rather than treating the copy as new art.
3. Humanoid attack variants: the game picks slash (A1), backslash (A3) or jab (A5) at random per swing, each body+weapon pair with 14 frames per direction. Only A1 is exported here; the pilot needs to say whether one variant represents the class or all three must be processed.
4. Layers: the humanoid body and axe are separate BAMs with the same anchor; the axe is drawn over the body at the same frame index. Both carry the false-colour key palette. Decide whether the sequence model sees body and weapon as separate sequences/composites, and how the normal map is combined (do not bake the weapon into the body's normal map if they need independent remapping/palettes).
5. Palette-remap slots: humanoid palettes are false-colour keys. Indices 4..87 are 7 x 12-entry runtime colour ranges (0 metal, 1 minor cloth, 2 main cloth, 3 skin, 4 leather, 5 armor, 6 hair) whose colours are replaced from the master palette at run time; index 0 is transparent (palette entry (0,255,0) green key), index 1 is the black shadow, and the remaining fixed entries (2, 3, 88..255) are hard-coded. The exported RGBA PNGs show the key palette, not final in-game colour. Any upscale that stays palette-indexed must preserve range membership (and blends between ranges), and review sheets need runtime palettes (>=6 plus tint/fade) before judging colour.
6. Beetle palette: fixed real-colour palette, no runtime colour ranges (m_falseColor = FALSE); index 0 transparent, index 1 black shadow. It can be reviewed in true colour directly.
7. Shadow handling: index 1 is opaque black in the RGBA PNGs (as in the pilot-1 samples). Pilot 1 removed index-1 pixels from RGB inference and re-ran the mask separately; per-frame shadow_px counts are in the manifest. The sequencing/normal-map arms should agree on whether the blob shadow is excluded from RGB/depth inference or replaced by a contact shadow.
8. Sequence grouping and temporal review: frame counts are humanoid walk 10, humanoid attack 14, beetle walk 16, beetle attack 13, per direction. Decide the unit fed to a video/sequence model (one direction cycle at a time vs all directions together; whether loop wrap is included) and how to measure static-frame flicker across the cycle. BAM V1 stores no frame durations; timing comes from the engine animation code, so do not infer playback rate from these files.
9. Normal maps per animation: map estimate should be anchored to the same reused body/weapon geometry across the cycle to avoid per-frame flicker; the tiny 1x frame sizes (humanoid body ~20-35 x 35-56 px; beetle ~59-82 x 44-83 px) mean a 4x master is the practical working size before BOX downsampling to the delivery scale.
10. Review sheets: composite layers at original centres over the assembled AR1000 crop / upscaled tiles at 1x, 1.5x and 2x. Humanoid frames need true runtime palettes before colour judging; the green transparent RGB in the PNGs is the palette key, not a fringe colour.
11. Blank weapon frames: WQLAXA1 (attack_slash, cycles 6, 7, 8) contains one 1x1 fully transparent frame per affected cycle with centre (80,80) (cycle 6 frame 8 / entry 98; cycle 7 frame 8 / entry 113; cycle 8 frame 7 / entry 127). It is a 'weapon hidden this frame' placeholder, not a drawable 80px-offset frame: the exported PNG/.idx are 1x1 transparent, each cycle's union_canvas excludes all-transparent frames, and frame records flag placeholder_1x1/all_transparent. Sequence and normal arms must treat these as blank frames (render nothing) and not let the (80,80) centre inflate the canvas. No other exported resource has all-transparent frames.

## 7. Reproduction

```sh
cd ~/source/iwd2r-hd-pack-worktrees/s28a/pipeline
~/hd-exp/venv/bin/python extract_sprite_frames.py \
    --game ~/.local/share/iwd2r/game \
    --out ~/hd-exp/sprite-pilot \
    --doc-dir ~/source/iwd2r-hd-pack-worktrees/s28a/pipeline/experiments
```

The game directory is opened read-only. No upscaler is invoked.
