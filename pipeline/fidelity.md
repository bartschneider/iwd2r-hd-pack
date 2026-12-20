# Fidelity policy

This document defines what the iwd2r HD pack means by "true to the original
vision", how a candidate HD asset is judged, and what gets recorded when it is
accepted. It applies to every class of art the pack ships. The full research
report behind it is `~/.opencode/plan/hd-fidelity-guidance.md` (2026-12-20);
the pilot results it builds on are in [`experiments/pilot1.md`](experiments/pilot1.md)
and [`experiments/seedvr2.md`](experiments/seedvr2.md).

**Labels.** *Fact* = documented or directly inspected; *Judgment* = an
art/engineering recommendation; *Proposal* = a gate or threshold to calibrate,
not an established result.

**Scope.** Fidelity constrains the **sharp-art layer only** (upscaled RGB/alpha
for UI, portraits, areas, spells, sprites). It is not a replacement for the
pack README's depth/normal maps or animated overlays, and a faithful sharp
layer does not claim those layers exist.

## What "true to the original vision" means — Judgment

Preserve **identity, composition, motion, palette behaviour and visual
emphasis**, not the original pixel grid. New pixels are acceptable only when
they clarify what the source already suggests. They must never turn ambiguity
into a new face, engraving, crack, smoke trail, particle or gameplay-looking
shape.

The artifact itself is the authority on its own look. A sharper or prettier
image that changes who is in the portrait, what a spell does, or where a door
is, is a rejection.

## Evidence hierarchy

When two renderings of the same asset disagree, prefer the higher source:

1. original models, paintings and renders;
2. official remasters made from those originals;
3. the shipped IWD2 asset;
4. matched EE / other-game art as style guidance only;
5. generative detail, always disclosed as invented.

- *Fact:* IWD:EE's Feature Guide says portraits and world-map art were
  "restored and remastered from original hi-res pieces"
  ([Feature Guide, p. 8](https://files.beamdog.com/files/IWDEE-Feature-Guide_en.pdf)).
  HMF_L is among the IWD2 portraits with a 420×660 IWD:EE counterpart
  ([community inventory](https://forums.beamdog.com/discussion/62178/original-portraits-from-icewind-dale-2);
  verify against legally obtained files — inventory is a lead, not a
  redistribution permission).
- *Fact:* BG2:EE areas are "remastered area artwork from original renders", and
  a developer specifies original 24-bit renders, not source models
  ([product page](https://www.beamdog.com/games/baldurs-gate-2-enhanced/),
  [Q&A](https://forums.beamdog.com/discussion/20476/ask-us-anything-volume-3/p11)).
  Recovering a better raster is the preferred route when originals survive.
- *Fact:* BG1's planned HD re-render was abandoned when source art was lost
  ([postmortem](https://www.gamedeveloper.com/programming/postmortem-overhaul-games-i-baldur-s-gate-enhanced-edition-i-)).
  High-resolution display is not recovered detail.
- *Fact:* EE UI work was hand-repainted, not model-upscaled (BG:EE
  [interview](https://classic.rpgfan.com/features/Baldurs_Gate_Enhanced_Edition_Interview/),
  [postmortem](https://www.gamedeveloper.com/programming/postmortem-overhaul-games-i-baldur-s-gate-enhanced-edition-i-)).
- *Fact:* EE spells centre on compositing, colour intent and consistency
  (1PP / patch 2.6 notes:
  [1PP docs](https://spellholdstudios.github.io/readmes/1pp/documentation/files/effects_readme.html),
  [patch 2.6](https://www.beamdog.com/news/patch-26-launches-today/));
  IWD:EE patch 2.6 says effects were reviewed for Icewind Dale's classic style
  with some originals restored. No reviewed source establishes a general HD
  redraw of Magic Missile or Web; do not claim one.
- *Fact:* Beamdog declined to recreate PST:EE's animated portraits where
  source art was lost, to avoid altering the original feel
  ([FAQ](https://forums.beamdog.com/discussion/63946/planescape-torment-enhanced-edition-faq)).
  Restraint and fallback are valid fidelity decisions.
- *Judgment:* where a trusted higher-tier reference exists (e.g. the IWD:EE
  portrait), compare against it before accepting any upscale.

## Per-class gates

**Hard gates** are exact unless the resource ledger explicitly approves a
hand redraw. **Alarms** are *proposals to calibrate* against nearest, Lanczos,
xBRZ/Scale2x and known-good references; they must not become automatic quality
scores or auto-accept rules.

| Class | Hard gates | Proposed numeric alarms (calibrate) and human rejection |
|---|---|---|
| **UI chrome** | Original logical layout, state count/order, transparent pixels and text path; no AI text. Border/corner/anchor landmark error 0 source px; reused matte IoU=1, coverage drift=0. | Any shifted 1 px border, changed state colour or regenerated fill goes to hand correction. Reject if nearest/xBRZ is not clearly beaten at actual UI size. Both pilot models fail this class. |
| **Portrait** | Exact aspect/crop policy, opaque output, L/S pairs independent and preserved; no face enhancer. Human review of identity and of scars, jewellery, equipment and props. | Alarms: facial-landmark drift >1 source px, low-pass mean ΔE00 >2, skin high-pass RMS outside 0.8–1.25× source. Reject changed identity/expression, plastic skin, invented ornament or grade drift regardless of SSIM. |
| **Spell effect** | Exact entries/LUT/cycles/timing/sound/anchors, palette and blend semantics, shape sequence; no added particles or tweens; reused matte exact. | Alarms for a rebuilt matte: per-frame IoU <0.995, abs coverage drift >0.002, centroid drift >0.25 source px, new connected component >1 source px; loop-delta ratio outside 0.95–1.05. Reject visible crawl, dulled flash, new halo/trail or wrong active extent in the real blend. |
| **Creature / equipment animation** | Exact cycle, centre and layer order; separate shadow and runtime material/index behaviour; body and equipment aligned. | Alarm: static-source flicker >1% or any palette fringe (selects frames for loop review). Reject crawling, plastic anatomy, changed weapon read or any failure under extreme palettes. Never ship raw RGB model output for remappable art. |
| **Area art** | WED/TIS geometry, doors/secondary/day/night variants, logical coordinates, and 1× search/height/light maps unchanged; no invented or removed object/walkability geometry. | Alarm: gradient-seam excess >1.05× source or any landmark movement; inspect every model-tile join. Review cracks/patina and repeated texture at 1× and 4×. |
| **Area animation** | Spell hard gates plus exact ARE anchor, map context, cycle duration and occlusion; no doubled shadow. | Use effect-extent and temporal alarms over the assembled area, not an isolated checkerboard. Reject seams, bright overlap lines, map/sprite drift. |

Check class-specific facts before designing a check:

- *Fact:* blending is not generic additive. `SPMAGMIS` uses
  `CVIDCELL_BRIGHTEST = 0x8` per-channel maximum; Fireball's components use
  flag `0x200` brightness path; translucency `0x2` is a separate path
  (`CVidCell.cpp`). Evaluate in the actual engine blend mode over the same
  background; grey/normal-alpha sheets and black-fill sheets are RGB
  inspections only, not acceptance evidence.
- *Fact:* BAM V1 cycles/LUTs, repeated frame entries, logical dimensions and
  signed centres are part of the asset. IWD2's KEY has zero VVC/VEF/PRO
  resources; do not impose a BG2 VVC model on it (IESDP
  [BAM V1](https://iesdp.bgforge.net/file_formats/ie_formats/bam_v1)).
- *Fact:* original IWD2 portraits are L=210×330 / S=42×42; IWD:EE is
  420×660 / M=169×266; BG/BG2 conventions differ. Do not copy one game's
  table into another.

## What is not acceptable

- Invented detail presented as the original's (filigree, hair strands,
  glints, cracks, masonry, smoke would be *generative*, not recovered).
- Airbrushed or plastic portraits; smoothing skin while sharpening armour;
  adding uniform synthetic noise to hide waxiness.
- Recoloured, retimed, tweened or re-silhouetted spell frames; new particles,
  glow shells or trails; duplicated or dropped LUT entries.
- Generic additive acceptance sheets that ignore the engine's real blend.
- Global "model accepted" decisions: no model, checkpoint or bundle mean
  accepts an individual asset or frame. Release only per accepted resource.
- Face-enhancer models on portraits; AI-upscaled or regenerated bitmap text.
- Shipping raw RGB model output for runtime-remappable characters or
  equipment.

## Blind review protocol

1. **Panel:** original nearest at the same logical size, deterministic
   control, current best, challenger, and official/reference art when
   available. Randomise candidate labels and order per reviewer; hide file
   names and model identities until votes are recorded.
2. **Two questions, asked separately:** "Which preserves the source's
   identity/intent?" and "Which looks better?" Fidelity must pass before
   aesthetic preference can select a candidate. Record defects, not just a
   winner.
3. **Views:** actual 1× display, intended 2×/4× delivery, and 4× detail crop.
   Full portrait + face + 42×42 sidebar; all UI states; area wide view + joins;
   sprites on checker/light/dark and a real area.
4. **Effects in motion:** synchronised lossless loops at native timing,
   including loop wrap and audio; slow motion is diagnostic only. Composite
   with the actual normal/translucent/brightest/brightness mode over dark,
   light and representative game backgrounds.
5. **In engine where possible:** replay the same save/input with original and
   HD assets; verify simulation/state, logical position/hit box and
   sound/phase timing are unchanged.
6. **Decision:** two reviewers where available, pack owner resolves
   disagreement. Any identity, geometry or timing defect is reject or retouch,
   even if the candidate looks better. Fall back to the original when evidence
   is insufficient.

## Per-resource ledger

Every resource (and each cycle where cycles differ) carries a record:

- resource id and **original hash** (source SHA-256);
- class and consumer/blend path; reference provenance;
- **chosen arm**: model/checkpoint hash, recipe, seed, scale, or hand-redraw
  note;
- **output hash**;
- structural-gate results and measurements; review sheet/loop paths;
  blind votes and recorded defects;
- **accepted by whom / date**, engine commit, and status:
  `accepted` | `retouch` | `rejected` | `fallback`;
- **original fallback retained** for every failure, unreviewed or rejected
  variant.

A bundle mean never accepts an individual frame. Metrics (1× BOX MAE/SSIM,
silhouette IoU, coverage drift, active-effect extent, landmark and temporal
checks) are triage and outlier finders, not proof of identity or good
brushwork. The ledger is the acceptance record.

## Measuring candidates

Always compare an HD master after a fixed premultiplied BOX downsample to 1×
as well as at delivery size. Add silhouette IoU (`alpha >= 0.5` at 1×),
coverage drift (mean and per-frame max), active-effect extent after engine
blend, landmark/centroid geometry in source-pixel units, palette-intent checks
at ≥6 runtime palettes plus tint/light/shadow-off/fade, fixed-anchor temporal
and loop-wrap deltas, and low-pass ΔE00 / skin high-pass RMS diagnostics.
Existing definitions are in `evaluate.py`. Freeze alarm values per class only
after control distributions are recorded.
