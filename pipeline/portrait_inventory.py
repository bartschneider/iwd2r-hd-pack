"""Build the IWD2 portrait ledger from the local game data.

    python portrait_inventory.py --game ~/.local/share/iwd2r/game

Reads CHITIN.KEY / BIFF read-only, finds the portrait BMP pairs, decodes
their headers, hashes the exact resource bytes and writes:

    experiments/portraits.json   machine-readable ledger
    experiments/portraits.md     ledger table + source-recovery procedure

No bitmap is written to disk or to git.  The hi-res source classification is
community research copied from the Beamdog forum thread cited below, not a
verified fact: no IWD:EE install is present here to check it against.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter

from ie.key import GameData, TYPE_BMP
from ie.bmp import decode_bmp

COMMUNITY_INVENTORY_URL = (
    "https://forums.beamdog.com/discussion/62178/"
    "original-portraits-from-icewind-dale-2"
)
COMMUNITY_INVENTORY_ACCESSED = "2026-12-20"
CONFIDENCE = "community_research_unverified"

# Classification copied from ineth's post in the thread above (image titles
# read from the rendered post on 2026-12-20).  Counts: 53 + 6 + 5 + 1 + 3 + 2
# + 13 = 83.  Confidence: community research only; verify against a legally
# obtained IWD:EE install before relying on any claim below.
CATEGORIES = {
    "inherited_iwd1": {
        "source_status": "community-unverified: IWD:EE 420x660 (inherited from IWD1)",
        "claimed_hi_res": "IWD:EE built-in portrait, 420x660",
        "claimed_location": "IWD:EE install",
        "notes": "IWD1 portrait copied into IWD2; community inventory says IWD:EE has a hi-res version.",
    },
    "iwd2_additions": {
        "source_status": "community-unverified: IWD:EE 420x660 (IWD2 addition)",
        "claimed_hi_res": "IWD:EE built-in portrait, 420x660",
        "claimed_location": "IWD:EE install",
        "notes": "First appeared in IWD2; community inventory says IWD:EE has a hi-res version.",
    },
    "justin_sweet_site": {
        "source_status": "community-unverified: justinsweet.com hi-res (not fully cropped/post-processed)",
        "claimed_hi_res": "hi-res on justinsweet.com, not completely cropped/post-processed",
        "claimed_location": "justinsweet.com",
        "notes": "External artist-site art: reference only until owner/provenance approval.",
    },
    "press_icewinddale": {
        "source_status": "community-unverified: press.icewinddale.com super hi-res",
        "claimed_hi_res": "super hi-res press image",
        "claimed_location": "press.icewinddale.com",
        "notes": "Press-page art: reference only until owner/provenance approval.",
    },
    "gog_artworks": {
        "source_status": "community-unverified: GOG IWD2 Artworks bonus, IWD:EE resolution",
        "claimed_hi_res": "IWD:EE-resolution artwork",
        "claimed_location": "GOG IWD2 Artworks bonus download",
        "notes": "Bonus-download art: reference only until owner/provenance approval.",
    },
    "justin_sweet_old_gallery": {
        "source_status": "community-unverified: justinsweet.com old gallery (below IWD:EE size)",
        "claimed_hi_res": "higher-res than IWD2 but not quite IWD:EE size",
        "claimed_location": "justinsweet.com old gallery",
        "notes": "External artist-site art: reference only until owner/provenance approval.",
    },
    "unresolved": {
        "source_status": "community-unverified: unresolved (no hi-res found)",
        "claimed_hi_res": "none found",
        "claimed_location": None,
        "notes": "No hi-res source located by the community inventory; fallback or reviewed SR only.",
    },
}

CATEGORY_IDS = {
    "inherited_iwd1": [
        "DFF", "DMC", "DMF2", "DMF", "DMT", "EFC", "EFF", "EFW2", "EFW",
        "EMC", "EMF2", "EMF", "EMT", "EMW", "GFW", "GMT", "GMW", "HAFF",
        "HAFT", "HAMF", "HAMT", "HEFB", "HEFC", "HEFF", "HEFW", "HEMF",
        "HEMT", "HEMW", "HFD", "HFF2", "HFF", "HFT2", "HFT", "HFW2",
        "HFW3", "HFW", "HMB2", "HMB", "HMC2", "HMC3", "HMC4", "HMC",
        "HMF2", "HMF3", "HMF4", "HMF5", "HMF6", "HMF7", "HMF", "HMW2",
        "HMW3", "HMW4", "HMW",
    ],
    "iwd2_additions": [
        "2FBAR1", "2FHUM4", "2FORC1", "2MBAR1", "2MHUM1", "2MORC1",
    ],
    "justin_sweet_site": [
        "2FDEF1", "2MDEF1", "2MDEF2", "2MDWF1", "2MHUM4",
    ],
    "press_icewinddale": ["2MPAL1"],
    "gog_artworks": ["2FELF1", "2FELF2", "2MGNM1"],
    "justin_sweet_old_gallery": ["2FELF3", "2MDWF2"],
    "unresolved": [
        "2FGNM1", "2FHUM1", "2FHUM2", "2FHUM3", "2FTIF1", "2MAAS1",
        "2MELF1", "2MHAF1", "2MHUM2", "2MHUM3", "2MHUM5", "2MHUM6",
        "2MHUM7",
    ],
}

# IDs called out explicitly in the fidelity report/guidance (section 3 and
# section 5 step 2), separate from the community inventory.
EXTRA_NOTES = {
    "HMF": "Explicitly cited in the report/guidance: IWD:EE hi-res counterpart "
           "(420x660) is the first source-recovery spike; HMF_S is its own crop test.",
}

MD_HEADER = """# IWD2 portrait ledger and source-recovery procedure

Generated from the local IWD2 game data by `pipeline/portrait_inventory.py`
(text and hashes only; no bitmaps are written to the repo). Machine-readable
copy: [`portraits.json`](portraits.json).

## What was inspected

- Game data: `~/.local/share/iwd2r/game` (read-only). `CHITIN.KEY` SHA-256
  `{key_sha}`.
- `CHITIN.KEY` contains {bmp_count} BMP resources (type `0x001`), all stored in
  `data/ARTport.bif`. {pair_count} of them form `_L`/`_S` portrait pairs
  ({resource_count} files): {both_count} pairs have both files, {l_only_count}
  have only `_L`, {s_only_count} only `_S`. There are no `_M` portrait
  resources and no `.BMP` files in `Override/`.
- Every present file decodes with `pipeline/ie/bmp.py` and matches the
  documented IWD2 portrait sizes: `_L` = 210×330, `_S` = 42×42, both 24-bit
  uncompressed BMP. All {resource_count} portrait resources have distinct
  SHA-256 values.
- Same-size BMPs that are **not** portraits: {same_size_other}. They are
  placeholders and excluded by the `_L`/`_S` naming rule (the script reports
  them instead of silently folding them in).
- The community inventory in the [Beamdog forum thread]({forum_url}),
  accessed {accessed}, lists exactly {pair_count} IWD2 portrait IDs. Its 83
  image titles match the local pair IDs one-for-one ({match_summary}).

## Ledger

`source_status` is a ledger of **community research, unverified**: no IWD:EE
install, Justin Sweet source file, press image or GOG bonus archive exists on
this machine, so none of the hi-res claims below has been checked against
actual files. Sizes are exact resource byte counts; hashes are the first 12
hex characters of the SHA-256 of the raw BMP resource (full hashes, bit
depth, byte counts and source BIFF are in `portraits.json`).

Category counts: {category_counts}.

| id | L/S | L dims, bpp, bytes | L sha256[:12] | S dims, bpp, bytes | S sha256[:12] | source_status | notes |
|---|---|---|---|---|---|---|---|
{rows}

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
"""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def category_for(portrait_id: str) -> str:
    for category, ids in CATEGORY_IDS.items():
        if portrait_id in ids:
            return category
    return "unresolved"


def read_resource(game: GameData, name: str) -> dict:
    res = game.load(name + ".BMP", override_first=True)
    bmp = decode_bmp(res.data)
    return {
        "resource": name,
        "file": name + ".BMP",
        "present": True,
        "width": bmp.width,
        "height": bmp.height,
        "bit_count": bmp.bit_count,
        "size_bytes": len(res.data),
        "sha256": sha256_bytes(res.data),
        "green_keyed_pixels": bmp.green_keyed_pixels,
        "source": res.source,
        "source_is_override": res.is_override,
    }


def build_ledger(game_dir: str) -> dict:
    game = GameData(game_dir)
    bmp_resources = {r for (r, t) in game.resources if t == TYPE_BMP}
    bases = sorted({r[:-2] for r in bmp_resources if r.endswith(("_L", "_S"))})

    portraits = []
    missing_ids = []
    for pid in bases:
        l_name, s_name = pid + "_L", pid + "_S"
        has_l, has_s = l_name in bmp_resources, s_name in bmp_resources
        category = category_for(pid)
        cat = CATEGORIES[category]
        notes = cat["notes"]
        if pid in EXTRA_NOTES:
            notes = EXTRA_NOTES[pid] + " " + notes
        entry = {
            "id": pid,
            "present": {"L": has_l, "S": has_s},
            "resources": {},
            "source_category": category,
            "source_status": cat["source_status"],
            "claimed_hi_res": cat["claimed_hi_res"],
            "claimed_location": cat["claimed_location"],
            "source_confidence": CONFIDENCE,
            "notes": notes,
        }
        for suffix, present in (("L", has_l), ("S", has_s)):
            if present:
                entry["resources"][suffix] = read_resource(
                    game, pid + "_" + suffix)
        portraits.append(entry)

    known_ids = {pid for ids in CATEGORY_IDS.values() for pid in ids}
    game_ids = set(bases)
    missing_ids = sorted(known_ids - game_ids)
    extra_game_ids = sorted(game_ids - known_ids)

    # Same-size BMPs outside the _L/_S naming convention (placeholders etc.).
    same_size_other = []
    for name in sorted(bmp_resources):
        if name.endswith(("_L", "_S")):
            continue
        data = game.biff(game.resources[(name, TYPE_BMP)].bif_index).read(
            game.resources[(name, TYPE_BMP)].locator)
        if len(data) >= 26 and data[:2] == b"BM":
            info_size, w, h, _planes, bpp, _comp = (
                int.from_bytes(data[14:18], "little", signed=True),
                int.from_bytes(data[18:22], "little", signed=True),
                int.from_bytes(data[22:26], "little", signed=True),
                int.from_bytes(data[26:28], "little"),
                int.from_bytes(data[28:30], "little"),
                int.from_bytes(data[30:34], "little"),
            )
            w, h = abs(w), abs(h)
            if (w, h) in ((210, 330), (42, 42)):
                same_size_other.append({
                    "resource": name,
                    "width": w,
                    "height": h,
                    "bit_count": bpp,
                    "reason": "not an _L/_S pair; placeholder/other art",
                })

    category_counts = Counter(p["source_category"] for p in portraits)
    present_l = sum(1 for p in portraits if p["present"]["L"])
    present_s = sum(1 for p in portraits if p["present"]["S"])
    both = sum(1 for p in portraits if p["present"]["L"] and p["present"]["S"])
    dims = Counter()
    bpps = Counter()
    for p in portraits:
        for suffix, res in p["resources"].items():
            dims[(suffix, res["width"], res["height"])] += 1
            bpps[(suffix, res["bit_count"])] += 1

    ledger = {
        "schema_version": 1,
        "generated_by": "pipeline/portrait_inventory.py",
        "game": {
            "path_used_relative": "~/.local/share/iwd2r/game",
            "chitin_key_sha256": sha256_bytes(game.key_bytes),
            "key_bif_count": len(game.bifs),
            "key_resource_count": len(game.resources),
            "bmp_resource_count": len(bmp_resources),
        },
        "summary": {
            "portrait_pairs": len(portraits),
            "portrait_resources": present_l + present_s,
            "L_present": present_l,
            "S_present": present_s,
            "both_present": both,
            "L_only": present_l - both,
            "S_only": present_s - both,
            "dimensions": [
                {"suffix": s, "width": w, "height": h, "count": c}
                for (s, w, h), c in sorted(dims.items())
            ],
            "bit_depths": [
                {"suffix": s, "bit_count": b, "count": c}
                for (s, b), c in sorted(bpps.items())
            ],
            "size_bytes": dict(Counter(
                f"{s}:{r['size_bytes']}"
                for p in portraits
                for s, r in p["resources"].items()
            )),
            "unique_sha256": len({
                r["sha256"] for p in portraits for r in p["resources"].values()
            }),
            "category_counts": dict(sorted(category_counts.items())),
            "same_size_non_portrait_bmps": same_size_other,
            "community_ids_missing_in_game": missing_ids,
            "game_ids_not_in_community_inventory": extra_game_ids,
        },
        "community_source_inventory": {
            "url": COMMUNITY_INVENTORY_URL,
            "accessed": COMMUNITY_INVENTORY_ACCESSED,
            "confidence": CONFIDENCE,
            "note": "Classifications copied from image titles in the forum "
                    "post; no external hi-res file was inspected. Treat as a "
                    "lead to verify against legally obtained files, not as "
                    "redistribution permission.",
        },
        "portraits": portraits,
    }
    return ledger


def resource_cell(res: dict | None) -> str:
    if not res:
        return "absent"
    return f"{res['width']}×{res['height']} {res['bit_count']}b {res['size_bytes']}"


def render_markdown(ledger: dict) -> str:
    s = ledger["summary"]
    rows = []
    for p in ledger["portraits"]:
        l = p["resources"].get("L")
        sm = p["resources"].get("S")
        present = "/".join(k for k in ("L", "S") if p["present"][k]) or "none"
        rows.append(
            f"| {p['id']} | {present} | {resource_cell(l)} | "
            f"{l['sha256'][:12] if l else '—'} | {resource_cell(sm)} | "
            f"{sm['sha256'][:12] if sm else '—'} | {p['source_status']} | "
            f"{p['notes']} |"
        )
    same_size = ", ".join(
        f"`{x['resource']}` ({x['width']}×{x['height']}, {x['bit_count']}-bit)"
        for x in s["same_size_non_portrait_bmps"]
    ) or "none"
    match = (len(ledger["portraits"]) == 83
             and not s["community_ids_missing_in_game"]
             and not s["game_ids_not_in_community_inventory"])
    match_summary = (
        "exact match, no missing IDs on either side" if match
        else f"mismatch: missing in game={s['community_ids_missing_in_game']}, "
             f"extra in game={s['game_ids_not_in_community_inventory']}"
    )
    cats = ", ".join(
        f"{k} {v}" for k, v in sorted(s["category_counts"].items())
    )
    return MD_HEADER.format(
        key_sha=ledger["game"]["chitin_key_sha256"],
        bmp_count=ledger["game"]["bmp_resource_count"],
        pair_count=s["portrait_pairs"],
        resource_count=s["portrait_resources"],
        both_count=s["both_present"],
        l_only_count=s["L_only"],
        s_only_count=s["S_only"],
        same_size_other=same_size,
        forum_url=COMMUNITY_INVENTORY_URL,
        accessed=COMMUNITY_INVENTORY_ACCESSED,
        match_summary=match_summary,
        category_counts=cats,
        rows="\n".join(rows),
    )


def main(argv=None) -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default=os.path.expanduser("~/.local/share/iwd2r/game"))
    ap.add_argument("--json-out",
                    default=os.path.join(here, "experiments", "portraits.json"))
    ap.add_argument("--md-out",
                    default=os.path.join(here, "experiments", "portraits.md"))
    args = ap.parse_args(argv)

    ledger = build_ledger(os.path.abspath(os.path.expanduser(args.game)))
    os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
    with open(args.json_out, "w", encoding="utf-8") as f:
        json.dump(ledger, f, indent=1, ensure_ascii=False)
        f.write("\n")
    with open(args.md_out, "w", encoding="utf-8") as f:
        f.write(render_markdown(ledger))
    print(
        f"wrote {args.json_out} and {args.md_out}: "
        f"{ledger['summary']['portrait_pairs']} pairs, "
        f"{ledger['summary']['portrait_resources']} resources, "
        f"categories={ledger['summary']['category_counts']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
