# IWD2 interface pack — first batch (issue #46)

Derived from Icewind Dale II's own interface art (fan work, non-commercial, free, not for sale; only useful with your own copy of the game).

## Layout

- `NAME.HDM` — a MOS picture (panel or screen) at 4x, in iwd2r's HD pack format (`pack_ui.py`).
- `NAME.HDB` — a BAM button/icon set at 4x, in iwd2r's HD pack format.
- Put this folder in a pack as `<pack>/ui/` and select it with iwd2r's `Program Options/HD Pack=<folder>`. A picture that is missing keeps the game's own art, so this batch can be installed beside later ones.

## Summary

- **162 of 4564 interface pictures** (18 panels + 16 `GBTNMED` + 128 unique `GUIBTACT` pictures) in **20 files**, 112 MB.
- Files: 18 `.HDM` panels/screens + 2 `.HDB` button sets (`GBTNMED.HDB` 16 frames, `GUIBTACT.HDB` 240 frames from the 128 unique pictures).
- All are exactly 4x the game's size and 8-bit RGB (or RGBA for `GUIINV08` and `GUISTBSB`, whose holes keep smooth 4x alpha).
- Recipe: mirror-pad 16 px -> SeedVR2 7B INT8 x4 (seed 959948902156062, euler/simple 1 step, cfg 1.0, denoise 1.0, tile 512/128, colour correction none) -> PST `true_colours` (sigma 2.0 source px) -> crop. Buttons were upscaled as two mirror-padded sheets (4x4 for `GBTNMED`, 16x8 for `GUIBTACT`), which beat individual upscales on every sample metric.
- SeedVR2 outputs are derived game art with an Apache-2.0 model and are generative (added stone/metal grain and scratches are invented, not recovered); review sheets are in `pack/review/ui/`, the report in `pipeline/experiments/ui-first-batch.md`, and the script in `pipeline/ui_upscale_seedvr2.py`. Human in-game review is still advised before release.

## Credits

| source | pictures | credit |
|---|---:|---|
| local IWD2 game data (`GUIINV.MOS`, `GUIW08/GUIW10`, `GUI*`, `STON10*.MOS`, `GBTNMED.BAM`, `GUIBTACT.BAM`) | 162 | IWD2 original upscaled with SeedVR2 7B INT8 + PST colour correction (derived game art) |
