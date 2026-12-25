#!/usr/bin/env python3
"""Plan retypesetting tasks for books once OCR is ready (local or cloud).

- Reuses existing verified `tex/part_00.tex` (detects `% PART_END_P<num>` to get body start).
- Splits body into ~22–26 page chunks snapped to section headings / paragraph starts.
- Extracts shared section title candidates and TOC OCR into work/section_plan.json and
  work/toc_raw.txt so all subagents of a book use consistent titles.
- Writes swarm_tasks/<NN>_part_XX.json and work/ref_<part>.md.
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

RT = Path(__file__).resolve().parents[1]

SEC_PAT = re.compile(
    r"^\s*(?:"
    r"第[一二三四五六七八九十百〇零0-9]{1,5}[章节编]\s*\S*"
    r"|[一二三四五六七八九十]{1,3}\s*[、.．]\s*\S+"
    r"|\d{1,3}\s*[.．、]\s*[^\d\s]\S*"
    r"|§\s*\d{1,2}\s*\S*"
    r"|引\s*言|前\s*言|序\s*言|附\s*录\s*\S*|结束语|后\s*记|练习题\s*\S*|习题\s*\S*|参考答案|习题解答\S*|练习题解法\S*"
    r")"
)


def load_pages_md(bid):
    p = RT / "books" / bid / "work" / "dual_pages.md"
    txt = p.read_text(encoding="utf-8")
    chunks = re.split(r"(?=\n\n## PDF页 \d+)", txt)
    header = chunks[0]
    pages = {}
    for c in chunks[1:]:
        m = re.match(r"\n\n## PDF页 (\d+)", c)
        if m:
            pages[int(m.group(1))] = c
    return header, pages


def extract_local_items_for_planning(bid, pages_n, cloud_pipe):
    """Return per-page list of (y0, x0, x1, kind, text) suitable for layout heuristics."""
    by_pg = {}
    lroot = RT / "ocr_local" / bid / "pages"
    if lroot.exists():
        for jp in lroot.glob("p*.json"):
            try:
                d = json.loads(jp.read_text(encoding="utf-8"))
            except Exception:
                continue
            pg = d.get("page", 0)
            if not (1 <= pg <= pages_n):
                continue
            rows = []
            for b in d.get("blocks", []):
                bb = b["bbox"]
                rows.append((bb[1], b.get("x0", bb[0]), bb[2], b["type"], b["text"].strip()))
            by_pg[pg] = rows
    for pg in range(1, pages_n + 1):
        if pg not in by_pg or not by_pg[pg]:
            rows = []
            for it in cloud_pipe.get(pg, []):
                bb = it.get("bbox", [0, 0, 0, 0])
                t = it.get("type", "text")
                kind = {"text": "text", "equation": "equation", "image": "figure", "table": "table",
                        "page_number": "footer", "header": "header", "footer": "footer"}.get(t, t)
                txt = (it.get("text") or "").strip()
                if it.get("list_items") and not txt:
                    txt = " ".join(it["list_items"])
                rows.append((bb[1], bb[0], bb[2], kind, txt))
            by_pg[pg] = sorted(rows, key=lambda r: (r[0], r[1]))
    return by_pg


def load_cloud_items(bid, mode):
    out = {}
    croot = RT / "ocr" / bid / mode / "chunks"
    if croot.exists():
        for cdir in sorted(croot.iterdir(), key=lambda d: -d.stat().st_mtime):
            jp = cdir / "chunk.json"
            if jp.exists():
                try:
                    for it in json.loads(jp.read_text(encoding="utf-8")):
                        out.setdefault(it.get("page_idx", 0) + 1, []).append(it)
                except Exception:
                    pass
    return out


def pn_of(rows):
    # explicit footer / page_number
    for y, x0, x1, kind, t in rows:
        if kind in ("footer", "page_number") and y > 880:
            nums = re.findall(r"\d{1,3}", t)
            if len(nums) == 1:
                v = int(nums[0])
                if v < 400:
                    return v
    for y, x0, x1, kind, t in rows:
        if y > 890 and re.fullmatch(r"[·•.\-—\s，,]*\d{1,3}[·•.\-—\s，,]*", t):
            v = int(re.findall(r"\d+", t)[0])
            if v < 400:
                return v
    return None


def find_toc_pages(by_pg, pages_n):
    toc = set()
    for pg in range(1, min(pages_n, 45) + 1):
        rows = by_pg.get(pg, [])
        texts = [r[4] for r in rows if r[3] not in ("footer", "page_number", "header") and r[4]]
        if not texts:
            continue
        joined = " ".join(texts)
        dots = sum(t.count("…") + t.count("...") + t.count("···") + t.count("⋯") + len(re.findall(r"\.{3,}", t)) for t in texts)
        long_prose = sum(1 for t in texts if len(t) > 34)
        entry_like = sum(1 for t in texts if len(t) < 55 and re.search(r"\d+\s*$", t))
        has_title = ("目录" in joined[:18].replace(" ", "")) or ("目" in joined[:6] and "录" in joined[:8])
        if long_prose <= 1 and (dots >= 3 or (entry_like >= 4 and len(texts) >= 5 and (has_title or entry_like >= int(0.5 * len(texts))))):
            toc.add(pg)
        elif has_title and long_prose == 0 and len(texts) <= 8:
            toc.add(pg)
    if toc:
        mx = max(toc)
        for pg in range(mx + 1, min(pages_n, mx + 8) + 1):
            texts = [r[4] for r in by_pg.get(pg, []) if r[3] not in ("footer", "page_number", "header") and r[4]]
            entry_like = sum(1 for t in texts if len(t) < 55 and re.search(r"\d+\s*$", t))
            dots = sum(t.count("…") + len(re.findall(r"\.{3,}", t)) for t in texts)
            long_prose = sum(1 for t in texts if len(t) > 34)
            if texts and long_prose == 0 and (entry_like >= int(0.45 * len(texts)) or dots >= 2):
                toc.add(pg)
            else:
                break
    return toc


def heading_candidates_on_page(rows):
    out = []
    for y, x0, x1, kind, t in rows:
        t = t.strip().replace("\n", " ")
        if not t or len(t) > 38 or kind in ("footer", "page_number", "header", "equation", "figure", "table"):
            continue
        center = (x0 + x1) / 2
        short = len(t) <= 26
        centered = 380 < center < 620
        non_sentence = not t.endswith(("。", "，", ",", "."))
        if SEC_PAT.match(t) and non_sentence and (centered or y < 300 or kind == "title"):
            out.append(t)
        elif kind == "title" and short and non_sentence and y > 90:
            out.append(t)
    return out


def find_body_start(bid, pages_n, by_pg):
    # 1. Existing part_00.tex with PART_END_P marker
    p0 = RT / "books" / bid / "tex" / "part_00.tex"
    if p0.exists():
        s = p0.read_text(encoding="utf-8")
        m = re.findall(r"PART_END_P(\d+)", s)
        if m:
            end_pg = int(m[-1])
            meta_p = RT / "books" / bid / "work" / "book_meta.json"
            meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
            # Guard: body_start should be right after part_00 end; update meta
            meta["body_start_pdf_page"] = min(pages_n, end_pg + 1)
            meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            return meta["body_start_pdf_page"], True

    toc_pages = find_toc_pages(by_pg, pages_n)
    last_toc = max(toc_pages) if toc_pages else 0
    # Find page numbered 1 with page+1 == 2 after last_toc
    body_start = None
    lo = max(2, last_toc + 1)
    for pg in range(lo, min(pages_n - 1, lo + 22) + 1):
        if pn_of(by_pg.get(pg, [])) == 1 and pn_of(by_pg.get(pg + 1, [])) == 2:
            # prefer one that has a section heading or is right after TOC
            heads = heading_candidates_on_page(by_pg.get(pg, []))
            if pg <= last_toc + 4 or heads:
                body_start = pg
                break
    if body_start is None:
        for pg in range(lo, min(pages_n - 1, lo + 25) + 1):
            if pn_of(by_pg.get(pg, [])) == 1 and heading_candidates_on_page(by_pg.get(pg, [])):
                body_start = pg
                break
    if body_start is None:
        # fallback: first page after last_toc with numbered section heading and pn==1
        for pg in range(max(2, last_toc + 1), min(pages_n, 30) + 1):
            hs = heading_candidates_on_page(by_pg.get(pg, []))
            if hs and (SEC_PAT.match(hs[0])) and pn_of(by_pg.get(pg, [])) in (1, None):
                body_start = pg
                break
    if body_start is None:
        body_start = min(pages_n, max(3, last_toc + 1))

    # Extend part_00 responsibility up to body_start - 1, unless last_toc is far and there are prefaces.
    return body_start, False


def clean_para_start(rows):
    texts = [r for r in rows if r[3] in ("text", "unassigned") and len(r[4]) >= 6 and 95 < r[0] < 350]
    if not texts:
        return False
    first = min(texts, key=lambda r: r[0])
    # indent estimate: compare against page median left of text lines
    all_x = [r[1] for r in rows if r[3] in ("text", "unassigned") and len(r[4]) >= 15 and 120 < r[0] < 850]
    if not all_x:
        return False
    med_x = sorted(all_x)[len(all_x) // 2]
    return first[1] > med_x + 30


def plan_book(book, target_len=24, force=False):
    bid, pages_n = book["id"], book["pages"]
    # Ensure unified dual_pages.md exists (build if missing or stale wrt OCR)
    workdir = RT / "books" / bid / "work"
    workdir.mkdir(parents=True, exist_ok=True)
    dp = workdir / "dual_pages.md"
    import subprocess
    if force or not dp.exists():
        subprocess.run([
            str(RT / "toolchain" / "venv" / "bin" / "python"),
            str(RT / "scripts" / "prep_unified.py"),
            "--books", bid,
        ], check=True, capture_output=True)

    cloud_pipe = load_cloud_items(bid, "pipeline")
    by_pg = extract_local_items_for_planning(bid, pages_n, cloud_pipe)
    toc_pages = find_toc_pages(by_pg, pages_n)

    # Save raw TOC OCR for reference
    toc_txt_lines = []
    for pg in sorted(toc_pages):
        toc_txt_lines.append(f"=== 目录候选页 PDF p{pg} ===")
        for y, x0, x1, kind, t in by_pg.get(pg, []):
            if t:
                toc_txt_lines.append(f"y={round(y)} {t}")
    (workdir / "toc_raw.txt").write_text("\n".join(toc_txt_lines), encoding="utf-8")

    body_start, front_exists = find_body_start(bid, pages_n, by_pg)

    # Section headings across whole body for shared reference & snap points
    section_pages = {body_start}
    sec_titles = {}
    for pg in range(body_start, pages_n + 1):
        hs = heading_candidates_on_page(by_pg.get(pg, []))
        for h in hs:
            if SEC_PAT.match(h) and len(h) <= 32:
                section_pages.add(pg)
                sec_titles.setdefault(pg, []).append(h)

    clean_pages = {body_start}
    for pg in range(body_start, pages_n + 1):
        if clean_para_start(by_pg.get(pg, [])):
            clean_pages.add(pg)

    ranges = []
    if body_start > 1:
        ranges.append({"role": "front", "start": 1, "end": body_start - 1})

    cur = body_start
    while pages_n - cur + 1 > 32:
        target = cur + target_len
        lo_b, hi_b = cur + 17, min(cur + 30, pages_n - 8)
        cand_sec = sorted(s for s in section_pages if lo_b <= s <= hi_b)
        if cand_sec:
            nxt = min(cand_sec, key=lambda s: (abs(s - target), s))
        else:
            cand_clean = sorted(s for s in clean_pages if lo_b <= s <= hi_b)
            nxt = min(cand_clean, key=lambda s: (abs(s - target), s)) if cand_clean else target
        ranges.append({"role": "body", "start": cur, "end": nxt - 1})
        cur = nxt
    if cur <= pages_n:
        ranges.append({"role": "body", "start": cur, "end": pages_n})

    # If part_00 already exists, mark front task as skip (done_existing), do not create swarm task for it
    meta_p = workdir / "book_meta.json"
    old_meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    stem = book["filename"][:-4]
    sp = stem.split(" ", 1)
    title = old_meta.get("title") or sp[0].split("、", 1)[-1]
    author = old_meta.get("author") if old_meta.get("author") is not None else (sp[1] if len(sp) > 1 else "")
    publisher = old_meta.get("publisher", "上海教育出版社")
    meta = {
        "title": title,
        "author": author,
        "publisher": publisher,
        "pdf_file": book["filename"],
        "pdf_path": book["pdf"],
        "body_start_pdf_page": body_start,
        "toc_pdf_pages": sorted(toc_pages),
        "pages": pages_n,
        "front_part_existing": front_exists,
    }
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    sec_plan = []
    for pg in range(body_start, pages_n + 1):
        for h in sec_titles.get(pg, []):
            sec_plan.append({"pdf_page": pg, "printed_page": pn_of(by_pg.get(pg, [])), "title": h})
    (workdir / "section_plan.json").write_text(json.dumps(sec_plan, ensure_ascii=False, indent=2), encoding="utf-8")

    # Assign part numbers so part_00 is always front (pages 1..body_start-1)
    # Even if front exists, part numbering: part_00 = front (or dummy), body starts at part_01 for consistency with existing files.
    out_tasks = []
    plan_path = RT / "task_plan_v2.json"
    existing_plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    for k in list(existing_plan.keys()):
        if existing_plan[k].get("book_id") == bid:
            del existing_plan[k]

    # clean stale swarm task jsons for this book
    tdir = RT / "swarm_tasks"
    tdir.mkdir(exist_ok=True)
    new_ids = set()

    for idx, r in enumerate(ranges):
        part = f"part_{idx:02d}"
        s, e = r["start"], r["end"]
        task_id = f"{bid}_{part}"
        out_tex_rel = f"retypeset/books/{bid}/tex/{part}.tex"
        out_tex = RT / "books" / bid / "tex" / f"{part}.tex"

        if r["role"] == "front" and front_exists:
            # Existing part_00 is reused; do not enqueue front task.
            continue

        cs, ce = max(1, s - 2), min(pages_n, e + 2)
        _, pages_md = load_pages_md(bid)
        sel = [pages_md[p] for p in range(cs, ce + 1) if p in pages_md]
        ctx_note = (
            f"\n\n> **任务边界**：本参考稿包含上下文参考页（PDF页 {cs}–{ce}）。"
            f"你的正式负责范围严格限定为 **PDF页 {s} 到 PDF页 {e}**（含首尾，共 {e-s+1} 页）。"
            f"范围之外的页只用于核对跨页断句，严禁把范围外整页内容写进你的 `.tex`，否则与相邻子代理重复。"
        )
        ref_path = workdir / f"ref_{part}.md"
        ref_path.write_text(ctx_note + "".join(sel), encoding="utf-8")

        task = {
            "task_id": task_id,
            "book_id": bid,
            "filename": book["filename"],
            "book_title": title,
            "book_author": author,
            "publisher": publisher,
            "part": part,
            "role": r["role"],
            "start_pdf_page": s,
            "end_pdf_page": e,
            "body_start_pdf_page": body_start,
            "prev_context_page": max(1, s - 1),
            "next_context_page": min(pages_n, e + 1),
            "is_first_body_part": (r["role"] == "body" and s == body_start),
            "is_last_part": (r["end"] == pages_n),
            "out_tex": out_tex_rel,
            "ref_md": f"retypeset/books/{bid}/work/ref_{part}.md",
            "prev_part": f"part_{idx-1:02d}" if idx > 0 else None,
            "next_part": f"part_{idx+1:02d}" if idx < len(ranges) - 1 else None,
        }
        (tdir / f"{task_id}.json").write_text(json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8")
        existing_plan[task_id] = task
        new_ids.add(task_id)
        out_tasks.append(task)

    for of in tdir.glob(f"{bid}_part_*.json"):
        if of.stem not in new_ids:
            of.unlink(missing_ok=True)

    plan_path.write_text(json.dumps(existing_plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return bid, body_start, front_exists, [(t["part"], t["role"], t["start_pdf_page"], t["end_pdf_page"]) for t in out_tasks]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--books", default="")
    ap.add_argument("--target-len", type=int, default=24)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    wanted = set(args.books.split(",")) if args.books else None
    for b in books:
        if wanted and b["id"] not in wanted:
            continue
        bid, bs, fe, ranges = plan_book(b, target_len=args.target_len, force=args.force)
        print(f"{bid}: body_start={bs} front_existing={fe} tasks={len(ranges)} -> {ranges}", flush=True)


if __name__ == "__main__":
    main()
