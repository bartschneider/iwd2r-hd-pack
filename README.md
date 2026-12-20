# iwd2r HD pack

An HD art pack for [iwd2r](https://github.com/thierbig/iwd2r), the source port of Icewind Dale II: upscaled UI, portraits, area tiles and creature animations, made with AI upscalers and checked by hand.

**Status: not started.** The pack belongs to the HD phase of iwd2r, which comes after the reverse engineering and the optional IWD2EE build. The plan is in iwd2r's [docs/hd-plan.md](https://github.com/thierbig/iwd2r/blob/main/docs/hd-plan.md), section "The project's own HD pack".

## What this is, and what it is not

- **A fan work.** The pack is derived from Icewind Dale II's art, which belongs to its rights holders. It is free, not for sale, and only useful with your own copy of the game.
- **Separate from iwd2r.** iwd2r is code only and contains no game art. This pack is a separate, optional download; iwd2r's install wizard will offer it.
- **Optional, with a fallback.** iwd2r loads HD assets from the pack where they exist and uses the original art everywhere else.

## Visual target: Pillars of Eternity II

The bar is Pillars of Eternity II: Deadfire's look, not just a sharper original. So the pack produces more than larger pixels:

- **Upscaled art**: UI, portraits, area tiles and creature animations.
- **Depth and normal maps** for the area art and the sprites, from AI depth and normal estimation touched up by hand. They are what let iwd2r's lighting (torches, spells, day and night, shadows) reach the scene and the characters the way Deadfire's does.
- **Animated overlays** where scenery should move: water, foliage, fog.

Characters stay 2D, lit through their normal maps; true 3D models are out of scope. The engine side is in iwd2r's [HD plan](https://github.com/thierbig/iwd2r/blob/main/docs/hd-plan.md#visual-target-pillars-of-eternity-ii).

## Layout

- `pipeline/`: the maintainers' tooling that produces the pack: extracting the original assets from a copy of the game, upscaling them, and rebuilding them in the formats the engine loads. Players never run it: they download the finished pack, and nothing is upscaled on their machine. The hard part is BAM handling: palettes, animation frames, shadows and colour-key transparency all have to survive the upscale.
- `pack/`: the produced assets, in iwd2r's pack format, once that format exists (iwd2r HD plan, phase 3).
  `pack/review/` holds the comparison sheets from pipeline experiments: any image made from the game's art goes under `pack/`, never under `pipeline/`.

## Prior art

Projects that already solved much of this for other Infinity Engine games. Study them before building anything; reuse code only after checking its licence.

- [PST:EE Forever](https://b5635.github.io/pst-ee-forever/compare.html): an HD mod for Planescape: Torment: Enhanced Edition. Its compare page shows vanilla next to the mod, including the effect pipeline and the raw sprite files frame by frame, which is the same BAM problem this pack faces.
- [BG2 HD Visual Project](https://bg2hd.gaurox.dev/): an unofficial HD mod for Baldur's Gate II: Enhanced Edition, with 4× maps, animated scenery and reworked sprites.
- [SeedVR](https://github.com/ByteDance-Seed/SeedVR) (7B): the open image and video restoration model the PST:EE Forever author settled on for upscaling. The maintainers run it on their own GPUs.

## Licence

The pipeline code in `pipeline/` is MIT-licensed (see `LICENSE`). The art in `pack/` is derived from the game's own art and is offered as a fan work only; it carries no licence beyond that.
