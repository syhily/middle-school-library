#!/usr/bin/env python3
"""Build unified per-page reference markdown combining cloud MinerU (pipeline/vlm)
and local OCR (PP-OCRv6 + layout + cropped figures).

Outputs per book:
  work/dual_pages.md       — unified page-by-page reference (## PDF页 K headings)
  work/figures.json        — merged figure candidates per page
  work/cloud_items_<mode>.json — normalized cloud block cache
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

RT = Path(__file__).resolve().parents[1]


def load_cloud_chunks(bid, mode):
    """Load cloud items grouped by 1-based PDF page, preferring later/smaller chunks if duplicates."""
    croot = RT / "ocr" / bid / mode / "chunks"
    by_page = {}
    if not croot.exists():
        return by_page
    dirs = sorted(croot.iterdir(), key=lambda d: (-d.stat().st_mtime))
    for cdir in dirs:
        jp = cdir / "chunk.json"
        mp = cdir / "chunk.md"
        if not (jp.exists() and mp.exists()):
            continue
        try:
            items = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            pg = it.get("page_idx", 0) + 1
            by_page.setdefault(pg, [])
            # dedup later (exact bbox+text)
            by_page[pg].append(it)
    # dedup per page by (type, rounded bbox, text prefix)
    out = {}
    for pg, lst in by_page.items():
        lst_sorted = sorted(lst, key=lambda x: (x.get("bbox", [0, 0, 0, 0])[1], x.get("bbox", [0, 0, 0, 0])[0]))
        seen = set()
        uniq = []
        for it in lst_sorted:
            b = it.get("bbox", [0, 0, 0, 0])
            txt = it.get("text", "") or ""
            key = (it.get("type"), round(b[0] / 30), round(b[1] / 30), txt[:25])
            if key in seen:
                continue
            seen.add(key)
            uniq.append(it)
        out[pg] = uniq
    return out


def fmt_cloud_lines(blks, mode):
    lines = []
    for b in blks:
        t = b.get("type")
        bb = b.get("bbox", [0, 0, 0, 0])
        y = bb[1]
        txt = (b.get("text") or "").strip()
        if t in ("header", "footer", "aside_text"):
            continue
        if t == "page_number":
            lines.append(f"  [页码: {txt}]")
        elif t == "equation":
            lines.append(f"  [公式 y={y}] {txt}")
        elif t == "image":
            caps = " ".join(b.get("image_caption") or []).strip()
            lines.append(f"  [云图 y={y} bbox={bb}] 图注={caps}")
        elif t == "table":
            caps = " ".join(b.get("table_caption") or []).strip()
            body = (b.get("table_body") or txt or "").strip()
            if len(body) > 500:
                body = body[:500] + "…"
            lines.append(f"  [表格 y={y} bbox={bb}] {caps} {body}")
        elif t == "page_footnote":
            lines.append(f"  [页底脚注 y={y}] {txt}")
        elif t == "list":
            for sub in b.get("list_items") or [txt]:
                lines.append(f"  [列表 y={y}] {sub}")
        else:
            lvl = b.get("text_level")
            pre = f"[标题L{lvl}] " if lvl else ""
            if txt:
                lines.append(f"  [文本 y={y}] {pre}{txt}")
    return lines


def cloud_crops(bid, items_by_page, pages_n):
    """Copy cloud-cropped figures into figures/cloud_... if local figures lack that region, return figs by page."""
    # Prefer existing crops already on disk (from earlier prep_book.py) and local crops.
    figdir = RT / "books" / bid / "figures"
    figdir.mkdir(parents=True, exist_ok=True)
    figs_by_page = {}
    fjson = RT / "books" / bid / "work" / "figures.json"
    if fjson.exists():
        try:
            old = json.loads(fjson.read_text(encoding="utf-8"))
            for k, lst in old.items():
                keep = [f for f in lst if (RT / "books" / bid / f["path"]).exists()]
                # drop full-page cover scan (area > 0.5 on page 1) from figure candidates
                if int(k) == 1:
                    keep = [f for f in keep if (f["bbox"][2]-f["bbox"][0])*(f["bbox"][3]-f["bbox"][1]) / 1e6 < 0.45]
                if keep:
                    figs_by_page[int(k)] = keep
        except Exception:
            pass
    return figs_by_page


def load_local_pages(bid, pages_n):
    out = {}
    lroot = RT / "ocr_local" / bid / "pages"
    if lroot.exists():
        for jp in lroot.glob("p*.json"):
            try:
                d = json.loads(jp.read_text(encoding="utf-8"))
            except Exception:
                continue
            if d.get("ok") and 1 <= d["page"] <= pages_n:
                out[d["page"]] = d
    return out


def build_page_section(pg, pages_n, loc, pipe, vlm, figs):
    lines = [f"\n\n## PDF页 {pg}（高清原页图 hi_pages/p{pg:03d}.jpg；120DPI参考图 orig_pages/p{pg:03d}.png）\n"]
    # images inline for this page sorted by y
    flist = sorted(figs, key=lambda f: (f["bbox"][1], f["bbox"][0]))

    if loc:
        # Compute dominant left margin & body height stats from medium/long lines
        bxs = [ln["bbox"][0] for ln in loc.get("lines", []) if len(ln["text"]) >= 12 and 120 < ln["bbox"][1] < 880]
        margin = Counter(round(x / 20) * 20 for x in bxs).most_common(1)[0][0] if bxs else 150

        # Build stream of blocks + figure markers by y
        stream = []
        for b in loc.get("blocks", []):
            stream.append((b["bbox"][1], 0, b["y0"], b["x0"], b))
        for f in flist:
            stream.append((f["bbox"][1], 1, f["bbox"][1], f["bbox"][0], f))
        stream.sort(key=lambda t: (t[0] // 12, t[1], t[0]))

        lines.append(f"### 本地 OCR 顺序流（正文左边距约 x={margin}，缩进两格约 x≈{margin+55}）\n")
        for _, kind, y, x, obj in stream:
            if kind == 1:
                wfrac = (obj["bbox"][2] - obj["bbox"][0]) / 10.0
                lines.append(
                    f"  [插图: {obj['path']} | 原页bbox={[round(v) for v in obj['bbox']]} | 宽约版心{wfrac:.0f}% | 宽高比={obj['aspect']} | 候选图注: {obj.get('caption','')}]"
                )
            else:
                t = obj["type"]
                txt = obj["text"]
                tag = t
                if t in ("header",):
                    tag = "页眉"
                elif t in ("footer",):
                    tag = "页脚/页码"
                elif t == "title":
                    tag = "标题"
                elif t == "equation":
                    tag = "公式行"
                elif t == "figure_caption":
                    tag = "图注行"
                elif t == "table_caption":
                    tag = "表注行"
                elif t == "reference":
                    tag = "文献"
                # heuristic notes
                note = ""
                if t in ("text", "unassigned") and 120 < y < 880 and len(txt) >= 6:
                    if x > margin + 34:
                        note = "【段首缩进】"
                    else:
                        note = "【顶格】"
                    if y > 915:
                        note += "【近页底，注意页底脚注】"
                    if len(txt) <= 24 and abs((x + obj.get("x0", x)) - 2 * 500) < 260 and not txt.endswith(("。", "，", "，", ",", ".")):
                        if re.match(r"^\s*(第[一二三四五六七八九十百0-9]+[章节编]|[一二三四五六七八九十]{1,3}[、.．]|\d{1,2}[.、．]?\s*[一-鿿]|§|附录|练习|习题|结束语|前\s*言|序|引\s*言|后\s*记)", txt):
                            note += "【疑似节标题】"
                lines.append(f"  [{tag} y={round(y)} x={round(x)}]{note} {txt}")
    elif pipe:
        lines.append("### 本地 OCR（尚未完成；以下使用云端底稿）\n")
    else:
        lines.append("### 本地 OCR（尚未完成，请直接 Read 原页图核对本页文字）\n")

    if pipe:
        lines.append("\n### 云端 MinerU pipeline 对照（公式 LaTeX、图注、脚注交叉校验）\n")
        fl = fmt_cloud_lines(pipe, "pipeline")
        lines.append("\n".join(fl) if fl else "  （本页云端 pipeline 无文本块，纯图/空白或缺失）")
    if vlm:
        lines.append("\n### 云端 MinerU vlm 对照\n")
        fl = fmt_cloud_lines(vlm, "vlm")
        lines.append("\n".join(fl) if fl else "  （本页云端 vlm 无文本块）")
    return "\n".join(lines)


def prep_book_unified(book):
    bid, pages_n = book["id"], book["pages"]
    bdir = RT / "books" / bid
    for sub in ("work", "figures", "tex", "build"):
        (bdir / sub).mkdir(parents=True, exist_ok=True)

    pipe = load_cloud_chunks(bid, "pipeline")
    vlm = load_cloud_chunks(bid, "vlm")
    loc = load_local_pages(bid, pages_n)
    figs_old = cloud_crops(bid, pipe, pages_n)

    figs_by_page = {}
    for pg in range(1, pages_n + 1):
        merged = list(figs_old.get(pg, []))
        # add local figures that don't duplicate existing ones (by IoU > 0.4)
        for lf in loc.get(pg, {}).get("figures", []):
            lbb = lf["bbox"]
            dup = False
            for ef in merged:
                ebb = ef["bbox"]
                ix0, iy0 = max(lbb[0], ebb[0]), max(lbb[1], ebb[1])
                ix1, iy1 = min(lbb[2], ebb[2]), min(lbb[3], ebb[3])
                inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
                area1 = (lbb[2] - lbb[0]) * (lbb[3] - lbb[1])
                area2 = (ebb[2] - ebb[0]) * (ebb[3] - ebb[1])
                if inter / max(min(area1, area2), 1) > 0.45:
                    dup = True
                    break
            if not dup:
                merged.append(lf)
        figs_by_page[pg] = sorted(merged, key=lambda f: (f["bbox"][1], f["bbox"][0]))

    header = [
        f"# {book['filename']} 多源逐页对照稿",
        "",
        "说明：",
        f"- 高清原页图（180 DPI，优先看这张）：`retypeset/books/{bid}/hi_pages/pKKK.jpg`（若某页尚无，用 `retypeset/books/{bid}/orig_pages/pKKK.png`）。",
        "- 「本地 OCR 顺序流」按页面位置从上到下排列，已尽量标出【段首缩进】【顶格】【标题】【公式行】【图注行】【页眉】【页脚/页码】和插图位置。",
        "- 「云端 MinerU pipeline 对照」提供 LaTeX 公式与文字交叉校验（可能有 `\\pmb`、`\\alpha` 误识、`tg`→`tan` 等错误，必须看原页图裁决）。",
        "- 「云端 MinerU vlm 对照」（若有）为另一路模型结果，可作文字通顺度参照（偶有幻觉补字）。",
        "- 所有坐标均为原页千分比（0–1000）。插图路径写 `figures/xxx.png` 即可在 LaTeX 中引用。",
        "",
    ]
    parts = ["\n".join(header)]
    for pg in range(1, pages_n + 1):
        parts.append(build_page_section(pg, pages_n, loc.get(pg), pipe.get(pg), vlm.get(pg), figs_by_page[pg]))

    (bdir / "work" / "dual_pages.md").write_text("\n".join(parts), encoding="utf-8")
    (bdir / "work" / "figures.json").write_text(json.dumps(figs_by_page, ensure_ascii=False, indent=1), encoding="utf-8")
    return {
        "book": bid,
        "local_pages": len(loc),
        "pipeline_pages": len(pipe),
        "vlm_pages": len(vlm),
        "pages": pages_n,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--books", default="")
    args = ap.parse_args()
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    wanted = set(args.books.split(",")) if args.books else None
    import concurrent.futures as cf
    sel = [b for b in books if not wanted or b["id"] in wanted]
    with cf.ProcessPoolExecutor(max_workers=8) as ex:
        for r in ex.map(prep_book_unified, sel):
            print(r, flush=True)


if __name__ == "__main__":
    main()
