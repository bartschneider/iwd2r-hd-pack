# IWD2 portrait pack — all 83 portraits

Derived from Icewind Dale II's own portrait art (fan work, non-commercial, free, not for sale; only useful with your own copy of the game).

## Layout

- `<ID>_L.BMP` — 420x660, 24-bit uncompressed BMP (large / character-record portrait).
- `<ID>_S.BMP` — 168x168, 24-bit uncompressed BMP (the party's portrait beside the action bar). Four times the game's 42x42. The game's small picture is a close-up of the large one, so this is the same close-up cut from `<ID>_L.BMP`, with the small one's mean colour and contrast (`pipeline/portrait_small.py`).
- Keys are the original `ARTport.bif` resource names (`<ID>_L`, `<ID>_S`), so iwd2r finds them by name. They are not the size the original game reads: use them with iwd2r's `HD Pack` option, not as game files.

## Summary

- Total: **83** portraits (`_L` + `_S` pairs) = 166 BMP files.
- Beamdog / IWD:EE 420x660: **59**
- Artist higher-resolution sources (cropped/scaled to 420x660): **10**
- SeedVR2 7B INT8 + PST upscales (420x660): **14** (13 with no hi-res source + 1 fall-through `2MHUM4`)
- Not done: the 6 Will Scarlett Ohara new-character extras (optional later; they would be new characters beside the originals, never replacements).

## Credits

| source | portraits | credit | source URL |
|---|---:|---|---|
| beamdog | 59 | Beamdog — Icewind Dale: Enhanced Edition portrait (420x660) | https://forums.beamdog.com/discussion/62178/original-portraits-from-icewind-dale-2 |
| justin_sweet_site | 4 | Justin Sweet — artist's higher-resolution artwork (justinsweet.com) | http://justinsweet.com/?page_id=515 |
| justin_sweet_old_gallery | 2 | Justin Sweet — artist's higher-resolution artwork (justinsweet.com old gallery) | http://www.justinsweet.com/GALLERY/ |
| gog_artworks | 3 | GOG.com — Icewind Dale II Artworks bonus (IWD:EE-resolution artwork) | GOG Icewind Dale II Artworks bonus download (gog.com) |
| press_icewinddale | 1 | Beamdog press.icewinddale.com — super high-resolution press artwork | http://press.icewinddale.com/ |
| seedvr2 | 14 | IWD2 original upscaled with SeedVR2 7B INT8 + PST colour correction (derived game art) | local IWD2 original (ARTport.bif); SeedVR2 recipe pipeline/experiments/seedvr2.md |

All 83 were obtained on 2026-12-26 from ineth's public community collection linked in the Beamdog forum thread (https://yadi.sk/d/gX6aN2iWy7ak8), which mirrors the original sources above. The original sites were checked: justinsweet.com/?page_id=515 no longer hosts the gallery images, www.justinsweet.com/GALLERY/ is 404, press.icewinddale.com does not resolve, and the GOG Artworks bonus requires a GOG purchase; the community mirror was used for all source files. Per-file URL, source file, transform and SHA-256 are in `manifest.json`.

SeedVR2 outputs are derived from IWD2 game art with an Apache-2.0 model (see `pipeline/experiments/seedvr2.md`); they are generative (added fine detail is invented, not recovered) and were reviewed against the originals in `pack/review/portraits/`. The 210x330 original is mirror-padded by 16 px on all sides before the upscale and the padding is cropped off after PST -> BOX, so the last 2 right columns / last 1-2 bottom rows have no border artefact (issue #43).

