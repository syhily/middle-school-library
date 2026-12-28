#!/usr/bin/env python3
"""Split books/<id>/tex/part_XX.tex into 00_front.tex and one file per chapter.

    00_front.tex      cover, title page, imprint, prefaces, table of contents, \\zxswmainmatter
    01_chapter.tex    the first chapter, 02_chapter.tex the second, ...

A chapter starts at every heading of the book's coarsest level (\\zxswchapter,
or \\zxswsec in books without chapters), so the files follow the table of
contents.  The build concatenates the files in name order, so the repairs the
old merge step applied to the OCR chunks (heading-level harmonisation, joining
sentences cut at chunk boundaries, moving headings that dangled at a chunk
end) are baked into the new files here, once.  This is a one-time migration:
the old merge logic lives in this script, build_book.py no longer needs it.

Also rewrites the indexes that referred to the old parts: book.json (drops
"parts"), books.json ("parts" count -> "chapters") and source_map.json
("parts_source_pages" -> "files_source_pages", derived from the verified
toc_map.json: the page of the scan each file starts on).

Usage:
  python3 scripts/tools/split_chapters.py            # every book
  python3 scripts/tools/split_chapters.py 01 02      # some books
  python3 scripts/tools/split_chapters.py --check    # only verify an existing split
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "build"))
import build_book  # noqa: E402  (sanitize_part, enforce_page_breaks, find_top_headings)

FILE_RE = re.compile(r"^(\d{2,3})_(front|chapter)\.tex$")
JOIN_COMMENT = re.compile(r"% \[cross-part (?:continuous|inline formula join)\]\n")


# ------------------------------------------------------------------ legacy merge
# Copy of the merge step the old build applied to the OCR chunks (build_book.py
# before the chapter files existed).  Kept here so the migration can be re-run.

def strip_part_markers(body):
    out = []
    for l in body.splitlines():
        st = l.strip()
        if st.startswith("% <<<PART_START>>>") or st.startswith("% <<<PART_END>>>"):
            continue
        if "<<<PART_END>>>" in l or "<<<PART_START>>>" in l:
            l = re.sub(r"\s*%\s*<<<PART_(?:END|START)>>>(?:\s*book=[^\n]*)?", "", l)
        if st.startswith("% PART_START_P") or st.startswith("% PART_END_P"):
            continue
        out.append(l)
    return "\n".join(out).strip()


def legacy_merge(parts_data):
    full = "\n".join(b for _, b, _ in parts_data)
    cn_secs = len(re.findall(r"\\zxswsec\{\s*(?:[一二三四五六七八九十]{1,3}[、\s]|第[一二三四五六七八九十0-9]+[章节编])", full))
    if cn_secs >= 3:
        sub_num = len(re.findall(r"\\zxswsub\{\s*\d+\s*[.．]", full))
        sec_num = len(re.findall(r"\\zxswsec\{\s*\d+\s*[.．]", full))
        if sub_num > sec_num:
            for i, (name, b, w) in enumerate(parts_data):
                b2 = re.sub(r"\\zxswsec\{(\s*\d+\s*[.．][^}]*)\}", r"\\zxswsub{\1}", b)
                if b2 != b:
                    parts_data[i] = (name, b2, w)
    anchor_body = None
    for name, b, _w in parts_data:
        if name != "part_00" and len(b) > 500:
            anchor_body = b
            break
    if anchor_body is not None:
        ch_in_anchor = bool(re.search(r"\\zxswchapter\{[ \u3000]*第[一二三四五六七八九十0-9]+章", anchor_body))
        sec_ch_in_anchor = bool(re.search(r"\\zxswsec\{[ \u3000]*第[一二三四五六七八九十0-9]+章", anchor_body))
        if ch_in_anchor and not sec_ch_in_anchor:
            for i, (name, b, w) in enumerate(parts_data):
                parts_data[i] = (name, re.sub(r"\\zxswsec\{(\s*第[一二三四五六七八九十0-9]+章[^}]*)\}", r"\\zxswchapter{\1}", b), w)
        cn_main_secs = len(re.findall(r"\\zxswsec\{\s*[一二三四五六七八九十]{1,3}[、\s]", "\n".join(bb for _, bb, _ in parts_data)))
        anchor_cn_ch = bool(re.search(r"\\zxswchapter\{\s*[一二三四五六七八九十]{1,3}[、\s]", anchor_body))
        anchor_cn_sec = bool(re.search(r"\\zxswsec\{\s*[一二三四五六七八九十]{1,3}[、\s]", anchor_body))
        if anchor_cn_ch and not anchor_cn_sec:
            for i, (name, b, w) in enumerate(parts_data):
                parts_data[i] = (name, re.sub(r"\\zxswsec\{(\s*[一二三四五六七八九十]{1,3}[、\s][^}]*)\}", r"\\zxswchapter{\1}", b), w)
        elif cn_main_secs >= 2 or anchor_cn_sec:
            for i, (name, b, w) in enumerate(parts_data):
                parts_data[i] = (name, re.sub(r"\\zxswchapter\{(\s*[一二三四五六七八九十]{1,3}[、\s][^}]*)\}", r"\\zxswsec{\1}", b), w)
        anchor_sub_n = len(re.findall(r"\\zxswsub\{\s*\d+\s*[.．]\s*\S", anchor_body))
        anchor_sec_n = len(re.findall(r"\\zxswsec\{\s*\d+\s*[.．]\s*\S", anchor_body))
        if anchor_sub_n > 0 and anchor_sub_n > anchor_sec_n:
            for i, (name, b, w) in enumerate(parts_data):
                parts_data[i] = (name, re.sub(r"\\zxswsec\{(\s*\d+\s*[.．][^}]*)\}", r"\\zxswsub{\1}", b), w)
        elif anchor_sec_n >= 2 and anchor_sec_n > anchor_sub_n:
            for i, (name, b, w) in enumerate(parts_data):
                parts_data[i] = (name, re.sub(r"\\zxswsub\{(\s*\d+\s*[.．][^}]*)\}", r"\\zxswsec{\1}", b), w)
    sub_ex = sum(len(re.findall(r"\\zxswsub\{[ \u3000]*练[ \u3000]*习", b)) for _, b, _ in parts_data)
    sec_ex = sum(len(re.findall(r"\\zxswsec\{[ \u3000]*练[ \u3000]*习(?![^}]*答案)", b)) for _, b, _ in parts_data)
    if sub_ex > 0 and sub_ex >= sec_ex:
        pat = re.compile(r"\\zxswsec\{([ \u3000]*练[ \u3000]*习[ \u3000]*[一二三四五六七八九十百0-9]+)\}")
        for i, (name, b, w) in enumerate(parts_data):
            parts_data[i] = (name, pat.sub(r"\\zxswsub{\1}", b), w)
    elif sec_ex > sub_ex and sub_ex > 0:
        pat = re.compile(r"\\zxswsub\{([ \u3000]*练[ \u3000]*习[ \u3000]*[一二三四五六七八九十百0-9]+)\}")
        for i, (name, b, w) in enumerate(parts_data):
            parts_data[i] = (name, pat.sub(r"\\zxswsec{\1}", b), w)
    for i in range(len(parts_data) - 1):
        name, body, w = parts_data[i]
        nname, nbody, nw = parts_data[i + 1]
        tail_match = re.search(r"(\n[ \t]*\\(?:zxswsec|zxswsub|zxswchapter)\{[^\n]+\}[ \t]*)$", "\n" + body)
        if tail_match:
            heading_line = tail_match.group(1).strip()
            parts_data[i] = (name, body[:tail_match.start()].rstrip(), w)
            parts_data[i + 1] = (nname, heading_line + "\n" + nbody.lstrip(), nw)
    merged = []
    for i, (name, body, warns) in enumerate(parts_data):
        body = strip_part_markers(body)
        parts_data[i] = (name, body, warns)
        prev_body = parts_data[i - 1][1] if i > 0 else ""
        header = f"% ================= {name} =================\n"
        if i == 0:
            merged.append(header + body + "\n\n")
            continue
        tprev = prev_body.rstrip()
        cur_stripped = body.lstrip()
        starts_with_heading = bool(re.match(r"^\\(zxswsec|zxswfrontsec|zxswchapter|zxswsub|footnote)\b", cur_stripped))
        starts_with_fig_or_env = bool(re.match(r"^\\(zxswfig|zxswfigpair|zxswfigtriple|begin\{(align|equation|gather|itemize|enumerate|longtable|tabular|center|titlepage|footnotesize))", cur_stripped))
        prev_ends_env = bool(re.search(r"\\end\{[A-Za-z*]+\}\s*$", tprev)) or (
            bool(re.search(r"\\zxsw(fig|figpair|figtriple)\{", tprev[-120:])) and not tprev.endswith(("。", "！", "？", ".")))
        last_char = tprev[-1] if tprev else ""
        mid_sentence = (last_char in ("，", "、", "；", "—", "（", "-", "=", "+", "〈", "「", "“") or ("\u4e00" <= last_char <= "\u9fff")) \
            and (last_char not in "。") and not prev_ends_env
        cur_starts_punct = cur_stripped[:1] in ("。", "，", "、", "！", "？", "）", "”")
        m_disp = re.match(r"^\\\[(.*?)\\\]\s*$", cur_stripped, re.S)
        can_inline_disp = bool(m_disp) and not starts_with_heading and (last_char in ("，", "、", "；", "—", "（") or last_char == "$" or (len(tprev) > 0 and "\u4e00" <= last_char <= "\u9fff"))
        if can_inline_disp and len(m_disp.group(1)) < 160 and "\\begin" not in m_disp.group(1) and (mid_sentence or last_char not in ("。", "！")):
            if merged:
                merged[-1] = merged[-1].rstrip() + "% [cross-part inline formula join]\n" + "$" + m_disp.group(1).strip() + "$" + "\n\n"
                continue
        if (mid_sentence or cur_starts_punct) and not starts_with_heading and not starts_with_fig_or_env:
            if merged:
                merged[-1] = merged[-1].rstrip() + "% [cross-part continuous]\n" + cur_stripped + "\n\n"
                continue
        merged.append(header + cur_stripped + "\n\n")
    return "\n".join(merged)


# ------------------------------------------------------------------ split

def merged_text_legacy(book):
    """The merged body the old build produced, before page breaks: [(name, body, warns)]."""
    meta = json.loads((book / "book.json").read_text(encoding="utf-8"))
    tdir = book / "tex"
    parts = meta.get("parts")
    if not parts or not all((tdir / f"{p}.tex").exists() for p in parts):  # already split
        return None
    parts_data, defined_names, seen = [], set(), False
    for i, name in enumerate(parts):
        body, warns = build_book.sanitize_part((tdir / f"{name}.tex").read_text(encoding="utf-8"), name, i == 0, i == len(parts) - 1, defined_names)
        if "\\zxswmainmatter" in body:
            if seen:
                body = body.replace("\\zxswmainmatter", "")
            else:
                seen = True
        parts_data.append((name, body, warns))
    if not seen:
        for i, (name, body, warns) in enumerate(parts_data):
            if i != 0 or not re.search(r"\\zxswfrontsec", body[:500]):
                parts_data[i] = (name, "\\zxswmainmatter\n\n" + body, warns)
                break
    return parts_data


def split_body(text):
    """Split the merged body into front matter and chapters: [(suffix, body, notes)].
    The front file holds everything before the first top-level heading (cover,
    title page, prefaces, TOC, \\zxswmainmatter and the control lines after it);
    every top-level heading then opens a chapter file, preceded by any page-break
    command or comment line that sits right above it."""
    text = re.sub(r"^% =+ \S+ =+\n", "", text, flags=re.M)        # part headers of the old merge
    text = JOIN_COMMENT.sub("", text)                              # the chunks are joined for good now
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    headings = build_book.find_top_headings(text)
    mainmatter = text.find("\\zxswmainmatter")
    mainmatter = text.find("\n", mainmatter) + 1 if mainmatter >= 0 else 0
    kinds = {h[2] for h in headings if h[0] >= mainmatter and h[2] != "zxswfrontsec"}
    top = "zxswchapter" if "zxswchapter" in kinds else "zxswsec"
    cuts, notes = [], []
    for start_, _end, kind, _title in headings:
        if start_ < mainmatter or kind not in (top, "zxswfrontsec"):
            continue
        line_start = text.rfind("\n", 0, start_) + 1
        cut = line_start
        while cut > 0:
            prev = text.rfind("\n", 0, cut - 1) + 1
            prev_line = text[prev:cut].strip()
            if not (re.fullmatch(r"\\(clearpage|newpage|zxswsecbreak)", prev_line) or prev_line.startswith("%")):
                break
            cut = prev
        cuts.append(cut)
    if not cuts:
        raise SystemExit("no chapter headings found")
    # body text between \zxswmainmatter and the first heading opens the first chapter file
    for m in re.finditer(r"^[^\\%\n][^\n]*$", text[mainmatter:cuts[0]], re.M):
        if m.group(0).strip():
            para = text.rfind("\n\n", 0, mainmatter + m.start()) + 2
            cuts.insert(0, para)
            notes.append("text before the first heading opens the first chapter file")
            break
    for cut in cuts[1:]:
        if not text[:cut].endswith("\n\n"):
            notes.append("a heading is not preceded by a blank line (harmless: heading macros start with \\par)")
            break
    files = [("front", text[:cuts[0]].strip())]
    files += [("chapter", body.strip()) for body in (text[a:b] for a, b in zip(cuts, cuts[1:] + [len(text)]))]
    return files, notes


def chapter_pages(book, files):
    """Page range of the scan for every file (from the verified toc_map.json):
    a file starts where its first heading starts in the scan, ends before the
    next file; a file whose heading has no entry continues the previous one."""
    sys.path.insert(0, str(ROOT / "scripts" / "tools" / "review"))
    import tocmap
    toc_map = json.loads((book / "toc_map.json").read_text(encoding="utf-8")) if (book / "toc_map.json").exists() else {}
    by_title = {}
    for e in toc_map.get("entries", []):
        by_title.setdefault(tocmap.norm_title(e["tex_title"]), []).append(e.get("orig_pdf_page"))
    source_map = json.loads((book / "source_map.json").read_text(encoding="utf-8"))
    body = source_map.get("body_start_pdf_page") or 1
    total = source_map.get("source_pdf_pages") or body
    starts = []
    for kind, body_text in files:
        if kind == "front":
            starts.append(1)
            continue
        headings = build_book.find_top_headings(body_text)
        title = re.sub(r"\\[a-zA-Z]+\*?", "", headings[0][3]) if headings else ""
        pages = by_title.get(tocmap.norm_title(title)) if title else None
        starts.append(pages[0] if pages else None)
    last = body
    for i, page in enumerate(starts):
        if page is None:
            starts[i] = last
        last = starts[i]
    ranges = []
    for i, page in enumerate(starts):
        end = starts[i + 1] - 1 if i + 1 < len(starts) else total
        ranges.append({"start_pdf_page": page, "end_pdf_page": max(end, page)})
    return ranges


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def write_indexes(book, names, files):
    meta_path = book / "book.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.pop("parts", None)
    meta["chapters"] = sum(1 for k, _ in files if k == "chapter")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sm_path = book / "source_map.json"
    sm = json.loads(sm_path.read_text(encoding="utf-8"))
    ranges = chapter_pages(book, files)
    sm.pop("parts_source_pages", None)
    sm["files_source_pages"] = {names[i]: ranges[i] for i in range(len(names))}
    sm_path.write_text(json.dumps(sm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    starts = [r["start_pdf_page"] for r in ranges]
    return sum(1 for a, b in zip(starts, starts[1:]) if a == b)


def migrate(bid, check_only):
    book = ROOT / "books" / bid
    tdir = book / "tex"
    parts_data = merged_text_legacy(book)
    if parts_data is None:
        files = chapter_files(tdir)
        if not files:
            print(f"{bid}: no chapter files and no legacy parts; skipped")
            return False
        if not check_only:
            kinds = ["front" if p.stem.endswith("_front") else "chapter" for p in files]
            shared = write_indexes(book, [p.name for p in files], list(zip(kinds, [p.read_text(encoding="utf-8") for p in files])))
            print(f"{bid}: already split into {len(files)} files; indexes refreshed" + (f" ({shared} continue on the page of the previous file)" if shared else ""))
        else:
            print(f"{bid}: already split into {len(files)} files")
        return True
    legacy = legacy_merge(parts_data)
    files, notes = split_body(legacy)
    # the files must reproduce the legacy body when concatenated in name order
    def norm(t):  # blank-line differences right before a heading do not reach TeX (its macros start with \par)
        return re.sub(r"\n+(?=\\zxsw(?:chapter|sec|frontsec)\s*\{)", "\n", re.sub(r"\n{2,}", "\n\n", t))
    concat = "\n\n".join(b for _, b in files)
    if norm(concat) != norm(re.sub(r"^% =+ \S+ =+\n", "", JOIN_COMMENT.sub("", legacy), flags=re.M).strip()):
        print(f"{bid}: split does not reproduce the merged body; skipped")
        return False
    if check_only:
        print(f"{bid}: split verified ({len(files)} files)" + ("; " + "; ".join(notes) if notes else "") + ")")
        return True
    width = max(2, len(str(len(files) - 1)))
    names = []
    for n, (kind, body) in enumerate(files):
        name = f"{n:0{width}d}_{kind}.tex"
        (tdir / name).write_text(body + "\n", encoding="utf-8")
        names.append(name)
    for old in parts_data:
        old_path = tdir / f"{old[0]}.tex"
        if old_path.exists():
            git("rm", "-q", str(old_path.relative_to(ROOT)))
    shared = write_indexes(book, names, files)
    print(f"{bid}: {len(parts_data)} parts -> {names[0]} + {len(names) - 1} chapter files"
          + (f" ({shared} continue on the page of the previous file)" if shared else "")
          + ("; " + "; ".join(notes) if notes else ""))
    return True


def chapter_files(tdir):
    out = []
    for p in tdir.iterdir():
        m = FILE_RE.match(p.name)
        if m:
            out.append((int(m.group(1)), p))
    return [p for _, p in sorted(out)]


def main():
    ap = argparse.ArgumentParser(description="Split the TeX parts of the books into chapter files.")
    ap.add_argument("books", nargs="*")
    ap.add_argument("--check", action="store_true", help="verify the split without writing")
    args = ap.parse_args()
    ids = [b.zfill(2) for b in args.books] or sorted(d.name for d in (ROOT / "books").iterdir() if d.is_dir() and (d / "book.json").exists())
    ok = all([migrate(bid, args.check) for bid in ids])  # list: report every book
    if ok and not args.check:
        idx_path = ROOT / "books.json"
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
        for b in idx:
            meta = json.loads((ROOT / "books" / b["id"] / "book.json").read_text(encoding="utf-8"))
            if "parts" in b:
                b.pop("parts")
            b["chapters"] = meta.get("chapters")
        idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
