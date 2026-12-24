#!/usr/bin/env python3
"""Review sheets for the all-creature EPX/Scale2x x4 baseline (issue #6 item 1).

Renders source 1x vs the indexed x4 baseline (pipeline/sprite_baseline.py
output) at 1x / 1.5x / 4x display zoom for a handful of varied creatures
(human fighter body+axe, beetle, iron golem, fire elemental, skeleton, dragon)
plus a deterministic random sample.  Derived game art: review only, under
pack/review/sprite-pilot-1/baseline/ in the repo; never under pipeline/.

Usage:
  ~/hd-exp/venv/bin/python pipeline/sprite_baseline_review.py
"""
from __future__ import annotations

import argparse
import json
import random
import os
import sys
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parent
sys.path.insert(0, str(_HERE))

import sprite_anim_study as study  # noqa: E402
from sprite_deterministic_upscale import (  # noqa: E402
    BG, ZOOM_TAG, flatten, make_sheet, nearest_display, resample_area,
)
from ie.key import GameData  # noqa: E402
from ie.bam import parse_bamc_or_bam  # noqa: E402

BASELINE = Path(os.path.expanduser("~/hd-exp/sprite-baseline"))
REVIEW_DIR = _REPO / "pack/review/sprite-pilot-1/baseline"
GAME = Path(os.path.expanduser("~/.local/share/iwd2r/game"))
ZOOMS = (1.0, 1.5, 4.0)
BG_RGB = (84, 84, 84)

# (label, [(bif, resource), ...] in draw order, sequence, cycle, frame index)
ROWS = [
    ("human fighter + axe\nwalk d0 f04 (CDMB1G11+WQLAXG1)",
     [("ANMCHAR", "CDMB1G11"), ("ANMWEAP", "WQLAXG1")], "walk", 0, 4),
    ("human fighter + axe\nattack d0 f07 (CDMB1A1+WQLAXA1)",
     [("ANMCHAR", "CDMB1A1"), ("ANMWEAP", "WQLAXA1")], "attack_1", 0, 7),
    ("beetle walk d0 f08 (MBETWK)",
     [("ANMBEET", "MBETWK")], "walk", 0, 8),
    ("iron golem walk d0 f05 (MGIRWK)",
     [("ANMGOLM", "MGIRWK")], "walk", 0, 5),
    ("fire elemental walk d0 f05 (MELFWK)",
     [("ANMELEM", "MELFWK")], "walk", 0, 5),
    ("skeleton walk d0 f05 (MSKAAWK)",
     [("ANMSKEL", "MSKAAWK")], "walk", 0, 5),
    ("dragon layer G1 block d0 f02 (MDR24100)",
     [("ANMDRG2", "MDR24100")], None, 0, 2),
]


class SourceCache:
    """Read source BAMs / baseline manifests on demand."""

    def __init__(self, baseline: Path, game_dir: Path):
        self.baseline = baseline
        self.game = None
        self.game_dir = game_dir
        self._bam = {}
        self._man = {}

    def manifest(self, bif: str, res: str) -> dict:
        key = (bif, res)
        if key not in self._man:
            p = self.baseline / "bifs" / bif / res / "manifest.json"
            self._man[key] = json.loads(p.read_text())
        return self._man[key]

    def source_bam(self, res: str):
        if res not in self._bam:
            if self.game is None:
                self.game = GameData(str(self.game_dir))
            r = self.game.load(res + ".BAM")
            self._bam[res] = parse_bamc_or_bam(r.data)
        return self._bam[res]

    def frame_meta(self, bif: str, res: str, sequence, cycle: int, k: int):
        m = self.manifest(bif, res)
        cy = None
        for c in m["cycles"]:
            if c["cycle"] == cycle and (sequence is None
                                        or c["sequence"] == sequence):
                cy = c
                break
        if cy is None:
            # sequence dir may include block suffix; match cycle + prefix
            cands = [c for c in m["cycles"]
                     if c["cycle"] == cycle and (sequence is None
                                                 or c["sequence"].startswith(sequence))]
            if not cands:
                raise KeyError(f"{res}: cycle {cycle} seq {sequence}")
            cy = cands[0]
        return m, cy, cy["frames"][k]

    def palette_rgb(self, bif: str, res: str, runtime: bool) -> np.ndarray:
        if runtime:
            rth, _vals, _info = study.load_runtime_lut()
            return np.asarray(rth, dtype=np.uint8)
        raw = (self.baseline / "bifs" / bif / res / "palette.pal").read_bytes()
        bgra = np.frombuffer(raw, dtype=np.uint8).reshape(256, 4)
        return bgra[:, [2, 1, 0]].copy()


def compose_row(cache: SourceCache, layers: list, sequence: str, cycle: int, k: int):
    """Compose layers at shared anchor; returns (src1_idx, x4_idx, palette_rgb)."""
    metas = []
    for bif, res in layers:
        m, cy, fr = cache.frame_meta(bif, res, sequence, cycle, k)
        metas.append((bif, res, m, cy, fr))
    # union canvas bounds (1x, anchor-relative)
    left = min(c["union_canvas"]["left"] for *_, c, _ in metas) - 2
    top = min(c["union_canvas"]["top"] for *_, c, _ in metas) - 2
    right = max(c["union_canvas"]["right"] for *_, c, _ in metas) + 2
    bottom = max(c["union_canvas"]["bottom"] for *_, c, _ in metas) + 2
    W, H = right - left, bottom - top
    ox, oy = -left, -top
    src = np.zeros((H, W), dtype=np.uint8)
    x4 = np.zeros((H * 4, W * 4), dtype=np.uint8)
    # runtime hmf_l for false-colour character sheets; fixed palette otherwise
    m0 = metas[0][2]
    runtime = m0.get("palette_model") == "false_color_ranges"
    pal = cache.palette_rgb(metas[0][0], metas[0][1], runtime)
    for bif, res, m, cy, fr in metas:
        if fr["all_transparent"]:
            continue
        bam = cache.source_bam(res)
        idx = np.frombuffer(bam.indices[fr["frame_entry"]], dtype=np.uint8) \
            .reshape(fr["height"], fr["width"])
        bx = ox - fr["center_x"]
        by = oy - fr["center_y"]
        sub = src[by:by + fr["height"], bx:bx + fr["width"]]
        msk = idx != 0
        sub[msk] = idx[msk]
        x4path = cache.baseline / "bifs" / bif / res / fr["idx"]
        idx4 = np.fromfile(x4path, dtype=np.uint8).reshape(
            fr["height"] * 4, fr["width"] * 4)
        bx4 = bx * 4
        by4 = by * 4
        sub4 = x4[by4:by4 + fr["height"] * 4, bx4:bx4 + fr["width"] * 4]
        msk4 = idx4 != 0
        sub4[msk4] = idx4[msk4]
    return src, x4, pal


def idx_to_rgba(idx: np.ndarray, pal: np.ndarray) -> np.ndarray:
    rgba = np.zeros(idx.shape + (4,), dtype=np.uint8)
    rgba[..., :3] = pal[idx]
    rgba[..., 3] = np.where(idx != 0, 255, 0).astype(np.uint8)
    return rgba


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default=str(BASELINE))
    ap.add_argument("--game", default=str(GAME))
    ap.add_argument("--out", default=str(REVIEW_DIR))
    ap.add_argument("--seed", type=int, default=20261224)
    args = ap.parse_args()
    cache = SourceCache(Path(args.baseline).expanduser(), Path(args.game).expanduser())
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    frames = []
    for label, layers, seq, cy, k in ROWS:
        src, x4, pal = compose_row(cache, layers, seq, cy, k)
        frames.append({
            "label": label, "src": idx_to_rgba(src, pal),
            "x4": idx_to_rgba(x4, pal),
            "shape_1x": [src.shape[1], src.shape[0]],
            "shape_x4": [x4.shape[1], x4.shape[0]],
        })
        print(f"row {label.splitlines()[0]}: {src.shape[1]}x{src.shape[0]} -> "
              f"{x4.shape[1]}x{x4.shape[0]}")

    for z in ZOOMS:
        tag = ZOOM_TAG[z]
        cells = []
        for fr in frames:
            src_disp = nearest_display(fr["src"], z)
            x4_asset = fr["x4"] if z == 4.0 else resample_area(fr["x4"], z)
            cells.append([flatten(src_disp, BG_RGB), flatten(x4_asset, BG_RGB)])
        title = (f"creature baseline — source 1x vs EPX/Scale2x x4 at {tag} display "
                 f"(palette-exact indexed out; human runtime hmf_l, others fixed "
                 f"palette; grey {BG_RGB[0]} bg)")
        labels = ["source 1x\n(nearest display)", "EPX/Scale2x x4\n(indexed baseline)"]
        p = out_dir / f"sheet_{tag}_baseline.png"
        make_sheet(title, labels, [f["label"] for f in frames], cells, p, z)
        print("sheet", p)

    # Deterministic random sample of single-frame creature BAMs across BIFs.
    inv = json.loads((Path(args.baseline).expanduser() / "inventory.json").read_text())
    rng = random.Random(args.seed)
    cands = [r for r in inv["resources"]
             if r.get("category") == "creature_animation"
             and r.get("frames_exported", 0) > 0
             and r.get("palette_model") == "fixed"]
    rng.shuffle(cands)
    sample_rows = []
    for rec in cands:
        if len(sample_rows) >= 8:
            break
        bif, res = rec["bif"], rec["resource"]
        m = cache.manifest(bif, res)
        if not m.get("cycles"):
            continue
        cy = m["cycles"][0]
        if not cy["frames"]:
            continue
        fr = cy["frames"][len(cy["frames"]) // 2]
        if fr["all_transparent"]:
            continue
        try:
            src, x4, pal = compose_row(cache, [(bif, res)], cy["sequence"],
                                       cy["cycle"], fr["index"])
        except Exception:
            continue
        if src.size == 0 or not (src != 0).any():
            continue
        sample_rows.append({
            "label": f"random sample: {res} ({bif.lower()})\n"
                     f"seq {cy['sequence']} dir{cy['bam_direction']} "
                     f"f{fr['index']:02d}",
            "src": idx_to_rgba(src, pal), "x4": idx_to_rgba(x4, pal),
        })
    if sample_rows:
        cells = []
        for fr in sample_rows:
            cells.append([
                flatten(nearest_display(fr["src"], 4.0), BG_RGB),
                flatten(fr["x4"], BG_RGB),
            ])
        p = out_dir / "random_sample_4x_baseline.png"
        make_sheet(
            f"creature baseline — random sample (seed {args.seed}), source vs EPX x4 at 4x",
            ["source 1x\n(nearest x4 display)", "EPX/Scale2x x4\n(indexed baseline)"],
            [f["label"] for f in sample_rows], cells, p, 4.0)
        print("sheet", p)

    meta = {
        "generated_by": "pipeline/sprite_baseline_review.py",
        "seed": args.seed,
        "sheets": sorted(p.name for p in out_dir.glob("*.png")),
        "rows": [f["label"] for f in frames],
        "random_sample_rows": [f["label"] for f in sample_rows],
        "palette_note": "human rows rendered in runtime hmf_l palette "
                        "(ranges 4..87 substituted; indexed baseline indices "
                        "unchanged); other rows in their fixed BAM palette; "
                        "index 0 transparent, index 1 shadow opaque black.",
    }
    (out_dir / "sheets.json").write_text(json.dumps(meta, indent=1) + "\n")
    print("wrote", out_dir)


if __name__ == "__main__":
    main()
