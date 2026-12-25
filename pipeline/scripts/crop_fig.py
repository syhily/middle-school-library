#!/usr/bin/env python3
"""Re-crop an illustration at 220 DPI using permille bbox [x0,y0,x1,y1] (0..1000)
on the scanned page image (same coordinate system as hi_pages/pKKK.jpg).
Automatically handles inverted (dark-paper) CCITT scans by inverting to white paper first.
"""
import json
import sys
from pathlib import Path
import pymupdf
from PIL import Image, ImageOps
import numpy as np

RT = Path(__file__).resolve().parents[1]


def render_scan_gray(pdf_path, pg1, dpi=220):
    doc = pymupdf.open(pdf_path)
    p = doc[pg1 - 1]
    clip = pymupdf.Rect(0, 0, p.rect.width, p.rect.height)
    imgs = p.get_images(full=True)
    if imgs:
        rects = p.get_image_rects(imgs[0][0])
        if rects:
            clip = rects[0]
    pix = p.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False, clip=clip)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
    doc.close()
    # If scanned paper renders dark (inverted negative / CCITT polarity), invert to bright paper
    arr = np.array(im)
    if float(np.median(arr)) < 128:
        im = ImageOps.invert(im)
    return im


def enhance_white_paper(im_gray):
    arr = np.array(im_gray, dtype=np.float32)
    # Paper is always bright (top 30% of pixel intensities on a scan page)
    hi = float(np.percentile(arr, 85))
    hi = max(hi, 215.0)
    # Ink is dark pixels (bottom 15%)
    lo = float(np.percentile(arr, 15))
    lo = min(lo, hi - 40.0)
    scaled = np.clip((arr - lo) / max(hi - lo, 1.0) * 255.0, 0, 255).astype(np.uint8)
    scaled = np.where(scaled > 220, 255, scaled).astype(np.uint8)
    return Image.fromarray(scaled)


def main():
    bid = sys.argv[1]
    pg = int(sys.argv[2])
    x0, y0, x1, y1 = map(float, sys.argv[3:7])
    name = Path(sys.argv[7]).name
    if not name.endswith(".png"):
        name += ".png"
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    b = next(b for b in books if b["id"] == bid)
    im = render_scan_gray(b["pdf"], pg, dpi=220)
    Wp, Hp = im.size
    box = (
        max(0, int(x0 / 1000.0 * Wp)),
        max(0, int(y0 / 1000.0 * Hp)),
        min(Wp, int(x1 / 1000.0 * Wp)),
        min(Hp, int(y1 / 1000.0 * Hp)),
    )
    im2 = enhance_white_paper(im.crop(box))
    out = RT / "books" / bid / "figures" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    im2.save(out, optimize=True)
    print(f"Saved {out} ({im2.width}x{im2.height}) -> LaTeX: figures/{name}")


if __name__ == "__main__":
    main()
