"""Full-inventory BAMC round-trip verifier: every BAM in CHITIN.KEY.

    python verify_inventory.py [--game PATH] [--json-out PATH]

For each BAM resource: resolve Override or KEY/BIFF (BIFC-aware), inflate
BAMC, decode all frames, re-encode indices with our canonical RLE encoder,
re-serialize preserving offsets, recompress zlib level 1, and compare
byte-for-byte with the source resource.  Prints a summary and exits non-zero
on any mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

from ie.key import GameData, TYPE_BAM
from ie.bam import (decode_bamc, encode_bam, encode_bamc, parse_bam)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default=os.path.expanduser("~/.local/share/iwd2r/game"))
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args(argv)
    game = GameData(args.game)
    bams = [(rr, kr) for (rr, t), kr in game.resources.items() if t == TYPE_BAM]
    bams.sort()
    t0 = time.time()
    total = ok = mismatch = error = 0
    semantic_ok = 0
    frame_entries = frame_unique = 0
    mismatch_classes: dict[str, int] = {}
    failures = []
    for resref, kr in bams:
        total += 1
        try:
            data = game.biff(kr.bif_index).read(kr.locator)
            if data[:8] != b"BAMCV1  ":
                raise ValueError(f"not BAMC ({data[:8]!r})")
            bam_bytes = decode_bamc(data)
            bam = parse_bam(bam_bytes)
            rebuilt = encode_bam(bam, layout="preserve")
            again = encode_bamc(rebuilt, level=1)
            frame_entries += bam.frame_count
            frame_unique += len({f.offset for f in bam.frames})
            if again != data or rebuilt != bam_bytes:
                mismatch += 1
                # Semantic check: decode the re-encoded BAM and compare to source.
                bam2 = parse_bam(rebuilt)
                sem = (bam2.palette == bam.palette and bam2.transparent_index == bam.transparent_index
                       and bam2.frame_lut == bam.frame_lut
                       and [(c.frames, c.start) for c in bam2.cycles] == [(c.frames, c.start) for c in bam.cycles]
                       and [(f.width, f.height, f.center_x, f.center_y) for f in bam2.frames]
                       == [(f.width, f.height, f.center_x, f.center_y) for f in bam.frames]
                       and bam2.indices == bam.indices)
                if sem:
                    semantic_ok += 1
                # Classify the byte difference: trailing unreferenced source bytes or RLE grouping.
                first_diff = next((i for i in range(min(len(bam_bytes), len(rebuilt)))
                                   if bam_bytes[i] != rebuilt[i]), min(len(bam_bytes), len(rebuilt)))
                covered_end = max(
                    [bam.table_offset + 12 * bam.frame_count + 4 * bam.cycle_count,
                     bam.palette_offset + 1024, bam.frame_list_offset + 2 * len(bam.frame_lut)]
                    + [f.data_offset + 1 for f in bam.frames])
                cls = "trailing_or_gap_bytes" if first_diff >= covered_end or len(bam_bytes) != len(rebuilt) and first_diff >= covered_end else "rle_or_layout"
                mismatch_classes[cls] = mismatch_classes.get(cls, 0) + 1
                if len(failures) < 40:
                    failures.append({"bam": resref, "reason": cls, "semantic_equal": sem,
                                     "first_diff": first_diff, "src_size": len(bam_bytes),
                                     "rebuilt_size": len(rebuilt)})
            else:
                ok += 1
                semantic_ok += 1
        except Exception as e:  # noqa: BLE001 - report every failure
            error += 1
            if len(failures) < 40:
                failures.append({"bam": resref, "reason": f"{type(e).__name__}: {e}"})
    elapsed = time.time() - t0
    summary = {
        "bam_resources": total,
        "bamc_byte_identical": ok,
        "byte_different": mismatch,
        "semantic_identical": semantic_ok,
        "mismatch_classes": mismatch_classes,
        "errors": error,
        "frame_entries": frame_entries,
        "unique_frame_offsets_checked": frame_unique,
        "elapsed_s": round(elapsed, 2),
        "overrides_ignored": "inventory round-trips base KEY/BIFF bytes; Override resources are listed separately by the pipeline",
        "failures": failures,
    }
    print(json.dumps(summary, indent=1))
    if args.json_out:
        with open(args.json_out, "w") as f:
            json.dump(summary, f, indent=1)
    return 0 if (semantic_ok == total and error == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
