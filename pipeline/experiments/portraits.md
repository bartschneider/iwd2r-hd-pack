# IWD2 portrait ledger and source-recovery procedure

Generated from the local IWD2 game data by `pipeline/portrait_inventory.py`
(text and hashes only; no bitmaps are written to the repo). Machine-readable
copy: [`portraits.json`](portraits.json).

## What was inspected

- Game data: `~/.local/share/iwd2r/game` (read-only). `CHITIN.KEY` SHA-256
  `4e157c811ffe059f65a2d1135a5c85b550796b3e98c6b848c49107c87d5ed531`.
- `CHITIN.KEY` contains 598 BMP resources (type `0x001`), all stored in
  `data/ARTport.bif`. 83 of them form `_L`/`_S` portrait pairs
  (166 files): 83 pairs have both files, 0
  have only `_L`, 0 only `_S`. There are no `_M` portrait
  resources and no `.BMP` files in `Override/`.
- Every present file decodes with `pipeline/ie/bmp.py` and matches the
  documented IWD2 portrait sizes: `_L` = 210×330, `_S` = 42×42, both 24-bit
  uncompressed BMP. All 166 portrait resources have distinct
  SHA-256 values.
- Same-size BMPs that are **not** portraits: `NOPORTLG` (210×330, 24-bit), `NOPORTSM` (42×42, 24-bit). They are
  placeholders and excluded by the `_L`/`_S` naming rule (the script reports
  them instead of silently folding them in).
- The community inventory in the [Beamdog forum thread](https://forums.beamdog.com/discussion/62178/original-portraits-from-icewind-dale-2),
  accessed 2026-12-20, lists exactly 83 IWD2 portrait IDs. Its 83
  image titles match the local pair IDs one-for-one (exact match, no missing IDs on either side).

## Ledger

`source_status` is a ledger of **community research, unverified**: no IWD:EE
install, Justin Sweet source file, press image or GOG bonus archive exists on
this machine, so none of the hi-res claims below has been checked against
actual files. Sizes are exact resource byte counts; hashes are the first 12
hex characters of the SHA-256 of the raw BMP resource (full hashes, bit
depth, byte counts and source BIFF are in `portraits.json`).

Category counts: gog_artworks 3, inherited_iwd1 53, iwd2_additions 6, justin_sweet_old_gallery 2, justin_sweet_site 5, press_icewinddale 1, unresolved 13.

| id | L/S | L dims, bpp, bytes | L sha256[:12] | S dims, bpp, bytes | S sha256[:12] | source_status | notes |
|---|---|---|---|---|---|---|---|
| 2FBAR1 | L/S | 210×330 24b 208614 | 110a361eeae7 | 42×42 24b 5432 | d82620d5b23f | community-unverified: IWD:EE 420x660 (IWD2 addition) | First appeared in IWD2; community inventory says IWD:EE has a hi-res version. |
| 2FDEF1 | L/S | 210×330 24b 208614 | aab0667c4029 | 42×42 24b 5432 | ac40b0236b72 | community-unverified: justinsweet.com hi-res (not fully cropped/post-processed) | External artist-site art: reference only until owner/provenance approval. |
| 2FELF1 | L/S | 210×330 24b 208614 | 7524d8432d95 | 42×42 24b 5432 | 9e0487e4437d | community-unverified: GOG IWD2 Artworks bonus, IWD:EE resolution | Bonus-download art: reference only until owner/provenance approval. |
| 2FELF2 | L/S | 210×330 24b 208614 | 8a2cdfd7caaf | 42×42 24b 5432 | 554679bbdfad | community-unverified: GOG IWD2 Artworks bonus, IWD:EE resolution | Bonus-download art: reference only until owner/provenance approval. |
| 2FELF3 | L/S | 210×330 24b 208616 | 0a0b5df0eb7e | 42×42 24b 5432 | c442c87b1650 | community-unverified: justinsweet.com old gallery (below IWD:EE size) | External artist-site art: reference only until owner/provenance approval. |
| 2FGNM1 | L/S | 210×330 24b 208614 | 860e1ea36261 | 42×42 24b 5432 | 26549154047b | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2FHUM1 | L/S | 210×330 24b 208616 | 88e57d3b27a5 | 42×42 24b 5432 | d3f8e67b15f2 | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2FHUM2 | L/S | 210×330 24b 208616 | 9779c57c67f8 | 42×42 24b 5432 | e4f25aab6b3b | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2FHUM3 | L/S | 210×330 24b 208616 | ebf0cc1a3775 | 42×42 24b 5432 | 483ca6cdbf07 | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2FHUM4 | L/S | 210×330 24b 208616 | 7046e07d70c9 | 42×42 24b 5432 | 82a49ebb7162 | community-unverified: IWD:EE 420x660 (IWD2 addition) | First appeared in IWD2; community inventory says IWD:EE has a hi-res version. |
| 2FORC1 | L/S | 210×330 24b 208616 | d90c98f13e42 | 42×42 24b 5432 | 6ed016962cfd | community-unverified: IWD:EE 420x660 (IWD2 addition) | First appeared in IWD2; community inventory says IWD:EE has a hi-res version. |
| 2FTIF1 | L/S | 210×330 24b 208614 | 7ee9b592517b | 42×42 24b 5432 | b9aed0f9434a | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MAAS1 | L/S | 210×330 24b 208614 | 66a92640ae98 | 42×42 24b 5432 | 2f04619d4571 | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MBAR1 | L/S | 210×330 24b 208616 | bc1ce7d7aa6a | 42×42 24b 5432 | 3fd87d014980 | community-unverified: IWD:EE 420x660 (IWD2 addition) | First appeared in IWD2; community inventory says IWD:EE has a hi-res version. |
| 2MDEF1 | L/S | 210×330 24b 208614 | 0154d801b489 | 42×42 24b 5432 | d2dfea336676 | community-unverified: justinsweet.com hi-res (not fully cropped/post-processed) | External artist-site art: reference only until owner/provenance approval. |
| 2MDEF2 | L/S | 210×330 24b 208616 | 52ee63b591dd | 42×42 24b 5432 | b5ab2844f04b | community-unverified: justinsweet.com hi-res (not fully cropped/post-processed) | External artist-site art: reference only until owner/provenance approval. |
| 2MDWF1 | L/S | 210×330 24b 208616 | 2e0b7d1db732 | 42×42 24b 5432 | 2308b1d7e802 | community-unverified: justinsweet.com hi-res (not fully cropped/post-processed) | External artist-site art: reference only until owner/provenance approval. |
| 2MDWF2 | L/S | 210×330 24b 208616 | ca3c88233f57 | 42×42 24b 5432 | 7cad64358a8c | community-unverified: justinsweet.com old gallery (below IWD:EE size) | External artist-site art: reference only until owner/provenance approval. |
| 2MELF1 | L/S | 210×330 24b 208614 | 4d6852a16a3b | 42×42 24b 5432 | 458d9f2da5ab | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MGNM1 | L/S | 210×330 24b 208614 | afcd7f092c21 | 42×42 24b 5432 | 09b67faabd4f | community-unverified: GOG IWD2 Artworks bonus, IWD:EE resolution | Bonus-download art: reference only until owner/provenance approval. |
| 2MHAF1 | L/S | 210×330 24b 208616 | 2427cd22444c | 42×42 24b 5432 | 171db56d748c | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MHUM1 | L/S | 210×330 24b 208614 | 9e900dae3c87 | 42×42 24b 5432 | 473bb2ddd60a | community-unverified: IWD:EE 420x660 (IWD2 addition) | First appeared in IWD2; community inventory says IWD:EE has a hi-res version. |
| 2MHUM2 | L/S | 210×330 24b 208616 | 74090a88b139 | 42×42 24b 5432 | 8335e76ff9d7 | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MHUM3 | L/S | 210×330 24b 208616 | c33954cb2f4a | 42×42 24b 5432 | 08fb07c4131f | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MHUM4 | L/S | 210×330 24b 208616 | ed4d10638c81 | 42×42 24b 5432 | 2ba17b8b60bf | community-unverified: justinsweet.com hi-res (not fully cropped/post-processed) | External artist-site art: reference only until owner/provenance approval. |
| 2MHUM5 | L/S | 210×330 24b 208616 | a6b1aa63772e | 42×42 24b 5432 | 0336c0e722bf | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MHUM6 | L/S | 210×330 24b 208616 | 2cb3c6ded6b6 | 42×42 24b 5432 | 5bc783c8e706 | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MHUM7 | L/S | 210×330 24b 208616 | 82263b73f332 | 42×42 24b 5432 | efb927258d9e | community-unverified: unresolved (no hi-res found) | No hi-res source located by the community inventory; fallback or reviewed SR only. |
| 2MORC1 | L/S | 210×330 24b 208614 | 682b01b0d9c0 | 42×42 24b 5432 | 0732a2051495 | community-unverified: IWD:EE 420x660 (IWD2 addition) | First appeared in IWD2; community inventory says IWD:EE has a hi-res version. |
| 2MPAL1 | L/S | 210×330 24b 208616 | 43e39aa496da | 42×42 24b 5432 | 915e982d0cf0 | community-unverified: press.icewinddale.com super hi-res | Press-page art: reference only until owner/provenance approval. |
| DFF | L/S | 210×330 24b 208614 | a9c5e318ef35 | 42×42 24b 5432 | 727d23ec4b20 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| DMC | L/S | 210×330 24b 208614 | 00272ba4f84f | 42×42 24b 5432 | a0ae87f285ca | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| DMF | L/S | 210×330 24b 208614 | ad0998f905cb | 42×42 24b 5432 | 3653b8312178 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| DMF2 | L/S | 210×330 24b 208614 | 22e8da5c084b | 42×42 24b 5432 | a555978eacba | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| DMT | L/S | 210×330 24b 208614 | 6af9f3493c64 | 42×42 24b 5432 | ae4be080c6af | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EFC | L/S | 210×330 24b 208614 | 42d1f343cd15 | 42×42 24b 5432 | b7bc627685e5 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EFF | L/S | 210×330 24b 208614 | 5566137eb893 | 42×42 24b 5432 | 84de8ffeaf1a | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EFW | L/S | 210×330 24b 208614 | 6648c67fb822 | 42×42 24b 5432 | b895069c8aa6 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EFW2 | L/S | 210×330 24b 208614 | 5845292e0ee7 | 42×42 24b 5432 | 2fab737e351b | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EMC | L/S | 210×330 24b 208614 | d58f87e4f3e8 | 42×42 24b 5432 | fd7f829e3d99 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EMF | L/S | 210×330 24b 208614 | eecc221a9831 | 42×42 24b 5432 | 1948f758885a | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EMF2 | L/S | 210×330 24b 208614 | 9728084b2c5e | 42×42 24b 5432 | cf04f84918d1 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EMT | L/S | 210×330 24b 208614 | a3e0d9dbe8a6 | 42×42 24b 5432 | e7116b9d4eb4 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| EMW | L/S | 210×330 24b 208614 | 8892a50428fa | 42×42 24b 5432 | 518a3ebb3fe7 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| GFW | L/S | 210×330 24b 208614 | 68341aca9b97 | 42×42 24b 5432 | a0587f55a60f | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| GMT | L/S | 210×330 24b 208614 | aa944c4b3353 | 42×42 24b 5432 | 2f0a87457283 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| GMW | L/S | 210×330 24b 208614 | e0a0d975dc40 | 42×42 24b 5432 | 6cde40218a29 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HAFF | L/S | 210×330 24b 208614 | 047715761494 | 42×42 24b 5432 | c682dae66280 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HAFT | L/S | 210×330 24b 208614 | c77e5fd48398 | 42×42 24b 5432 | 8a599251b96c | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HAMF | L/S | 210×330 24b 208614 | 6c6cdbbbb38a | 42×42 24b 5432 | 05c7247abe10 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HAMT | L/S | 210×330 24b 208614 | a559208bdec6 | 42×42 24b 5432 | b71b34cb0b9b | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HEFB | L/S | 210×330 24b 208614 | d073c5de3d18 | 42×42 24b 5432 | 8a54f0f39769 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HEFC | L/S | 210×330 24b 208614 | 70e7aa49f8f6 | 42×42 24b 5432 | d065b9a5d8dd | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HEFF | L/S | 210×330 24b 208614 | 927a9364f166 | 42×42 24b 5432 | d3e3355f2378 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HEFW | L/S | 210×330 24b 208614 | 63b4d6ba1cb4 | 42×42 24b 5432 | 8cf31d87c62b | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HEMF | L/S | 210×330 24b 208614 | 4614a5e0f423 | 42×42 24b 5432 | 1ffa9cda5f89 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HEMT | L/S | 210×330 24b 208614 | 12c6245130d1 | 42×42 24b 5432 | 5bd79c6f4c89 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HEMW | L/S | 210×330 24b 208614 | 78f767464c1b | 42×42 24b 5432 | b20570682a03 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFD | L/S | 210×330 24b 208614 | f41187e4890a | 42×42 24b 5432 | 7498ed2624c2 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFF | L/S | 210×330 24b 208614 | c8951873d5c0 | 42×42 24b 5432 | 73ea9cdb44a6 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFF2 | L/S | 210×330 24b 208614 | e2583347466e | 42×42 24b 5432 | 32951f1f6ca8 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFT | L/S | 210×330 24b 208614 | 3cae886d685d | 42×42 24b 5432 | 45894e8333a3 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFT2 | L/S | 210×330 24b 208614 | 9491b2107f98 | 42×42 24b 5432 | a49d178bd22f | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFW | L/S | 210×330 24b 208614 | 396ef72dbf40 | 42×42 24b 5432 | 7701c583a964 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFW2 | L/S | 210×330 24b 208614 | a481f7cf825d | 42×42 24b 5432 | e0083dbedcd5 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HFW3 | L/S | 210×330 24b 208614 | 4eaa31bc3249 | 42×42 24b 5432 | c5b622e79c2b | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMB | L/S | 210×330 24b 208614 | ca91db80e1dc | 42×42 24b 5432 | 0f282cee04a9 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMB2 | L/S | 210×330 24b 208614 | 43ce6a1186d3 | 42×42 24b 5432 | 92dfac7eb875 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMC | L/S | 210×330 24b 208614 | ef3c0daf97d0 | 42×42 24b 5432 | 4d45bdec191e | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMC2 | L/S | 210×330 24b 208614 | 0d90967d47c6 | 42×42 24b 5432 | 96b6cdf1dc69 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMC3 | L/S | 210×330 24b 208614 | db612749193e | 42×42 24b 5432 | 58aef30368b0 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMC4 | L/S | 210×330 24b 208614 | b9ba75a234b5 | 42×42 24b 5432 | b4eb98bd9d29 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMF | L/S | 210×330 24b 208614 | ce9b36845440 | 42×42 24b 5432 | 217945b76ed9 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | Explicitly cited in the report/guidance: IWD:EE hi-res counterpart (420x660) is the first source-recovery spike; HMF_S is its own crop test. IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMF2 | L/S | 210×330 24b 208614 | c0499bc70da1 | 42×42 24b 5432 | 951e66a2cb02 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMF3 | L/S | 210×330 24b 208614 | a32421149588 | 42×42 24b 5432 | f42b321aa459 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMF4 | L/S | 210×330 24b 208614 | b896bcd4bf89 | 42×42 24b 5432 | 7055533b43a1 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMF5 | L/S | 210×330 24b 208614 | e666a2a32871 | 42×42 24b 5432 | e2fd1f0edce3 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMF6 | L/S | 210×330 24b 208614 | df20ff95e7ae | 42×42 24b 5432 | 9441371e9318 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMF7 | L/S | 210×330 24b 208614 | 5c5346bb472d | 42×42 24b 5432 | 0728c98cee1d | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMW | L/S | 210×330 24b 208614 | c7df25920a68 | 42×42 24b 5432 | 3b0d8b64f5d8 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMW2 | L/S | 210×330 24b 208614 | 2684d64926ef | 42×42 24b 5432 | 7b9e8e238528 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMW3 | L/S | 210×330 24b 208614 | 9b91f855f74f | 42×42 24b 5432 | dc1997336e5a | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |
| HMW4 | L/S | 210×330 24b 208614 | 91709c69ec1a | 42×42 24b 5432 | e24f8ae00963 | community-unverified: IWD:EE 420x660 (inherited from IWD1) | IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version. |

Legend: `210×330 24b N` = 210×330 pixels, 24-bit BMP, N bytes;
`42×42 24b N` likewise. `L/S` shows which files exist.

## Source-status categories

- **IWD1-inherited (53)** and **IWD2 additions (6)**: the community inventory
  says IWD:EE ships 420×660 versions. The official IWD:EE Feature Guide says
  portraits and world-map art were "restored and remastered from original
  hi-res pieces"; HMF_L is specifically named. That is the only category whose
  source is the EE itself; still unverified per resource until inspected.
- **justinsweet.com (5)**, **justinsweet.com old gallery (2)**,
  **press.icewinddale.com (1)**, **GOG IWD2 Artworks bonus (3)**: external or
  bundled art at various resolutions, full provenance and redistribution
  rights not established here. Reference only until owner/provenance review.
- **Unresolved (13)**: no higher-resolution version found by that 2016–2017
  inventory. Absence in one thread is not proof none exists.

## What to do when a legally obtained IWD:EE install is available

No IWD:EE install exists on this machine; this is the procedure to run then.
Keep all extracted reference art outside git (e.g. `~/hd-exp/review/iwdee/`)
and record only hashes and review artefacts in the repo. No external art goes
into `pack/` or the pack inputs without explicit owner/provenance approval.

1. **Extract and hash HMF_L's counterpart.** Resolve HMF_L from the legally
   obtained IWD:EE install (CHITIN.KEY/BIFF or its Override, using the same
   read-only extractor pattern as `pipeline/ie/`). Confirm dimensions are
   420×660 and record resource name, container, exact byte size, SHA-256, and
   extraction date. Do not write the image under `pipeline/`.
2. **Register crop and colour against IWD2 HMF_L.** Compare the 420×660 EE
   image with the local 210×330 BMP (`ce9b36845440…`): both are 210:330 aspect,
   so test a 2× BOX downsample of the EE image against the IWD2 original and
   also test alignment/crop offsets. Measure low-pass CIEDE2000 at 1×, aligned
   facial landmarks (eye corners, nose, mouth, jaw) in source-pixel units,
   silhouette/background alignment, and skin high-pass RMS ratio. Record any
   crop, scale, gamma or colour transform explicitly; do not silently colour
   match. Use the guidance's portrait alarms (landmark drift >1 source px,
   low-pass mean ΔE00 >2, skin high-pass RMS outside 0.8–1.25×) as triage,
   not pass marks. Identity, expression, paint texture and prop inventory
   still need human review; no face enhancer.
3. **Review sheet for HMF_L.** Show the original IWD2 HMF_L (1× and intended
   delivery size), the IWD:EE 420×660 counterpart (native, 1× BOX, and 4×
   detail crop), Real-ESRGAN x4, and SeedVR2 `none`/`LAB`/`PST`, with a
   deterministic control. Blind labels/order per reviewer; ask separately
   "preserves identity/intent" and "looks better"; record defects, not just a
   winner. Accept the EE art as the fidelity reference first; only then judge
   whether any SR arm should be kept, retouched or rejected.
4. **Repeat for a small panel** covering every category: the 53 inherited +
   six IWD2 additions (EE 420×660 counterparts), the eleven external finds
   (five justinsweet.com, two old gallery, one press, three GOG), and the 13
   unresolved. For each source record
   provenance, legal/ownership status, resolution, crop and colour treatment.
   For the 13 unresolved, run the same panel only as a fallback/SR review with
   the original as default; do not invent a source.
5. **Keep HMF_S as its own crop test.** The IWD:EE reference is a large
   portrait (420×660; M=169×266 per its guide), not a 42×42 sidebar asset.
   The IWD2 L and S files need not share a crop. Review the original 42×42 S
   independently: check its face framing, compare candidate treatments (e.g.
   re-derived / upscaled S versus shrunk HD) at 42×42 and in the real sidebar
   with health/damage overlays, and keep the original S if no candidate
   preserves readability and identity.
6. **Gate on provenance before import.** Until the pack owner approves the
   provenance and redistribution rights of IWD:EE, Justin Sweet, press or GOG
   art, use those files only as references for review and scoring. Do not
   commit them to `pipeline/`, do not ship them in the pack, and keep per-file
   hashes and approval records in the ledger.

## Limits

No IWD:EE or other external hi-res file was inspected locally. The community
inventory is a lead, not verified fact or redistribution permission. The
ledger records IWD2-side bytes exactly; its `source_status` column inherits
the community research's uncertainty.
