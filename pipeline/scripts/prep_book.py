#!/usr/bin/env python3
"""Prepare a single book for fast parallel proofreading & LaTeX retypesetting.

Outputs under retypeset/books/NN/:
  figures/pXXXX_YY.png   — 300-DPI cropped & cleaned illustrations from original PDF
  work/dual_pages.md     — page-by-page merged reading text (vlm base + pipeline cross-check)
  work/blocks.json       — structured block stream with figure paths & bbox
Usage:
  python prep_book.py <book_id e.g. 01> [--pages 1-120]
"""
import argparse
import json
import re
from pathlib import Path
import pymupdf
from PIL import Image, ImageOps
import numpy as np

RT = Path(__file__).resolve().parents[1]
CHUNK = 150


def load_merged(book_id: str, mode: str):
    bdir = RT / "ocr" / book_id / mode
    mfile = bdir / "merged" / "content_list.json"
    if mfile.exists():
        return json.loads(mfile.read_text(encoding="utf-8"))
    # Assemble from whatever chunks are done so far (sorted)
    items = []
    croot = bdir / "chunks"
    if croot.exists():
        for cdir in sorted(croot.iterdir()):
            jp = cdir / "chunk.json"
            if jp.exists():
                items.extend(json.loads(jp.read_text(encoding="utf-8")))
    items.sort(key=lambda x: (x.get("page_idx", 0), x.get("bbox", [0, 0])[1], x.get("bbox", [0, 0])[0]))
    return items


def clean_and_save_figure(doc, page_idx_0, bbox, out_path: Path):
    p = doc[page_idx_0]
    W, H = p.rect.width, p.rect.height
    x0, y0, x1, y1 = bbox
    # small padding (1.5 permille) to keep outer strokes
    pad_x = 2.0 / 1000.0
    pad_y = 2.0 / 1000.0
    clip = pymupdf.Rect(
        max(0, (x0 / 1000.0 - pad_x)) * W,
        max(0, (y0 / 1000.0 - pad_y)) * H,
        min(1, (x1 / 1000.0 + pad_x)) * W,
        min(1, (y1 / 1000.0 + pad_y)) * H,
    )
    pix = p.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY, clip=clip, alpha=False)
    tmp = out_path.with_suffix(".raw.png")
    pix.save(str(tmp))
    im = Image.open(tmp).convert("L")
    # auto crop margins tightly + 8px white margin, remove yellowed paper & speckles
    arr = np.array(im, dtype=np.float32)
    # white-point stretch: paper around 170-230 -> 255, ink < 110 -> dark
    hi = np.percentile(arr, 92)
    lo = np.percentile(arr, 3)
    if hi - lo < 30:
        hi = min(255.0, lo + 80.0)
    scaled = np.clip((arr - lo) / max(hi - lo, 1) * 255.0, 0, 255).astype(np.uint8)
    # threshold very faint noise
    scaled = np.where(scaled > 225, 255, scaled).astype(np.uint8)
    im2 = Image.fromarray(scaled)
    bw = im2.point(lambda v: 255 if v > 200 else 0)
    bbox_tight = bw.getbbox()
    if bbox_tight:
        bx0, by0, bx1, by1 = bbox_tight
        m = 8
        bx0 = max(0, bx0 - m); by0 = max(0, by0 - m)
        bx1 = min(im2.width, bx1 + m); by1 = min(im2.height, by1 + m)
        im2 = im2.crop((bx0, by0, bx1, by1))
    # save grayscale PNG (good contrast, keeps grayscale photo shading in kaleidoscope etc.)
    im2.save(out_path, optimize=True)
    if tmp.exists():
        tmp.unlink()
    return im2.width, im2.height


def latex_escape_text(s: str) -> str:
    # NOT escaped fully here; prep produces readable reference text, agents write LaTeX.
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("book_id")
    ap.add_argument("--pages", default="")
    args = ap.parse_args()
    bid = args.book_id
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    book = next(b for b in books if b["id"] == bid)
    bdir = RT / "books" / bid
    figdir = bdir / "figures"
    workdir = bdir / "work"
    texdir = bdir / "tex"
    for d in (figdir, workdir, texdir, bdir / "build"):
        d.mkdir(parents=True, exist_ok=True)

    pipe = load_merged(bid, "pipeline")
    vlm = load_merged(bid, "vlm")
    doc = pymupdf.open(book["pdf"])

    p_range = None
    if args.pages:
        a, b = args.pages.split("-")
        p_range = (int(a), int(b))  # 1-based inclusive

    def in_range(pidx1):
        return p_range is None or (p_range[0] <= pidx1 <= p_range[1])

    # Collect figures from both modes, prefer pipeline bbox (no-hallucination detector), dedup by overlap
    figs_by_page = {}
    seen_keys = set()

    def collect_figs(items, tag):
        for idx, it in enumerate(items):
            if it.get("type") not in ("image", "table"):
                continue
            pg0 = it.get("page_idx", 0)
            if not in_range(pg0 + 1):
                continue
            bbox = it.get("bbox", [0, 0, 0, 0])
            key = (pg0, round(bbox[0] / 25), round(bbox[1] / 25), round(bbox[2] / 25), round(bbox[3] / 25))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            fname = f"p{pg0+1:04d}_{int(bbox[0]):03d}_{int(bbox[1]):03d}.png"
            fpath = figdir / fname
            if not fpath.exists():
                try:
                    w, h = clean_and_save_figure(doc, pg0, bbox, fpath)
                except Exception as e:
                    print(f"warn crop {bid} p{pg0+1} {bbox}: {e}")
                    continue
            else:
                with Image.open(fpath) as im:
                    w, h = im.size
            caps = it.get("image_caption") or it.get("table_caption") or []
            cap = " ".join(caps).strip()
            entry = {
                "path": f"figures/{fname}",
                "bbox": bbox,
                "caption": cap,
                "width_px": w,
                "height_px": h,
                "aspect": round(w / max(h, 1), 3),
                "src": tag,
            }
            figs_by_page.setdefault(pg0 + 1, []).append(entry)

    collect_figs(pipe, "pipeline")
    # also include vlm-only images on pages if far from existing boxes
    for idx, it in enumerate(vlm):
        if it.get("type") not in ("image", "table"):
            continue
        pg0 = it.get("page_idx", 0)
        if not in_range(pg0 + 1):
            continue
        bbox = it.get("bbox", [0, 0, 0, 0])
        key = (pg0, round(bbox[0] / 25), round(bbox[1] / 25), round(bbox[2] / 25), round(bbox[3] / 25))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        fname = f"p{pg0+1:04d}_{int(bbox[0]):03d}_{int(bbox[1]):03d}.png"
        fpath = figdir / fname
        if not fpath.exists():
            try:
                w, h = clean_and_save_figure(doc, pg0, bbox, fpath)
            except Exception:
                continue
        else:
            with Image.open(fpath) as im:
                w, h = im.size
        caps = it.get("image_caption") or it.get("table_caption") or []
        figs_by_page.setdefault(pg0 + 1, []).append({
            "path": f"figures/{fname}", "bbox": bbox, "caption": " ".join(caps).strip(),
            "width_px": w, "height_px": h, "aspect": round(w / max(h, 1), 3), "src": "vlm",
        })

    # Organize text blocks by page for pipeline and vlm
    def by_page(items):
        out = {}
        for it in items:
            pg = it.get("page_idx", 0) + 1
            if not in_range(pg):
                continue
            out.setdefault(pg, []).append(it)
        return out

    pp = by_page(pipe)
    vp = by_page(vlm)

    def fmt_blocks(blks, include_images_inline=False):
        lines = []
        for b in blks:
            t = b.get("type")
            y = b.get("bbox", [0, 0, 0, 0])[1]
            x0 = b.get("bbox", [0, 0, 0, 0])[0]
            if t in ("header", "footer", "page_number", "aside_text"):
                lines.append(f"  [{t} y={y}] {b.get('text', '')}")
            elif t in ("image", "table"):
                caps = " ".join(b.get("image_caption") or b.get("table_caption") or [])
                if include_images_inline:
                    lines.append(f"  [图 y={y} bbox={b['bbox']}] 图注={caps}")
            elif t == "equation":
                lines.append(f"  [公式 y={y}] {b.get('text', '')}")
            else:
                lvl = b.get("text_level")
                prefix = f"[标题L{lvl}] " if lvl else ""
                txt = b.get("text", "")
                if not txt and b.get("list_items"):
                    txt = " / ".join(b["list_items"])
                lines.append(f"  [{t} y={y} x={x0}] {prefix}{txt}")
        return "\n".join(lines)

    md_lines = [f"# {book['filename']} 双模式逐页对照稿", ""]
    md_lines.append("说明：每页给出 VLM 底稿（含插图位置标记与坐标）与 pipeline 对照（用于核对公式/文字分歧）。插图已裁切好放在 figures/ 下，可直接用 \\includegraphics 引用。页眉/页码已标注可忽略。")
    md_lines.append("")
    pmin = p_range[0] if p_range else 1
    pmax = p_range[1] if p_range else book["pages"]
    for pg in range(pmin, pmax + 1):
        md_lines.append(f"\n\n## PDF页 {pg}（原页图 orig_pages/p{pg:03d}.png）\n")
        md_lines.append("### VLM 顺序（带图位置与图注）\n")
        vlines = []
        # interleave vlm text blocks and our deduped figures sorted by y coordinate
        vtexts = [b for b in vp.get(pg, []) if b.get("type") not in ("image", "table")]
        fentries = sorted(figs_by_page.get(pg, []), key=lambda e: e["bbox"][1])
        merged_stream = []
        for b in vtexts:
            merged_stream.append(("b", b.get("bbox", [0, 0])[1], b))
        for f in fentries:
            merged_stream.append(("f", f["bbox"][1], f))
        # stable sort by y, for ties put text first
        merged_stream.sort(key=lambda t: (t[1], 0 if t[0] == "b" else 1))
        for kind, y, obj in merged_stream:
            if kind == "f":
                rel = "../" + obj["path"]
                vlines.append(f"  [插图: {rel} | 原页bbox={obj['bbox']} | 宽高比={obj['aspect']} | OCR图注: {obj['caption']}]")
            else:
                t = obj.get("type")
                x0 = obj.get("bbox", [0, 0])[0]
                if t in ("header", "footer", "page_number", "aside_text"):
                    vlines.append(f"  [{t}] {obj.get('text', '')}")
                elif t == "equation":
                    vlines.append(f"  [公式] {obj.get('text', '')}")
                else:
                    lvl = obj.get("text_level")
                    prefix = f"[标题L{lvl}] " if lvl else ""
                    txt = obj.get("text", "")
                    if not txt and obj.get("list_items"):
                        txt = " / ".join(obj["list_items"])
                    vlines.append(f"  [{t} x={x0}] {prefix}{txt}")
        md_lines.append("\n".join(vlines) if vlines else "  （无文本块，纯图/空白页，请直接查看原页图）")
        md_lines.append("\n### pipeline 对照\n")
        md_lines.append(fmt_blocks(pp.get(pg, []), include_images_inline=True))

    out_md = workdir / ("dual_pages.md" if p_range is None else f"dual_pages_{pmin:03d}_{pmax:03d}.md")
    out_md.write_text("\n".join(md_lines), encoding="utf-8")
    (workdir / ("figures.json" if p_range is None else f"figures_{pmin:03d}_{pmax:03d}.json")).write_text(
        json.dumps(figs_by_page, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"book {bid} ({book['filename']}): prepared {pmax-pmin+1} pages, {sum(len(v) for v in figs_by_page.values())} figures -> {out_md}")


if __name__ == "__main__":
    main()
