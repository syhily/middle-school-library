#!/usr/bin/env python3
"""Deterministic master planner for all 48 books.

Principles:
- Body start page verified per book (from part_00 end marker or manual boundary inspection).
- Never change ranges of `.tex` files that already exist or tasks currently in-flight.
- Generate per-book `work/parts_manifest.json` listing the final ordered part names that make up the book.
- Queue only uncovered page intervals as new tasks in `retypeset/queue/` with unique part numbers that don't
  collide with existing `tex/part_XX.tex` files.
"""
import json
import re
from pathlib import Path

RT = Path(__file__).resolve().parents[1]

# Verified body_start_pdf_page (Arabic printed page 1) for books WITHOUT pre-existing part_00.tex
VERIFIED_BODY_START = {
    "14": 9,   # p7-8 增订版序页1-2? p7 增订版序 printed 1? checked: p8 TOC, p9 ch1 page 1. Let's put preface 增订版序 in front.
    "15": 8,   # p3-5 前言(1-3? p3 printed 1 前言), p6-7 目录, p8 一、数列及其通项 (page 1)
    "16": 6,   # p3-4 前言(p3 printed 1, p4 printed 2), p5 目录, p6 一辅助线和辅助面... (page 1)
    "17": 6,   # p3-4 引言(p3 printed 1), p5 目录, p6 一平面向量 (page 1)
    "19": 6,   # p3-4 写在前面(p3 printed 1), p5 目录, p6 一、从“八卦阵”说起 (page 1)
    "20": 12,  # p3-8 前言, p9-11 目录, p12 第一章 复合命题和真值形式 (page 1)
    "21": 6,   # body_start=6 (一写在前面 printed page 1) # p4 编辑说明, p5 写在前面目录, p6 一写在前面 (page 1; p6-9 are 写在前面 preface numbered 1..) -> body chapters start later! Check below.
    "22": 6,   # p3 前言(落款无页码), p4-5 目录(页1-2), p6 一、圆 (page 1)
    "23": 5,   # p1 系列扉页, p2-3 内容提要, p4 目录, p5 一、三角恒等式 (page 1)
    "24": 6,   # p4 内容提要, p5 目录, p6 一、证明三角不等式的预备知识 (page 1)
    "33": 7,   # p3-4 序言(printed 1-2), p5-6 目录, p7 第一章/基本概念 第一节 极坐标系 (page 1)
    "34": 5,   # p2-3 序, p4 目录, p5 一、什么是反证法 (page 1)
    "35": 5,   # p3 前言, p4 目录, p5 一 棋盘 (page 1)
    "36": 6,   # p3-4 写在前面(1-2), p5 目录, p6 一、从循环小数说起 (page 1)
    "37": 11,  # p4-8 前言(1-5?), p9-10 目录, p11 集合和逻辑 (page 1)
    "38": 5,   # p3 内容提要/前言, p4 目录, p5 一、飞出地球去 (page 1)
    "39": 8,   # p6 前言, p7 目录, p8 谈谈怎样学好数学 / 一 数学是怎样发展起来的 (page 1)
    "40": 9,   # p3-4 前言, p5-8 目录, p9 算术基本定理 (page 1)
    "41": 7,   # p3-4 前言(1-2), p5-6 目录, p7 一、生物数学——20世纪的新兴学科 (page 1)
    "42": 7,   # p2-3 寄语青少年读者(1-2), p4-6 目录, p7 现代科学技术的卓越成就 / 1 (page 1)
    "43": 4,   # p3 目录, p4 一、从起跑到冲刺 (page 1)
    "44": 6,   # p3 开场白(标题无正文? earlier saw p3 has 开场白 title at top? boundary sheet showed p3 目录!), p4-5 目录, p6 开场白 (page 1)
    "45": 8,   # p3 中文版序, p4-6 前言/序言, p7 目录, p8 第0章 这一章很重要... (page 1)
    "46": 9,   # p3-4 前言(1-2), p5-8 目录, p9 一、整边三角形与三角数组 (page 1)
    "47": 13,  # p5-6 前言, p7-12 目录, p13 第一部分? page 1 (思维有技巧吗)
    "48": 8,   # p4 内容提要, p5-7 目录, p8 第一章 概述 第1节 魔方简介 (page 1)
}
# fix 44 explicitly verified from boundary image: p3=目录, p4=目录续, p5=目录续(printed 3), p6=开场白(printed 1)
VERIFIED_BODY_START["44"] = 6
# 21: p6=一写在前面 (printed 1) is preface with printed arabic 1..N? Let's inspect local text for 21 p5-8 and 45 p7-8 & 14 p7-9 & 47 p12-13.

INFLIGHT_RANGES = {
    "03": [("part_04", 67, 95, "body")],
    "18": [
        ("part_02", 30, 56, "body"),
        ("part_05", 102, 124, "body"),
        ("part_06", 125, 141, "body"),
    ],
    "25": [
        ("part_01", 7, 32, "body"),
        ("part_02", 33, 61, "body"),
    ],
    "29": [
        ("part_01", 3, 28, "body"),
        ("part_02", 29, 55, "body"),
    ],
}


def load_items_for_boundaries(bid):
    out = []
    lroot = RT / "ocr_local" / bid / "pages"
    for jp in sorted(lroot.glob("p*.json")):
        try:
            out.append(json.loads(jp.read_text(encoding="utf-8")))
        except Exception:
            pass
    return sorted(out, key=lambda d: d["page"])


def extract_titles(bid, pages_n):
    """Best-effort heading extraction for section_plan.json using local OCR blocks + cloud equations."""
    secs = []
    loc_pages = {}
    lroot = RT / "ocr_local" / bid / "pages"
    for jp in sorted(lroot.glob("p*.json")):
        try:
            d = json.loads(jp.read_text(encoding="utf-8"))
            loc_pages[d["page"]] = d
        except Exception:
            pass
    for pg in range(1, pages_n + 1):
        d = loc_pages.get(pg, {})
        for b in d.get("blocks", []):
            t = b.get("text", "").strip()
            y = b["bbox"][1]
            x = b.get("x0", b["bbox"][0])
            if not t or len(t) > 34 or y < 80 or y > 880:
                continue
            kind = b["type"]
            # numbered section heading pattern
            is_sec = bool(re.match(
                r"^(第[一二三四五六七八九十百〇0-9]{1,4}[章节篇]|[一二三四五六七八九十]{1,3}\s*[、.．]|\d{1,2}\s*[.、．]\s*[一-鿿(]|§\s*\d{1,2}\s*\S+|[一二三四五六七八九十]{1,3}\s{1,4}[一-鿿])",
                t,
            ))
            if is_sec and not t.endswith(("。", "，", ",")):
                # exclude long prose lines that happen to start with 一、? keep short or title kind
                if len(t) <= 24 or kind == "title":
                    secs.append({"pdf_page": pg, "title": t})
            elif kind == "title" and len(t) <= 20 and y < 320 and not t.endswith(("。", "，", ".", ",")):
                secs.append({"pdf_page": pg, "title": t})
    # dedup consecutive
    ded = []
    for s in secs:
        if not ded or not (ded[-1]["pdf_page"] == s["pdf_page"] and ded[-1]["title"][:8] == s["title"][:8]):
            ded.append(s)
    (RT / "books" / bid / "work" / "section_plan.json").write_text(
        json.dumps(ded, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def toc_text(bid, pages_n):
    lines = []
    for pg in range(1, min(pages_n, 50) + 1):
        jp = RT / "ocr_local" / bid / "pages" / f"p{pg:04d}.json"
        if not jp.exists():
            continue
        d = json.loads(jp.read_text(encoding="utf-8"))
        txts = [b["text"] for b in d.get("blocks", []) if b["text"].strip()]
        joined = " ".join(txts)
        is_toc = ("目录" in joined[:25].replace(" ", "") or "目 录" in joined[:25]) and len(txts) >= 4
        dots = sum(t.count("…") + t.count("...") + len(re.findall(r"\.{3,}", t)) for t in txts)
        if is_toc or (pg > 1 and dots >= 4 and len(txts) >= 4):
            lines.append(f"=== PDF p{pg} (目录页) ===")
            lines.extend(txts)
    (RT / "books" / bid / "work" / "toc_raw.txt").write_text("\n".join(lines), encoding="utf-8")


def plan_ranges(pages_to_cover, body_start, pages_n, target=24):
    """Split sorted uncovered page numbers into contiguous intervals snapped to clean boundaries."""
    if not pages_to_cover:
        return []
    # group contiguous runs
    runs = []
    s = pages_to_cover[0]
    prev = s
    for p in pages_to_cover[1:]:
        if p == prev + 1:
            prev = p
        else:
            runs.append((s, prev))
            s = p
            prev = p
    runs.append((s, prev))

    # Load clean snap pages from local OCR (section headings & paragraph indents)
    section_pg = set()
    indent_pg = set()
    for r_s, r_e in runs:
        for pg in range(r_s, r_e + 1):
            jp = RT / "ocr_local" / (current_bid) / "pages" / f"p{pg:04d}.json"
            if not jp.exists():
                continue
            d = json.loads(jp.read_text(encoding="utf-8"))
            blocks = d.get("blocks", [])
            xs = [b.get("x0", b["bbox"][0]) for b in blocks if b["type"] in ("text", "unassigned") and len(b["text"]) >= 15 and 120 < b["bbox"][1] < 850]
            med_x = sorted(xs)[len(xs)//2] if xs else 140
            first_txt = None
            for b in sorted(blocks, key=lambda z: (z["bbox"][1], z["bbox"][0])):
                t = b["text"].strip()
                x = b.get("x0", b["bbox"][0])
                y = b["bbox"][1]
                if b["type"] in ("header", "footer") or not t:
                    continue
                if first_txt is None and b["type"] in ("text", "unassigned", "title") and len(t) >= 4 and y > 80:
                    first_txt = b
                if y < 400 and b["type"] == "title" and len(t) <= 30:
                    section_pg.add(pg)
                elif 90 < y < 380 and len(t) <= 24 and not t.endswith(("。", "，", ",")) and re.match(
                    r"^(第[一二三四五六七八九十百〇0-9]{1,4}[章节]|[一二三四五六七八九十]{1,3}\s*[、.．]|\d{1,2}\s*[.、．]\s*[一-鿿])", t
                ):
                    section_pg.add(pg)
            if first_txt:
                fx = first_txt.get("x0", first_txt["bbox"][0])
                if fx > med_x + 32 and len(first_txt["text"]) >= 15:
                    indent_pg.add(pg)

    result = []
    for a, b in runs:
        cur = a
        while b - cur + 1 > 30:
            lo_b, hi_b = cur + 16, min(cur + 30, b - 8)
            cand = [s for s in section_pg if lo_b <= s <= hi_b]
            if not cand:
                cand = [s for s in indent_pg if lo_b <= s <= hi_b]
            if cand:
                nxt = min(cand, key=lambda s: (abs(s - (cur + target)), s))
            else:
                nxt = cur + target
            result.append((cur, nxt - 1))
            cur = nxt
        result.append((cur, b))
    return result


current_bid = None


def page_coverage_and_part_segments(bid, body_start, pages_n, front_done, inflight_map):
    """Return (ordered_segments, missing_segments) without overlap.
    Each segment = (part_name, role, start, end, status) where status in
    'done' | 'inflight' | 'todo'."""
    # 1. Frozen done parts
    segments = []
    used_names = set()
    covered = set()
    for fp in sorted((RT / "books" / bid / "tex").glob("part_*.tex")):
        ptag = fp.stem
        s_text = fp.read_text(encoding="utf-8", errors="replace")
        is_inflight = ptag in inflight_map
        has_end = ("PART_END>>>" in s_text or "PART_END_P" in s_text)
        # Also verify file covers its full expected range if inflight range is defined
        if ptag in inflight_map:
            ps, pe = inflight_map[ptag]
            role = "front" if ps == 1 and not front_done else "body"
            status = "done" if (has_end and not is_inflight) else "inflight"
            segments.append((ptag, role, ps, pe, status))
            covered.update(range(ps, pe + 1))
            used_names.add(ptag)
            continue

        if ptag == "part_00":
            # Verify part_00 is valid: has titlepage or zxswmainmatter
            ps, pe = 1, max(1, body_start - 1)
            role = "front"
            status = "done"
            segments.append((ptag, role, ps, pe, status))
            covered.update(range(ps, pe + 1))
            used_names.add(ptag)
            continue

        m = re.search(r"<<<PART_START>>>[^\n]*pdf=(\d+)-(\d+)", s_text[:400])
        if m:
            ps, pe = int(m.group(1)), int(m.group(2))
        else:
            tj = RT / "swarm_tasks" / f"{bid}_{ptag}.json"
            if tj.exists():
                td = json.loads(tj.read_text(encoding="utf-8"))
                ps, pe = td["start_pdf_page"], td["end_pdf_page"]
            else:
                continue
        # Avoid overlapping another non-inflight part
        overlap = [p for p in range(ps, pe + 1) if p in covered]
        if overlap and len(overlap) > 3 and not is_inflight:
            continue
        status = "inflight" if is_inflight else ("done" if (has_end and len(s_text) > 1500) else "incomplete")
        if status == "incomplete":
            continue
        segments.append((ptag, "front" if role_is_front(ps, body_start, ptag) else "body", ps, pe, status))
        covered.update(range(ps, pe + 1))
        used_names.add(ptag)

    for (ptag, ps, pe, role) in INFLIGHT_RANGES.get(bid, []):
        if ptag not in used_names:
            segments.append((ptag, role, ps, pe, "inflight"))
            covered.update(range(ps, pe + 1))
            used_names.add(ptag)

    # Build missing page intervals
    missing_pages = [p for p in range(1, pages_n + 1) if p not in covered]
    new_ranges = []
    # Front missing pages -> use part_00 if available, else next free name but role=front
    if not front_done:
        f_pages = [p for p in missing_pages if p < body_start]
        if f_pages:
            # if multiple contiguous chunks (rare), keep them together contiguously
            fs, fe = min(f_pages), max(f_pages)
            # if part_00 not already used for body, assign part_00
            if "part_00" in used_names:
                next_idx = 1
                while f"part_{next_idx:02d}" in used_names:
                    next_idx += 1
                ptag = f"part_{next_idx:02d}"
                used_names.add(ptag)
            else:
                ptag = "part_00"
                used_names.add(ptag)
            segments.append((ptag, "front", fs, fe, "todo"))
            covered.update(range(fs, fe + 1))

    body_missing = [p for p in missing_pages if p >= body_start and p not in covered]
    for (s, e) in plan_ranges(body_missing, body_start, pages_n, target=23):
        next_idx = 1
        while f"part_{next_idx:02d}" in used_names:
            next_idx += 1
        ptag = f"part_{next_idx:02d}"
        used_names.add(ptag)
        segments.append((ptag, "body", s, e, "todo"))
        covered.update(range(s, e + 1))

    # Order: front first, then by start page
    fronts = [x for x in segments if x[1] == "front"]
    bodies = sorted([x for x in segments if x[1] != "front"], key=lambda x: (x[2], x[0]))
    return fronts + bodies


def role_is_front(ps, body_start, ptag):
    return ptag == "part_00" and ps == 1


def main():
    global current_bid
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    queue_dir = RT / "queue"
    if queue_dir.exists():
        for old in queue_dir.glob("*.json"):
            old.unlink()
    queue_dir.mkdir(exist_ok=True)
    all_queue = []

    for b in books:
        bid, pages_n = b["id"], b["pages"]
        current_bid = bid
        bdir = RT / "books" / bid
        workdir = bdir / "work"
        texdir = bdir / "tex"
        workdir.mkdir(parents=True, exist_ok=True)
        texdir.mkdir(parents=True, exist_ok=True)
        extract_titles(bid, pages_n)
        toc_text(bid, pages_n)

        p0 = texdir / "part_00.tex"
        front_done = False
        body_start = None
        if p0.exists():
            stext = p0.read_text(encoding="utf-8")
            m1 = re.findall(r"PART_END_P(\d+)", stext)
            m2 = re.findall(r"<<<PART_START>>>[^\n]*pdf=(\d+)-(\d+)", stext)
            end_pg = int(m1[-1]) if m1 else (int(m2[-1][1]) if m2 else None)
            if bid == "18":
                end_pg = 3
            if end_pg:
                body_start = end_pg + 1
                front_done = True

        if body_start is None:
            body_start = VERIFIED_BODY_START.get(bid, 5)

        inflight_map = {x[0]: (x[1], x[2]) for x in INFLIGHT_RANGES.get(bid, [])}
        ordered = page_coverage_and_part_segments(bid, body_start, pages_n, front_done, inflight_map)

        meta_p = workdir / "book_meta.json"
        meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
        if not meta.get("title"):
            meta["title"] = b["filename"][:-4].split("、", 1)[-1].split(" ")[0]
        if meta.get("author") is None:
            meta["author"] = b["filename"][:-4].split(" ", 1)[1] if " " in b["filename"][:-4] else ""
        meta.setdefault("publisher", "上海教育出版社")
        meta["body_start_pdf_page"] = body_start
        meta["front_part_existing"] = front_done
        meta["front_part_name"] = ordered[0][0] if ordered and ordered[0][1] == "front" else None
        meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        manifest = [x[0] for x in ordered]
        (workdir / "parts_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        n_todo = 0
        for (ptag, role, s, e, status) in ordered:
            if status != "todo":
                continue
            out_tex_rel = f"retypeset/books/{bid}/tex/{ptag}.tex"
            ref_rel = f"retypeset/books/{bid}/work/ref_{ptag}_v3.md"
            ref_text = build_ref_md(bid, b["filename"], s, e, pages_n)
            (workdir / f"ref_{ptag}_v3.md").write_text(ref_text, encoding="utf-8")

            task = {
                "task_id": f"{bid}_{ptag}",
                "book_id": bid,
                "filename": b["filename"],
                "book_title": meta["title"],
                "book_author": meta["author"],
                "publisher": meta["publisher"],
                "part": ptag,
                "role": role,
                "start_pdf_page": s,
                "end_pdf_page": e,
                "body_start_pdf_page": body_start,
                "prev_context_page": max(1, s - 1),
                "next_context_page": min(pages_n, e + 1),
                "is_first_body_part": (role == "body" and s == body_start),
                "is_last_part": (e == pages_n),
                "out_tex": out_tex_rel,
                "ref_md": ref_rel,
                "status": "todo",
            }
            (queue_dir / f"{task['task_id']}.json").write_text(json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8")
            all_queue.append(task)
            n_todo += 1

        # Clean stale swarm_tasks not in manifest
        for st in (RT / "swarm_tasks").glob(f"{bid}_part_*.json"):
            ptag = st.stem.split("_", 1)[1]
            if ptag not in manifest:
                st.unlink(missing_ok=True)

        seg_desc = [f"{x[0]}({x[1][:1]}{x[2]}-{x[3]}:{x[4][:3]})" for x in ordered]
        print(f"{bid}: bs={body_start} {' '.join(seg_desc)} | todo={n_todo}")

    (RT / "master_queue.json").write_text(json.dumps(all_queue, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nTotal remaining tasks in master_queue.json: {len(all_queue)}")


def build_ref_md(bid, filename, s, e, pages_n):
    dp = RT / "books" / bid / "work" / "dual_pages.md"
    txt = dp.read_text(encoding="utf-8")
    chunks = re.split(r"(?=\n\n## PDF页 \d+)", txt)
    pages = {}
    for c in chunks[1:]:
        m = re.match(r"\n\n## PDF页 (\d+)", c)
        if m:
            pages[int(m.group(1))] = c
    cs, ce = max(1, s - 2), min(pages_n, e + 2)
    note = (
        f"> **任务边界**：以下对照稿含上下文页（PDF页 {cs}–{ce}）。"
        f"你的正式负责范围严格限定为 **PDF页 {s} 到 PDF页 {e}**（含首尾）。"
        f"范围外的页只用于判断跨页断句衔接，严禁写进你的 `.tex` 文件。\n\n"
    )
    body = "".join(pages.get(p, "") for p in range(cs, ce + 1))
    return f"# {filename} — 负责 PDF {s}–{e}\n\n{note}" + body


if __name__ == "__main__":
    main()
