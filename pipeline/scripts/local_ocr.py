#!/usr/bin/env python3
"""Local offline OCR for all books using RapidOCR (PP-OCRv6) + RapidLayout on OpenVINO.

Outputs per page:
  retypeset/ocr_local/<NN>/pages/pXXXX.json   (lines with boxes, layout blocks, figure paths)
  retypeset/books/<NN>/figures/loc_pXXXX_<x0>_<y0>.png   (300/200-DPI enhanced crops)
  retypeset/books/<NN>/hi_pages/pXXXX.jpg     (180-DPI grayscale JPEG for visual proofreading)

Priority: books with no cloud OCR first, then pipeline-only books, then dual-cloud books.
"""
import argparse
import concurrent.futures as cf
import json
import os
import time
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

import cv2
import numpy as np
import pymupdf
from PIL import Image
from rapidocr import RapidOCR, EngineType
from rapid_layout import RapidLayout

RT = Path(__file__).resolve().parents[1]
OUT_ROOT = RT / "ocr_local"

_OCR = None
_LAYOUT = None


def init_worker():
    global _OCR, _LAYOUT
    import logging
    logging.disable(logging.INFO)
    params = {
        "Global.log_level": "error",
        "Global.use_cls": False,
        "Det.limit_type": "max",
        "Det.limit_side_len": 1400,
        "Rec.rec_batch_num": 16,
        "Det.engine_type": EngineType.OPENVINO,
        "Cls.engine_type": EngineType.OPENVINO,
        "Rec.engine_type": EngineType.OPENVINO,
        "EngineConfig.openvino.inference_num_threads": 2,
        "EngineConfig.openvino.performance_hint": "LATENCY",
    }
    _OCR = RapidOCR(params=params)
    _LAYOUT = RapidLayout(
        engine_type="openvino",
        engine_cfg={"inference_num_threads": 2, "performance_hint": "LATENCY"},
    )


def save_enhanced_crop(im_gray: Image.Image, out_path: Path, tight: bool = True):
    arr = np.array(im_gray, dtype=np.float32)
    hi = float(np.percentile(arr, 94))
    lo = float(np.percentile(arr, 3))
    if hi - lo < 25:
        hi = min(255.0, lo + 80.0)
    scaled = np.clip((arr - lo) / max(hi - lo, 1.0) * 255.0, 0, 255).astype(np.uint8)
    scaled = np.where(scaled > 228, 255, scaled).astype(np.uint8)
    im2 = Image.fromarray(scaled)
    if tight:
        bw = im2.point(lambda v: 255 if v > 195 else 0)
        bb = bw.getbbox()
        if bb:
            bx0, by0, bx1, by1 = bb
            m = 10
            bx0 = max(0, bx0 - m)
            by0 = max(0, by0 - m)
            bx1 = min(im2.width, bx1 + m)
            by1 = min(im2.height, by1 + m)
            im2 = im2.crop((bx0, by0, bx1, by1))
    im2.save(out_path, optimize=True)
    return im2.width, im2.height


def group_lines_in_box(lines, bx):
    x0, y0, x1, y1 = bx
    inside = [ln for ln in lines if x0 - 8 <= ln["cx"] <= x1 + 8 and y0 - 10 <= ln["cy"] <= y1 + 10]
    if not inside:
        return []
    inside.sort(key=lambda ln: (round(ln["y0"] / 18.0), ln["x0"]))
    # merge lines on same baseline
    rows = []
    for ln in inside:
        if rows and abs(ln["cy"] - rows[-1]["cy"]) < max(14.0, 0.55 * ln["h"]):
            rows[-1]["items"].append(ln)
            n = len(rows[-1]["items"])
            rows[-1]["cy"] = (rows[-1]["cy"] * (n - 1) + ln["cy"]) / n
        else:
            rows.append({"cy": ln["cy"], "items": [ln]})
    merged = []
    for r in rows:
        items = sorted(r["items"], key=lambda z: z["x0"])
        texts = []
        prev_x1 = None
        for it in items:
            t = it["text"]
            if prev_x1 is not None and it["x0"] - prev_x1 > 2.2 * max(it["h"], 20):
                texts.append("   ")
            texts.append(t)
            prev_x1 = it["x1"]
        merged.append({
            "text": "".join(texts),
            "x0": items[0]["x0"], "y0": min(i["y0"] for i in items),
            "x1": max(i["x1"] for i in items), "y1": max(i["y1"] for i in items),
            "score": round(float(np.mean([i["score"] for i in items])), 3),
        })
    return merged


def process_page(task):
    bid, pdf_path, pg1 = task
    out_dir = OUT_ROOT / bid / "pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / f"p{pg1:04d}.json"
    hi_dir = RT / "books" / bid / "hi_pages"
    hi_dir.mkdir(parents=True, exist_ok=True)
    hi_jpg = hi_dir / f"p{pg1:04d}.jpg"
    if out_json.exists():
        try:
            d = json.loads(out_json.read_text(encoding="utf-8"))
            if d.get("ok"):
                if not hi_jpg.exists():
                    doc0 = pymupdf.open(pdf_path)
                    p0 = doc0[pg1 - 1]
                    W0, H0 = p0.rect.width, p0.rect.height
                    clip0 = pymupdf.Rect(0, 0, W0, H0)
                    for imginfo in p0.get_images(full=True):
                        rects = p0.get_image_rects(imginfo[0])
                        if rects:
                            clip0 = rects[0]
                            break
                    pix0 = p0.get_pixmap(dpi=180, colorspace=pymupdf.csGRAY, clip=clip0, alpha=False)
                    pix0.pil_save(str(hi_jpg), format="JPEG", quality=88)
                return (bid, pg1, True, "cached")
        except Exception:
            pass

    try:
        doc = pymupdf.open(pdf_path)
        p = doc[pg1 - 1]
        W, H = p.rect.width, p.rect.height
        clip = pymupdf.Rect(0, 0, W, H)
        imgs = p.get_images(full=True)
        if imgs:
            rects = p.get_image_rects(imgs[0][0])
            if rects:
                clip = rects[0]

        # Render 200 DPI on the scan image area for OCR and cropping
        scale_200 = 200.0 / 72.0
        pix200 = p.get_pixmap(matrix=pymupdf.Matrix(scale_200, scale_200), colorspace=pymupdf.csGRAY, clip=clip, alpha=False)
        im200 = Image.frombytes("L", (pix200.width, pix200.height), pix200.samples)
        Wp, Hp = im200.size

        # Save 180 DPI JPEG preview for agents (if not yet present)
        if not hi_jpg.exists():
            pix180 = p.get_pixmap(dpi=180, colorspace=pymupdf.csGRAY, clip=clip, alpha=False)
            pix180.pil_save(str(hi_jpg), format="JPEG", quality=88)

        # Feed ~1500 px wide version to OCR/layout for speed & consistency
        target_w = 1500
        if Wp > target_w * 1.15:
            im_ocr = im200.resize((target_w, int(round(Hp * target_w / Wp))), Image.BICUBIC)
        else:
            im_ocr = im200
        arr_ocr = np.array(im_ocr)
        Wo, Ho = im_ocr.size
        to_pdf_x = W / Wo
        to_pdf_y = H / Ho

        r = _OCR(arr_ocr)
        lo = _LAYOUT(arr_ocr)

        lines = []
        if r.txts is not None and len(r.txts) > 0:
            for box, txt, sc in zip(r.boxes, r.txts, r.scores):
                xs = [pt[0] for pt in box]
                ys = [pt[1] for pt in box]
                x0, y0, x1, y1 = min(xs) * to_pdf_x, min(ys) * to_pdf_y, max(xs) * to_pdf_x, max(ys) * to_pdf_y
                if not txt.strip():
                    continue
                lines.append({
                    "text": txt.strip(),
                    "bbox": [round(float(x0) / W * 1000, 1), round(float(y0) / H * 1000, 1), round(float(x1) / W * 1000, 1), round(float(y1) / H * 1000, 1)],
                    "score": round(float(sc), 3),
                    "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2,
                    "w": x1 - x0, "h": max(y1 - y0, 1),
                })

        blocks = []
        fig_entries = []
        layout_items = []
        for b, s, c in zip(lo.boxes, lo.scores, lo.class_names):
            s = float(s)
            if s < 0.45:
                continue
            x0, y0, x1, y1 = [float(v) * (W / Wo if i % 2 == 0 else H / Ho) for i, v in enumerate(b)]
            # convert layout from Wo,Ho scale properly:
            # lo ran on arr_ocr of size Wo x Ho
            sx = W / Wo
            sy = H / Ho
            x0, y0 = float(b[0]) * sx, float(b[1]) * sy
            x1, y1 = float(b[2]) * sx, float(b[3]) * sy
            layout_items.append((c, s, [x0, y0, x1, y1]))

        # Figures & tables: crop from im200 (200 DPI) at full quality
        seen_fig = []
        for c, s, bb in layout_items:
            if c not in ("figure", "table"):
                continue
            x0, y0, x1, y1 = bb
            w_frac = (x1 - x0) / W
            h_frac = (y1 - y0) / H
            area = w_frac * h_frac
            # skip page-1 full-page cover art as figure
            if pg1 == 1 and area > 0.5:
                continue
            if area < 0.003 or w_frac < 0.04:
                continue
            # skip near-full-page scan background detection
            if w_frac > 0.94 and h_frac > 0.92:
                continue
            dup = False
            for sb in seen_fig:
                ix0, iy0 = max(x0, sb[0]), max(y0, sb[1])
                ix1, iy1 = min(x1, sb[2]), min(y1, sb[3])
                inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
                union = (x1 - x0) * (y1 - y0) + (sb[2] - sb[0]) * (sb[3] - sb[1]) - inter
                if union > 0 and inter / union > 0.45:
                    dup = True
                    break
            if dup:
                continue
            seen_fig.append(bb)
            px0 = max(0, int((x0 / W) * Wp - 6))
            py0 = max(0, int((y0 / H) * Hp - 6))
            px1 = min(Wp, int((x1 / W) * Wp + 6))
            py1 = min(Hp, int((y1 / H) * Hp + 6))
            fname = f"loc_p{pg1:04d}_{int(round(x0/W*1000)):03d}_{int(round(y0/H*1000)):03d}.png"
            fpath = RT / "books" / bid / "figures" / fname
            fpath.parent.mkdir(parents=True, exist_ok=True)
            cw, ch = save_enhanced_crop(im200.crop((px0, py0, px1, py1)), fpath)
            # find nearby caption below (within 6% of page height)
            cap = ""
            for ln in lines:
                if abs(ln["cy"] - y1) < 0.05 * H and ln["cx"] >= x0 - 30 and ln["cx"] <= x1 + 60:
                    if any(k in ln["text"] for k in ("图", "表")) and len(ln["text"]) <= 30:
                        if not cap or abs(ln["y0"] - y1) < abs(cap[0] - y1):
                            cap = (ln["y0"], ln["text"])
            fig_entries.append({
                "path": f"figures/{fname}",
                "bbox": [round(float(x0) / W * 1000, 1), round(float(y0) / H * 1000, 1), round(float(x1) / W * 1000, 1), round(float(y1) / H * 1000, 1)],
                "caption": cap[1] if cap else "",
                "width_px": cw, "height_px": ch,
                "aspect": round(cw / max(ch, 1), 3),
                "score": round(s, 3),
                "type": c,
                "src": "local",
            })

        # Group text lines into paragraphs/lines for each layout block (excluding figure boxes)
        assigned = set()
        order_blocks = []
        for c, s, bb in sorted(layout_items, key=lambda z: (z[2][1], z[2][0])):
            if c in ("figure", "table"):
                # remove figure_caption blocks that fall inside figure
                continue
            if c == "figure_caption" and any(
                fc[0] <= (bb[1]+bb[3])/2 <= fc[3] and fc[1] - 20 <= bb[2] and bb[0] <= fc[2] + 20
                for fc in seen_fig
            ):
                pass
            px_box = bb
            sub = group_lines_in_box(lines, px_box)
            used = set()
            for ln in lines:
                if px_box[0] - 8 <= ln["cx"] <= px_box[2] + 8 and px_box[1] - 10 <= ln["cy"] <= px_box[3] + 10:
                    used.add(id(ln))
            assigned |= used
            for m in sub:
                order_blocks.append({
                    "type": c,
                    "score": round(s, 3),
                    "bbox": [round(bb[0] / W * 1000, 1), round(bb[1] / H * 1000, 1), round(bb[2] / W * 1000, 1), round(bb[3] / H * 1000, 1)],
                    "lines": [m],
                    "text": m["text"],
                    "x0": float(round(m["x0"] / W * 1000, 1)),
                    "y0": float(round(m["y0"] / H * 1000, 1)),
                })
        # unassigned lines (missed by layout)
        for ln in sorted(lines, key=lambda z: (z["y0"], z["x0"])):
            if id(ln) not in assigned:
                order_blocks.append({
                    "type": "unassigned",
                    "score": ln["score"],
                    "bbox": [float(v) for v in ln["bbox"]],
                    "lines": [{"text": ln["text"], "x0": float(ln["x0"]), "y0": float(ln["y0"]), "x1": float(ln["x1"]), "y1": float(ln["y1"]), "score": float(ln["score"])}],
                    "text": ln["text"],
                    "x0": round(ln["x0"] / W * 1000, 1),
                    "y0": round(ln["y0"] / H * 1000, 1),
                })
        order_blocks.sort(key=lambda z: (z["bbox"][1] // 15, z["bbox"][0]))

        # clean internal coords from serialized blocks to keep json compact
        compact_blocks = []
        for b in order_blocks:
            compact_blocks.append({
                "type": b["type"],
                "score": b["score"],
                "bbox": b["bbox"],
                "x0": b["x0"],
                "y0": b["y0"],
                "text": b["text"],
            })

        payload = {
            "ok": True,
            "page": pg1,
            "width_px": Wp,
            "height_px": Hp,
            "n_lines": len(lines),
            "blocks": compact_blocks,
            "lines": [{k: ln[k] for k in ("text", "bbox", "score")} for ln in sorted(lines, key=lambda z: (z["y0"], z["x0"]))],
            "figures": sorted(fig_entries, key=lambda f: (f["bbox"][1], f["bbox"][0])),
        }
        tmp = out_json.with_suffix(".tmp.json")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else float(o)), encoding="utf-8")
        tmp.replace(out_json)
        return (bid, pg1, True, f"lines={len(lines)} figs={len(fig_entries)}")
    except Exception as e:
        import traceback
        return (bid, pg1, False, traceback.format_exc()[-300:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--books", default="")
    args = ap.parse_args()

    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    # Determine cloud coverage per book to set priority
    prio_a, prio_b, prio_c = [], [], []
    for b in books:
        if args.books and b["id"] not in set(args.books.split(",")):
            continue
        bid, pages = b["id"], b["pages"]
        has_p = len(list((RT / "ocr" / bid / "pipeline" / "chunks").glob("*/chunk.json"))) > 0 if (RT / "ocr" / bid / "pipeline").exists() else False
        # exact coverage via pages from json files
        covered_p = set()
        croot = RT / "ocr" / bid / "pipeline" / "chunks"
        if croot.exists():
            for jp in croot.glob("*/chunk.json"):
                try:
                    for it in json.loads(jp.read_text(encoding="utf-8")):
                        covered_p.add(it.get("page_idx", -1) + 1)
                except Exception:
                    pass
        cov_ratio = len(covered_p) / max(pages, 1)
        b["_cov"] = round(cov_ratio, 3)
        if cov_ratio < 0.5:
            prio_a.append(b)
        elif cov_ratio < 0.95:
            prio_b.append(b)
        else:
            prio_c.append(b)

    ordered = prio_a + prio_b + prio_c
    all_tasks = []
    for b in ordered:
        bid, pages = b["id"], b["pages"]
        for pg in range(1, pages + 1):
            jp = OUT_ROOT / bid / "pages" / f"p{pg:04d}.json"
            if not jp.exists():
                all_tasks.append((bid, b["pdf"], pg))
            else:
                hi_jpg = RT / "books" / bid / "hi_pages" / f"p{pg:04d}.jpg"
                if not hi_jpg.exists():
                    all_tasks.append((bid, b["pdf"], pg))

    print(f"Local OCR total pending page tasks: {len(all_tasks)} (priority A books: {[b['id'] for b in prio_a]})", flush=True)
    t0 = time.time()
    done = 0
    ok_count = 0
    failed = []
    with cf.ProcessPoolExecutor(max_workers=args.workers, initializer=init_worker) as ex:
        futs = [ex.submit(process_page, t) for t in all_tasks]
        for fut in cf.as_completed(futs):
            bid, pg, ok, msg = fut.result()
            done += 1
            if ok:
                ok_count += 1
            else:
                failed.append((bid, pg, msg))
            if done % 25 == 0 or not ok or done == len(all_tasks):
                el = time.time() - t0
                rate = done / max(el, 1)
                eta_min = (len(all_tasks) - done) / max(rate, 1e-6) / 60
                print(f"[{done}/{len(all_tasks)} ok={ok_count}] {el/60:.1f}min elapsed, {rate:.2f} pg/s, ETA {eta_min:.1f}min | last {bid} p{pg} {msg[:120]}", flush=True)

    (RT / "ocr_local_status.json").write_text(json.dumps({"done": done, "ok": ok_count, "failed": failed[:100]}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Local OCR finished: ok={ok_count}, failed={len(failed)}", flush=True)


if __name__ == "__main__":
    main()
