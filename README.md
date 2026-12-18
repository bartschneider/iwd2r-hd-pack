# iwd2r HD pack

An HD art pack for [iwd2r](https://github.com/thierbig/iwd2r), the source port of Icewind Dale II: upscaled UI, portraits, area tiles and creature animations, made with AI upscalers and checked by hand.

**Status: not started.** The pack belongs to the HD phase of iwd2r, which comes after the reverse engineering and the optional IWD2EE build. The plan is in iwd2r's [docs/hd-plan.md](https://github.com/thierbig/iwd2r/blob/main/docs/hd-plan.md), section "The project's own HD pack".

## What this is, and what it is not

- **A fan work.** The pack is derived from Icewind Dale II's art, which belongs to its rights holders. It is free, not for sale, and only useful with your own copy of the game.
- **Separate from iwd2r.** iwd2r is code only and contains no game art. This pack is a separate, optional download; iwd2r's install wizard will offer it.
- **Optional, with a fallback.** iwd2r loads HD assets from the pack where they exist and uses the original art everywhere else.

## Layout

- `pipeline/`: the tooling that produces the pack: extracting the original assets from the player's game, upscaling them, and rebuilding them in the formats the engine loads. The hard part is BAM handling: palettes, animation frames, shadows and colour-key transparency all have to survive the upscale.
- `pack/`: the produced assets, in iwd2r's pack format, once that format exists (iwd2r HD plan, phase 3).

## Licence

The pipeline code in `pipeline/` is MIT-licensed (see `LICENSE`). The art in `pack/` is derived from the game's own art and is offered as a fan work only; it carries no licence beyond that.
