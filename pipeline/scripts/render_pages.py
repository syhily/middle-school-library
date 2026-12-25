#!/usr/bin/env python3
"""Pre-render all original PDF pages to 120-DPI grayscale PNGs so agents can Read them directly."""
import concurrent.futures as cf
import json
import sys
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parents[2]
RT = ROOT / "retypeset"
DPI = int(sys.argv[1]) if len(sys.argv) > 1 else 120


def render_book(b):
    out_dir = RT / "books" / b["id"] / "orig_pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(b["pdf"])
    todo = []
    for i in range(len(doc)):
        out = out_dir / f"p{i+1:03d}.png"
        if not out.exists() or out.stat().st_size < 1000:
            todo.append(i)
    for i in todo:
        pix = doc[i].get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False)
        pix.save(str(out_dir / f"p{i+1:03d}.png"))
    return f"{b['id']}: rendered {len(todo)} new pages (total {len(doc)})"


def main():
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    with cf.ProcessPoolExecutor(max_workers=6) as ex:
        for msg in ex.map(render_book, books):
            print(msg, flush=True)


if __name__ == "__main__":
    main()
