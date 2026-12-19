# SeedVR2 arm — model hashes, versions and recipe

Machine: Apple M5 Max, 18 cores, 128 GB unified memory, macOS 27.3 (26C62). Date: 2026-12-19 (UTC).

## Models (Hugging Face `Comfy-Org/SeedVR2`, Apache-2.0 per Comfy docs)

| File | Bytes | SHA-256 |
|---|---:|---|
| `diffusion_models/seedvr2_7b_int8_convrot.safetensors` | 8,334,897,976 | `5aa0d25fc9d35e449b659d0c9a5dcb22e2a4fa04032101b95a39da42b32c1be6` |
| `diffusion_models/seedvr2_3b_int8_convrot.safetensors` (fallback, smoke-tested only) | 3,458,259,704 | `c3dec8bcc5916843a8a858572970597462e1f2dc598d6dfd818f6cd40f53a157` |
| `vae/seedvr2_ema_vae_fp16.safetensors` | 501,324,814 | `20678548f420d98d26f11442d3528f8b8c94e57ee046ef93dbb7633da8612ca1` |

## Runtime versions

- ComfyUI (native upstream clone, no custom nodes): **0.49.0**, commit `3345662d7ab15b79fad722a618152b8d3d4dc7a7`
- Python 3.12.13 (uv venv), PyTorch 2.16.0 (MPS built + available), torchvision 0.29.2
- transformers 5.27.1, safetensors 0.8.0, numpy 2.5.5, Pillow 13.0.0, scipy 1.18.1, scikit-image 0.26.0
- comfy-kitchen 0.2.44, comfy-aimdo 0.6.2, comfyui-frontend-package 1.62.3, comfyui-workflow-templates 0.11.142
- Device MPS; ComfyUI default attention (sub-quadratic optimization); INT8 convrot ops via comfy-kitchen eager emulation; `model weight dtype torch.bfloat16, manual cast: torch.bfloat16`; VAE fp16
- Server: `cd ~/hd-exp/seedvr2/ComfyUI && ../venv/bin/python main.py --listen 127.0.0.1 --port 8188 --disable-auto-launch`

## Recipe

- `LoadImage → ResizeImageMaskNode(lanczos, x4) → SeedVR2Preprocess → VAEEncodeTiled → SeedVR2Conditioning → KSampler → VAEDecodeTiled → SeedVR2PostProcessing → SaveImage`
- Model `seedvr2_7b_int8_convrot.safetensors` (`weight_dtype=default`), VAE `seedvr2_ema_vae_fp16.safetensors`
- Pre-resize lanczos x4, scale 4; seed **959948902156062** (fixed); **steps 1, cfg 1.0, sampler euler, scheduler simple, denoise 1.0**
- VAE tiled **tile 512 / overlap 128** (temporal 4096/8 defaults); one still frame per call (no video latent)
- Colour correction: masters `none`; variants `none` / `lab` / `pst` (PST:EE Forever `true_colours`, Gaussian sigma = 2.0 source px, applied post hoc to `none`)
- Input handling: transparent pixels filled from nearest opaque colour (black for FIREBAX); CDMB1G11 shadow pixels removed, filled from nearest non-transparent/non-shadow neighbour, reconstructed as separate nearest-x4 mask; alpha at x4 = nearest upscale of source hard coverage; x2 = BOX downsample of x4

## Inputs and outputs

- Sample bundles: `~/hd-exp/samples/` (lossless extract from PR #1 pipeline, `meta.json` + `READY`); game KEY SHA-256 `4e157c811ffe059f65a2d1135a5c85b550796b3e98c6b848c49107c87d5ed531`
- Per-run timings, memory, QA, input RGB SHA-256, raw-output SHA-256 and x4-master SHA-256 are in `metrics.json` in this directory.
- Counts: 90 x4 masters, 90 x2 BOX downsamples, 9 colour-variant masters, 10 shadow masks, 15 contact sheets, 6 area overlays (heavy files stay in `~/hd-exp/out/seedvr2/`, not in git).
- Reproducibility check: re-running `GBTNSTD/frame_001` with the same seed gave bit-identical pixels (max abs diff 0).
