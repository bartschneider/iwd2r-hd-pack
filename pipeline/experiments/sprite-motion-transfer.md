# HD-pack sprite pilot — video motion transfer arm (Wan-Animate-2, self-hosted on MPS)

**Date:** 2026-12-21 · **Issue:** thierbig/iwd2r-hd-pack#6 · **Policy:** [`pipeline/fidelity.md`](../fidelity.md) (creature/equipment animation row)
**Branch:** `sprite/pilot-motion-transfer` (off upstream/main `da355ce` = PR #27 merged) · **Script (repo):** `pipeline/sprite_motion_transfer.py`
**Metrics (repo copy):** `pipeline/experiments/sprite-motion-transfer-metrics.json` (scratch: `~/hd-exp/sprite-pilot/motion-transfer/motion-transfer-metrics.json`, `run-log.json`, `prep.json`)
**Review sheets (repo):** `pack/review/sprite-pilot-1/motion-transfer/` — `strip_{walk,attack}_dir{0,4}_{x4,1x,1p5x}.png`, `face_strip_{walk,attack}_dir{0,4}.png`, `anim_{walk,attack}_dir{0,4}.{png,gif}`
**Scratch:** `~/hd-exp/sprite-pilot/motion-transfer/{inputs,raw,assets,sheets}` (game-derived / generated images stay in scratch, not git)
**Model weights kept on disk (not in git):** `~/hd-exp/seedvr2/ComfyUI/models/` — `diffusion_models/wan_animate_2_int8_convrot.safetensors` (16.65 GB), `loras/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors` (0.74 GB), `text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` (6.74 GB), `clip_vision/clip_vision_h.safetensors` (1.26 GB), `vae/Wan2_1_VAE_bf16.safetensors` (0.25 GB) = **25.64 GB one-off download** (~6 min). No API keys in env/configs used; no hosted-arm results invented.

## Verdict

- **Motion transfer runs headless on this Mac and is cheap/fast enough.** Wan-Animate-2 (Wan2.2-Animate-2-14B) on ComfyUI 0.49.0/MPS: **6.5–8.8 % consecutive body MAD** (lower = more stable) vs **11.1–13.6 %** for per-frame FLUX 3 (PR #22, both no-head and head-anchored variants) and **3.9–6.7 %** for the frozen canonical `g_1x_mode` baseline. Raw 384² frames show the **same painted bearded fighter** across all 14 frames of the axe-toss clip and all 10 walk frames — no per-frame identity reinvention — and the motion follows both the source sprite composites (Arm 1) and the Blender v3 renders (Arm 2). **So yes: motion transfer beats per-frame FLUX on temporal body/identity stability.**
- **But it does not beat FLUX + the PR #20 canonical-head anchor on the source-head-aligned `sprite_face` metric** — and honesty requires separating two things. On the exact `sprite_face.py` measurement used for PR #19/#22 (crop aligned to the **source** head-core centroid, evaluated over the source head mask): motion-transfer face corr all-pairs **0.012–0.274 (Arm 1) / 0.014–0.161 (Arm 2)**, MAD **8.4–15.0 %** — same order as FLUX *without* head anchor (0.028–0.192 / 14.4–17.1 %) and below FLUX + head anchor (0.564–0.705 / 5.09–7.49 %). The head anchor wins that metric by stamping the **same frozen 12×12 head cell** on every frame; motion transfer instead paints a face that turns/tilts with the pose and whose head position is not locked to the source head centroid. On a supplementary metric aligned by the **generated** head-core centroid, Arm 2 walk dir0 reaches **corr 0.668 / MAD 6.38 % / SSIM 0.593** (comparable to FLUX + anchor 0.705 / 5.09 % / 0.445) — but attack clips remain 0.005–0.044 because the face genuinely turns profile/back during the toss. In MAD terms motion transfer is **better than source animation itself** (source face MAD all-pairs 14.3–25.4 %): it is a coherent repaint, not a flickering one.
- **Silhouette / motion does not beat FLUX+anchor.** Same composite-area-box + `g_1x_mode` pass: silhouette IoU vs source composite **0.555 / 0.455 / 0.485 / 0.302** (Arm 1) and **0.528 / 0.443 / 0.503 / 0.329** (Arm 2) for walk d0 / attack d0 / walk d4 / attack d4 vs FLUX + head anchor **0.571 / 0.499 / — / 0.456** (PR #22; walk d4 was not run in PR #22). Centroid error 2.1–5.9 px vs FLUX 2.57 / 4.12 / 4.57. Scale flicker (area rel std) tracks source almost exactly (e.g. attack d0 0.110 vs source 0.103; attack d4 0.131 vs 0.132). Consecutive silhouette IoU 0.34–0.67 vs source 0.65–0.78 — motion is approximated at body level, not frame-exact.
- **Arm 2 (Blender-driven) is the better arm for identity, Arm 1 (sprite-driven) is close on motion.** Arm 2's clean 3D driving video gives the cleanest head/face coherence (walk d0 generated-head corr 0.668, MAD 6.38 %, body MAD 6.49 %), lower centroid error on walk and better silhouette IoU on walk/attack d4. Arm 1 (x12-nearest blocky source sprite driving) works too — **no pose detector is involved in Wan-Animate-2**, the driving frames go straight in, so the "sprite too crude to drive" worry does not apply to this model; the model reads the blocky silhouette well enough to reproduce stride, arm raise, crouch and recovery. Arm 1 was slightly better on attack d0 IoU (0.455 vs 0.443) and face-MAD.
- **The detached airborne axe is still not reproduced.** Both arms follow the arm/body beats (raise, crouch, recovery) but the model keeps the battle axe attached to the hand rather than painting a free-floating spinning axe above the head; same practical conclusion as PR #22: keep the **separate body+weapon layer architecture** (engine already draws the original weapon BAM over the body; or generate body-only and composite the original weapon layer).
- **1× palette read is the weak spot of the pack pass.** Motion-transfer frames come out as soft, low-contrast dark iron/leather paintings; after `g_1x_mode`→`hmf_l` they read darker and muddier than the flat-block source sprite (fewer bright tan-arm blocks, smile-free face, scattered bright steel specks from residual edge highlights — reduced by a 1 px binary-opening of the foreground key). At ×4 the character is recognizable and consistent; at 1×/1.5× it is readable as a dark armoured warrior but not yet a match for the source's clarity. Palette / SetRange contract is exact on every frame: **0 membership / 0 transparent / 0 shadow / 0 SetRange changed-outside / 0 SetRange missed** over all 48 frames × 2 arms (`px_x4` 445,216 Arm 1 / 452,400 Arm 2), 0 clipped x4 px.
- **Arm 3 (hosted motion-control) dropped** — `env | grep -i 'kling|runway|pika|luma'` is empty and no such configs exist under `~/.config`; no hosted keys, nothing run, no invented numbers.

## 1. Model & hardware — what actually ran

- **Model:** `Comfy-Org/Wan-Animate-2` (repack of `Wan-AI/Wan2.2-Animate-2-14B`, Apache-2.0) — the 2026 successor to Wan2.2-Animate-14B. Why this one: ComfyUI 0.49.0 has native core nodes `WanAnimate2ToVideo` / `WanAnimate2Cache` (no DWPose / SAM2 / KJNodes preprocessing; the raw driving video goes straight in), while Wan2.2-Animate v1 (`WanAnimateToVideo`) needs `comfyui_controlnet_aux` + `ComfyUI-KJNodes` + `segment-anything-2`, none installed in this ComfyUI (only `ComfyUI-GGUF`). The brief's Arm-1 question "does the pose detector handle the blocky sprite" is therefore moot for this model: there is no pose detector.
- **Quantisation:** **int8_convrot** diffusion checkpoint (16.65 GB, `weight_dtype=default`, `comfy_kitchen` eager emulation on MPS) + **LightX2V I2V 14B 480p 4-step distill LoRA** (0.74 GB, strength 1.0). No GGUF needed; bf16 32.8 GB was not downloaded/tried because int8 fit comfortably. Variants in the same repo: `wan_animate_2_bf16` / `wan_animate_2_distill_bf16` (32.79 GB each) and `wan_animate_2_distill_int8_convrot` (16.65 GB); upstream also lists **Wan-Animate-2-Lite** (streaming/latency-reduced, not in the Comfy-Org repack) — none downloaded beyond the int8 base + LoRA.
- **Graph (headless ComfyUI HTTP API, `POST /prompt`, polled):** `UNETLoader` → `LoraLoaderModelOnly` → `WanAnimate2Cache` (`device=cpu`, `dtype=default`) → `ModelSamplingSD3` (shift 5); `CLIPLoader` umt5 fp8_scaled type wan → positive (`Character Description…` + `Background description: flat solid pure white background, no ground shadow…`), negative, and `positive_pose` (motion sentence per action); `CLIPVisionLoader` clip_vision_h → `CLIPVisionEncode` on reference and driving first frame; driving frames uploaded as PNGs and chained with `ImageBatch` into `WanAnimate2ToVideo(width=height=384, length=17 attack / 13 walk padded to 4k+1, reference_image, pose_video, positive_pose, clip_vision_output(_pose), pose_strength=1, reference_image_strength=1)` → `BasicScheduler(simple, 6 steps)` + `KSamplerSelect(lcm)` + `SamplerCustom(cfg=1, seed=12345)` → `TrimVideoLatent` → `VAEDecode` → `SaveImage`; first N generated frames used (padded tail dropped). Pose-branch caching halved sampling to ~6.7 s/step.
- **Hardware:** Apple M5 Max, 128 GB unified memory, MPS, no CUDA; ComfyUI 0.49.0 + PyTorch 2.16.0 in `~/hd-exp/seedvr2/venv`; server `--listen 127.0.0.1 --port 8188 --disable-auto-launch` (restarted to pick up the new weights; pid in `~/hd-exp/seedvr2/comfyui.pid`). Peak server RSS during a clip **10.4–12.8 GB**. Resolution used: **384×384**, 6 steps, one fixed seed per clip (no seed sweep, one sample per clip).
- **Prompts:** look-only positive prompt (identity/armour/axe + flat white background), English quality negative, and a per-action motion sentence for `positive_pose` (walk: striding in place; attack: axe-toss attack with raise, catch/strike, recovery; camera static). Full strings in the metrics JSON `meta.model.prompts` and `run-log.json`.

## 2. Inputs & arms

- **Reference (both arms):** PR #17 canonical whole-figure FLUX 3 hi-res per action×facing (`~/hd-exp/sprite-pilot/gen-head-flux3/hi/{walk,attack}_dir{0,4}.png`, 672×880 magenta keyed with `g3.segment_figure`, figure placed on flat white 384² canvas at 82 % height, bottom-centre).
- **Arm 1 driving:** PR #21 source sprite composites (body+weapon at shared anchor, non-shadow, runtime `hmf_l`) rendered on white, fixed union bbox per clip, **NEAREST** upscale to 82 % height (`inputs/arm1/<clip>/f00..`).
- **Arm 2 driving:** Blender v3 512² RGBA renders (`~/hd-exp/sprite-pilot/blender-3d-v3/renders/{walk,attack}_dir{0,4}_f*.png`) composited on white, fixed union alpha bbox per clip, premultiplied-alpha LANCZOS resize to 82 % height (`inputs/arm2/<clip>/f00..`).
- **Pack pass (both arms, unchanged from PR #22):** per-frame foreground key from the generated 384² frame (border-median flat-background key, border-connected + enclosed components, 1 px opening to strip white-halo rim, ~74 px minimum component filter) → PR #20 `composite_area_box` scale normalisation against the source composite non-shadow silhouette → PR #18 `g_1x_mode` (palette-first semantic block quantise at hi-res → modal runtime palette index per 1× logical pixel → NEAREST ×4) → runtime `hmf_l` `[30,27,66,84,23,30,0]` → exact palette/SetRange verification. No canonical-head anchor applied (the arm measures what the video model actually paints).
- Clips: `walk dir0` 10 f, `attack dir0` 14 f, `walk dir4` 10 f, `attack dir4` 14 f → 48 frames per arm, 96 frames total.

## 3. Metrics

### 3.1 Motion vs source composite (body+weapon non-shadow, same metric as PR #22)

| metric | Arm 1 walk d0 | Arm 1 attack d0 | Arm 1 walk d4 | Arm 1 attack d4 | Arm 2 walk d0 | Arm 2 attack d0 | Arm 2 walk d4 | Arm 2 attack d4 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| silhouette IoU mean | 0.555 | 0.455 | 0.485 | 0.302 | 0.528 | 0.443 | 0.503 | 0.329 |
| silhouette IoU min | 0.462 | 0.323 | 0.318 | 0.056 | 0.461 | 0.214 | 0.431 | 0.084 |
| centroid err mean / max (px) | 2.05 / 3.6 | 5.05 / 10.4 | 2.79 / 5.99 | 5.66 / 12.2 | 2.66 / 4.1 | 4.75 / 8.6 | 2.55 / 5.26 | 5.93 / 13.7 |
| gen / source silhouette area rel std | 0.086 / 0.051 | 0.103 / 0.103 | 0.050 / 0.061 | 0.134 / 0.132 | 0.055 / 0.051 | 0.110 / 0.103 | 0.061 / 0.061 | 0.131 / 0.132 |
| consecutive silhouette IoU gen / source | 0.663 / 0.784 | 0.465 / 0.725 | 0.465 / 0.668 | 0.335 / 0.651 | 0.670 / 0.784 | 0.511 / 0.725 | 0.558 / 0.668 | 0.387 / 0.651 |
| axe-tip distance range gen / source | 0.106 / 0.176 | 0.152 / 0.364 | 0.109 / 0.151 | 0.136 / 0.394 | 0.104 / 0.176 | 0.072 / 0.364 | 0.101 / 0.151 | 0.157 / 0.394 |
| axe-tip angle range gen / source (deg) | 65.8 / 32.0 | 162.6 / 177.7 | 146.6 / 178.6 | 177.0 / 179.1 | 32.0 / 32.0 | 175.5 / 177.7 | 136.0 / 178.6 | 169.4 / 179.1 |
| clipping x4 px total / max frame | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

*(Axe-tip = furthest silhouette pixel from centroid; it tracks axe swing only loosely because the airborne axe is not detached in the outputs — treat as a motion artefact indicator, not a weapon-state measure.)*

### 3.2 Identity / frame consistency (`sprite_face.py`, source-head-centroid aligned 80×80 x4 crops)

| action | Arm | face corr all-pairs | face MAD all-pairs % | face corr consec | face MAD consec % | face SSIM | body MAD consec % | body corr consec |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| walk d0 | **Arm 1** | 0.274 | 8.37 | 0.348 | 7.03 | 0.291 | 6.70 | 0.36 |
| walk d0 | **Arm 2** | 0.121 | 8.65 | 0.262 | 7.47 | 0.346 | 6.49 | 0.39 |
| attack d0 | Arm 1 | −0.009 | 12.49 | 0.108 | 11.24 | 0.183 | 8.86 | 0.13 |
| attack d0 | Arm 2 | 0.014 | 12.35 | 0.106 | 11.31 | 0.180 | 7.09 | 0.36 |
| walk d4 | Arm 1 | 0.176 | 14.38 | 0.296 | 11.96 | 0.337 | 7.49 | 0.21 |
| walk d4 | Arm 2 | 0.161 | 15.03 | 0.252 | 13.53 | 0.450 | 8.79 | 0.24 |
| attack d4 | Arm 1 | 0.030 | 13.74 | 0.045 | 13.40 | 0.218 | 7.09 | 0.18 |
| attack d4 | Arm 2 | 0.100 | 10.05 | 0.155 | 9.32 | 0.319 | 8.69 | 0.19 |

Supplementary **generated-head-aligned** metric (crop aligned to the generated head-core centroid = hair 76–87 | skin 40–51 | fixed ≥88, same 80×80 x4 window; shows what the video model itself paints):

| action | Arm | gen-head corr all-pairs | gen-head MAD all-pairs % | gen-head corr consec | gen-head MAD consec % | gen-head SSIM | ref corr |
|---|---|---:|---:|---:|---:|---:|---:|
| walk d0 | Arm 1 | 0.412 | 11.08 | 0.538 | 8.17 | 0.521 | 0.673 |
| walk d0 | Arm 2 | **0.668** | **6.38** | **0.717** | **5.33** | **0.593** | **0.821** |
| attack d0 | Arm 1 | 0.157 | 12.01 | 0.285 | 9.81 | 0.382 | 0.473 |
| attack d0 | Arm 2 | 0.005 | 11.52 | 0.203 | 8.34 | 0.362 | 0.382 |
| walk d4 | Arm 1 | 0.196 | 14.09 | 0.372 | 10.36 | 0.494 | 0.504 |
| walk d4 | Arm 2 | 0.429 | 9.96 | 0.519 | 7.51 | 0.582 | 0.705 |
| attack d4 | Arm 1 | −0.005 | 11.30 | 0.230 | 7.36 | 0.332 | 0.532 |
| attack d4 | Arm 2 | 0.044 | 10.25 | 0.228 | 8.31 | 0.343 | 0.412 |

Source fidelity is low by construction (face_src_corr −0.07…0.27, MAD 34–42 %): the figure is a generative repaint of the character from the PR #17 reference, disclosed under `pipeline/fidelity.md`.

### 3.3 Comparison vs per-frame FLUX (same pipeline/metrics; FLUX numbers from PR #19/#22)

| arm / metric | FLUX 3 per-frame no-head (PR #22) | FLUX 3 + PR #20 head anchor (PR #22) | frozen canonical `g_1x` (PR #22) | old PR #19 (same metric) | **motion transfer Arm 1** (this PR) | **motion transfer Arm 2** (this PR) |
|---|---:|---:|---:|---:|---:|---:|
| face corr all-pairs — walk d0 | 0.192 | **0.705** | 0.265 | — | 0.274 | 0.121 |
| face corr all-pairs — attack d0 | 0.028 | **0.685** | 0.172 | — | −0.009 | 0.014 |
| face corr all-pairs — attack d4 | 0.028 | **0.564** | 0.093 | — | 0.030 | 0.100 |
| face MAD all-pairs % — walk d0 | 14.41 | **5.09** | 11.40 | — | 8.37 | 8.65 |
| face MAD all-pairs % — attack d0 | 16.61 | **6.89** | 7.33 | — | 12.49 | 12.35 |
| face MAD all-pairs % — attack d4 | 17.12 | **7.49** | 15.27 | — | 13.74 | 10.05 |
| body MAD consec % — walk d0 | 12.16 | 12.17 | 3.87 | 6.72 | **6.70** | **6.49** |
| body MAD consec % — attack d0 | 11.15 | 11.12 | 6.52 | 9.71 | **8.86** | **7.09** |
| body MAD consec % — attack d4 | 13.62 | 13.53 | 6.66 | — | **7.09** | **8.69** |
| silhouette IoU mean — walk d0 | 0.560 | **0.571** | 0.492 | 0.479 | 0.555 | 0.528 |
| silhouette IoU mean — attack d0 | 0.477 | **0.499** | 0.281 | 0.353 | 0.455 | 0.443 |
| silhouette IoU mean — attack d4 | 0.416 | **0.456** | 0.393 | — | 0.302 | 0.329 |
| centroid err (px) — attack d0 | 4.52 | 4.12 | — | 8.43 | 5.05 | 4.75 |
| generated-head corr all-pairs — walk d0 | — | (stamped 1.000 local) | — | — | 0.412 | **0.668** |
| generated-head corr all-pairs — attack d0 | — | (stamped 1.000 local) | — | — | **0.157** | 0.005 |
| generated-head MAD all-pairs % — walk d0 | — | — | — | — | 11.08 | **6.38** |
| generated-head MAD all-pairs % — attack d0 | — | — | — | — | 12.01 | 11.52 |

Reading: motion transfer is the most stable **un-stamped** temporal arm on body MAD (about half the per-frame FLUX flicker, still above frozen) and matches FLUX+anchor's walk face stability only when aligned to its own generated head (Arm 2 walk). It loses on attack face corr because the model actually rotates/turns the head with the pose, and it loses to FLUX+anchor on silhouette IoU. FLUX+anchor's top face corr is a fixed stamped head — it buys consistency by killing head animation; the owner can choose which contract they want.

### 3.4 Palette / style / cost

| check | Arm 1 | Arm 2 |
|---|---:|---:|
| frames / opaque x4 px | 48 / 445,216 | 48 / 452,400 |
| membership / transparent / shadow violations | 0 / 0 / 0 | 0 / 0 / 0 |
| SetRange changed outside / missed | 0 / 0 | 0 / 0 |
| clipped x4 px total / max | 0 / 0 | 0 / 0 |
| unique indexed colours mean per frame | ~30 | ~30 |
| wall-clock per clip (s): walk d0 / attack d0 / walk d4 / attack d4 | 44.6 / 52.8 / 48.3 / 59.2 | 55.4 / 72.8 / 57.1 / 72.2 |
| mean / total | 51.25 s / 205.0 s | 64.38 s / 257.5 s |
| peak server RSS (GB) | 10.4–10.5 | 10.5–12.8 |
| $ per clip / total | $0.00 / $0.00 (self-hosted MPS) | $0.00 / $0.00 (self-hosted MPS) |
| model download | 25.64 GB one-off (~6 min) | same shared weights |

Git diff holds code, report, metrics JSON and review-sheet PNGs only — no keys, no weights.

## 4. Honest gaps

- **Pilot scale:** 4 clips, one character, 2 facings, 384×384, 6 steps, one fixed seed per clip; no higher-res / longer-clip / seed sweep, no other directions or actions, no in-engine replay, no arm-3 comparison.
- **Airborne axe:** neither arm detaches the axe from the hand during the toss phase, despite the driving video showing a detached axe overhead (same failure mode as FLUX on dir0 f03/f05). Keep the engine's separate body + weapon BAM layer architecture (PR #22 recommendation stands).
- **Head/face alignment:** motion-transfer heads are placed by the driving pose, not pinned to the source head centroid; the source-mask `sprite_face` numbers are therefore not directly comparable to the stamped-head anchor. Both metric views are reported.
- **Palette look:** the 1× `hmf_l` read is dark/muddy compared with the source sprite and with FLUX + head anchor; residual bright steel specks need more than the 1 px opening (e.g. soften hi-res speculars before semantic quantise, or lean on the engine's layered body/weapon route). Not a final production sprite.
- **Wan-Animate-2 vs Wan2.2-Animate-14B (v1):** used the newer Animate-2 (no DWPose); v1 would need custom nodes (controlnet_aux/KJNodes/SAM2) not installed here. The v1 path was not attempted.

## 5. Reproduce

```sh
# ComfyUI server on 127.0.0.1:8188 (models already in ~/hd-exp/seedvr2/ComfyUI/models)
cd ~/hd-exp/seedvr2/ComfyUI && ~/hd-exp/seedvr2/venv/bin/python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch > ~/hd-exp/seedvr2/comfyui.log 2>&1 &

~/hd-exp/venv/bin/python pipeline/sprite_motion_transfer.py \
  --poses walk:0,attack:0,walk:4,attack:4 --arms arm1,arm2 --res 384 --steps 6 --seed 12345 \
  --out ~/hd-exp/sprite-pilot/motion-transfer-metrics.json \
  --pack-review-dir pack/review/sprite-pilot-1/motion-transfer
# stage selectors: --stage prep | run | post | all; --force re-runs a clip; outputs cached in scratch
```

Part of issue #6. Prior arm files/PRs #19–#27 untouched.
