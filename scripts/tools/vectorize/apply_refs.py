#!/usr/bin/env python3
"""Point a book's figure macros at their TikZ .tex files (extensionless tikz/<slot_id> paths).

Only replaces path arguments whose corresponding .tex file actually exists in books/<id>/tikz/.
Unconverted slots keep their original PNG path and continue to compile via \\includegraphics.

Usage:
  python3 scripts/tools/vectorize/apply_refs.py <bid> [<bid> ...] [--all]
"""
import argparse
import json
import re
from pathlib import Path

import common


def remaining_raster_refs(bid):
    tdir = common.ROOT / "books" / bid / "tex"
    cnt = 0
    for fp in common.source_files(tdir.parent):
        t = fp.read_text(encoding="utf-8")
        t = "\n".join("" if l.lstrip().startswith("%") else l.split("%")[0] for l in t.splitlines())
        for slot in common.iter_figure_slots(t):
            for _, val, _, _ in slot["path_args"]:
                v = val.strip()
                if not v.startswith("tikz/"):
                    cnt += 1
    return cnt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bids", nargs="*")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    bids = sorted(f"{i:02d}" for i in range(1, 49)) if args.all else [str(b).zfill(2) for b in args.bids]

    for bid in bids:
        work = common.WORK_ROOT / bid
        mp = work / "manifest.json"
        manifest = json.loads(mp.read_text()) if mp.exists() else common.scan_book_slots(bid)
        mapping = {}
        n_tex = 0
        for slot in manifest:
            tt = Path(slot["tikz_tex"])
            if tt.exists():
                mapping.setdefault(slot["path_value"], slot["tikz_base"])
                n_tex += 1
        n_rep = common.rewrite_book_slots(bid, mapping)
        rem = remaining_raster_refs(bid)
        print(f"[{bid}] tikz files mapped={len(mapping)} (slots with tex={n_tex}), path args replaced={n_rep}, remaining non-tikz image slots={rem}")


if __name__ == "__main__":
    main()
