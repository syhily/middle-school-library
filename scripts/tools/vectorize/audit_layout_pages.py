#!/usr/bin/env python3
"""Automated layout checks + side-by-side page rendering for a compiled book PDF.

Usage:
  scripts/tools/geo_ocr/python.sh scripts/tools/vectorize/audit_layout_pages.py <bid> \
      --out-dir build/vec_work/book_audit/<bid>/layout --dpi 120

Checks on output/<bid>.pdf:
  - page dimensions equal 130x184 mm
  - body-page content extending outside text margins (beyond 2mm tolerance; pages >=4)
  - near-blank pages (possible accidental blank pages from figure pushes / stray page breaks)
  - possible caption/figure page separation (caption block near top of page or isolated near bottom)

Renders JPEG comparison sheets (left = reference page, right = new PDF page):
  - new pages 1..3 compared with output/01.pdf pages 1..3 (series-standard cover/title/bottom copyright reference)
  - a sample of TOC pages, chapter-start pages and body pages (left = corresponding original scan page when mappable)
  - flagged suspect pages (caption-separation / near-blank candidates) side-by-side with neighboring original page
"""
import argparse
import json
import re
from pathlib import Path

import fitz
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
MM = 72.0 / 25.4
CAP_RE = re.compile(r'^\s*[（(]?图\s*[0-9一二三四五六七八九十]+')


def page_bbox_info(page):
    r = page.rect
    blocks = page.get_text('blocks')
    xs0, ys0, xs1, ys1 = [], [], [], []
    for b in blocks:
        t = (b[4] or '').strip()
        if not t:
            continue
        xs0.append(b[0]); ys0.append(b[1]); xs1.append(b[2]); ys1.append(b[3])
    draw_rects = []
    try:
        for d in page.get_drawings():
            dr = d['rect']
            if dr.width > 0.5 and dr.height > 0.5:
                draw_rects.append(dr)
    except Exception:
        pass
    for im in page.get_image_info():
        bb = im.get('bbox')
        if bb:
            x0, y0, x1, y1 = bb
            draw_rects.append(fitz.Rect(x0, y0, x1, y1))
    for dr in draw_rects:
        xs0.append(dr.x0); ys0.append(dr.y0); xs1.append(dr.x1); ys1.append(dr.y1)
    if xs0:
        return fitz.Rect(min(xs0), min(ys0), max(xs1), max(ys1)), blocks
    return None, blocks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('bid')
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--dpi', type=int, default=120)
    ap.add_argument('--max-pairs', type=int, default=44)
    args = ap.parse_args()

    bid = args.bid.zfill(2)
    new_path = ROOT / 'output' / f'{bid}.pdf'
    if not new_path.exists():
        raise SystemExit(f'Missing {new_path}; build the book first')
    new_doc = fitz.open(str(new_path))
    orig_path = ROOT / f'original_pdfs/{bid}.pdf'
    orig_doc = fitz.open(str(orig_path)) if orig_path.exists() else None
    ref01_path = ROOT / 'output' / '01.pdf'
    ref01 = fitz.open(str(ref01_path)) if ref01_path.exists() else None
    sm_path = ROOT / 'books' / bid / 'source_map.json'
    sm = json.loads(sm_path.read_text(encoding='utf-8')) if sm_path.exists() else {}

    out_dir = Path(args.out_dir).resolve()
    if out_dir.exists():
        import shutil
        shutil.rmtree(out_dir)
    (out_dir / 'raw').mkdir(parents=True)

    w_exp, h_exp = 130 * MM, 184 * MM
    issues = {'page_size': [], 'margin_overflow': [], 'near_blank': [], 'caption_top': [], 'caption_bottom': []}
    toc_pages = set()
    chapter_pages = []
    fig_pages = []

    # find body start in new PDF: first page after TOC containing part content; approximate via TOC pages text density
    for i, pg in enumerate(new_doc):
        pno = i + 1
        txt = pg.get_text('text') or ''
        st = txt.strip()
        r = pg.rect
        if abs(r.width - w_exp) > 2 or abs(r.height - h_exp) > 2:
            issues['page_size'].append(pno)
        bb, blocks = page_bbox_info(pg)
        n_draw = 0
        try:
            n_draw = len(pg.get_drawings())
        except Exception:
            pass
        n_img = len(pg.get_image_info())
        if n_draw > 8 or n_img > 0:
            fig_pages.append(pno)
        # chapter-like pages: a short heading near top and page is start of a section
        if pno > 3 and len(st) < 120 and not ('目' in st[:10] and '录' in st[:12]) and ('章' in st[:40] or re.match(r'^\s*[一二三四五六七八九十]+\s*[、．.]', st)):
            chapter_pages.append(pno)
        # TOC heuristic
        if re.search(r'目\s*录', st[:30]) and pno < 20:
            toc_pages.add(pno)

        if bb and pno >= 4:
            # skip running header/footer when checking horizontal text overflow: use text blocks only inside body band
            body_xs0 = [b[0] for b in blocks if b[4].strip() and 40 < b[1] < r.height - 45]
            body_xs1 = [b[2] for b in blocks if b[4].strip() and 40 < b[1] < r.height - 45]
            draw_overflow = []
            for d in pg.get_drawings():
                dr = d['rect']
                if dr.width > 12 and dr.height > 8 and 25 * MM < dr.y0 < r.height - 28 * MM:
                    if dr.x0 < 14 * MM - 8 or dr.x1 > r.width - 14 * MM + 8:
                        draw_overflow.append((round(dr.x0, 1), round(dr.x1, 1)))
            if (body_xs0 and (min(body_xs0) < 14 * MM - 11 or max(body_xs1) > r.width - 14 * MM + 11)) or draw_overflow:
                issues['margin_overflow'].append(dict(page=pno, text_x0=round(min(body_xs0), 1) if body_xs0 else None,
                                                      text_x1=round(max(body_xs1), 1) if body_xs1 else None,
                                                      draw_over=len(draw_overflow)))
            if n_draw < 5 and n_img == 0 and len(st) < 25:
                issues['near_blank'].append(dict(page=pno, text=st[:40]))
            for b in blocks:
                t = (b[4] or '').strip()
                if not CAP_RE.match(t):
                    continue
                if b[1] < 21 * MM and pno > 4:
                    # caption in top band of body — check if drawings above it are absent
                    above_draw = [d['rect'] for d in pg.get_drawings() if d['rect'].y1 <= b[1] + 5 and 30 * MM < d['rect'].y0 < 22 * MM]
                    if not above_draw and n_img == 0:
                        issues['caption_top'].append(dict(page=pno, caption=t[:40]))
                if b[3] > r.height - 24 * MM:
                    issues['caption_bottom'].append(dict(page=pno, caption=t[:40]))

    # Build comparison pairs list: (label, left_doc, left_pno_1based, right_pno_1based)
    pairs = []
    for p in (1, 2, 3):
        left_doc = ref01 if ref01 else orig_doc
        pairs.append((f'统一标准参照页 {p}（左：01 标准页 {p} / 右：本书新 PDF 第 {p} 页）', left_doc, p, p))

    # TOC sample + chapter pages + first body figure pages
    # Piecewise mapping between part anchor points: find where each part's first real sentence lands in new PDF.
    anchors = []  # list of (new_pno, orig_pdf_page)

    def norm_cn(s):
        return re.sub(r'\s+', '', s or '')

    norm_pages = [norm_cn(pg.get_text('text')) for pg in new_doc]
    for part_name, pinfo in sorted((sm.get('parts_source_pages') or {}).items()):
        if part_name == 'part_00':
            continue
        osp = pinfo.get('start_pdf_page')
        if not osp:
            continue
        ppath = ROOT / 'books' / bid / 'tex' / f'{part_name}.tex'
        if not ppath.exists():
            continue
        raw = ppath.read_text(encoding='utf-8')
        # strip commands/braces roughly to find a plain CJK run of >=10 chars
        cjk_runs = re.findall(r'[一-鿿，。、；：？！“”（）]{10,}', raw)
        key = norm_cn(cjk_runs[0][:18]) if cjk_runs else ''
        found = None
        if key:
            for idx, np in enumerate(norm_pages):
                if idx < 3:
                    continue
                if key[:14] in np:
                    found = idx + 1
                    break
        if found:
            anchors.append((found, int(osp)))

    if anchors:
        offset = anchors[0][1] - anchors[0][0]
    else:
        body_start = sm.get('body_start_pdf_page') or 5
        ps = (sm.get('parts_source_pages') or {}).get('part_01', {})
        offset = (ps.get('start_pdf_page', body_start)) - 8

    def to_orig(pnew):
        if orig_doc is None:
            return None
        if not anchors:
            po = pnew + offset
        else:
            if pnew <= anchors[0][0]:
                po = anchors[0][1] - (anchors[0][0] - pnew)
            elif pnew >= anchors[-1][0]:
                po = anchors[-1][1] + (pnew - anchors[-1][0])
            else:
                po = anchors[-1][1] + (pnew - anchors[-1][0])
                for (n0, o0), (n1, o1) in zip(anchors, anchors[1:]):
                    if n0 <= pnew <= n1:
                        po = o0 + (o1 - o0) * (pnew - n0) / max(1, (n1 - n0))
                        break
        return max(1, min(len(orig_doc), int(round(po))))

    layout_sample = []
    for tp in sorted(toc_pages)[:2]:
        layout_sample.append(tp)
    # chapter pages sample (up to 5 evenly spaced)
    ch = sorted(set(chapter_pages))
    if len(ch) > 5:
        ch = [ch[int(k * (len(ch) - 1) / 4)] for k in range(5)]
    layout_sample.extend(ch)
    # add first 3 figure pages and middle figure page
    fp = sorted(set(fig_pages))
    layout_sample.extend(fp[:4])
    if len(fp) > 6:
        layout_sample.append(fp[len(fp) // 2])
    # add suspect pages
    suspect = sorted({d['page'] for d in issues['caption_top'] + issues['caption_bottom'] + issues['near_blank'] + issues['margin_overflow']})
    for sp in suspect[:16]:
        if sp not in layout_sample:
            layout_sample.append(sp)
    for lp in layout_sample:
        if 4 <= lp <= len(new_doc) and len(pairs) < args.max_pairs:
            po = to_orig(lp)
            pairs.append((f'版面页 {lp}（左：原书 PDF 约第 {po} 页 / 右：新 PDF 第 {lp} 页）', orig_doc, po, lp))

    def render_crop(doc, pno):
        if doc is None or pno is None or not (1 <= pno <= len(doc)):
            im = Image.new('RGB', (600, 850), 'white')
            return im
        pg = doc[pno - 1]
        pix = pg.get_pixmap(dpi=args.dpi, alpha=False)
        im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        return im

    sheets = []
    for k in range(0, len(pairs), 2):
        chunk = pairs[k:k + 2]
        rows = []
        label_h = 56
        target_h = 980
        row_w = 2 * 700 + 60
        canvas_h = (target_h + label_h + 30) * len(chunk) + 20
        canvas = Image.new('RGB', (row_w, canvas_h), 'white')
        y = 10
        from PIL import ImageDraw, ImageFont
        dr = ImageDraw.Draw(canvas)
        font = ImageFont.truetype(str(ROOT / 'fonts' / 'MiSans-Regular.ttf'), 22)
        for label, ldoc, lp, rp in chunk:
            im_l = render_crop(ldoc, lp)
            im_r = render_crop(new_doc, rp)
            h1 = target_h
            im_l = im_l.resize((int(im_l.width * h1 / im_l.height), h1), Image.LANCZOS)
            im_r = im_r.resize((int(im_r.width * h1 / im_r.height), h1), Image.LANCZOS)
            dr.text((25, y + 8), label[:60], fill='black', font=font)
            dr.text((row_w // 2 + 25, y + 8), '右栏（新 PDF）', fill='black', font=font)
            y_img = y + label_h
            canvas.paste(im_l, (25, y_img))
            canvas.paste(im_r, (row_w // 2 + 15, y_img))
            dr.line([(row_w // 2, y_img), (row_w // 2, y_img + h1)], fill=(180, 180, 180), width=2)
            y += target_h + label_h + 25
        sp = out_dir / f'layout_{k // 2 + 1:03d}.jpg'
        canvas.save(sp, 'JPEG', quality=85)
        sheets.append(str(sp))

    report = dict(bid=bid, pages=len(new_doc), offset_guess=offset, issues=issues, sheets=sheets)
    (out_dir / 'layout_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Book {bid} layout audit: pages={len(new_doc)}, sheets={len(sheets)}, '
          f'issues={{k: len(v) for k,v in issues.items()}}'.replace('{k: len(v) for k,v in issues.items()}', str({k: len(v) for k, v in issues.items()})), f'dir={out_dir}')


if __name__ == '__main__':
    main()
