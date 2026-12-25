#!/usr/bin/env python3
"""Plan proofreading/typesetting tasks per book cleanly.

Convention (matches reference retypeset PDF):
- part_00 (role=front): PDF pages 1..body_start-1 (cover, title page, prefaces, 内容提要, etc.)
  Ends with \makezxswtoc and \zxswmainmatter (so next page is Arabic page 1 with body page style).
- part_01..N (role=body): pure body PDF page ranges [start..end], split at section headings or
  indented paragraph starts so cross-part paragraph splits are minimized.
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

RT = Path(__file__).resolve().parents[1]
PY = str(RT / "toolchain" / "venv" / "bin" / "python")

SEC_PAT = re.compile(
    r"^\s*(?:"
    r"第[一二三四五六七八九十百〇零0-9]{1,5}[章节编]"
    r"|[一二三四五六七八九十]{1,3}\s*[、.．]\s*\S"
    r"|\d{1,3}\s*[.．、]\s*[^\d\s]"
    r"|§\s*\d{1,2}|§\s*[一二三四五六七八九十]+"
    r"|\d{1,3}\s+[一-鿿]{2,20}\s*$"
    r")"
)
HEAD_WORD_RE = re.compile(r"^\s*(?:第[一二三四五六七八九十百〇零0-9]{1,6}[章节编篇部]|[一二三四五六七八九十]{1,3}[、.．]|\d{1,3}[.．、]\s*[^\d]|§|引\s*言|附\s*录|结束语)")
BAD_FRONT_TITLE = re.compile(r"^(前\s*言|序\s*言|序|前\s*记|写\s*在\s*前\s*面|目\s*录|内\s*容\s*提\s*要|出\s*版\s*说\s*明|编者的话|译者的话|重排版|丛书)")


def load_items(bid, mode):
    mfile = RT / "ocr" / bid / mode / "merged" / "content_list.json"
    if mfile.exists():
        return json.loads(mfile.read_text(encoding="utf-8"))
    items = []
    croot = RT / "ocr" / bid / mode / "chunks"
    if croot.exists():
        for cdir in sorted(croot.iterdir()):
            jp = cdir / "chunk.json"
            if jp.exists():
                items.extend(json.loads(jp.read_text(encoding="utf-8")))
    items.sort(key=lambda x: (x.get("page_idx", 0), x.get("bbox", [0, 0])[1], x.get("bbox", [0, 0])[0]))
    return items


def chunks_done(bid, pages, mode):
    for s in range(1, pages + 1, 150):
        e = min(s + 149, pages)
        if not (RT / "ocr" / bid / mode / "chunks" / f"{s:03d}-{e:03d}" / "done.ok").exists():
            return False
    return True


def page_stats(blks):
    ts = []
    dot_chars = 0
    for b in blks:
        if b.get("type") in ("text", "list", "ref_text"):
            s = b.get("text") or ""
            if b.get("list_items"):
                s += "".join(b["list_items"])
            dot_chars += s.count("…") + s.count("...") + s.count("⋯")
            ts.append((b.get("bbox", [0, 0, 0, 0]), s))
    total = sum(len(s) for _, s in ts)
    xs = [round(bx[0] / 20) * 20 for bx, s in ts if len(s) > 8 and 40 < bx[0] < 350]
    x_mode = max(set(xs), key=xs.count) if xs else 140
    cand = [(bx, s) for bx, s in ts if 75 < bx[1] < 320 and len(s) > 8]
    first_indent = False
    if cand:
        bx, _ = min(cand, key=lambda z: z[0][1])
        if bx[0] > x_mode + 22:
            first_indent = True
    return {"chars": total, "dots": dot_chars, "first_indent": first_indent}


def find_toc_pages(by_pg, pages_n):
    toc_pages = set()
    for pg in range(1, min(pages_n, 40) + 1):
        blks = by_pg.get(pg, [])
        non_empty = [(b.get("text") or "").strip() for b in blks if b.get("type") == "text" and (b.get("text") or "").strip()]
        if not non_empty:
            continue
        joined = " ".join(non_empty)
        dot_hits = sum(t.count("…") + t.count("...") + t.count("···") + t.count("⋯") for t in non_empty)
        long_prose = sum(1 for t in non_empty if len(t) > 36)
        entry_like = sum(1 for t in non_empty if len(t) < 50 and re.search(r"\d+\s*$", t))
        has_toc_title = "目录" in joined[:15] or "目 录" in joined[:15]
        if long_prose <= 1 and (dot_hits >= 3 or (entry_like >= 4 and len(non_empty) >= 5 and (has_toc_title or entry_like >= int(0.6 * len(non_empty))))):
            toc_pages.add(pg)
        elif has_toc_title and len(non_empty) <= 6 and long_prose == 0:
            toc_pages.add(pg)
    # Include immediately following continuation TOC pages (no title, entry-like)
    if toc_pages:
        mx = max(toc_pages)
        for pg in range(mx + 1, min(pages_n, mx + 8) + 1):
            non_empty = [(b.get("text") or "").strip() for b in by_pg.get(pg, []) if b.get("type") == "text" and (b.get("text") or "").strip()]
            entry_like = sum(1 for t in non_empty if len(t) < 50 and re.search(r"\d+\s*$", t))
            dot_hits = sum(t.count("…") + t.count("...") + t.count("⋯") for t in non_empty)
            long_prose = sum(1 for t in non_empty if len(t) > 36)
            if non_empty and long_prose == 0 and (entry_like >= int(0.5 * len(non_empty)) or dot_hits >= 2):
                toc_pages.add(pg)
            else:
                break
    return toc_pages


def find_headings(blks):
    out = []
    for b in blks:
        if b.get("type") != "text":
            continue
        t = (b.get("text") or "").strip().replace("\n", " ")
        bx = b.get("bbox", [0, 0, 0, 0])
        y = bx[1]
        tl = b.get("text_level")
        x0 = bx[0]
        if not t or len(t) > 42:
            continue
        # heading-like: explicit text_level, or short non-sentence-ending line in upper 40% of page with center-ish x
        if tl or (y < 400 and 130 < x0 < 780 and not t.endswith(("。", "，", ",", ".")) and len(t) < 30 and (SEC_PAT.match(t) or HEAD_WORD_RE.match(t))):
            if not BAD_FRONT_TITLE.match(t):
                out.append((y, t))
    out.sort(key=lambda z: z[0])
    return out


def plan_for_book(b):
    bid = b["id"]
    bdir = RT / "books" / bid
    dual = bdir / "work" / "dual_pages.md"
    if not dual.exists() or not (bdir / "work" / "figures.json").exists():
        subprocess.run([PY, str(RT / "scripts" / "prep_book.py"), bid], check=True, capture_output=True)

    vitems = load_items(bid, "vlm")
    pitems = load_items(bid, "pipeline")
    by_pg = {}
    for it in vitems:
        by_pg.setdefault(it.get("page_idx", 0) + 1, []).append(it)
    for it in pitems:
        pg = it.get("page_idx", 0) + 1
        if pg not in by_pg:
            by_pg[pg] = []
    # fill pages with empty vlm from pipeline
    for pg in list(by_pg.keys()):
        if not by_pg[pg]:
            by_pg[pg] = [x for x in pitems if x.get("page_idx", 0) + 1 == pg]

    pages_n = b["pages"]
    toc_pages = find_toc_pages(by_pg, pages_n)
    last_toc = max(toc_pages) if toc_pages else 2

    # Section heading candidates after last TOC page (within reasonable window)
    section_pages = set()
    body_candidates = []
    for pg in range(3, pages_n + 1):
        if pg in toc_pages:
            continue
        heads = find_headings(by_pg.get(pg, []))
        sec_heads = [t for _, t in heads if SEC_PAT.match(t) and len(t) < 38]
        if sec_heads:
            section_pages.add(pg)
            if pg >= last_toc - 1:
                body_candidates.append(pg)

    # Body start: first page AFTER last TOC page whose printed page number is 1 (or 引言/一、 heading),
    # fallback last_toc + 1. Also handle books with NO TOC (last_toc=0): use pn==1 & pn+1==2 sequence.
    def pn_of(pg):
        blks = by_pg.get(pg, [])
        for b in blks:
            if b.get("type") == "page_number":
                raw = b.get("text", "")
                nums = re.findall(r"\d+", raw)
                if len(nums) == 1 and int(nums[0]) < 400:
                    return int(nums[0])
        for b in blks:
            bb = b.get("bbox", [0, 0, 0, 0])
            t = (b.get("text") or "").strip()
            if bb[1] > 880 and re.fullmatch(r"[·•.\-\s，]*\d{1,3}[·•.\-\s，]*", t):
                v = int(re.findall(r"\d+", t)[0])
                if v < 400:
                    return v
        return None

    body_start = None
    if last_toc > 2 or toc_pages:
        lo = max(1, last_toc + 1)
        for pg in range(lo, min(pages_n, lo + 12) + 1):
            if pn_of(pg) == 1:
                body_start = pg
                break
        # if front preface after TOC is numbered 1..2 and real body restarts at 1 later, prefer later restart if within 25 pages
        for pg in range(lo + 1, min(pages_n - 2, lo + 25) + 1):
            if pn_of(pg) == 1 and pn_of(pg + 1) == 2:
                body_start = pg
                break
        if body_start is None:
            body_start = min(pages_n, lo)
    else:
        # No TOC detected: find first numbered section with pn==1
        for pg in range(3, min(pages_n, 25) + 1):
            if pn_of(pg) == 1 and pn_of(pg + 1) == 2:
                body_start = pg
                break
        if body_start is None:
            for pg in body_candidates:
                body_start = pg
                break
        if body_start is None:
            body_start = 3

    # Clean paragraph-start pages for body chunk snapping
    clean_pages = {body_start}
    section_pages.add(body_start)
    for pg in range(body_start, pages_n + 1):
        st = page_stats(by_pg.get(pg, []))
        if st["first_indent"] and st["chars"] > 80:
            clean_pages.add(pg)

    ranges = []
    if body_start > 1:
        ranges.append({"role": "front", "start": 1, "end": body_start - 1})

    cur = body_start
    while pages_n - cur + 1 > 45:
        target = cur + 32
        cand_sec = [s for s in section_pages if cur + 22 <= s <= min(cur + 45, pages_n - 12)]
        if cand_sec:
            nxt = min(cand_sec, key=lambda s: abs(s - target))
        else:
            cand_clean = [s for s in clean_pages if cur + 20 <= s <= min(cur + 45, pages_n - 10)]
            nxt = min(cand_clean, key=lambda s: abs(s - target)) if cand_clean else min(cur + 32, pages_n - 10)
        ranges.append({"role": "body", "start": cur, "end": nxt - 1})
        cur = nxt
    ranges.append({"role": "body", "start": cur, "end": pages_n})

    # If no front pages at all (body_start == 1), put cover/title into first body task so nothing is lost
    if body_start == 1 and ranges:
        ranges[0]["include_front_too"] = True

    stem = b["filename"][:-4]
    sp = stem.split(" ", 1)
    title_guess = sp[0].split("、", 1)[-1]
    author_guess = sp[1] if len(sp) > 1 else ""
    wmeta = bdir / "work" / "book_meta.json"
    wmeta.write_text(json.dumps({
        "title": title_guess, "author": author_guess, "publisher": "上海教育出版社",
        "pdf_file": b["filename"], "pdf_path": b["pdf"], "body_start_pdf_page": body_start,
        "toc_pdf_pages": sorted(toc_pages),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    tdir = RT / "swarm_tasks"
    tdir.mkdir(exist_ok=True)
    new_part_names = {f"part_{i:02d}" for i in range(len(ranges))}
    for of in list(tdir.glob(f"{bid}_part_*.json")):
        ptag = of.stem[len(bid) + 1:]
        if ptag not in new_part_names:
            of.unlink(missing_ok=True)

    full_txt = dual.read_text(encoding="utf-8")
    chunks = re.split(r"(?=\n\n## PDF页 \d+)", full_txt)
    header = chunks[0]
    page_blocks = {}
    for c in chunks[1:]:
        m_pg = re.match(r"\n\n## PDF页 (\d+)", c)
        if m_pg:
            page_blocks[int(m_pg.group(1))] = c

    plan_path = RT / "task_plan.json"
    existing_plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
    for k in list(existing_plan.keys()):
        if existing_plan[k]["book_id"] == bid:
            del existing_plan[k]

    out_tasks = []
    for idx, r in enumerate(ranges):
        part = f"part_{idx:02d}"
        s, e = r["start"], r["end"]
        cs, ce = max(1, s - 2), min(pages_n, e + 2)
        sel = [page_blocks[p] for p in range(cs, ce + 1) if p in page_blocks]
        ctx_note = (
            f"\n\n> 注意：本对照稿包含少量上下文参考页（PDF页 {cs}-{ce}）。"
            f"**你的正式负责范围仅为 PDF页 {s} 到 PDF页 {e}**（含首尾）。"
            f"上下文页（范围之外的页）只用于核对跨页断句和节标题衔接，**严禁把范围外整页内容写进你的片段**，"
            f"否则与相邻子代理产出重复。若你的最后一页末尾恰好是一个未完的句子且下一页（PDF页 {e+1}）开头只有一两行就结束该句，"
            f"你也不要越界补写下一页内容——主合并器会按原句拼接相邻片段。\n"
        )
        ref_path = bdir / "work" / f"ref_{part}.md"
        ref_path.write_text(header + ctx_note + "".join(sel), encoding="utf-8")

        task = {
            "task_id": f"{bid}_{part}",
            "book_id": bid,
            "filename": b["filename"],
            "part": part,
            "role": r["role"],
            "include_front_too": r.get("include_front_too", False),
            "start_pdf_page": s,
            "end_pdf_page": e,
            "body_start_pdf_page": body_start,
            "prev_context_page": max(1, s - 1),
            "next_context_page": min(pages_n, e + 1),
            "is_last_part": (idx == len(ranges) - 1),
            "out_tex": f"retypeset/books/{bid}/tex/{part}.tex",
            "ref_md": f"retypeset/books/{bid}/work/ref_{part}.md",
            "prev_part": f"part_{idx-1:02d}" if idx > 0 else None,
            "next_part": f"part_{idx+1:02d}" if idx < len(ranges) - 1 else None,
        }
        (tdir / f"{task['task_id']}.json").write_text(json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8")
        existing_plan[task["task_id"]] = task
        out_tasks.append(task)

    plan_path.write_text(json.dumps(existing_plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return bid, body_start, out_tasks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--books", default="")
    args = ap.parse_args()
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    wanted = set(args.books.split(",")) if args.books else None
    for b in books:
        if wanted and b["id"] not in wanted:
            continue
        if not (chunks_done(b["id"], b["pages"], "pipeline") and chunks_done(b["id"], b["pages"], "vlm")):
            print(f"skip {b['id']}: OCR not complete", flush=True)
            continue
        bid, bs, ts = plan_for_book(b)
        print(f"{bid}: body_start={bs}, {len(ts)} tasks -> {[(t['role'], t['start_pdf_page'], t['end_pdf_page']) for t in ts]}", flush=True)


if __name__ == "__main__":
    main()
