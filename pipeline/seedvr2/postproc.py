"""Post-process + QA helpers for the SeedVR2 HD-pack arm."""
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from skimage.metrics import structural_similarity as ssim


def true_colours(up, x1, sigma=2.0):
    """PST:EE Forever low-frequency colour correction (tools/hires/upscale.py:22-32).

    up: uint8 RGB (h*k, w*k, 3); x1: uint8 RGB (h, w, 3). Blur source and block-averaged HD over
    `sigma` source pixels; add the low-frequency difference back to the HD image.
    """
    h, w = x1.shape[:2]
    k = up.shape[0] // h
    g = lambda v: ndi.gaussian_filter(v, (sigma, sigma, 0))
    d = g(x1.astype(np.float32)) - g(up.reshape(h, k, w, k, 3).mean((1, 3), dtype=np.float32))
    big = np.stack([np.asarray(Image.fromarray(d[..., c]).resize((w * k, h * k), Image.BILINEAR)) for c in range(3)], -1)
    return np.clip(np.round(up + big), 0, 255).astype(np.uint8)


def fill_transparent(rgb, alpha_mask, mode="nearest"):
    """RGB input for the model: nearest opaque colour under transparent pixels (or black)."""
    rgb = rgb.copy()
    tr = alpha_mask == 0
    if not tr.any() or not (~tr).any():
        return rgb
    if mode == "black":
        rgb[tr] = 0
        return rgb
    idx = ndi.distance_transform_edt(tr, return_distances=False, return_indices=True)
    rgb[tr] = rgb[idx[0][tr], idx[1][tr]]
    return rgb


def downscale_box(img, factor):
    """Integer BOX downsample."""
    if factor == 1:
        return img
    w, h = img.size
    return img.resize((w // factor, h // factor), Image.BOX)


def coverage_alpha(alpha4, k=4, soft=False):
    """Reconstruct alpha at k x from a 1x coverage mask: nearest (hard pixel-grid) by default."""
    a = (np.asarray(alpha4) > 127).astype(np.uint8) * 255
    im = Image.fromarray(a, "L")
    if soft:
        return np.asarray(im.resize((im.width * k, im.height * k), Image.LANCZOS))
    return np.asarray(im.resize((im.width * k, im.height * k), Image.NEAREST))


def qa_stats(arr):
    """Numeric validity checks on an RGB/RGBA uint8 array."""
    rgb = arr[..., :3].astype(np.float32)
    st = {
        "finite": bool(np.isfinite(arr).all()),
        "mean": [round(float(x), 2) for x in rgb.mean((0, 1))],
        "std": round(float(rgb.std()), 2),
        "pct_near_black": round(float((rgb.max(-1) <= 2).mean() * 100), 2),
        "pct_white": round(float((rgb.min(-1) >= 253).mean() * 100), 2),
    }
    if arr.shape[-1] == 4:
        a = arr[..., 3]
        st["alpha_mean"] = round(float(a.mean()), 2)
        st["opaque_pct"] = round(float((a == 255).mean() * 100), 2)
    st["ok"] = st["finite"] and st["std"] > 2.0 and st["pct_near_black"] < 99.0
    return st


def compare_to_source(orig_rgba, hd_rgba, k=4):
    """Downsample HD to 1x with BOX and compare against the source (RGB over opaque pixels)."""
    hd1 = np.asarray(downscale_box(Image.fromarray(hd_rgba, "RGBA"), k).convert("RGB"), dtype=np.float32)
    o1 = np.asarray(orig_rgba[..., :3], dtype=np.float32)
    mask = orig_rgba[..., 3] > 0 if orig_rgba.shape[-1] == 4 else np.ones(o1.shape[:2], bool)
    diff = np.abs(hd1 - o1)[mask]
    mae = float(diff.mean()) if diff.size else float("nan")
    mse = float((diff ** 2).mean()) if diff.size else float("nan")
    psnr = float(10 * np.log10(255.0 ** 2 / mse)) if mse > 0 else 99.0
    try:
        # SSIM on the 1x composite over black (so transparent-pixel RGB cannot skew it)
        def over_black(a):
            if a.shape[-1] == 4:
                return (a[..., :3].astype(np.float32) * (a[..., 3:4].astype(np.float32) / 255.0))
            return a[..., :3].astype(np.float32)
        o1b = over_black(orig_rgba)
        hd1_full = np.asarray(downscale_box(Image.fromarray(hd_rgba, "RGBA"), k).convert("RGBA"))
        h1b = over_black(hd1_full)
        win = 3 if min(o1.shape[:2]) < 7 else 7
        s = float(ssim(o1b, h1b, channel_axis=2, data_range=255, win_size=win))
    except Exception:
        s = float("nan")
    out = {"mae_1x": round(mae, 3), "psnr_1x": round(psnr, 2), "ssim_1x": round(s, 4)}
    if orig_rgba.shape[-1] == 4:
        a0 = orig_rgba[..., 3].astype(np.float32) / 255.0
        a1 = np.asarray(downscale_box(Image.fromarray(hd_rgba[..., 3], "L"), k), dtype=np.float32) / 255.0
        out["alpha_mean_src"] = round(float(a0.mean()), 4)
        out["alpha_mean_hd1"] = round(float(a1.mean()), 4)
        out["alpha_mae_1x"] = round(float(np.abs(a1 - a0).mean()), 4)
    return out


def checker_bg(w, h, cell=16):
    y, x = np.mgrid[0:h, 0:w]
    c = (((x // cell) + (y // cell)) % 2).astype(np.uint8)
    bg = np.where(c[..., None] == 0, 200, 255).astype(np.uint8).repeat(3, -1)
    return bg


def compose_on(rgba, bg):
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    return np.clip(rgba[..., :3].astype(np.float32) * a + bg * (1 - a), 0, 255).astype(np.uint8)


def contact_sheet(items, cols, pad=8, title=None, bg=(24, 24, 28), min_cw=0):
    """items: list of (label, PIL.Image RGB). Returns PIL.Image."""
    if not items:
        return None
    cw = max(max(im.width for _, im in items), min_cw)
    ch = max(im.height for _, im in items)
    lh = 16
    rows = (len(items) + cols - 1) // cols
    head = 24 if title else 0
    W = cols * (cw + pad) + pad
    H = head + rows * (ch + lh + pad) + pad
    sheet = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(sheet)
    if title:
        d.text((pad, 5), title, fill=(230, 230, 235))
    for i, (label, im) in enumerate(items):
        r, c = divmod(i, cols)
        x = pad + c * (cw + pad)
        y = head + pad + r * (ch + lh + pad)
        d.text((x, y), label, fill=(210, 210, 215))
        sheet.paste(im, (x, y + lh))
    return sheet
