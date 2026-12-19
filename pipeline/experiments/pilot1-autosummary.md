# Pilot 1 arms 1-2 auto-summary

## Per-bundle fidelity (x4 master BOX-downsampled to 1x, RGB over #808080)

| bundle | arm | n | MAE mean | MAE median | MAE max | SSIM mean | SSIM min | alpha |dCov| mean | alpha IoU mean |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| area_animation | nearest | 16 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 |
| area_animation | xbrz | 16 | 1.3772 | 1.4712 | 1.814 | 0.98765 | 0.98369 | 0.00023 | 0.99974 |
| area_animation | scale2x | 16 | 0.9833 | 0.9986 | 1.4306 | 0.98882 | 0.98482 | 0.00263 | 0.99995 |
| area_animation | real-esrgan | 16 | 2.8833 | 2.9851 | 4.3468 | 0.9761 | 0.96803 | 0.00037 | 1.0 |
| area_crop | nearest | 1 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 |
| area_crop | xbrz | 1 | 2.2318 | 2.2318 | 2.2318 | 0.97784 | 0.97784 | 0.0 | 1.0 |
| area_crop | scale2x | 1 | 0.5154 | 0.5154 | 0.5154 | 0.99233 | 0.99233 | 0.0 | 1.0 |
| area_crop | real-esrgan | 1 | 7.9563 | 7.9563 | 7.9563 | 0.83807 | 0.83807 | 0.0 | 1.0 |
| character_axe | nearest | 10 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 |
| character_axe | xbrz | 10 | 3.4542 | 3.4194 | 5.0312 | 0.98231 | 0.96569 | 0.00827 | 1.0 |
| character_axe | scale2x | 10 | 0.898 | 0.7999 | 2.2552 | 0.99413 | 0.97998 | 0.00605 | 1.0 |
| character_axe | real-esrgan | 10 | 16.0862 | 16.0397 | 18.754 | 0.87222 | 0.84116 | 0.00962 | 1.0 |
| character_body | nearest | 10 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 |
| character_body | xbrz | 10 | 4.1306 | 4.0289 | 4.7526 | 0.98291 | 0.98093 | 0.00081 | 1.0 |
| character_body | scale2x | 10 | 2.727 | 2.6841 | 3.0384 | 0.98388 | 0.98229 | 0.00686 | 1.0 |
| character_body | real-esrgan | 10 | 13.3003 | 13.3212 | 15.3966 | 0.8833 | 0.8604 | 0.00435 | 1.0 |
| portrait | nearest | 1 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 |
| portrait | xbrz | 1 | 0.4014 | 0.4014 | 0.4014 | 0.99694 | 0.99694 | 0.0 | 1.0 |
| portrait | scale2x | 1 | 0.0274 | 0.0274 | 0.0274 | 0.99968 | 0.99968 | 0.0 | 1.0 |
| portrait | real-esrgan | 1 | 2.2908 | 2.2908 | 2.2908 | 0.9539 | 0.9539 | 0.0 | 1.0 |
| spell | nearest | 30 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 |
| spell | xbrz | 30 | 1.8368 | 2.0006 | 2.5162 | 0.98599 | 0.97984 | 0.00124 | 0.99971 |
| spell | scale2x | 30 | 1.0108 | 1.0341 | 2.0519 | 0.98886 | 0.98091 | 0.00758 | 0.99999 |
| spell | real-esrgan | 30 | 3.989 | 4.4792 | 5.5124 | 0.95701 | 0.92036 | 0.00131 | 1.0 |
| ui | nearest | 12 | 0.0 | 0.0 | 0.0 | 1.0 | 1.0 | 0.0 | 1.0 |
| ui | xbrz | 12 | 0.9563 | 0.9309 | 1.0887 | 0.99085 | 0.99009 | 0.0 | 1.0 |
| ui | scale2x | 12 | 0.3557 | 0.3579 | 0.4487 | 0.9949 | 0.99382 | 0.0 | 1.0 |
| ui | real-esrgan | 12 | 8.803 | 8.7728 | 11.4379 | 0.86088 | 0.8249 | 0.0 | 1.0 |

## Worst MAE outliers (top 5 per bundle/arm)

- **area_animation/nearest**: frame_000:0.0(ssim 1.0), frame_001:0.0(ssim 1.0), frame_002:0.0(ssim 1.0), frame_003:0.0(ssim 1.0), frame_004:0.0(ssim 1.0)
- **area_animation/xbrz**: frame_008:1.814(ssim 0.98853), frame_009:1.7216(ssim 0.98725), frame_007:1.5854(ssim 0.98673), frame_001:1.556(ssim 0.98369), frame_014:1.525(ssim 0.98468)
- **area_animation/scale2x**: frame_009:1.4306(ssim 0.98791), frame_007:1.3045(ssim 0.98706), frame_014:1.1924(ssim 0.98482), frame_008:1.0946(ssim 0.99192), frame_000:1.0818(ssim 0.98591)
- **area_animation/real-esrgan**: frame_008:4.3468(ssim 0.96803), frame_009:3.7511(ssim 0.97035), frame_007:3.3841(ssim 0.97076), frame_012:3.1537(ssim 0.97548), frame_000:3.1081(ssim 0.97262)
- **area_crop/nearest**: area_crop:0.0(ssim 1.0)
- **area_crop/xbrz**: area_crop:2.2318(ssim 0.97784)
- **area_crop/scale2x**: area_crop:0.5154(ssim 0.99233)
- **area_crop/real-esrgan**: area_crop:7.9563(ssim 0.83807)
- **character_axe/nearest**: frame_084:0.0(ssim 1.0), frame_085:0.0(ssim 1.0), frame_086:0.0(ssim 1.0), frame_087:0.0(ssim 1.0), frame_088:0.0(ssim 1.0)
- **character_axe/xbrz**: frame_090:5.0312(ssim 0.96569), frame_084:4.9111(ssim 0.96779), frame_091:4.4688(ssim 0.9756), frame_085:3.7712(ssim 0.98355), frame_087:3.4683(ssim 0.9833)
- **character_axe/scale2x**: frame_090:2.2552(ssim 0.97998), frame_089:1.8889(ssim None), frame_084:1.6111(ssim 0.9843), frame_085:1.0784(ssim 0.99348), frame_087:0.9921(ssim 0.99449)
- **character_axe/real-esrgan**: frame_087:18.754(ssim 0.84277), frame_089:18.3333(ssim None), frame_086:17.7937(ssim 0.87101), frame_088:16.8519(ssim 0.84116), frame_093:16.366(ssim 0.87696)
- **character_body/nearest**: frame_043:0.0(ssim 1.0), frame_044:0.0(ssim 1.0), frame_045:0.0(ssim 1.0), frame_046:0.0(ssim 1.0), frame_047:0.0(ssim 1.0)
- **character_body/xbrz**: frame_048:4.7526(ssim 0.98093), frame_049:4.451(ssim 0.985), frame_050:4.3182(ssim 0.98289), frame_047:4.2229(ssim 0.98256), frame_045:4.0575(ssim 0.98142)
- **character_body/scale2x**: frame_048:3.0384(ssim 0.9829), frame_050:2.933(ssim 0.9841), frame_043:2.7893(ssim 0.98229), frame_047:2.7758(ssim 0.9839), frame_051:2.714(ssim 0.98293)
- **character_body/real-esrgan**: frame_048:15.3966(ssim 0.8604), frame_049:14.3721(ssim 0.88128), frame_050:14.2268(ssim 0.87508), frame_047:13.7999(ssim 0.87177), frame_051:13.5354(ssim 0.87121)
- **portrait/nearest**: HMF_L:0.0(ssim 1.0)
- **portrait/xbrz**: HMF_L:0.4014(ssim 0.99694)
- **portrait/scale2x**: HMF_L:0.0274(ssim 0.99968)
- **portrait/real-esrgan**: HMF_L:2.2908(ssim 0.9539)
- **spell/nearest**: frame_000:0.0(ssim 1.0), frame_001:0.0(ssim 1.0), frame_002:0.0(ssim 1.0), frame_003:0.0(ssim 1.0), frame_004:0.0(ssim 1.0)
- **spell/xbrz**: frame_000:2.5162(ssim 0.98404), frame_001:2.5022(ssim 0.9827), frame_022:2.4237(ssim 0.98068), frame_023:2.3405(ssim 0.98008), frame_017:2.2947(ssim 0.98273)
- **spell/scale2x**: frame_000:2.0519(ssim 0.98091), frame_001:1.6396(ssim 0.98536), frame_023:1.4591(ssim 0.98283), frame_022:1.4271(ssim 0.98396), frame_024:1.3329(ssim 0.98345)
- **spell/real-esrgan**: frame_000:5.5124(ssim 0.9661), frame_022:5.1421(ssim 0.96032), frame_001:5.1222(ssim 0.95303), frame_006:5.0721(ssim 0.92954), frame_005:4.9454(ssim 0.92305)
- **ui/nearest**: frame_000:0.0(ssim 1.0), frame_001:0.0(ssim 1.0), frame_002:0.0(ssim 1.0), frame_003:0.0(ssim 1.0), frame_004:0.0(ssim 1.0)
- **ui/xbrz**: frame_004:1.0887(ssim 0.99112), frame_008:1.0671(ssim 0.99009), frame_000:1.0491(ssim 0.9907), frame_005:0.9619(ssim 0.99065), frame_006:0.9611(ssim 0.99072)
- **ui/scale2x**: frame_006:0.4487(ssim 0.99382), frame_005:0.396(ssim 0.99416), frame_009:0.3903(ssim 0.99441), frame_010:0.3855(ssim 0.99477), frame_002:0.3753(ssim 0.99445)
- **ui/real-esrgan**: frame_009:11.4379(ssim 0.8249), frame_001:11.3418(ssim 0.82579), frame_005:11.0226(ssim 0.83332), frame_004:9.4751(ssim 0.86058), frame_007:9.353(ssim 0.83574)

## Temporal diagnostics

| cycle | arm | src Δ | arm Δ | ratio | static flicker >8 | loop wrap src/arm |
|---|---|---:|---:|---:|---:|---|
| ui_c0 | nearest | 22.9197 | 22.9197 | 1.0 | 0.0 | 30.9935/30.9935 |
| ui_c0 | xbrz | 22.9197 | 22.7058 | 0.991 | 0.00057 | 30.9935/30.8757 |
| ui_c0 | scale2x | 22.9197 | 22.9236 | 1.0 | 0.0 | 30.9935/30.9964 |
| ui_c0 | real-esrgan | 22.9197 | 25.5744 | 1.116 | 0.3069 | 30.9935/33.6496 |
| ui_c1 | nearest | 22.308 | 22.308 | 1.0 | 0.0 | 29.8105/29.8105 |
| ui_c1 | xbrz | 22.308 | 22.0813 | 0.99 | 0.00055 | 29.8105/29.7475 |
| ui_c1 | scale2x | 22.308 | 22.2842 | 0.999 | 0.00218 | 29.8105/29.8024 |
| ui_c1 | real-esrgan | 22.308 | 24.5987 | 1.103 | 0.3317 | 29.8105/32.7268 |
| ui_c2 | nearest | 23.0372 | 23.0372 | 1.0 | 0.0 | 31.1632/31.1632 |
| ui_c2 | xbrz | 23.0372 | 22.8307 | 0.991 | 0.00115 | 31.1632/31.0383 |
| ui_c2 | scale2x | 23.0372 | 23.0301 | 1.0 | 0.00057 | 31.1632/31.1477 |
| ui_c2 | real-esrgan | 23.0372 | 25.7195 | 1.116 | 0.32071 | 31.1632/33.858 |
| character_body_c0 | nearest | 23.5723 | 23.5723 | 1.0 | 0.0 | 27.5181/27.5181 |
| character_body_c0 | xbrz | 23.5723 | 22.3692 | 0.949 | 0.22739 | 27.5181/26.2162 |
| character_body_c0 | scale2x | 23.5723 | 22.9252 | 0.973 | 0.15147 | 27.5181/26.9208 |
| character_body_c0 | real-esrgan | 23.5723 | 19.5748 | 0.83 | 0.52919 | 27.5181/22.6837 |
| character_axe_c0 | nearest | 17.3403 | 17.3403 | 1.0 | 0.0 | 25.4004/25.4004 |
| character_axe_c0 | xbrz | 17.3403 | 17.0563 | 0.984 | 0.53571 | 25.4004/24.5779 |
| character_axe_c0 | scale2x | 17.3403 | 17.1974 | 0.992 | 0.10714 | 25.4004/24.8766 |
| character_axe_c0 | real-esrgan | 17.3403 | 16.2281 | 0.936 | 0.82143 | 25.4004/24.184 |
| spell_c0 | nearest | 14.6049 | 14.6049 | 1.0 | 0.0 | 1.9561/1.9561 |
| spell_c0 | xbrz | 14.6049 | 14.0745 | 0.964 | 0.04947 | 1.9561/1.931 |
| spell_c0 | scale2x | 14.6049 | 14.2688 | 0.977 | 0.0355 | 1.9561/1.8777 |
| spell_c0 | real-esrgan | 14.6049 | 13.865 | 0.949 | 0.1406 | 1.9561/2.0238 |
| area_animation_c0 | nearest | 2.8079 | 2.8079 | 1.0 | 0.0 | 8.9544/8.9544 |
| area_animation_c0 | xbrz | 2.8079 | 2.7802 | 0.99 | 0.00409 | 8.9544/8.98 |
| area_animation_c0 | scale2x | 2.8079 | 2.7739 | 0.988 | 0.00406 | 8.9544/8.8905 |
| area_animation_c0 | real-esrgan | 2.8079 | 2.7562 | 0.982 | 0.00658 | 8.9544/9.084 |

## Seam diagnostics (AR1000 crop)

- source gradient seam ratio (boundary/interior): 0.931
- **nearest**: MAE 0.0, TIS grid boundary 0.0 vs interior 0.0 (ratio 0.0), gradient seam ratio 0.931 (x1.0 vs src)
- **xbrz**: MAE 2.2318, TIS grid boundary 2.06 vs interior 2.243 (ratio 0.918), gradient seam ratio 0.942 (x1.012 vs src)
- **scale2x**: MAE 0.5154, TIS grid boundary 0.401 vs interior 0.5229 (ratio 0.767), gradient seam ratio 0.952 (x1.023 vs src)
- **real-esrgan**: MAE 7.9563, TIS grid boundary 7.6332 vs interior 7.9774 (ratio 0.957), gradient seam ratio 0.948 (x1.018 vs src)
- **per-64px-tile inference (Real-ESRGAN)**: 64 tiles in 1.46s, MAE 8.0483, boundary 7.7684 vs interior 8.0667 (ratio 0.963), gradient seam ratio 0.936 (x1.005 vs src)

### Model tile-join on frames wider than 256 px
- spell/frame_029 (300px): join 0.0 vs frame 0.0 (x0.0)
