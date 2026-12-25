#!/usr/bin/env python3
"""Compile one agent's LaTeX fragment in an isolated directory and render previews.

Usage:
  <venv_python> check_part.py <book_id> <part_name_without_ext> [--kind body|front] [--max-pages 8]
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path
import pymupdf

RT = Path(__file__).resolve().parents[1]
STY_DIR = RT / "template"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("book_id")
    ap.add_argument("part")
    ap.add_argument("--kind", default="body", choices=["body", "front"])
    ap.add_argument("--max-pages", type=int, default=8)
    args = ap.parse_args()

    bdir = RT / "books" / args.book_id
    tex_file = bdir / "tex" / f"{args.part}.tex"
    if not tex_file.exists():
        print(f"ERROR: missing {tex_file}")
        sys.exit(2)

    bdir_build = bdir / "build" / args.part
    bdir_build.mkdir(parents=True, exist_ok=True)

    rel_tex = os.path.relpath(tex_file, bdir_build)
    book_title = "测试书名"
    import json
    meta_p = bdir / "work" / "book_meta.json"
    if meta_p.exists():
        m = json.loads(meta_p.read_text(encoding="utf-8"))
        book_title = m.get("title", book_title)
    else:
        idx = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
        for b in idx:
            if b["id"] == args.book_id:
                # strip NN、 and author
                stem = b["filename"][:-4]
                parts = stem.split(" ", 1)
                book_title = parts[0].split("、", 1)[-1]
                break

    rel_graphics = os.path.relpath(bdir, bdir_build)
    rel_sty = os.path.relpath(STY_DIR, bdir_build)
    if args.kind == "front":
        setup = r"""\zxswfrontmatter"""
    else:
        setup = r"""\pagestyle{zxswbody}\renewcommand{\zxswbooktitle}{""" + book_title + r"""}\markboth{1. 测试节}{1. 测试节}"""

    wrapper = f"""\\documentclass[twoside,openany,fontset=none,UTF8]{{ctexart}}
\\usepackage{{{STY_DIR}/zxsw}}
\\graphicspath{{{{{rel_graphics}/}}{{{rel_sty}/}}}}
\\renewcommand{{\\zxswbooktitle}}{{{book_title}}}
\\begin{{document}}
{setup}
\\input{{{rel_tex}}}
\\end{{document}}
"""
    wpath = bdir_build / "wrapper.tex"
    wpath.write_text(wrapper, encoding="utf-8")

    cmd = ["xelatex", "-interaction=nonstopmode", "-halt-on-error", "wrapper.tex"]
    try:
        passes = 2 if args.kind == "front" else 1
        for _ in range(passes):
            p1 = subprocess.run(cmd, cwd=str(bdir_build), capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        print("ERROR: xelatex timed out (>120s)")
        sys.exit(3)

    log_text = (bdir_build / "wrapper.log").read_text(encoding="utf-8", errors="replace")
    errors = []
    lines = log_text.splitlines()
    for i, ln in enumerate(lines):
        if ln.startswith("!"):
            ctx = "\n".join(lines[i:i+8])
            errors.append(ctx)
            if len(errors) >= 5:
                break

    pdf_path = bdir_build / "wrapper.pdf"
    if p1.returncode != 0 or errors or not pdf_path.exists():
        print(f"FAIL: {args.part} (exit={p1.returncode})")
        for e in errors:
            print("---- LaTeX error ----")
            print(e)
        sys.exit(1)

    # Check overfull hboxes > 25pt and missing characters
    import re
    overfulls = re.findall(r"Overfull \\hbox \(([0-9.]+)pt\)", log_text)
    big_over = [x for x in overfulls if float(x) > 25]
    missing_chars = log_text.count("Missing character:")

    doc = pymupdf.open(str(pdf_path))
    npages = len(doc)
    nprev = min(npages, args.max_pages)
    prev_dir = bdir_build / "previews"
    prev_dir.mkdir(exist_ok=True)
    for old in prev_dir.glob("page_*.png"):
        old.unlink()
    # render first, middle, last samples up to nprev
    if npages <= nprev:
        idxs = list(range(npages))
    else:
        idxs = sorted(set([0, 1] + [round(i * (npages - 1) / (nprev - 1)) for i in range(nprev)]))
    for i in idxs:
        pix = doc[i].get_pixmap(dpi=90)
        pix.save(str(prev_dir / f"page_{i+1:03d}.png"))

    print(f"OK: {args.part} compiled ({npages} pages in test wrapper, exit={p1.returncode})")
    print(f"Previews in: {prev_dir} (pages rendered: {[i+1 for i in idxs]})")
    if big_over:
        print(f"WARN: {len(big_over)} overfull hboxes > 25pt (max {max(float(x) for x in overfulls):.1f}pt) — check wide formulas/tables")
    if missing_chars:
        print(f"WARN: {missing_chars} 'Missing character' warnings — check for unicode symbols (e.g. ①②, √, ≠) outside math mode or math inside text")
    # print undefined references / citations if any (ignore on pass 1)
if __name__ == "__main__":
    main()
