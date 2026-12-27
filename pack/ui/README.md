# IWD2 interface pack — batches 1, 2 and 3 (issue #46)

Derived from Icewind Dale II's own interface art (fan work, non-commercial, free, not for sale; only useful with your own copy of the game).

## Layout

- `NAME.HDM` — a MOS picture (panel or screen) at 4x, in iwd2r's HD pack format (`pack_ui.py`).
- `NAME.HDB` — a BAM button/icon set at 4x, in iwd2r's HD pack format (`pack_ui.py`).
- Put this folder in a pack as `<pack>/ui/` and select it with iwd2r's `Program Options/HD Pack=<folder>`. A picture that is missing keeps the game's own art, so any batch can be installed alone.

## Summary

- **4404 of 4564 interface pictures** in **2270 files**, 1108 MB:
  - **Batch 1** (`pipeline/experiments/ui-first-batch.md`): 162 pictures in 20 files, 112 MB — 18 `.HDM` panels/screens + 2 `.HDB` button sets (`GBTNMED`, `GUIBTACT`). Unchanged from PR #49.
  - **Batch 2** (`pipeline/experiments/ui-second-batch.md`): **1249 of 4564 pictures in 173 files, 363 MB** — the rest of folders `1-world` and `2-screens`: 54 panels/screens (55 `.HDM`; `GUIERR2B` feeds `GUIERR2B.MOS` and `GUIERR1B.MOS`) + 1195 BAM pictures (118 `.HDB`, including `TOGGLE`/`GBTNPERM` built from the shared `GBTNOPT3` pictures), 13.25 MP at 1x.
  - **Batch 3** (`pipeline/experiments/ui-third-batch.md`): **2993 of 4564 pictures in 2077 files, 633 MB** — `3-start` (102 new pictures; `START` was already batch 1), `7-loading` (34), `4-items` (2469 item bag+dragged icons, 1277 sets, 24 sheets; each pair's bag and dragged frames stay in one sheet), `5-spells` (385 on 2 sheets) and world maps `WMAP1`–`WMAP3` (3): 48 new start panels + 27 loading panels + 3 world maps + 2915 BAM pictures in 28 sheets; 81 `.HDM` (incl. shared `GMPNMODB`, `GUIGATYP`, `GTRSCRN`) + 1996 `.HDB` (incl. shared item/spell BAM names and `GTREAS03`), 23.31 MP at 1x.
- All are exactly 4x the game's size and 8-bit RGB (or RGBA where the original has holes, with smooth 4x alpha from the 1x mask, bicubic x4).
- Recipe: mirror-pad 16 px -> SeedVR2 7B INT8 x4 (seed 959948902156062, euler/simple 1 step, cfg 1.0, denoise 1.0, tile 512/128, colour correction none) -> PST `true_colours` (sigma 2.0 source px) -> crop. Panels run as one crop (1152 px crop limit / 128 px overlap for bigger pictures).
- Small BAM pictures were upscaled on mirror-padded sheets: all frames of one BAM set stay together in one sheet, in frame order, side by side (for items the bag `-000` and dragged `-001` pictures of one item are one set on one sheet). Each cell is padded 8 px; transparent-background pictures (`holes=yes`: `CURSORS`, `GCOMMBTN`, `CGEAR`, spell school animations, item icons, spells, etc.) are padded with their own edge colour (median RGB of the opacity boundary ring), not a shared hole colour, and keep the extractor's nearest-colour fill under holes; RGB cells are mirror-padded; alpha is the 1x mask bicubic x4.
- **Bitmap font glyphs** (`NUMFONT`, `NUMBER`, `NUMBER2`, `NUMBER3`, `CAROT`: 51 tiny 2–13 px glyph pictures, already in `1-world`/`2-screens`) are **exact 4x nearest**, not SeedVR2: the model smeared the 1 px glyph patterns and drifted colour; `fidelity.md` forbids AI-upscaled text.
- SeedVR2 outputs are derived game art with an Apache-2.0 model and are generative (added stone/metal grain, scratches, painterly relief and cleaned-up dithering are invented, not recovered); review sheets are in `pack/review/ui/` (`b2_*.png` batch 2, `b3_*.png` batch 3), the reports in `pipeline/experiments/ui-first-batch.md`, `ui-second-batch.md` and `ui-third-batch.md`, and the scripts in `pipeline/ui_upscale_seedvr2.py`, `pipeline/ui_second_batch_seedvr2.py` and `pipeline/ui_third_batch_seedvr2.py`. Human in-game review is still advised before release.

## Credits

| source | pictures | credit |
|---|---:|---|
| local IWD2 game data (`GUIINV.MOS`, `GUIW08/GUIW10`, `GUI*`, `STON10*.MOS`, `GBTNMED.BAM`, `GUIBTACT.BAM`) | 162 | IWD2 original upscaled with SeedVR2 7B INT8 + PST colour correction (derived game art) |
| local IWD2 game data (rest of `1-world` + `2-screens`: `STONSLOT`, `GCOMMBTN`, `CGEAR`, `CURSORS`, `CURSARW`, `GBTN*`, `GUIST*`, `CONT*`, panels `GUI*`/`GOP*`/`GMWD*`/`GUIRLVL*`, spell school `*CG` animations, status/font BAMs) | 1249 | IWD2 original: 1198 upscaled with SeedVR2 7B INT8 + PST colour correction (derived game art); 51 bitmap font glyph pictures exact 4x nearest |
| local IWD2 game data (batch 3: `3-start` character creation/start screens and buttons `MMTRCHB`/`GBTNLRG3`; `7-loading` LOAD/loading screens, bars, `SKULANIM`/`GTREAS02`; `4-items` item bag+dragged icons; `5-spells` spell icons; `WMAP1`–`WMAP3` world maps) | 2993 | IWD2 original upscaled with SeedVR2 7B INT8 + PST colour correction (derived game art) |
