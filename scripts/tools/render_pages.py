#!/usr/bin/env python3
"""Render pages of a built book to PNG for visual inspection, optionally as
side-by-side sheets.

Usage:
    python3 scripts/tools/render_pages.py 07 --pages 13,42 --per-row 2
    python3 scripts/tools/render_pages.py 03 --pages 94-96 --dpi 110 --per-row 3
    python3 scripts/tools/render_pages.py 05 --pages 75 --crop 768x400+0+100 --scale 200
    python3 scripts/tools/render_pages.py --pdf output/07.pdf --pages 1-3 --out review/07

Pages accept single numbers and ranges ("12-14,42"). Without --out, output goes
to build/NN/render/ (for a book id) or next to the PDF (for --pdf). Sheets are
named a-<first>-<last>.png; single pages p<NNNN>.png.

Dependencies: Ghostscript (`gs`); ImageMagick (`magick` or `montage`) for --per-row.
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("command failed: %s\n%s" % (" ".join(cmd), r.stderr[-2000:]))


def parse_pages(spec):
    pages = []
    for part in spec.split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            sys.exit("bad page spec: %r" % part)
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        pages += list(range(a, b + 1))
    return sorted(set(pages))


def render_page(pdf, page, dpi, out_png, crop=None, scale=None):
    cmd = ["gs", "-q", "-sDEVICE=pnggray", "-r%d" % dpi, "-dTextAlphaBits=4",
           "-dGraphicsAlphaBits=4", "-dNOPAUSE", "-dBATCH", "-dSAFER",
           "-dFirstPage=%d" % page, "-dLastPage=%d" % page, "-sOutputFile=%s" % out_png, str(pdf)]
    sh(cmd)
    if crop or scale:
        cmd = [shutil.which("magick") or "magick", str(out_png)]
        if crop:
            cmd += ["-crop", crop, "+repage"]
        if scale:
            cmd += ["-scale", "%d%%" % scale]
        tmp = out_png.with_suffix(".tmp.png")
        cmd += [str(tmp)]
        sh(cmd)
        tmp.replace(out_png)


def make_sheet(files, out, gap=8):
    magick = shutil.which("magick")
    if magick:
        sh([magick, *map(str, files), "+append", "-bordercolor", "white", "-border", "%dx0" % gap, str(out)])
    elif shutil.which("montage"):
        sh(["montage", *map(str, files), "-tile", "%dx1" % len(files), "-geometry", "+%d+0" % gap, str(out)])
    else:
        sys.exit("ImageMagick (magick or montage) is required for --per-row")


def main():
    ap = argparse.ArgumentParser(description="Render pages of a book for visual inspection.")
    ap.add_argument("book", nargs="?", help="book id, e.g. 07 (uses build/07/main.pdf)")
    ap.add_argument("--pdf", help="render this PDF instead of a built book")
    ap.add_argument("--pages", required=True, help='pages, e.g. "13,42" or "12-14,42"')
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--per-row", type=int, default=1, help="pack N pages side by side into one sheet (default 1)")
    ap.add_argument("--crop", help="ImageMagick crop, e.g. 768x400+0+100 (pixels at --dpi)")
    ap.add_argument("--scale", type=int, help="post-crop zoom in percent, e.g. 200")
    ap.add_argument("--out", help="output directory")
    args = ap.parse_args()

    if args.pdf:
        pdf = Path(args.pdf)
        out = Path(args.out) if args.out else pdf.parent / "render" / pdf.stem
    elif args.book:
        bid = args.book.zfill(2)
        pdf = ROOT / "build" / bid / "main.pdf"
        out = Path(args.out) if args.out else ROOT / "build" / bid / "render"
    else:
        sys.exit("give a book id or --pdf")
    if not pdf.exists():
        sys.exit("PDF not found: %s" % pdf)
    pages = parse_pages(args.pages)
    out.mkdir(parents=True, exist_ok=True)
    pngs = []
    for p in pages:
        png = out / ("p%04d.png" % p)
        render_page(pdf, p, args.dpi, png, args.crop, args.scale)
        pngs.append(png)
    if args.per_row <= 1:
        for png in pngs:
            print(png)
        return
    n = args.per_row
    for i in range(0, len(pngs), n):
        grp = pngs[i:i + n]
        sheet = out / ("a-%04d-%04d.png" % (pages[i], pages[i + len(grp) - 1]))
        make_sheet(grp, sheet)
        for png in grp:
            png.unlink()
        print(sheet)


if __name__ == "__main__":
    main()
