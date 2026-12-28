# Pipeline

Tooling that turns the player's own Icewind Dale II install into HD-pack
candidates: lossless extraction, deterministic controls, model runners,
metrics and review sheets. Code here is MIT-licensed (see `../LICENSE`);
game art, extracted frames and model weights never enter git.

The pilot result is in [`experiments/pilot1.md`](experiments/pilot1.md)
(auto-summary tables in [`experiments/pilot1-autosummary.md`](experiments/pilot1-autosummary.md),
hashes in [`experiments/pilot1-hashes.md`](experiments/pilot1-hashes.md), and
review contact sheets in [`pack/review/pilot-1/experiments/sheets/`](../pack/review/pilot-1/experiments/sheets/)).
Contact sheets contain derived game art for review only; the MIT licence covers
the pipeline code, not the art. Art lives under `pack/`.

What counts as faithful to the original, the per-class gates and the review
ledger are in [`fidelity.md`](fidelity.md). It constrains the sharp-art layer
only, not the depth/normal maps or animated overlays.

**Scope vs the pack README target:** pilot 1 covers only the "Upscaled art"
(sharp-art) layer for arms 1–2. The README's Pillars of Eternity II target also
requires depth/normal maps for area art and sprites, animated overlays
(water/foliage/fog), hand review and the pack contract; those are not
implemented or measured by this pilot (see `experiments/pilot1.md` §1.1).

## Layout

```text
pipeline/
  ie/key.py          KEY V1 + BIFF V1 / BIFC V1.0 reader, Override precedence, fixed tilesets
  ie/bam.py          BAM v1 + BAMC decode/encode (RLE, palette, centres, cycles/LUT)
  ie/bmp.py          uncompressed 4/8/24-bit BMP decoder
  ie/tis.py          TIS V1 fixed tiles, WED V1.3 parser, whole-area assembly
  extract.py         export the pilot sample bundles (PNG + meta.json + READY)
  extract_sprite_frames.py  sprite-pilot creature walk/attack frame + cycle inventory
  experiments/sprite-frames.md  sprite-pilot frame inventory and open questions
  controls.py        nearest, alpha-aware BOX downsample, external xBRZ / Scale2x calls
  models/realesrgan.py  RRDBNet (RealESRGAN_x4plus) + explicit overlapping-tile runner
  run_arms.py        run controls + Real-ESRGAN general x4 on the samples
  evaluate.py        downscale metrics, temporal + seam diagnostics, contact sheets
  verify_inventory.py  BAMC round-trip over every BAM in CHITIN.KEY
  sprite_baseline.py  EPX/Scale2x x4 of every creature and equipment BAM, with manifests and checks
  pack_creatures.py  the creature pack iwd2r loads: one compressed .I2C per BAM (format in the file)
  i2c2.py  the richer creature file: soft edges and in-between shades that still take every colour effect
  enlarge.py  creature frames enlarged 2x or 4x by rule, no AI
  pack_smooth_creatures.py  a whole creature pack made with it, no new art
  pack_effects.py    the same for effects with hard edges, the maps' animations and items on the ground; glows need no file (why: see the file)
  pack_hds_creatures.py  PST:EE Forever's upscaled monsters to creature files (credit: see the file)
  pack_painted_creatures.py  templates for painted people, and the painted PNGs to creature files
  pack_areas.py      an area map out of the game to upscale, and back at 4x into the .HDT iwd2r loads (format in the file)
  pack_ui.py         the interface's art out of the game as pictures, and back at 4x into the .HDM/.HDB iwd2r loads (format in the file)
  overview_maps.py   the map screen's small pictures at 4x, from the HD map of the area or else the game's own, for pack_ui.py
  clean_ui.py        the packed interface art again with smooth outlines and without the mesh in glows and gold, no AI (rules in the file)
  area_upscale_seedvr2.py  overlapping-crop SeedVR2 7B INT8 + PST upscale of an exported area map to 4x
  area_review_sheets.py    old-vs-new review sheets for an upscaled area map (1x/2x/4x spots)
  pack_release.py    the finished pack cut into bundles and lists for a release, and the signed index iwd2r's launcher asks for
  portrait_inventory.py  IWD2 portrait ledger -> experiments/portraits.{json,md}
  portrait_pack.py   all 83 portrait pack (IWD:EE/artist sources + SeedVR2 fall-throughs) -> pack/portraits/
  tests/  unit tests against the installed game data
```

## Environment (pilot 1)

Pinned Python 3.12 via `uv`, dependencies in `requirements.txt`:

```sh
uv venv --python 3.12 ~/hd-exp/venv
uv pip install --python ~/hd-exp/venv/bin/python -r requirements.txt
```

External GPL tools (invoked as separate processes, never linked or copied into
this MIT tree):

- xBRZ: build `xbrzraw` (a tiny raw-RGBA wrapper; source in `tools/xbrzraw.cpp`)
  against [T1T4N/xBRZ-cli](https://github.com/T1T4N/xBRZ-cli) at commit
  `8e1220d` (GPL-3.0) into `~/hd-exp/tools/xbrz_raw/`:

  ```sh
  git clone https://github.com/T1T4N/xBRZ-cli.git ~/hd-exp/tools/xBRZ-cli
  mkdir -p ~/hd-exp/tools/xbrz_raw && cp tools/xbrzraw.cpp ~/hd-exp/tools/xbrz_raw/
  cd ~/hd-exp/tools/xbrz_raw
  clang++ -O2 -std=c++17 -I../xBRZ-cli/Sources/xBRZ xbrzraw.cpp \
      ../xBRZ-cli/Sources/xBRZ/xbrz.cpp -o xbrzraw
  ```
- Scale2x: `brew install scale2x` -> `/opt/homebrew/bin/scalex` (GPL-2.0).
- Real-ESRGAN weights: `RealESRGAN_x4plus.pth` from the official release into
  `~/hd-exp/models/` (SHA-256
  `4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1`).
  Code BSD-3-Clause; weight redistribution permission is not explicit upstream.

## Running the pilot

Heavy outputs belong outside git, e.g. under `~/hd-exp/`:

```sh
# 1. Round-trip tests (requires an IWD2 install; set IWD2_GAME if not default)
python -m unittest discover -s tests -v

# 2. Lossless sample export: PNG RGBA + meta.json + READY last
python extract.py --game ~/.local/share/iwd2r/game --out ~/hd-exp/samples

# 3. Arms 1-2: controls + Real-ESRGAN general x4 (masters, x2 BOX copies, run_info)
python run_arms.py --samples ~/hd-exp/samples --out ~/hd-exp/out \
    --weights ~/hd-exp/models/RealESRGAN_x4plus.pth

# 4. Metrics, temporal/seam diagnostics, contact sheets
python evaluate.py --samples ~/hd-exp/samples --out ~/hd-exp/out \
    --weights ~/hd-exp/models/RealESRGAN_x4plus.pth

# 5. Optional: BAMC byte/semantic round-trip across all 11,366 BAMs
python verify_inventory.py --json-out ~/hd-exp/out/inventory_roundtrip.json
```

`extract.py` writes `READY` last so parallel workers can poll for it. The game
directory is opened read-only; Override files win over KEY/BIFF exactly as the
engine loads them.
