#!/usr/bin/env python3
"""Standalone side-by-side preview for semantic TikZ rework tasks (no shared manifest or build dir needed).

Usage:
  scripts/tools/geo_ocr/python.sh scripts/tools/vectorize/rework_preview.py \
      --slots-json path/to/slots.json --out-dir build/vec_work/rework/<task>/prev --per-page 6 --dpi 100

slots.json: list of objects with keys:
  id       - short label printed above the pair (e.g. dig_p012_001)
  tex_file - path to the TikZ .tex file to input (absolute or repo-relative)
  orig_png - path to the original figure PNG/JPG (absolute or repo-relative)
  caption  - optional caption string

Writes out_dir/sheet_XXX.jpg (JPEG, max width 1600px) and sheets_index.json,
and prints missing_chars count. Compiles in an isolated out_dir/cbuild directory.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import fitz
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]


def esc_tex(s):
    return str(s or "").replace("_", "\\_").replace("%", "\\%").replace("&", "\\&")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slots-json", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--per-page", type=int, default=6, choices=[2, 4, 6, 9])
    ap.add_argument("--dpi", type=int, default=100)
    args = ap.parse_args()

    raw = json.loads(Path(args.slots_json).read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "slots" in raw:
        raw = raw["slots"]
    items = []
    for i, it in enumerate(raw):
        tf = Path(it["tex_file"])
        if not tf.is_absolute():
            tf = ROOT / tf
        op = Path(it["orig_png"])
        if not op.is_absolute():
            op = ROOT / op
        if not tf.exists() or not op.exists():
            print(f"SKIP missing file: tex={tf} exists={tf.exists()} png={op} exists={op.exists()}")
            continue
        items.append({
            "id": it.get("id") or it.get("slot_id") or f"slot_{i:03d}",
            "tex_file": str(tf.resolve()),
            "orig_png": str(op.resolve()),
            "caption": it.get("caption", ""),
        })

    out_dir = Path(args.out_dir).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cbuild = out_dir / "cbuild"
    cbuild.mkdir()
    (cbuild / "tikz_preview").mkdir()
    for it in items:
        link = cbuild / "tikz_preview" / (it["id"].replace("/", "_") + ".tex")
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(Path(it["tex_file"]))
    if (ROOT / "fonts").exists():
        (cbuild / "fonts").symlink_to(ROOT / "fonts", target_is_directory=True)
    shutil.copy2(ROOT / "template" / "zxsw.sty", cbuild / "zxsw.sty")
    if (ROOT / "template" / "zxsw_logo.pdf").exists():
        shutil.copy2(ROOT / "template" / "zxsw_logo.pdf", cbuild / "zxsw_logo.pdf")

    pp = args.per_page
    cols = {2: 2, 4: 2, 6: 3, 9: 3}[pp]
    wcol = {2: "0.48", 4: "0.48", 6: "0.315", 9: "0.315"}[pp]
    hh = {2: "0.40", 4: "0.39", 6: "0.25", 9: "0.21"}[pp]

    body_pages = []
    for start in range(0, len(items), pp):
        chunk = items[start:start + pp]
        cells = []
        for it in chunk:
            safe_id = it["id"].replace("/", "_")
            rel_tex = f"tikz_preview/{safe_id}.tex"
            rel_img = it["orig_png"]
            cell = (
                f"\\begin{{minipage}}[t]{{{wcol}\\textwidth}}\\centering "
                f"{{\\scriptsize {esc_tex(safe_id)}}}\\\\[0.5mm]"
                f"\\includegraphics[width=0.47\\linewidth,height={hh}\\paperheight,keepaspectratio]{{{rel_img}}}\\hfill"
                f"\\resizebox{{0.47\\linewidth}}{{!}}{{\\input{{{rel_tex}}}}}"
                "\\end{minipage}"
            )
            cells.append(cell)
        rows = ["\\hfill".join(cells[r:r + cols]) for r in range(0, len(cells), cols)]
        body_pages.append("\n\\vspace{4mm}\n".join(rows) + "\n\\newpage\n")

    doc_tex = (
        "\\documentclass[UTF8,fontset=none]{ctexart}\n"
        "\\usepackage{zxsw}\n"
        "\\usetikzlibrary{arrows.meta,calc,patterns,positioning,decorations.pathmorphing,decorations.pathreplacing,"
        "decorations.markings,shapes.geometric,intersections,through}\n"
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
        m = re.search(r"\n!.*?(?=\nl\.\d+|\Z)", log, re.S)
        print("PREVIEW COMPILE FAILED:", (m.group(0)[:1800] if m else log[-1800:]))
        sys.exit(1)

    pdf = fitz.open(cbuild / "preview.pdf")
    missing = log.count("Missing character:")
    sheet_map = []
    for pno in range(len(pdf)):
        chunk = items[pno * pp:(pno + 1) * pp]
        jpg_path = out_dir / f"sheet_{pno + 1:03d}.jpg"
        tmp_png = out_dir / f"_tmp_{pno + 1:03d}.png"
        pdf[pno].get_pixmap(dpi=args.dpi).save(str(tmp_png))
        im = Image.open(tmp_png).convert("RGB")
        if im.width > 1600:
            im = im.resize((1600, int(im.height * 1600 / im.width)), Image.LANCZOS)
        im.save(jpg_path, "JPEG", quality=82)
        tmp_png.unlink()
        sheet_map.append({"sheet": str(jpg_path), "slot_ids": [c["id"] for c in chunk]})
    (out_dir / "sheets_index.json").write_text(json.dumps(sheet_map, ensure_ascii=False, indent=2))
    print(f"Preview compiled OK: {len(pdf)} JPEG sheets for {len(items)} slots, missing_chars={missing}, dir={out_dir}")


if __name__ == "__main__":
    main()
