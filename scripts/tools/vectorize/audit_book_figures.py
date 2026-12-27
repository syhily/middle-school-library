#!/usr/bin/env python3
"""Render book-true side-by-side comparison sheets (original figure vs verbatim book macro call).

Each comparison cell has inner width exactly 102mm (the book textwidth under zxsw.sty geometry),
so \zxswfig / \zxswfigpair / \zxswfigtriple render at the exact same physical width, caption font
size and TikZ scale as inside output/<bid>.pdf.

Usage:
  /tmp/pdfcheck_venv/bin/python scripts/tools/vectorize/audit_book_figures.py <bid> \
      --out-dir build/vec_work/book_audit/<bid>/figs --per-page 2 --dpi 160

Outputs out_dir/sheet_XXX.jpg and sheets_index.json, and reports missing_chars and any compile errors.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import fitz
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
TEXTWIDTH_MM = 102.0


def parse_macro_calls(text):
    # Mask lines that are pure macro definitions or comments so we don't match inner macro bodies
    masked = list(text)
    for line_m in re.finditer(r'^.*$', text, flags=re.M):
        s = line_m.group(0).lstrip()
        if s.startswith('%') or s.startswith('\\def') or s.startswith('\\newcommand') or s.startswith('\\renewcommand'):
            for i in range(line_m.start(), line_m.end()):
                masked[i] = ' '
    mtext = ''.join(masked)

    pat = re.compile(r'\\(zxswfig[A-Za-z]*|zxswwrap[rl]|includegraphics)\s*(?:\[[^\]]*\])?')
    items = []
    pos = 0
    while pos < len(mtext):
        m = pat.search(mtext, pos)
        if not m:
            break
        name = m.group(1)
        cur = m.end()
        args = []
        while cur < len(mtext) and len(args) < 12:
            while cur < len(mtext) and mtext[cur] in ' \t\n':
                cur += 1
            if cur < len(mtext) and mtext[cur] == '{':
                depth = 0
                j = cur
                while j < len(mtext):
                    c = mtext[j]
                    if c == '\\':
                        j += 2
                        continue
                    if c == '{':
                        depth += 1
                    elif c == '}':
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                args.append(text[cur + 1:j])  # from original text (not masked)
                cur = j + 1
            else:
                break
        paths = []
        for idx, a in enumerate(args):
            if ('tikz/' in a or 'figures/' in a) and '{' not in a and '}' not in a:
                paths.append((idx, a.strip()))
        if paths:
            raw = text[m.start():cur].strip()
            items.append(dict(name=name, start=m.start(), end=cur, args=args, paths=paths, raw=raw))
            pos = cur
        else:
            pos = m.end()
    return items


def esc_tex(s):
    return str(s or '').replace('\\', '\\textbackslash{}').replace('_', '\\_').replace('%', '\\%').replace('&', '\\&').replace('#', '\\#')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('bid')
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--per-page', type=int, default=2)
    ap.add_argument('--dpi', type=int, default=160)
    ap.add_argument('--only-part', default=None)
    ap.add_argument('--parts', default=None, help='comma-separated part names, e.g. part_01,part_02')
    args = ap.parse_args()

    bid = args.bid.zfill(2)
    out_dir = Path(args.out_dir).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    crops_dir = out_dir / 'orig_crops'
    crops_dir.mkdir()

    # manifest map
    mmap = {}
    for mf in ('manifest.json', 'partb_manifest.json', 'extra_manifest.json'):
        mp = ROOT / 'build' / 'vec_work' / bid / mf
        if mp.exists():
            data = json.loads(mp.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                data = data.get('slots') or data.get('items') or []
            for it in data or []:
                oi = it.get('orig_image') or ''
                if oi and Path(oi).exists():
                    for key in ((it.get('tikz_base') or '').split('/')[-1],
                                Path(it.get('tikz_tex') or '').stem):
                        if key:
                            mmap[key] = oi

    sm_path = ROOT / 'books' / bid / 'source_map.json'
    sm = json.loads(sm_path.read_text(encoding='utf-8')) if sm_path.exists() else {}
    ref_src = sm.get('referenced_figures_source') or {}
    orig_pdf_path = ROOT / (sm.get('local_original_pdf') or f'original_pdfs/{bid}.pdf')
    orig_doc = fitz.open(str(orig_pdf_path)) if orig_pdf_path.exists() else None
    page_clip_cache = {}

    def orig_crop_png(orig_png_path, idx):
        if not orig_png_path or not Path(orig_png_path).exists():
            return ''
        base = Path(orig_png_path).name
        info = ref_src.get(base)
        if orig_doc is not None and info and info.get('source_pdf_page') and info.get('bbox_per_mille'):
            pno = int(info['source_pdf_page'])
            if 1 <= pno <= len(orig_doc):
                x0, y0, x1, y1 = info['bbox_per_mille']
                pad = 20  # per mille extra margin so surrounding labels/braces are not clipped
                page = orig_doc[pno - 1]
                r = page.rect
                clip = fitz.Rect(
                    max(0, (x0 - pad) / 1000.0 * r.width),
                    max(0, (y0 - pad) / 1000.0 * r.height),
                    min(r.width, (x1 + pad) / 1000.0 * r.width),
                    min(r.height, (y1 + pad) / 1000.0 * r.height),
                )
                cp = crops_dir / f'{idx:03d}_{base}'
                pix = page.get_pixmap(clip=clip, dpi=180, colorspace=fitz.csGRAY)
                pix.save(str(cp))
                return str(cp)
        return str(Path(orig_png_path).resolve())

    allowed_parts = None
    if args.parts:
        allowed_parts = set(p.strip() for p in args.parts.split(',') if p.strip())
    elif args.only_part:
        allowed_parts = {args.only_part}

    part_defs = {}
    all_items = []
    for pf in sorted((ROOT / 'books' / bid / 'tex').glob('part_*.tex')):
        part = pf.stem
        if part == 'part_00':
            continue
        if allowed_parts is not None and part not in allowed_parts:
            continue
        txt = pf.read_text(encoding='utf-8')
        defs = []
        for line in txt.splitlines()[:60]:
            ls = line.strip()
            if ls.startswith('\\def') or ls.startswith('\\newcommand'):
                defs.append(ls)
        part_defs[part] = '\n'.join(defs)
        for it in parse_macro_calls(txt):
            it['part'] = part
            all_items.append(it)

    # Build left/right blocks
    entries = []
    for i, it in enumerate(all_items):
        name = it['name']
        paths = [p for _, p in it['paths']]
        path_idxs = [idx for idx, _ in it['paths']]
        args_l = it['args']

        # resolve original images for each path arg
        origs = []
        for _, p in it['paths']:
            if p.startswith('figures/'):
                cand = ROOT / 'books' / bid / p
                op = str(cand) if cand.exists() else mmap.get(p, '')
            else:
                base = p.split('/')[-1]
                op = mmap.get(base, '')
                if not op:
                    cand = ROOT / 'books' / bid / 'figures' / f'{base}.png'
                    op = str(cand) if cand.exists() else ''
            origs.append(orig_crop_png(op, i))

        def cap_after(idx):
            if idx + 1 < len(args_l) and all(idx + 1 != pi for pi in path_idxs):
                return args_l[idx + 1]
            return ''

        # right side: verbatim macro (for wrap macros, use non-wrap equivalent to avoid wrapfig in minipage issues)
        if name in ('zxswwrapr', 'zxswwrapl') and len(it['paths']) == 1:
            idx, p = it['paths'][0]
            w = args_l[0] if args_l else '0.4'
            right_tex = f'\\zxswfig{{{w}}}{{{p}}}{{{cap_after(idx)}}}'
        elif name == 'zxswfiggraphic' and len(it['paths']) == 1:
            idx, p = it['paths'][0]
            right_tex = f'\\centering\\zxswfiggraphic{{{args_l[0]}}}{{{p}}}'
        else:
            right_tex = it['raw']
            if name not in ('zxswfig', 'zxswfigpair', 'zxswfigtriple'):
                defs = part_defs.get(it['part'], '')
                if defs:
                    right_tex = '{%\n' + defs + '\n' + it['raw'] + '\n}%'

        # left side mirrors layout with original crops
        maxh = r'0.33\textheight'
        if len(origs) == 1 and origs[0]:
            if name == 'zxswfig' and args_l:
                wexpr = f'{args_l[0]}\\linewidth'
            elif name == 'zxswfiggraphic' and args_l:
                wexpr = args_l[0]
            else:
                wexpr = r'0.6\linewidth'
            cap = cap_after(it['paths'][0][0])
            left_tex = (f'\\begin{{center}}\\includegraphics[width={wexpr},height={maxh},keepaspectratio]{{{origs[0]}}}\\\\[2bp]'
                        f'{{\\fontsize{{7.5bp}}{{10bp}}\\selectfont {cap}}}\\end{{center}}')
        elif len(origs) >= 2 and all(origs):
            if name == 'zxswfigpair' and len(origs) == 2:
                mw = '0.47'
            elif name == 'zxswfigtriple' and len(origs) == 3:
                mw = '0.31'
            else:
                mw = f'{1.0/len(origs) - 0.03:.3f}'
            cells = []
            for (idx, _), op in zip(it['paths'], origs):
                cap = cap_after(idx)
                cells.append(f'\\begin{{minipage}}[b]{{{mw}\\linewidth}}\\centering '
                             f'\\includegraphics[width=\\linewidth,height={maxh},keepaspectratio]{{{op}}}\\\\[3bp]'
                             f'{{\\fontsize{{7.5bp}}{{10bp}}\\selectfont {cap}}}\\end{{minipage}}')
            left_tex = '\\begin{center}' + '\\hfill'.join(cells) + '\\end{center}'
        else:
            left_tex = '\\centering\\textit{[原图路径待核对]}'

        labels = ', '.join(Path(p).name for p in paths)
        title_line = esc_tex(f'#{i+1}  {it["part"]}  {name}  {labels}')
        cell = (
            '\\noindent\\begin{minipage}[t]{210mm}\\centering\\small ' + title_line + '\\end{minipage}\\par\n'
            '\\noindent\\begin{minipage}[t]{102mm}\\centering\\scriptsize 左=原图裁切\\\\[0.4mm]\\end{minipage}'
            '\\hfill\\begin{minipage}[t]{102mm}\\centering\\scriptsize 右=书内原样宏输出\\\\[0.4mm]\\end{minipage}\\par\n'
            '\\vspace{-2mm}\\noindent\\begin{minipage}[t]{102mm}' + left_tex + '\\end{minipage}'
            '\\hfill\\begin{minipage}[t]{102mm}' + right_tex + '\\end{minipage}\\par\n'
            '\\vspace{1mm}{\\scriptsize 正文字号参照：在 $\\triangle ABC$ 中，$\\angle A=30^{\\circ}$，$x_{1,2}=\\dfrac{-b\\pm\\sqrt{b^2-4ac}}{2a}$，标签应为清晰数学字体。}\\par\n'
            '\\vspace{3mm}\\hrule\\vspace{4mm}\\par\n'
        )
        entries.append(dict(meta=dict(index=i + 1, part=it['part'], macro=name, paths=paths,
                                      orig_pngs=[Path(o).name for o in origs]),
                            tex=cell))

    pp = args.per_page
    pages_tex = []
    for s in range(0, len(entries), pp):
        pages_tex.append('\n'.join(e['tex'] for e in entries[s:s + pp]) + '\\newpage\n')

    pw = TEXTWIDTH_MM * 2 + 20
    cbuild = out_dir / 'cbuild'
    cbuild.mkdir()
    (cbuild / 'tikz').symlink_to(ROOT / 'books' / bid / 'tikz', target_is_directory=True)
    if (ROOT / 'books' / bid / 'figures').exists():
        (cbuild / 'figures').symlink_to(ROOT / 'books' / bid / 'figures', target_is_directory=True)
    (cbuild / 'fonts').symlink_to(ROOT / 'fonts', target_is_directory=True)
    shutil.copy2(ROOT / 'template' / 'zxsw.sty', cbuild / 'zxsw.sty')
    if (ROOT / 'template' / 'zxsw_logo.pdf').exists():
        shutil.copy2(ROOT / 'template' / 'zxsw_logo.pdf', cbuild / 'zxsw_logo.pdf')

    doc_tex = (
        '\\documentclass[UTF8,fontset=none]{ctexart}\n'
        '\\usepackage{zxsw}\n'
        f'\\geometry{{paperwidth={pw:.1f}mm,paperheight=297mm,left=8mm,right=8mm,top=8mm,bottom=8mm}}\n'
        '\\setlength{\\parindent}{0pt}\\setlength{\\parskip}{0pt}\n'
        '\\pagestyle{empty}\n'
        '\\begin{document}\n'
        '{\\fontsize{9.46bp}{16.32bp}\\selectfont\n'
        + '\n'.join(pages_tex) +
        '\n}\\end{document}\n'
    )
    (cbuild / 'audit.tex').write_text(doc_tex, encoding='utf-8')
    proc = subprocess.run(['xelatex', '-interaction=nonstopmode', '-halt-on-error', 'audit.tex'],
                          cwd=str(cbuild), capture_output=True, text=True, timeout=2400)
    logp = cbuild / 'audit.log'
    log = logp.read_text(errors='replace') if logp.exists() else proc.stdout
    if proc.returncode != 0 or '\n!' in log:
        m = re.search(r'\n!.*?(?=\nl\.\d+|\Z)', log, re.S)
        print('AUDIT PREVIEW COMPILE FAILED:', (m.group(0)[:2000] if m else log[-2000:]))
        sys.exit(1)

    pdf = fitz.open(str(cbuild / 'audit.pdf'))
    missing = log.count('Missing character:')
    sheet_map = []
    for pno in range(len(pdf)):
        chunk = entries[pno * pp:(pno + 1) * pp]
        jpg = out_dir / f'sheet_{pno + 1:03d}.jpg'
        tmp = out_dir / f'_tmp_{pno + 1:03d}.png'
        pdf[pno].get_pixmap(dpi=args.dpi).save(str(tmp))
        im = Image.open(tmp).convert('RGB')
        if im.width > 2000:
            im = im.resize((2000, int(im.height * 2000 / im.width)), Image.LANCZOS)
        im.save(jpg, 'JPEG', quality=88)
        tmp.unlink()
        sheet_map.append(dict(sheet=str(jpg), items=[e['meta'] for e in chunk]))
    (out_dir / 'sheets_index.json').write_text(json.dumps(sheet_map, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Book {bid} audit preview OK: {len(pdf)} sheets for {len(entries)} figure calls, missing_chars={missing}, dir={out_dir}')


if __name__ == '__main__':
    main()
