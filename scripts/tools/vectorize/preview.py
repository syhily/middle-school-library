#!/usr/bin/env python3
"""Render side-by-side comparison sheets (original image left vs TikZ .tex right) for converted slots.

Usage:
  scripts/tools/geo_ocr/python.sh scripts/tools/vectorize/preview.py <bid> [--per-page 9] [--dpi 100] [--out-dir PATH] [--slots-file ids.txt]

Previews slots that have BOTH an existing .tex file and an existing orig_image in build/vec_work/<bid>/manifest.json.
Each landscape sheet contains --per-page pairs (4 -> 2x2, 6 -> 3x2, 9 -> 3x3).
Writes sheets sheet_XXX.png plus sheets_index.json mapping each sheet to its slot_ids, and reports missing_chars.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[3]


def esc_tex(s):
    return str(s or "").replace("_", "\\_").replace("%", "\\%").replace("&", "\\&")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bid")
    ap.add_argument("--per-page", type=int, default=9, choices=[4, 6, 9])
    ap.add_argument("--dpi", type=int, default=100)
    ap.add_argument("--out-dir", type=str, default=None)
    ap.add_argument("--slots-file", type=str, default=None)
    args = ap.parse_args()

    bid = args.bid.zfill(2)
    work = ROOT / "build" / "vec_work" / bid
    manifest = json.loads((work / "manifest.json").read_text())

    only_ids = None
    if args.slots_file:
        only_ids = set(Path(args.slots_file).read_text().split())

    items = []
    for it in manifest:
        if only_ids is not None and it["slot_id"] not in only_ids:
            continue
        if Path(it["tikz_tex"]).exists() and it.get("orig_image") and Path(it["orig_image"]).exists():
            items.append(it)

    out_dir = (Path(args.out_dir) if args.out_dir else (work / "preview")).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cbuild = out_dir / "cbuild"
    cbuild.mkdir()
    for sub in ("figures", "tikz", "fonts"):
        src = (ROOT / "books" / bid / sub) if sub != "fonts" else (ROOT / "fonts")
        if src.exists():
            (cbuild / sub).symlink_to(src, target_is_directory=True)
    shutil.copy2(ROOT / "template" / "zxsw.sty", cbuild / "zxsw.sty")
    shutil.copy2(ROOT / "template" / "zxsw_logo.pdf", cbuild / "zxsw_logo.pdf")

    pp = args.per_page
    cols = {4: 2, 6: 3, 9: 3}[pp]
    wcol = {4: r"0.47\linewidth", 6: r"0.31\linewidth", 9: r"0.31\linewidth"}[pp]
    hh = {4: r"0.28\paperheight", 6: r"0.24\paperheight", 9: r"0.21\paperheight"}[pp]

    body_pages = []
    for start in range(0, len(items), pp):
        chunk = items[start:start + pp]
        cells = []
        for it in chunk:
            rel_tex = f"tikz/{it['slot_id']}.tex"
            rel_img = str(Path(it["orig_image"]).resolve())
            cell = (
                "\\begin{minipage}[t]{" + wcol + "}\\centering "
                f"{{\\scriptsize {esc_tex(it['slot_id'])}}}\\\\[0.5mm]"
                f"\\includegraphics[width=0.47\\linewidth,height={hh},keepaspectratio]{{{rel_img}}}\\hfill"
                f"\\resizebox{{0.47\\linewidth}}{{!}}{{\\input{{{rel_tex}}}}}"
                "\\end{minipage}"
            )
            cells.append(cell)
        rows = []
        for r in range(0, len(cells), cols):
            rows.append("\\hfill".join(cells[r:r + cols]))
        body_pages.append("\n\\vspace{3mm}\n".join(rows) + "\n\\newpage\n")

    doc_tex = (
        "\\documentclass[UTF8,fontset=none]{ctexart}\n"
        "\\usepackage{zxsw}\n"
        "\\geometry{paperwidth=420mm,paperheight=297mm,left=10mm,right=10mm,top=10mm,bottom=10mm}\n"
        "\\setlength{\\parindent}{0pt}\n"
        "\\pagestyle{empty}\n"
        "\\begin{document}\n"
        + "\n".join(body_pages)
        + "\\end{document}\n"
    )
    (cbuild / "preview.tex").write_text(doc_tex, encoding="utf-8")
    proc = subprocess.run(
        ["xelatex", "-interaction=nonstopmode", "-halt-on-error", "preview.tex"],
        cwd=cbuild, capture_output=True, text=True, timeout=1800,
    )
    logp = cbuild / "preview.log"
    log = logp.read_text(errors="replace") if logp.exists() else proc.stdout
    if proc.returncode != 0 or "\n!" in log:
        import re
        m = re.search(r"\n!.*?(?=\nl\.\d+|\Z)", log, re.S)
        print("PREVIEW COMPILE FAILED:", (m.group(0)[:1500] if m else log[-1500:]))
        sys.exit(1)

    pdf = fitz.open(cbuild / "preview.pdf")
    missing = log.count("Missing character:")
    print(f"Preview compiled: {len(pdf)} sheets for {len(items)} converted figures (missing_chars={missing})")

    sheet_map = []
    for pno in range(len(pdf)):
        slot_ids = [items[pno * pp + j]["slot_id"] for j in range(pp) if pno * pp + j < len(items)]
        png_path = out_dir / f"sheet_{pno + 1:03d}.png"
        pdf[pno].get_pixmap(dpi=args.dpi).save(str(png_path))
        sheet_map.append({"sheet": str(png_path), "slot_ids": slot_ids})
    (out_dir / "sheets_index.json").write_text(json.dumps(sheet_map, ensure_ascii=False, indent=2))
    print("Sheets written to", out_dir)


if __name__ == "__main__":
    main()
