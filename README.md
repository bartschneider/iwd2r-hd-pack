# iwd2r HD pack

An HD art pack for [iwd2r](https://github.com/thierbig/iwd2r), the source port of Icewind Dale II: upscaled maps, creatures, interface, portraits and movies, made with AI upscalers and hand-written rules, and checked in the running game.

![The Targos docks in iwd2r: the original map on the left, the HD map on the right](pack/review/readme/targos-docks-before-after.jpg)

*The Targos docks in the game: the original map on the left, the pack's on the right.*

## Status (27 December 2026)

**In progress, and already running in the game. There is no download yet:** the first one comes with iwd2r's first public release.

| Art | State | What is left |
|---|---|---|
| **Portraits** | Done: all 83, large and small | |
| **Chapter screens** | Done: all 7, in 16:9 | |
| **Interface** | Done: panels, buttons, icons, item and spell pictures, stone borders, overview maps, at 4x | The overview maps get sharper with each HD area ([#46](https://github.com/thierbig/iwd2r-hd-pack/issues/46)) |
| **Area maps** | 18 of 105: all of Targos, at 4x | The other chapters ([#43](https://github.com/thierbig/iwd2r-hd-pack/issues/43)) |
| **Creatures** | Nearly all of them smoother, enlarged by rule without AI; 18 monsters redrawn in HD | Real HD detail for people, armour and the other monsters |
| **Movies** | Intro, middle and end play in 1080p widescreen | Sharper versions ([#38](https://github.com/thierbig/iwd2r-hd-pack/issues/38)) |
| **Spell effects** | Just started | Glows, projectiles, explosions |
| **Lighting maps, moving scenery** | Not started | See the visual target below |

The first release waits for all maps, creatures, interface art and movies. The plan is in iwd2r's [docs/hd-plan.md](https://github.com/thierbig/iwd2r/blob/main/docs/hd-plan.md).

## Helping

The [open issues](https://github.com/thierbig/iwd2r-hd-pack/issues) say what is wanted. Please comment on one before you start, so that nobody makes the same map twice. The tools and how to run them are in [pipeline/README.md](pipeline/README.md); upscaling needs your own copy of the game and a strong graphics card.

To see a pack you have built in the game, set `HD Pack` and `Creature Pack` in `icewind2.ini` as described in iwd2r's [docs/running.md](https://github.com/thierbig/iwd2r/blob/main/docs/running.md).

## What this is, and what it is not

- **A fan work.** The pack is derived from Icewind Dale II's art, which belongs to its rights holders. It is free, not for sale, and only useful with your own copy of the game.
- **Separate from iwd2r.** iwd2r is code only and contains no game art. This pack is a separate, optional download; iwd2r's launcher will offer it.
- **Optional, with a fallback.** iwd2r loads HD assets from the pack where they exist and uses the original art everywhere else.

## Visual target: Pillars of Eternity II

The bar is Pillars of Eternity II: Deadfire's look, not just a sharper original. So the pack is meant to become more than larger pixels:

- **Upscaled art**: interface, portraits, area maps, creatures and movies. This is the part being made now.
- **Depth and normal maps** for the area art and the sprites, from AI depth and normal estimation touched up by hand. They are what let iwd2r's lighting (torches, spells, day and night, shadows) reach the scene and the characters the way Deadfire's does.
- **Animated overlays** where scenery should move: water, foliage, fog.

Characters stay 2D, lit through their normal maps; true 3D models are out of scope. The engine side is in iwd2r's [HD plan](https://github.com/thierbig/iwd2r/blob/main/docs/hd-plan.md#visual-target-pillars-of-eternity-ii).

## Layout

- `pipeline/`: the maintainers' tooling that produces the pack: extracting the original assets from a copy of the game, upscaling them, and rebuilding them in the formats the engine loads. Players never run it: they download the finished pack, and nothing is upscaled on their machine. The hard part is BAM handling: palettes, animation frames, shadows and colour-key transparency all have to survive the upscale.
- `pack/`: the finished portraits (`pack/portraits/`) and interface art (`pack/ui/`). The 4x maps are too large for the repository and are attached to releases, linked from the pull request that delivered them.
  `pack/review/` holds comparison sheets: any image made from the game's art goes under `pack/`, never under `pipeline/`.

## Prior art

Projects that already solved much of this for other Infinity Engine games. Study them before building anything; reuse code only after checking its licence.

- [PST:EE Forever](https://b5635.github.io/pst-ee-forever/compare.html): an HD mod for Planescape: Torment: Enhanced Edition. Its compare page shows vanilla next to the mod, including the effect pipeline and the raw sprite files frame by frame, which is the same BAM problem this pack faces.
- [BG2 HD Visual Project](https://bg2hd.gaurox.dev/): an unofficial HD mod for Baldur's Gate II: Enhanced Edition, with 4× maps, animated scenery and reworked sprites.
- [SeedVR](https://github.com/ByteDance-Seed/SeedVR) (7B): the open image and video restoration model the PST:EE Forever author settled on for upscaling. The maintainers run it on their own GPUs.

## Credits

- **[bartschneider](https://github.com/bartschneider)**: the Targos maps, the interface art, the portrait set, and much of the upscaling pipeline.
- **smeagolheart**: the widescreen movies and the 16:9 chapter screens ([#3](https://github.com/thierbig/iwd2r-hd-pack/issues/3)).
- **[b5635](https://github.com/b5635/pst-ee-forever-assets)**, author of PST:EE Forever: the 18 HD monsters.
- **Beamdog**: 59 portraits, from Icewind Dale: Enhanced Edition. **Justin Sweet**: the original paintings behind others. Each portrait's source is in [pack/portraits/manifest.json](pack/portraits/manifest.json).

## Licence

The pipeline code in `pipeline/` is MIT-licensed (see `LICENSE`). The art in `pack/` is derived from the game's own art and is offered as a fan work only; it carries no licence beyond that.
