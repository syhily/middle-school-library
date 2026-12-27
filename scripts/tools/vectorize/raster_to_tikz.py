#!/usr/bin/env python3
"""Convert blurry raster figure images into compact pure-vector TikZ .tex files.

Method:
  OpenCV grayscale + Gaussian smoothing + Otsu binarization -> ink bbox crop -> small speckle removal
  -> optional high-confidence isolated ASCII letter/digit OCR labels erased and replaced by crisp \\node
  -> cv2.findContours (external + holes via RETR_CCOMP) -> approxPolyDP polygon simplification
  -> grouped into \\path[fill=black,even odd rule] with explicit '--' segments (holes preserved, crossings black).

Run with an interpreter that has cv2, numpy, PIL (e.g. /tmp/pdfcheck_venv/bin/python on this machine):
  /tmp/pdfcheck_venv/bin/python scripts/tools/vectorize/raster_to_tikz.py <bid> [--workers 3] [--no-ocr]
      [--epsilon 1.6] [--blur 1.15] [--only-missing] [--slots-file ids.txt] [--limit N] [--overwrite]

Default behavior: converts slots that do NOT yet have a .tex file UNLESS --overwrite or --slots-file is given
(i.e., passing --slots-file explicitly regenerates ONLY the listed slots, so manual edits to other files stay safe).
"""
import argparse
import concurrent.futures as cf
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common

LABEL_OK_RE = re.compile(r"^[A-Za-z][A-Za-z0-9']{0,3}$|^[0-9]{1,2}$")


def label_to_latex(txt: str):
    txt = txt.strip()
    if LABEL_OK_RE.match(txt):
        return f"${txt}$"
    return None


def convert_one(slot: dict, bid: str, epsilon: float, blur_sigma: float, use_ocr: bool):
    orig = slot.get("orig_image")
    out_tex = Path(slot["tikz_tex"])
    out_tex.parent.mkdir(parents=True, exist_ok=True)
    if not orig or not Path(orig).exists():
        return (slot["slot_id"], False, "missing orig_image", 0)

    work = common.WORK_ROOT / bid / "cache" / slot["slot_id"]
    work.mkdir(parents=True, exist_ok=True)

    try:
        g0 = cv2.imread(str(orig), cv2.IMREAD_GRAYSCALE)
        if g0 is None:
            return (slot["slot_id"], False, "imread failed", 0)
        oh, ow = g0.shape
        s = 1.0
        if ow > 950:
            s = 900.0 / ow
        elif ow < 320:
            s = 380.0 / ow
        g = cv2.resize(g0, (int(round(ow * s)), int(round(oh * s))), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
        gh, gw = g.shape
        b = cv2.GaussianBlur(g, (5, 5), blur_sigma)
        _, bi = cv2.threshold(b, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        ink = bi > 0

        ys, xs = np.where(ink)
        if len(xs) == 0:
            return (slot["slot_id"], False, "empty ink mask", 0)
        pad = 4
        x0, x1 = max(0, int(xs.min()) - pad), min(gw, int(xs.max()) + pad + 1)
        y0, y1 = max(0, int(ys.min()) - pad), min(gh, int(ys.max()) + pad + 1)
        g = g[y0:y1, x0:x1]
        ink = ink[y0:y1, x0:x1].copy()
        ch, cw = ink.shape
        if cw < 8 or ch < 8:
            return (slot["slot_id"], False, "tiny crop", 0)

        n, lab, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
        clean = np.zeros_like(ink)
        min_a = max(7.0, 0.00006 * cw * ch)
        for k in range(1, n):
            if stats[k, cv2.CC_STAT_AREA] >= min_a:
                clean[lab == k] = True
        ink = clean

        nodes = []
        if use_ocr:
            gfile = work / "ocr_gray.png"
            cv2.imwrite(str(gfile), g)
            try:
                proc = subprocess.run(
                    ["tesseract", str(gfile), "stdout", "--psm", "11", "-l", "eng", "tsv"],
                    capture_output=True, timeout=20,
                )
                tsv = proc.stdout.decode("utf-8", errors="replace")
            except Exception:
                tsv = ""

            lp = cv2.HoughLinesP((ink.astype(np.uint8)) * 255, 1, np.pi / 180, threshold=30, minLineLength=30, maxLineGap=4)
            segs = [tuple(map(int, l)) for l in np.asarray(lp).reshape(-1, 4)] if lp is not None else []

            cand = []
            for ln in tsv.splitlines()[1:]:
                c = ln.split("\t")
                if len(c) < 12 or c[0] != "5":
                    continue
                try:
                    conf = float(c[10]); bx, by, bw, bh = int(c[6]), int(c[7]), int(c[8]), int(c[9])
                except ValueError:
                    continue
                txt = c[11].strip()
                if conf < 72 or not label_to_latex(txt):
                    continue
                if bw < 4 or bh < 5 or bw > 0.2 * cw or bh > 0.22 * ch:
                    continue
                cand.append((bx, by, bw, bh, txt, conf))

            kept = []
            for b1 in sorted(cand, key=lambda x: -x[5]):
                bx, by, bw, bh = b1[:4]
                if any(max(0, min(bx + bw, k[0] + k[2]) - max(bx, k[0])) * max(0, min(by + bh, k[1] + k[3]) - max(by, k[1])) > 0.25 * min(bw * bh, k[2] * k[3]) for k in kept):
                    continue
                kept.append(b1)

            for bx, by, bw, bh, txt, conf in kept:
                ix0, iy0, ix1, iy1 = bx + 2, by + 2, bx + bw - 2, by + bh - 2
                hit = False
                for sx1, sy1, sx2, sy2 in segs:
                    for t in np.linspace(0.1, 0.9, 15):
                        px, py = sx1 + t * (sx2 - sx1), sy1 + t * (sy2 - sy1)
                        if ix0 <= px <= ix1 and iy0 <= py <= iy1:
                            hit = True
                            break
                    if hit:
                        break
                if hit:
                    continue
                ex0, ey0 = max(0, bx - 1), max(0, by - 1)
                ex1, ey1 = min(cw, bx + bw + 1), min(ch, by + bh + 1)
                ink[ey0:ey1, ex0:ex1] = False
                nodes.append((bx + bw / 2.0, by + bh / 2.0, label_to_latex(txt), bh))

        contours, hier = cv2.findContours((ink.astype(np.uint8)) * 255, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        hier = hier[0] if hier is not None else []
        units = []
        for i, c in enumerate(contours):
            if len(hier) <= i or int(hier[i][3]) != -1:
                continue
            group = [c]
            for j in range(len(contours)):
                if len(hier) > j and int(hier[j][3]) == i:
                    group.append(contours[j])
            poly_list = []
            for cc in group:
                ap = cv2.approxPolyDP(cc, epsilon, True)
                pts = [(int(round(p[0][0])), int(round(ch - p[0][1]))) for p in ap]
                if len(pts) >= 3:
                    poly_list.append(pts)
            if poly_list:
                units.append(poly_list)

        sx_mm = nat_w_mm = max(22.0, min(68.0, ow / 9.5)) / cw
        nat_w_mm = sx_mm * cw
        nat_h_mm = nat_w_mm * ch / cw
        sy_mm = nat_h_mm / ch

        paths_tex = []
        for i in range(0, len(units), 6):
            sub = []
            for u in units[i:i + 6]:
                for pl in u:
                    sub.append("--".join(f"({px},{py})" for px, py in pl) + " --cycle")
            if sub:
                paths_tex.append("\\path[fill=black,even odd rule]" + " ".join(sub) + ";")
        for cx, cy, lat, bh in nodes:
            nx = int(round(cx))
            ny = int(round(ch - cy))
            fs = max(5.5, min(11.0, bh / ch * nat_h_mm * 2.83465 * 0.65))
            paths_tex.append(f"\\node[anchor=center,inner sep=0.4pt,font=\\fontsize{{{fs:.2f}pt}}{{{fs*1.2:.2f}pt}}\\selectfont] at ({nx},{ny}) {{{lat}}};")

        tex = (
            f"\\begin{{tikzpicture}}[x={sx_mm:.5f}mm,y={sy_mm:.5f}mm,line cap=round,line join=round]\n"
            + "\n".join(paths_tex) + "\n\\end{tikzpicture}\n"
        )
        out_tex.write_text(tex, encoding="utf-8")
        return (slot["slot_id"], True, f"units={len(units)} labels={len(nodes)} kb={len(tex.encode())//1024}", len(tex.encode()))
    except Exception as e:
        return (slot["slot_id"], False, f"exception: {e}", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bid")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--blur", type=float, default=1.15)
    ap.add_argument("--epsilon", type=float, default=1.6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only-missing", action="store_true", help="Only convert slots that do not yet have a .tex file")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite all selected slots")
    ap.add_argument("--slots-file", type=str, default=None)
    ap.add_argument("--slots-json", type=str, default=None, help="Convert explicit manifest subset json path")
    args = ap.parse_args()

    bid = args.bid.zfill(2)
    work = common.WORK_ROOT / bid
    if args.slots_json:
        manifest = json.loads(Path(args.slots_json).read_text())
    else:
        if not (work / "manifest.json").exists():
            manifest = common.scan_book_slots(bid)
            work.mkdir(parents=True, exist_ok=True)
            (work / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
        else:
            manifest = json.loads((work / "manifest.json").read_text())

    only_ids = None
    explicit = bool(args.slots_file)
    if args.slots_file:
        only_ids = set(Path(args.slots_file).read_text().split())

    tasks = []
    for slot in manifest:
        if only_ids is not None and slot["slot_id"] not in only_ids:
            continue
        if args.only_missing and Path(slot["tikz_tex"]).exists():
            continue
        tasks.append(slot)
    if args.limit:
        tasks = tasks[:args.limit]

    t0 = time.time()
    ok, fails, total_bytes = 0, [], 0
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(convert_one, s, bid, args.epsilon, args.blur, not args.no_ocr) for s in tasks]
        for f in cf.as_completed(futs):
            sid, success, msg, nbytes = f.result()
            if success:
                ok += 1
                total_bytes += nbytes
            else:
                fails.append((sid, msg))
    avg_kb = (total_bytes / max(1, ok)) / 1024
    print(f"[{bid}] converted {ok}/{len(tasks)} ok ({time.time()-t0:.1f}s, avg {avg_kb:.1f} KB/tex), failures={len(fails)} {fails[:6]}")


if __name__ == "__main__":
    main()
