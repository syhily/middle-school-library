#!/usr/bin/env python3
"""Decompile vector figures from original_pdfs/32_重排版.pdf into TikZ .tex files.

Preserves PDF clipping via native TikZ `\\clip` scopes (from extended drawing clip scissor rects)
and places native PDF figure labels as LaTeX nodes anchored at their bbox centers.

Run with an interpreter that has pymupdf (fitz):
  scripts/tools/geo_ocr/python.sh scripts/tools/vectorize/pdf_to_tikz.py
"""
import argparse
import json
import math
import re
from pathlib import Path

import fitz  # PyMuPDF

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common

BP_TO_MM = 25.4 / 72.0  # PyMuPDF coordinates are 1/72 inch units (bp)


def norm_key(s):
    return re.sub(r"\s+", "", s).replace("．", ".")


def collect_page_lines(page):
    lines = []
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        for l in b["lines"]:
            raw = "".join(s["text"] for s in l["spans"])
            bbox = fitz.Rect(l["bbox"])
            max_sz = max(s["size"] for s in l["spans"]) if l["spans"] else 0
            spans = [s for s in l["spans"] if s["text"].strip()]
            lines.append({"text": raw.strip(), "norm": norm_key(raw), "bbox": bbox, "size": max_sz, "spans": spans})
    return lines


def caption_key_from_line(line):
    n = line["norm"]
    if re.fullmatch(r"图\d+\.\d+", n):
        return n
    return None


def fmt_pt(x):
    s = f"{x:.2f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def prepare_drawings_with_clips(page):
    """Return list of dicts {d, clip} in content order, tracking extended clip stack."""
    ext = page.get_drawings(extended=True)
    stack = []  # list of (level, scissor Rect)
    out = []
    for item in ext:
        t = item["type"]
        lvl = item.get("level", 0)
        if t == "clip":
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            stack.append((lvl, fitz.Rect(item["scissor"])))
            continue
        if t == "group":
            continue
        while stack and stack[-1][0] >= lvl:
            stack.pop()
        clip = None
        if stack:
            clip = fitz.Rect(stack[-1][1])
            for _, sr in stack[:-1]:
                clip &= sr
        r = fitz.Rect(item["rect"]) if "rect" in item else None
        if r is not None and r.y0 < 35 and r.height < 3 and r.width > 200:
            continue  # running header rule
        if clip is not None:
            eff = fitz.Rect(r) & clip if r is not None else fitz.Rect(clip)
        else:
            eff = fitz.Rect(r) if r is not None else fitz.Rect(0, 0, 0, 0)
        if eff.is_empty or eff.width <= 0.05 or (eff.height <= 0.05 and r and r.width > 250):
            if r and r.height < 0.05 and r.width < 250 and (clip is None or clip.contains(r)):
                eff = fitz.Rect(r)  # thin zero-height line segments valid if kept
            else:
                continue
        out.append({"d": item, "clip": clip, "eff": eff})
    return out


COLOR_DEFS = {}


def color_name(rgb):
    if rgb is None:
        return None
    r, g, b = [round(max(0.0, min(1.0, c)), 4) for c in rgb]
    if r < 0.01 and g < 0.01 and b < 0.01:
        return "black"
    key = (r, g, b)
    if key not in COLOR_DEFS:
        COLOR_DEFS[key] = f"zxswvc{len(COLOR_DEFS):03d}"
    return COLOR_DEFS[key]


def dash_opt(dashes):
    if not dashes or dashes.startswith("[]"):
        return None
    m = re.search(r"\[([^\]]*)\]\s*([-\d.]+)", dashes)
    if not m:
        return None
    vals = [float(v) for v in m.group(1).split()]
    if not vals or sum(vals) == 0:
        return None
    if len(vals) >= 2:
        return f"dash pattern=on {fmt_pt(vals[0])}pt off {fmt_pt(vals[1])}pt"
    return f"dash pattern=on {fmt_pt(vals[0])}pt"


def build_drawing_tikz(d, to_mm):
    items = d["items"]
    subpaths = []
    cur = []
    cur_pt = None

    def flush():
        nonlocal cur
        if cur:
            subpaths.append(cur)
            cur = []

    for it in items:
        kind = it[0]
        if kind == "l":
            p1, p2 = it[1], it[2]
            if cur_pt is None or math.hypot(p1.x - cur_pt[0], p1.y - cur_pt[1]) > 1.0:
                flush()
                x, y = to_mm(p1.x, p1.y)
                cur.append(f"({x:.2f},{y:.2f})")
            x, y = to_mm(p2.x, p2.y)
            cur.append(f"--({x:.2f},{y:.2f})")
            cur_pt = (p2.x, p2.y)
        elif kind == "c":
            p1, c1, c2, p2 = it[1], it[2], it[3], it[4]
            if cur_pt is None or math.hypot(p1.x - cur_pt[0], p1.y - cur_pt[1]) > 1.0:
                flush()
                x, y = to_mm(p1.x, p1.y)
                cur.append(f"({x:.2f},{y:.2f})")
            a1, b1 = to_mm(c1.x, c1.y)
            a2, b2 = to_mm(c2.x, c2.y)
            ax, by = to_mm(p2.x, p2.y)
            cur.append(f"..controls({a1:.2f},{b1:.2f})and({a2:.2f},{b2:.2f})..({ax:.2f},{by:.2f})")
            cur_pt = (p2.x, p2.y)
        elif kind == "re":
            r = it[1]
            flush()
            x1, y1 = to_mm(r.x0, r.y0)
            x2, y2 = to_mm(r.x1, r.y1)
            subpaths.append([f"({min(x1,x2):.2f},{min(y1,y2):.2f})rectangle({max(x1,x2):.2f},{max(y1,y2):.2f})"])
            cur_pt = None
        elif kind == "qu":
            q = it[1]
            flush()
            pts = [q.ul, q.ur, q.lr, q.ll]
            coords = [to_mm(p.x, p.y) for p in pts]
            subpaths.append(["(" + f"{coords[0][0]:.2f},{coords[0][1]:.2f}" + ")" + "".join(f"--({x:.2f},{y:.2f})" for x, y in coords[1:]) + "--cycle"])
            cur_pt = None
    if cur:
        flush()

    style = []
    fill_c = color_name(d.get("fill"))
    stroke_c = color_name(d.get("color"))
    dtype = d.get("type", "s")
    has_fill = d.get("fill") is not None and dtype in ("f", "fs")
    has_stroke = d.get("color") is not None and dtype in ("s", "fs")

    if has_fill and has_stroke:
        cmd = "\\filldraw"
        if stroke_c and stroke_c != "black":
            style.append(f"draw={stroke_c}")
        if fill_c and fill_c != "black":
            style.append(f"fill={fill_c}")
    elif has_fill:
        cmd = "\\fill"
        if fill_c and fill_c != "black":
            style.append(f"fill={fill_c}")
    else:
        cmd = "\\draw"
        if stroke_c and stroke_c != "black":
            style.append(f"draw={stroke_c}")

    w = d.get("width")
    if has_stroke and w is not None:
        style.append(f"line width={fmt_pt(w)}pt")
    do = dash_opt(d.get("dashes"))
    if do:
        style.append(do)
    if d.get("fill_opacity") is not None and d["fill_opacity"] < 0.99:
        style.append(f"fill opacity={d['fill_opacity']:.3f}")
    if d.get("stroke_opacity") is not None and d["stroke_opacity"] < 0.99:
        style.append(f"draw opacity={d['stroke_opacity']:.3f}")
    if d.get("even_odd"):
        style.append("even odd rule")

    opt_str = ("[" + ",".join(style) + "]") if style else ""
    out = []
    for sp in subpaths:
        body = " ".join(sp)
        if (d.get("closePath") or has_fill) and not body.endswith("--cycle") and not "rectangle" in body:
            body += " --cycle"
        out.append(f"{cmd}{opt_str}{body};")
    return out


def extract_figure_from_page(page, cap_line, lines, prep_drawings, band_left, band_right, all_spans):
    cap_rect = cap_line["bbox"]
    cap_cx = (cap_rect.x0 + cap_rect.x1) / 2

    # 1. Prefer a clip scissor rectangle directly above caption in this column (exact figure box)
    scissor_boxes = []
    for ent in prep_drawings:
        if ent["clip"] is not None:
            r = ent["clip"]
            if r.y1 <= cap_rect.y0 + 4 and r.y1 >= cap_rect.y0 - 45 and r.x1 > band_left and r.x0 < band_right:
                if r not in scissor_boxes:
                    scissor_boxes.append(r)
    # choose tightest/nearest scissor box above caption
    fig_scissor = None
    if scissor_boxes:
        # pick scissor whose bottom is closest above caption, prefer overlapping caption x span
        near = [r for r in scissor_boxes if r.x1 >= cap_rect.x0 - 20 and r.x0 <= cap_rect.x1 + 20]
        use = near or scissor_boxes
        fig_scissor = min(use, key=lambda r: (cap_rect.y0 - r.y1 if cap_rect.y0 >= r.y1 else 0) + abs((r.x0 + r.x1) / 2 - cap_cx) * 0.15)

    cand = []
    for ent in prep_drawings:
        eff = ent["eff"]
        if eff.height < 0.05 and eff.width < 0.05:
            continue
        if eff.y0 < 35:
            continue
        if eff.width > 260 and eff.height < 2:
            continue
        if eff.y1 > cap_rect.y0 + 2:
            continue
        if fig_scissor is not None:
            # drawings inside fig_scissor or belonging to its clip stack
            if ent["clip"] is not None and ent["clip"].intersects(fig_scissor):
                if (ent["clip"] & fig_scissor).get_area() > 0.5 * min(ent["clip"].get_area(), fig_scissor.get_area()):
                    cand.append(ent)
                    continue
            if eff.intersects(fig_scissor) and (eff & fig_scissor).get_area() > 0.5 * max(0.1, eff.get_area()):
                cand.append(ent)
            continue
        if eff.x1 < band_left or eff.x0 > band_right:
            continue
        cand.append(ent)

    if not cand and fig_scissor is None:
        return None

    if fig_scissor is not None:
        fig_box = fitz.Rect(fig_scissor)
        selected = cand
    else:
        # cluster cand by eff bbox proximity (3pt)
        boxes = [fitz.Rect(e["eff"]) for e in cand]
        n = len(boxes)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(n):
            ri = fitz.Rect(boxes[i].x0 - 3, boxes[i].y0 - 3, boxes[i].x1 + 3, boxes[i].y1 + 3)
            for j in range(i + 1, n):
                if ri.intersects(boxes[j]):
                    a, b = find(i), find(j)
                    if a != b:
                        parent[b] = a
        clusters = {}
        for i in range(n):
            clusters.setdefault(find(i), []).append(cand[i])
        cl_list = []
        for ents in clusters.values():
            u = fitz.Rect(ents[0]["eff"])
            for e in ents[1:]:
                u |= e["eff"]
            near = u.x1 >= cap_rect.x0 - 22 and u.x0 <= cap_rect.x1 + 22
            cl_list.append({"rect": u, "ents": ents, "near": near})
        bottom = [g for g in cl_list if g["rect"].y1 <= cap_rect.y0 + 3 and g["rect"].y1 >= cap_rect.y0 - 32 and g["near"]]
        if not bottom:
            above = [g for g in cl_list if g["rect"].y1 <= cap_rect.y0 + 3 and g["near"]]
            if not above:
                return None
            bottom = [max(above, key=lambda g: g["rect"].y1)]
        selected = [e for g in bottom for e in g["ents"]]
        cur = fitz.Rect(bottom[0]["rect"])
        for g in bottom[1:]:
            cur |= g["rect"]
        # merge closely related clusters above (small gap, x overlap, no body text line between)
        body_lines = [l for l in lines if l["size"] >= 8.5 and l["bbox"].y0 > 34 and l["bbox"].y1 < cap_rect.y0 - 2]
        changed = True
        while changed:
            changed = False
            for g in cl_list:
                gr = g["rect"]
                if all(g is b for b in bottom):
                    continue
                if g in bottom:
                    continue
                if gr.y1 > cur.y0 + 4 or gr.y1 < cur.y0 - 28:
                    continue
                if gr.x1 < cur.x0 - 4 or gr.x0 > cur.x1 + 4:
                    continue
                blocked = any(bl["bbox"].y1 <= cur.y0 + 1 and bl["bbox"].y0 >= gr.y1 - 1 and
                              bl["bbox"].x1 > min(gr.x1, cur.x1) - 4 and bl["bbox"].x0 < max(gr.x0, cur.x0) + 4 for bl in body_lines)
                if blocked:
                    continue
                bottom.append(g)
                selected.extend(g["ents"])
                cur |= gr
                changed = True
        fig_box = cur

    # labels strictly above caption and near figure box
    cap_rects = [l["bbox"] for l in lines if caption_key_from_line(l) is not None]
    labels = []
    for s in all_spans:
        sb = fitz.Rect(s["bbox"])
        if sb.y1 > cap_rect.y0 - 0.5 or sb.y0 < 30 or s["size"] >= 8.5:
            continue
        if any(sb.intersects(cr) for cr in cap_rects):
            continue
        scx = (sb.x0 + sb.x1) / 2
        scy = (sb.y0 + sb.y1) / 2
        # label must be inside or very close to figure box horizontally within column band and vertically near top/bottom of fig
        if fig_scissor is not None:
            inside = (fig_box.x0 - 10 <= scx <= fig_box.x1 + 10 and fig_box.y0 - 8 <= scy <= fig_box.y1 + 2)
        else:
            inside = (fig_box.x0 - 12 <= scx <= fig_box.x1 + 12 and fig_box.y0 - 14 <= scy <= fig_box.y1 + 2 and scx >= band_left - 8 and scx <= band_right + 8)
        if inside:
            labels.append(s)

    # final figure bbox: for scissor case keep exact scissor box; else union drawing eff and label bboxes
    if fig_scissor is None:
        bbox = fitz.Rect(fig_box)
        for s in labels:
            bbox |= fitz.Rect(s["bbox"])
        # expand slightly for label glyph extents
        bbox.x0 -= 2.5; bbox.x1 += 2.5; bbox.y0 -= 2.5; bbox.y1 = min(cap_rect.y0 - 1.0, bbox.y1 + 1.5)
    else:
        bbox = fitz.Rect(fig_box)
        # include labels extending slightly outside clip box (within reason)
        for s in labels:
            sb = fitz.Rect(s["bbox"])
            if sb.x0 > bbox.x0 - 15 and sb.x1 < bbox.x1 + 15 and sb.y0 > bbox.y0 - 12 and sb.y1 < bbox.y1 + 12:
                bbox |= sb
        # widen by tiny pad for stroke widths, keep natural proportions
        bbox.x0 -= 1.5; bbox.x1 += 1.5; bbox.y0 -= 1.5; bbox.y1 += 1.0

    bx0 = bbox.x0
    by_bot = bbox.y1  # PDF bottom y in page coords

    def to_mm(x, y):
        return ((x - bx0) * BP_TO_MM, (by_bot - y) * BP_TO_MM)

    # group consecutive drawings with identical clip rect into scope
    tikz_lines = []
    cur_clip = None

    def close_scope():
        nonlocal cur_clip
        if cur_clip is not None:
            tikz_lines.append("\\end{scope}")
            cur_clip = None

    for ent in selected:
        c = ent["clip"]
        # restrict scope clip to final figure bbox intersect clip if c present so lines clipped to figure box too
        eff_c = fitz.Rect(c) & bbox if c is not None else fitz.Rect(bbox)
        same = (cur_clip is not None and abs(cur_clip.x0 - eff_c.x0) < 0.3 and abs(cur_clip.y0 - eff_c.y0) < 0.3 and
                abs(cur_clip.x1 - eff_c.x1) < 0.3 and abs(cur_clip.y1 - eff_c.y1) < 0.3)
        if not same:
            close_scope()
            cx0, cy_top = to_mm(eff_c.x0, eff_c.y0)
            cx1, cy_bot = to_mm(eff_c.x1, eff_c.y1)
            tikz_lines.append(f"\\begin{{scope}}\\clip ({cx0:.2f},{cy_bot:.2f})rectangle({cx1:.2f},{cy_top:.2f});")
            cur_clip = eff_c
        tikz_lines.extend(build_drawing_tikz(ent["d"], to_mm))
    close_scope()

    for s in labels:
        lat = common.span_text_to_latex(s["text"])
        if not lat:
            continue
        sb = fitz.Rect(s["bbox"])
        cx, cy = to_mm((sb.x0 + sb.x1) / 2, (sb.y0 + sb.y1) / 2)
        fs = s.get("size", 7.5)
        tikz_lines.append(
            f"\\node[anchor=center,inner sep=0pt,font=\\fontsize{{{fs:.2f}bp}}{{{fs*1.2:.2f}bp}}\\selectfont] at ({cx:.2f},{cy:.2f}) {{{lat}}};"
        )

    tex = "\\begin{tikzpicture}[x=1mm,y=1mm,line cap=round,line join=round]\n" + "\n".join(tikz_lines) + "\n\\end{tikzpicture}\n"
    return tex


def caption_candidates(cap):
    ck = norm_key(cap) if cap and cap.strip() else ""
    if not ck:
        return []
    if re.fullmatch(r"图\d+\.\d+", ck):
        return [ck]
    nums = re.findall(r"图(\d+\.\d+)", ck)
    return ["图" + x for x in nums] or [ck]


def run_book32(write_tex=True):
    bid = "32"
    bpdf = common.ROOT / "original_pdfs" / "32_重排版.pdf"
    doc = fitz.open(bpdf)
    page_data = []
    cap_index = {}
    total_imgs = 0
    for pno in range(len(doc)):
        page = doc[pno]
        lines = collect_page_lines(page)
        prep = prepare_drawings_with_clips(page)
        all_spans = [s for l in lines for s in l["spans"]]
        caps = []
        for l in lines:
            ck = caption_key_from_line(l)
            if ck:
                caps.append((ck, l))
                cap_index.setdefault(ck, []).append((pno, l))
        infos = page.get_image_info(xrefs=True)
        total_imgs += len(infos)
        page_data.append((page, lines, prep, all_spans, caps, infos))

    print("ref pdf total embedded image instances:", total_imgs, "unique standalone caption keys:", len(cap_index))
    manifest = json.loads((common.WORK_ROOT / bid / "manifest.json").read_text())
    tdir = common.ROOT / "books" / bid / "tikz"
    if write_tex:
        tdir.mkdir(parents=True, exist_ok=True)

    results = []
    n_vec = 0
    n_raster = 0
    unmatched = []
    for item in manifest:
        entry = dict(item)
        cands = caption_candidates(item["caption"])
        ck_use = next((k for k in cands if k in cap_index), None)
        tex = None
        ref_im = None
        if ck_use:
            pno, cap_line = cap_index[ck_use][0]
            page, lines, prep, all_spans, caps, infos = page_data[pno]
            row_caps = sorted([(ck2, l) for ck2, l in caps if abs(l["bbox"].y0 - cap_line["bbox"].y0) < 6], key=lambda x: x[1]["bbox"].x0)
            cap_rect = cap_line["bbox"]
            ccx = (cap_rect.x0 + cap_rect.x1) / 2
            band_left, band_right = 28.0, page.rect.width - 28.0
            for idx, (ck2, l) in enumerate(row_caps):
                if l is cap_line:
                    if idx > 0:
                        pcx = (row_caps[idx - 1][1]["bbox"].x0 + row_caps[idx - 1][1]["bbox"].x1) / 2
                        band_left = max(band_left, (pcx + ccx) / 2)
                    if idx + 1 < len(row_caps):
                        ncx = (row_caps[idx + 1][1]["bbox"].x0 + row_caps[idx + 1][1]["bbox"].x1) / 2
                        band_right = min(band_right, (ncx + ccx) / 2)
                    break
            tex = extract_figure_from_page(page, cap_line, lines, prep, band_left, band_right, all_spans)
            entry["ref_pdf_page"] = pno + 1
            # if vector extraction tiny/failed, extract overlapping embedded raster image
            # check if there is an embedded image directly above caption
            best = None
            for im in infos:
                b = fitz.Rect(im["bbox"])
                if b.y1 <= cap_rect.y0 + 6 and b.y1 >= cap_rect.y0 - 300 and b.x1 > band_left and b.x0 < band_right:
                    # center near caption or overlapping figure box
                    if best is None or (b & fitz.Rect(band_left, b.y0, band_right, b.y1)).get_area() > 0:
                        best = im
            if best is not None:
                # If vector tikz is sparse (<6 draw/fill cmds) and there is a substantial embedded image, use raster ref image
                img_area = fitz.Rect(best["bbox"]).get_area()
                if tex is None or (tex.count("\\draw") + tex.count("\\fill") < 6 and img_area > 1500):
                    out_im = common.WORK_ROOT / bid / "ref_images" / f"{item['slot_id']}.png"
                    out_im.parent.mkdir(parents=True, exist_ok=True)
                    bb = fitz.Rect(best["bbox"])
                    pix = page.get_pixmap(clip=bb, dpi=300, alpha=False)
                    pix.save(str(out_im))
                    ref_im = str(out_im)
                    tex = None
        entry["matched"] = bool(tex)
        if tex and write_tex:
            Path(entry["tikz_tex"]).write_text(tex, encoding="utf-8")
            entry["_tex_ok"] = True
            n_vec += 1
        else:
            entry["_tex_ok"] = False
        if ref_im:
            entry["ref_raster_png"] = ref_im
            n_raster += 1
        if not tex and not ref_im:
            unmatched.append((item["slot_id"], item["caption"]))
        results.append(entry)

    # prepend global unique color defs to matched files
    if write_tex:
        pre = "".join(f"\\definecolor{{{nm}}}{{rgb}}{{{r:.4f},{g:.4f},{b:.4f}}}\n" for (r, g, b), nm in sorted(COLOR_DEFS.items(), key=lambda kv: kv[1])) + "\n"
        # Note: COLOR_DEFS was populated across all files; only names actually used in each file needed, global list harmless
        # Better keep one shared small color palette file? Simpler: only include used names per file.
        for entry in results:
            if entry.get("_tex_ok"):
                fp = Path(entry["tikz_tex"])
                body = fp.read_text(encoding="utf-8")
                used_pre = "".join(f"\\definecolor{{{nm}}}{{rgb}}{{{r:.4f},{g:.4f},{b:.4f}}}\n"
                                   for (r, g, b), nm in sorted(COLOR_DEFS.items(), key=lambda kv: kv[1]) if nm in body)
                fp.write_text(used_pre + body, encoding="utf-8")

    (common.WORK_ROOT / bid / "pdf_match.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"Book 32 vector matched: {n_vec}/{len(manifest)}, embedded raster images extracted for fallback: {n_raster}, completely unmatched: {len(unmatched)}")
    print("unmatched:", unmatched)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    run_book32()
