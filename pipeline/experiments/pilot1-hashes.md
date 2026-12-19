# Pilot 1 hashes manifest

Generated 2026-12-19 from the pilot run on Apple M5 Max / macOS 27.3 (see `pilot1.md`).
Heavy outputs (x4 masters, x2 BOX copies) stay outside git in `~/hd-exp/out/`; the
contact-sheet PNGs listed below are committed under the pack art area in
`pack/review/pilot-1/experiments/sheets/`.

The contact-sheet PNGs contain derived Icewind Dale II art (fan work, not MIT);
they are included for review only, as requested by the maintainer.

## Model weights

| Artifact | SHA-256 | Source |
|---|---|---|
| `RealESRGAN_x4plus.pth` (67040989 B) | `4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1` | https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth |

Runtime: torch `2.16.0`, Python `3.12.13`, MPS FP32; `RealESRGAN_x4plus` (RRDBNet 23 blocks / 64 feat / 32 grow, scale 4), seed N/A (deterministic), tile 256, overlap 16, pad multiple 16, no face enhancement.

### ncnn parity-check package

Used only as an independent cross-check of the PyTorch output (`out/ncnn_crosscheck.json`).

| Artifact | SHA-256 |
|---|---|
| `realesrgan-ncnn-vulkan-20220424-macos.zip` | `e0ad05580abfeb25f8d8fb55aaf7bedf552c375b5b4d9bd3c8d59764d2cc333a` |
| `realesrgan-ncnn-vulkan` binary | `c1c35d92079085de96b9d547fd7e4464bc8a2e9ccf28d7b8c712d72ade91b7cc` |
| `models/realesrgan-x4plus.param` | `35330ececcea33b6c397a72548e788d5d53becee4734c50b7fada36e89f10a86` |
| `models/realesrgan-x4plus.bin` | `713ee713b0353afaa27976f0563a64a5043bd70b9bd8936c2e26e25ebcdbcddf` |

## Tool hashes

| Tool | Version / provenance | SHA-256 |
|---|---|---|
| xBRZ external binary `~/hd-exp/tools/xbrz_raw/xbrzraw` | built from T1T4N/xBRZ-cli `8e1220dea095fe3a59c747d3670b9f1a3bd0c104` (GPL-3.0) + `pipeline/tools/xbrzraw.cpp`; no `--help` version string | `01d96cda9ed3c806d2cc445a73ad1d9e07fa1b924594217bbe5eb6155f4ebdc2` |
| Scale2x `scalex` | brew scale2x 4.0 (GPL-2.0), `scale2x v4.0 by Andrea Mazzoleni, http://www.scale2x.it | Fast implementation of the Scale2/3/4x effects` | `7da7410937eaff6e29f09ec609fc9d9beef07ea5dfe83ff754d4b13ed23b1edd` |
| `pipeline/tools/xbrzraw.cpp` (MIT wrapper source) | repo copy | `ed888da6782ab406c198cf2c844a703536145bc068053fb814a6b184d4d61219` |

Python packages: python 3.12.13, platform macOS-27.3-arm64-arm-64bit, machine arm64, torch 2.16.0, torch_mps_available True, mps_built True, pillow 13.0.0, numpy 2.5.5, opencv 5.1.0, scipy 1.18.1.

## Input / source hashes

| Input | SHA-256 |
|---|---|
| `CHITIN.KEY` | `4e157c811ffe059f65a2d1135a5c85b550796b3e98c6b848c49107c87d5ed531` |
| `samples/meta.json` | `4ec3e9c2a4230febf30251995ecf18d50f8f779465c6cc4214b8d77e04c94e8a` |
| `GBTNSTD.BAM` (key:data/GUIbam.bif) | `3aea30cda6534dc3c86b0048604f6d26dc67506f3aad5f5cda64efa6852663f1` |
| `HMF_L.BMP` (key:data/ARTport.bif) | `ce9b3684544097a9d379c724330dcba6fba78c3e716b8ef8d75e2efde255e628` |
| `CDMB1G11.BAM` (key:data/ANMchar.bif) | `f852b70c92d8151e6c4376ea208d7fe916451e43201f0126413296e7aeaa63a7` |
| `WQLAXG1.BAM` (key:data/ANMweap.bif) | `b6f4d9555aeeb9e061104a4a1ba61bff30891cfb8e6837366b9ce82da40efb88` |
| `FIREBAX.BAM` (key:data/SPLbam.bif) | `6db451ae1165d4c55af077f7d3e5e69c5c4efea9b0b2ee34b1f5d05ebde3e11e` |
| `1000MS1.BAM` (key:data/AR1000.bif) | `6de89714ca08c67977129d6eeb39a6b8f378ba7aa28408f39c65062041c8458d` |
| `AR1000.WED` (key:data/AR1000.bif) | `672d8905e0fd888997bf44cbc50fec45fb7f22abbb4262e1c28d553ef31dca26` |
| `AR1000.TIS` | `b2cb318d1a8397c7885797ff010c7140e1aa5620c5f8e8aa334048d69d39b3a2` |
| `AR1000.ARE` | `e3f35321d027928a9ce68e36412738e3fe9e7ae1be82b404271dd058ee75641b` |

Sample PNG indices hashes are per frame in `samples/meta.json` (`indices_sha256`), and
`bamc_roundtrip_byte_identical: true` for all five sample BAMs.

## Run output hashes

### Contact sheets (committed in `pack/review/pilot-1/experiments/sheets/`)

| Sheet | Size | SHA-256 |
|---|---|---|
| `area_animation_x2_sheet.png` | 1330x2630 | `47c60857d4944186f4b228a2f68c14b032af5f231d012f9948ee85c4b60bcbe4` |
| `area_crop_x1_sheet.png` | 3200x546 | `1cede4a079faeea080c7b433369dde281846250de86616c8ace1ca0fd01c1196` |
| `area_crop_x4_zoom_sheet.png` | 3968x674 | `0044209a636c8c36647b231fb9fe55c0cefeee54c3380a109fda68cfc7302c43` |
| `character_composite_x2_sheet.png` | 450x1006 | `5ea600ad4552cca3d0a59a745886883e75d69ae9fb388d16ae64bf2c8198c941` |
| `character_composite_x2_sheet_dark.png` | 450x1006 | `25f3900513b0eddf2234073a8a6058966e133935c8703de4e5c9856720999b8f` |
| `character_composite_x2_sheet_light.png` | 450x1006 | `a364daf559ef931eeccf07b4d90d174af67ff2a37a3d80c13ed745bdbd5eb6ef` |
| `character_composite_x4_sheet.png` | 780x1906 | `b64e93e05b2acbab575e526517a20e80edb2dbd5e49ad85a594822c26358314c` |
| `portrait_x2_sheet.png` | 2220x694 | `78129e1f1851cb64b7ef3a5a252cb11c9b6158c45b981f8a46c53b6d2a3f0eb1` |
| `spell_x2_sheet.png` | 3120x6978 | `fcb5fe147f76252c4abdabaf014fd0122cdc2a9811bffe82afa5ff088636239c` |
| `ui_x2_sheet.png` | 1290x722 | `6bc8c8887a56303031454c4bce112e8c845fb69fbb21b95bb17382b55ef4d829` |
| `ui_x4_sheet.png` | 2460x674 | `1daadd1cd1f4b2aba5e91f7451fdd8f9260bd4337881bf5415fa13cb893e9f99` |

### Result and metadata files (kept in `~/hd-exp/out/`)

| File | SHA-256 |
|---|---|
| `out/run_info.json` | `f65f191c4bf8201b910f35350fc8f289b079b3d531c2f355986cd596999923ea` |
| `out/metrics.csv` | `1803627845976615eda1a649072adbc9034aa7770c6d09efd33934afefd65e00` |
| `out/metrics.json` | `337a35fca09dca85173925524c75dbf4d7140c285f8c5243872864875d38c2f5` |
| `out/summary.json` | `c1558a39479593103e3fce2178ff1a805e38f4a62927a82aa33115802360ac6d` |
| `out/summary.md` | `34aa09cfed97659599d94d3e3e3839fae31af99dfd46f38d9099935248961937` |
| `out/temporal.json` | `ff07ff48c67812c9e442b2bcbd3cc32478154fa33634f486492eb11c3a555442` |
| `out/seam.json` | `a82e696314ef51c3d06b410e3cf8ca1d90fdf8bcfa7125634503e4955bf5e4c7` |
| `out/inventory_roundtrip.json` | `5fd2a2b352871fad2e1e01baa57ad0c1d3517534329b15f0b1fb8ff773f58c4a` |
| `out/ncnn_crosscheck.json` | `467f29bc0e29aab8e51d361b0c2f9d5b7eb0afb35dc130aab9fb0b3a3addb7c6` |
| `out/diagnostics/area_crop_realesrgan_per_tile_x4.png` | `8b0c16d8d6052e0e11c29bb8fff428a9272a8b26cc507642c9cbc4eb107fc96e` |

### Heavy masters (kept in `~/hd-exp/out/`, not committed)

- x4 RGBA masters: 320 PNGs under `out/masters/<arm>/<bundle>/` — sorted `sha256  relpath` manifest digest `3bf0dbbc0b35bac365d8313bf443a50ce2c68d5fc518dce4a5b6611269bf456e`.
- x2 BOX masters: 320 PNGs under `out/x2/<arm>/<bundle>/` — sorted `sha256  relpath` manifest digest `a23d4709f8a6f2d137c64e36af44bd41e0a19ca45eccae3857f37b7cae60d065`.
- Arms: nearest, xbrz, scale2x, real-esrgan; bundles: ui (12), portrait (1), character_body (10), character_axe (10), spell (30), area_animation (16), area_crop (1) = 80 images per arm.

### Reports committed alongside

- `pipeline/experiments/pilot1.md` — `b20a234e0563782a57b8de00b27858947afa6f000edac59ba54191050b492025`
- `pipeline/experiments/pilot1-autosummary.md` — `34aa09cfed97659599d94d3e3e3839fae31af99dfd46f38d9099935248961937`
- `pipeline/experiments/pilot1-inventory.json` — `b458b3dd2d0902149f5920171ed8850f7ad97d091d588fc19c036f58dc1c9798`
