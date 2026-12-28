#!/usr/bin/env python3
"""Merge the chapter files of a book (books/<id>/tex/NN_*.tex, in name order) and compile it with XeLaTeX.

Usage:
  python3 scripts/build/build_book.py 01 [--passes 3] [--no-compress] [--jobs N] [--no-figcache]

Dependencies: Python 3.9+ (standard library only) and TeX Live with xelatex.
Optional: Ghostscript (`gs`) for compressing embedded grayscale images.
"""

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from figcache import collect_figure_refs, ensure_figure_cache, write_figure_map

ROOT = Path(__file__).resolve().parents[2]


END_SENTENCE_PUNCT = "。！？!?；;：:”’」』）)】》…"

def sanitize_part(src_text, part_name, is_first, is_last, defined_names):
    s = src_text
    # remove markdown fences if agent wrapped accidentally
    s = re.sub(r"^```(?:latex|tex)?\s*", "", s.strip(), flags=re.MULTILINE)
    s = re.sub(r"^```\s*$", "", s, flags=re.MULTILINE)

    warnings = []
    lines = s.splitlines()
    out_lines = []
    for ln in lines:
        stripped = ln.strip()
        # strip forbidden document-level commands
        if re.match(r"^\\documentclass\b", stripped):
            warnings.append(f"stripped documentclass: {stripped}")
            continue
        if re.match(r"^\\usepackage(\[.*\])?\{", stripped):
            warnings.append(f"stripped usepackage: {stripped}")
            continue
        if re.match(r"^\\begin\{document\}", stripped):
            warnings.append("stripped begin{document}")
            continue
        if re.match(r"^\\end\{document\}", stripped):
            warnings.append("stripped end{document}")
            continue
        if re.match(r"^\\setcounter\{page\}", stripped) and not is_first:
            warnings.append(f"stripped setcounter page: {stripped}")
            continue
        if re.match(r"^\\pagenumbering\{", stripped) and not is_first:
            warnings.append(f"stripped pagenumbering: {stripped}")
            continue
        out_lines.append(ln)
    s = "\n".join(out_lines)

    # Rename colliding \newcommand definitions and \def names with a file-specific
    # suffix.  \renewcommand is left alone: redefining an existing macro
    # (\arraystretch & co.) is its purpose, and renaming it would silently
    # drop the redefinition.
    cmds = set(re.findall(r"\\(?:newcommand|providecommand)\s*\{?\s*\\([A-Za-z@]+)", s))
    defs = set(re.findall(r"\\(?:gdef|edef|xdef|def)\s*\\([A-Za-z@]+)", s))
    for name in sorted(cmds | defs):
        if name in ("makeatletter", "makeatother") or name.startswith("zxsw"):
            continue
        if name in defined_names:
            new_name = f"{name}{re.sub(r'[^0-9]', '', part_name)}x"
            s = re.sub(rf"\\{name}\b", rf"\\{new_name}", s)
            warnings.append(f"renamed duplicate macro \\{name} -> \\{new_name}")
        else:
            defined_names.add(name)

    # front/main matter control normalization
    if not is_first:
        s = s.replace("\\zxswfrontmatter", "")
        # remove stray titlepages / frontmatter macros if present
        s = re.sub(r"\\makezxswtitlepage\{[^}]*\}\{[^}]*\}\{[^}]*\}", "", s)
        s = re.sub(r"\\makezxswtoc", "", s)
        # Remove \zxswmainmatter only if duplicated mid-body AFTER real body started
        # Keep first occurrence if this is the first part that needs it.
    if is_first and "\\zxswmainmatter" not in s:
        warnings.append("first part lacks \\zxswmainmatter — will ensure mainmatter before body")

    if is_first:
        s = normalize_front_titlepage(s, warnings)
        # Ensure TOC comes after all \zxswfrontsec blocks and right before \zxswmainmatter
        it = s.find("\\makezxswtoc")
        if it >= 0:
            im = s.find("\\zxswmainmatter", it)
            after_im = s.find("\\zxswmainmatter", im + 5) if im >= 0 else -1
            # if any \zxswfrontsec appears AFTER \makezxswtoc (and before part end), move TOC+mainmatter to end of front content
            tail_after_toc = s[it:]
            if "\\zxswfrontsec" in tail_after_toc[tail_after_toc.find("\\makezxswtoc")+12:]:
                last_frontsec = s.rfind("\\zxswfrontsec")
                # find end of that last frontsec section (next command of sectioning or end of s)
                # safer: move makezxswtoc..mainmatter block to just after the last frontsec's paragraph block (at end of s since part_00 is pure front)
                block_start = it
                block_end = im + len("\\zxswmainmatter") if im >= 0 else it + len("\\makezxswtoc")
                block_txt = s[block_start:block_end]
                s_rem = (s[:block_start] + s[block_end:]).rstrip()
                s = s_rem + "\n\n" + block_txt + "\n"
                warnings.append("moved makezxswtoc after trailing frontsec sections in the front file")
    return s.strip(), warnings

def normalize_front_titlepage(s, warnings):
    import re as _re
    # 1) If more than one titlepage environment exists and there is no \makezxswtitlepage:
    # replace the 2nd titlepage block (handwritten title page that often overflows) with \makezxswtitlepage
    tps = list(_re.finditer(r"\\begin\{titlepage\}.*?\\end\{titlepage\}", s, _re.S))
    if len(tps) >= 2 and "\\makezxswtitlepage" not in s:
        second = tps[1]
        # try to extract author/title/publisher from block
        m2 = second.group(0)
        # Find lines with selectfont ...\par
        texts = _re.findall(r"\\selectfont\s+([^}]+?)\\par\}", m2)
        # Fallback: use book_meta from build call later — keep generic clean one-page title page via geometry
        # Count occurrences to see if \vspace*{62mm} overflowed; replace with compact safe single page layout
        safe = (
            "\\begin{titlepage}\n\\thispagestyle{empty}%\n"
            "\\vspace*{14mm}\\begin{center}\n"
            "{\\heiti\\fontsize{11.5bp}{16bp}\\selectfont 中\\quad 学\\quad 生\\quad 文\\quad 库\\par}\n"
            "\\vspace{2.5mm}{\\color{zxswgray}\\rule{0.82\\linewidth}{0.6pt}\\par}\n"
            "\\vspace{10mm}{\\zhsong\\bfseries\\fontsize{19bp}{26bp}\\selectfont \\zxswFrontTitleKeep\\par}\n"
            "\\end{center}\n\\end{titlepage}"
        )
        # Instead of placeholder macro, extract clean title/author/publisher strings from m2 plain text
        plain = _re.sub(r"\\[a-zA-Z@]+\*?(?:\[[^\]]*\])?", " ", m2)
        plain = _re.sub(r"[{}%]", " ", plain)
        words = [w.strip() for w in plain.split("\n") if w.strip()]
        # Keep simple: just tighten vertical spacings in the existing handwritten 2nd titlepage so it fits one page
        tight = m2.replace("\\vspace*{16mm}", "\\vspace*{12mm}").replace("\\vspace{62mm}", "\\vspace{48mm}").replace("\\vspace{14mm}", "\\vspace{10mm}")
        s = s[:second.start()] + tight + s[second.end():]
        warnings.append("tightened handwritten 2nd titlepage vertical spacing to fit one page")

    # 2) Cover position fix: if first titlepage contains \raisebox with \dimexpr or manual negative hspace, rewrite to page overlay
    tps2 = list(_re.finditer(r"\\begin\{titlepage\}.*?\\end\{titlepage\}", s, _re.S))
    if tps2:
        first = tps2[0]
        cov = first.group(0)
        if "\\raisebox" in cov or "\\hspace*{-14mm}" in cov or ("remember picture" not in cov and "tikzpicture" in cov):
            mt = _re.search(r"\\begin\{tikzpicture\}(\[[^\]]*\])?(.*?)\\end\{tikzpicture\}", cov, _re.S)
            if mt:
                inner = mt.group(2)
                opts = mt.group(1) or ""
                mm_units = ("x=1mm" in opts) or ("x = 1mm" in opts)
                unit_spec = "x=1mm,y=1mm" if mm_units else "x=1bp,y=1bp"
                if "current page.south west" in inner:
                    inner_body = inner
                else:
                    # Strip an outer manual offset scope such as shift={(-14mm,-168.5mm)} so
                    # coordinates (0,0)-(130,184) are measured directly from the paper's south west.
                    mopen = _re.match(r"\s*\\begin\{scope\}\[shift\s*=\s*\{\(\s*-[0-9.]+mm\s*,\s*-[0-9.]+mm\s*\)\}\]", inner)
                    if mopen and inner.rstrip().endswith("\\end{scope}"):
                        inner_body = inner[mopen.end():inner.rstrip().rfind("\\end{scope}")]
                    else:
                        inner_body = inner
                safe_cov = (
                    "\\begin{titlepage}\n  \\thispagestyle{empty}%\n  \\null\n"
                    f"  \\begin{{tikzpicture}}[remember picture,overlay,{unit_spec}]\n"
                    f"    \\begin{{scope}}[shift={{(current page.south west)}}]\n"
                    + inner_body +
                    "\n    \\end{scope}\n  \\end{tikzpicture}%\n  \\vspace*{\\fill}\n\\end{titlepage}"
                )
                s = s[:first.start()] + safe_cov + s[first.end():]
                warnings.append("normalized cover to page-anchored overlay")
    return s

SOURCE_FILE_RE = re.compile(r"^(\d{2,3})_[A-Za-z0-9]+\.tex$")


def source_files(tdir):
    """The chapter files of a book in reading order: 00_front.tex, 01_chapter.tex, ..."""
    found = []
    for p in tdir.iterdir():
        m = SOURCE_FILE_RE.match(p.name)
        if m:
            found.append((int(m.group(1)), p))
    return [p for _, p in sorted(found)]


def merge_book_tex(parts_data):
    """Concatenate the source files in name order.  Each file is a complete unit
    (front matter or one chapter, see scripts/tools/split_chapters.py), so the
    seams need no repair; the heading and page-break policy below works on the
    whole text."""
    merged = []
    for name, body, _warns in parts_data:
        merged.append(f"% ================= {name} =================\n" + body.strip() + "\n\n")
    return "\n".join(merged)


HEADER_RE = re.compile(r"^% =+ (\S+) =+$")


def build_line_map(merged_text, files):
    """For every source file, which lines of the final merged text are identical
    to which lines of the file: [{"name", "header_line", "anchors":
    [[merged_line, source_line, length], ...]}].  SyncTeX reports positions in
    merged_body.tex; the review tool uses this map to name the real file and
    line (scripts/tools/review/server.py, locate)."""
    lines = merged_text.splitlines()
    headers = {}
    for n, line in enumerate(lines, 1):
        m = HEADER_RE.match(line)
        if m:
            headers[m.group(1)] = n
    out = []
    for fp in files:
        name = fp.stem
        start = headers.get(name)
        if not start:
            continue
        end = min((h for h in headers.values() if h > start), default=len(lines) + 1)
        src = fp.read_text(encoding="utf-8").splitlines()
        region = lines[start:end - 1]
        anchors = [[start + 1 + blk.b, blk.a + 1, blk.size]
                   for blk in difflib.SequenceMatcher(None, src, region, autojunk=False).get_matching_blocks() if blk.size]
        out.append({"name": name, "header_line": start, "anchors": anchors})
    return out


HEADING_CMD_RE = re.compile(r"\\(zxswchapter|zxswsec|zxswfrontsec)\s*\{")
CN_SEC_RE = re.compile(r"^\s*[一二三四五六七八九十]{1,3}[、\s]")
NUM_SEC_RE = re.compile(r"^\s*\d+(?:\s*[.．]|\s+)(?![0-9])")


def find_top_headings(text):
    headings = []
    for m in HEADING_CMD_RE.finditer(text):
        i = m.end()
        depth = 1
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == "{" and text[i - 1] != "\\":
                depth += 1
            elif ch == "}" and text[i - 1] != "\\":
                depth -= 1
            i += 1
        headings.append((m.start(), i, m.group(1), text[m.end():i - 1]))
    return headings


def plain_char_count(s):
    s = re.sub(r"(?<!\\)%[^\n]*", "", s)
    s = re.sub(r"\\[a-zA-Z]+\*?", " ", s)
    return len(re.findall(r"[0-9A-Za-z一-鿿]", s))


def enforce_page_breaks(text):
    headings = find_top_headings(text)
    if not headings:
        return text, 0

    def norm_title(t):
        return re.sub(r"\\(?:q?quad|hspace\*?\{[^}]*\})", " ", t)

    has_chapter = any(h[2] == "zxswchapter" for h in headings)
    secs = [h for h in headings if h[2] == "zxswsec"]
    cn_secs = sum(1 for h in secs if CN_SEC_RE.match(norm_title(h[3])))
    num_secs = [h for h in secs if NUM_SEC_RE.match(norm_title(h[3]))]
    num_lens = []
    for h in num_secs:
        nxt = next((g[0] for g in headings if g[0] > h[0]), len(text))
        num_lens.append(plain_char_count(text[h[1]:nxt]))
    num_median = sorted(num_lens)[len(num_lens) // 2] if num_lens else 0

    out = []
    cursor = 0
    prev_h = None
    breaks = 0
    for h in headings:
        start, end, kind, title = h
        brk = False
        if kind in ("zxswchapter", "zxswfrontsec"):
            brk = True
        elif kind == "zxswsec":
            nt = norm_title(title)
            is_cn = bool(CN_SEC_RE.match(nt))
            is_num = bool(NUM_SEC_RE.match(nt))
            if has_chapter:
                brk = is_cn
            elif is_num and num_secs and len(num_secs) >= 30 and num_median < 800:
                brk = False
            elif is_num and cn_secs >= 2:
                brk = False
            else:
                brk = True

        if brk:
            before = text[cursor:start] if start >= cursor else text[:start]
            tail_src = text[:start]
            lines = [ln for ln in tail_src.splitlines() if ln.strip() and not ln.lstrip().startswith("%")]
            last_line = lines[-1].strip() if lines else ""
            already_broken = bool(re.search(r"\\(?:clearpage|newpage|zxswmainmatter|zxswfrontmatter|makezxswtoc)\s*$", last_line))
            if not already_broken and kind != "zxswchapter" and prev_h is not None:
                gap_plain = plain_char_count(text[prev_h[1]:start])
                limit = 200 if prev_h[2] == "zxswchapter" else 100
                if gap_plain < limit:
                    brk = False
            if brk:
                insert_at = start
                while insert_at > 0 and text[insert_at - 1] in " \t":
                    insert_at -= 1
                out.append(text[cursor:insert_at])
                # 章与前言节必另起一页；普通节用 \zxswsecbreak（上一页不足 5 行时不另起，避免孤页）
                out.append(("\\clearpage" if kind in ("zxswchapter", "zxswfrontsec") else "\\zxswsecbreak") + "\n\n")
                cursor = insert_at
                breaks += 1

        prev_h = h

    out.append(text[cursor:])
    return "".join(out), breaks


GS_ARGS = [
    "gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5", "-dNOPAUSE", "-dQUIET", "-dBATCH",
    "-dAutoRotatePages=/None",
    "-dDownsampleGrayImages=true", "-dGrayImageResolution=150", "-dGrayImageDownsampleType=/Bicubic",
    "-dAutoFilterGrayImages=false", "-dGrayImageFilter=/DCTEncode", "-dJPEGQ=85",
    "-dDownsampleColorImages=true", "-dColorImageResolution=150", "-dColorImageDownsampleType=/Bicubic",
    "-dAutoFilterColorImages=false", "-dColorImageFilter=/DCTEncode",
    "-dDownsampleMonoImages=true", "-dMonoImageResolution=300",
    "-dColorConversionStrategy=/LeaveColorUnchanged",
]


def compress_pdf(src: Path, dst: Path, timeout: int = 300) -> bool:
    tmp = dst.with_suffix(".tmp.pdf")
    if tmp.exists():
        tmp.unlink()
    r = subprocess.run(GS_ARGS + [f"-sOutputFile={tmp}", str(src)], capture_output=True, text=True, timeout=timeout)
    if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
        os.replace(tmp, dst)
        return True
    if tmp.exists():
        tmp.unlink()
    return False


def aux_signature(bbuild: Path) -> str:
    """Hash of every auxiliary file xelatex may read back on the next pass."""
    h = hashlib.sha1()
    for ext in ("aux", "toc", "out", "lof", "lot", "ind", "bbl"):
        p = bbuild / f"main.{ext}"
        h.update(ext.encode())
        h.update(p.read_bytes() if p.exists() else b"")
    return h.hexdigest()


RERUN_RE = re.compile(
    r"Rerun to get|Label\(s\) may have changed|Rerun LaTeX|old paper used|undefined references")


def run_latex_passes(bbuild: Path, passes: int, timeout: int):
    """Run xelatex until the auxiliary files stop changing (at least two passes, at most `passes`).

    Returns (last_log, passes_run, converged, error_context) where error_context is
    None unless a pass failed.
    """
    cmd = ["xelatex", "-interaction=nonstopmode", "-halt-on-error", "-synctex=1", "main.tex"]
    last_log = ""
    prev_sig = None
    converged = False
    passes_run = 0
    for _ in range(max(2, passes)):
        proc = subprocess.run(cmd, cwd=str(bbuild), capture_output=True, text=True, timeout=timeout)
        log_path = bbuild / "main.log"
        last_log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else proc.stdout
        passes_run += 1
        if proc.returncode != 0 or "\n!" in last_log:
            lns = last_log.splitlines()
            ctx = ""
            for idx, ln in enumerate(lns):
                if ln.startswith("!"):
                    ctx = "\n".join(lns[max(0, idx - 2):idx + 10])
                    break
            return last_log, passes_run, False, ctx
        sig = aux_signature(bbuild)
        if prev_sig is not None and sig == prev_sig and not RERUN_RE.search(last_log):
            converged = True
            break
        prev_sig = sig
    return last_log, passes_run, converged, None


def build(bid: str, timeout: int = 1200, passes: int = 3, compress: bool = True,
          jobs: int = 1, figcache: bool = True) -> dict:
    t0 = time.time()
    bid = str(bid).zfill(2)
    bdir = ROOT / "books" / bid
    meta_path = bdir / "book.json"
    if not meta_path.exists():
        raise SystemExit(f"Unknown book id {bid}: missing {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    tdir = bdir / "tex"
    bbuild = ROOT / "build" / bid
    bbuild.mkdir(parents=True, exist_ok=True)

    files = source_files(tdir)
    if not files:
        return {"book": bid, "status": "INCOMPLETE", "missing_parts": [f"books/{bid}/tex/NN_front.tex, NN_chapter.tex, ..."]}

    parts_data = []
    defined_names = set()
    seen_mainmatter = False
    all_warns = []
    for i, fp in enumerate(files):
        name = fp.stem
        body, warns = sanitize_part(fp.read_text(encoding="utf-8"), name, i == 0, i == len(files) - 1, defined_names)
        if "\\zxswmainmatter" in body:
            if seen_mainmatter:
                body = body.replace("\\zxswmainmatter", "")
                warns.append("removed duplicate \\zxswmainmatter")
            else:
                seen_mainmatter = True
        parts_data.append((name, body, warns))
        all_warns.extend(f"{name}: {w}" for w in warns)

    if not seen_mainmatter:
        for i, (name, body, warns) in enumerate(parts_data):
            if i != 0 or not re.search(r"\\zxswfrontsec", body[:500]):
                parts_data[i] = (name, "\\zxswmainmatter\n\n" + body, warns)
                break

    merged_text = merge_book_tex(parts_data)
    merged_text, page_breaks = enforce_page_breaks(merged_text)
    (bbuild / "merged_body.tex").write_text(merged_text, encoding="utf-8")
    (bbuild / "linemap.json").write_text(json.dumps(build_line_map(merged_text, files), ensure_ascii=False), encoding="utf-8")

    for fname in ("zxsw.sty", "zxsw_logo.pdf"):
        shutil.copy2(ROOT / "template" / fname, bbuild / fname)

    fig_link = bbuild / "figures"
    if fig_link.is_symlink() or fig_link.exists():
        if fig_link.is_dir() and not fig_link.is_symlink():
            shutil.rmtree(fig_link)
        else:
            fig_link.unlink()
    os.symlink(os.path.relpath(bdir / "figures", bbuild), fig_link)

    fonts_link = bbuild / "fonts"
    if fonts_link.is_symlink() or fonts_link.exists():
        if fonts_link.is_dir() and not fonts_link.is_symlink():
            shutil.rmtree(fonts_link)
        else:
            fonts_link.unlink()
    os.symlink(os.path.relpath(ROOT / "fonts", bbuild), fonts_link)

    tikz_link = bbuild / "tikz"
    if tikz_link.is_symlink() or tikz_link.exists():
        if tikz_link.is_dir() and not tikz_link.is_symlink():
            shutil.rmtree(tikz_link)
        else:
            tikz_link.unlink()
    if (bdir / "tikz").is_dir():
        os.symlink(os.path.relpath(bdir / "tikz", bbuild), tikz_link)

    figmap, fig_failures, fig_rendered, fig_sec = {}, [], 0, 0.0
    if figcache:
        figmap, fig_failures, fig_rendered, fig_sec = ensure_figure_cache(
            bdir, bbuild, collect_figure_refs(merged_text), jobs, timeout,
            log=lambda msg: print(msg, flush=True))
    write_figure_map(bbuild, figmap)

    title = meta.get("title", f"Book {bid}")
    author = meta.get("author", "")
    title_tex = title.replace("√", r"$\surd$") if "$" not in title else title
    author_tex = author.replace("  ", r"\quad ")

    main_tex = (
        "\\documentclass[twoside,openany,fontset=none,UTF8]{ctexart}\n"
        "\\usepackage{zxsw}\n"
        "\\input{zxswfigmap}\n"
        "\\graphicspath{{./}}\n"
        f"\\renewcommand{{\\zxswbooktitle}}{{{title_tex}}}\n"
        f"\\hypersetup{{pdftitle={{ {title} }}, pdfauthor={{ {author} }}}}\n"
        "\\begin{document}\n"
        "\\input{merged_body}\n"
        "\\end{document}\n"
    )
    (bbuild / "main.tex").write_text(main_tex, encoding="utf-8")

    last_log, passes_run, converged, error_ctx = run_latex_passes(bbuild, passes, timeout)
    if error_ctx is not None:
        return {"book": bid, "status": "FAIL", "pass": passes_run, "errors": error_ctx, "warnings": all_warns}

    out_dir = ROOT / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    dst_pdf = out_dir / f"{bid}.pdf"
    src_pdf = bbuild / "main.pdf"
    compressed = False
    if compress and shutil.which("gs"):
        compressed = compress_pdf(src_pdf, dst_pdf)
    if not compressed:
        shutil.copy2(src_pdf, dst_pdf)

    m_pages = re.findall(r"Output written on main\.pdf \((\d+) pages?", last_log)
    npages = int(m_pages[-1]) if m_pages else 0
    missing_chars = re.findall(r"Missing character: ([^\n]+)", last_log)
    overfulls = [float(x) for x in re.findall(r"Overfull \\hbox \(([0-9.]+)pt\)", last_log)]
    big_over = [x for x in overfulls if x > 25]

    bookmarks = None
    try:
        import fitz  # optional, only used for reporting if available
        with fitz.open(str(dst_pdf)) as doc:
            npages = len(doc)
            bookmarks = len(doc.get_toc())
    except Exception:
        pass

    report = {
        "book": bid,
        "title": title,
        "status": "OK",
        "output_pdf": str(dst_pdf.relative_to(ROOT)),
        "pages": npages,
        "bookmarks": bookmarks,
        "size_mb": round(dst_pdf.stat().st_size / 1e6, 2),
        "compressed": compressed,
        "missing_chars_count": len(missing_chars),
        "missing_chars_sample": sorted(set(missing_chars))[:10],
        "big_overfull_25pt_count": len(big_over),
        "files": len(parts_data),
        "page_breaks_inserted": page_breaks,
        "passes_run": passes_run,
        "converged": converged,
        "figures_cached": len(figmap),
        "figures_rendered": fig_rendered,
        "figures_render_sec": round(fig_sec, 1),
        "figures_failed": fig_failures,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    (bbuild / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    ap = argparse.ArgumentParser(description="Build one re-typeset book of the series.")
    ap.add_argument("book_id", help="Two-digit book number, e.g. 01 (integers 1-48 also accepted, zero-padded to 2 digits)")
    ap.add_argument("--timeout", type=int, default=1200, help="Per-pass xelatex timeout in seconds")
    ap.add_argument("--passes", type=int, default=3, help="Maximum number of xelatex passes (default: 3); stops earlier once .aux/.toc/.out are stable")
    ap.add_argument("--no-compress", action="store_true", help="Skip Ghostscript PDF compression")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="Parallel xelatex processes for pre-rendering TikZ figures (default: CPU count)")
    ap.add_argument("--no-figcache", action="store_true", help="Do not pre-render TikZ figures to cached PDFs; typeset them in-document on every pass")
    args = ap.parse_args()
    bid = args.book_id.zfill(2)
    r = build(bid, timeout=args.timeout, passes=args.passes, compress=not args.no_compress,
              jobs=max(1, args.jobs), figcache=not args.no_figcache)
    if r.get("status") == "OK":
        figs = f", figs {r['figures_cached']} cached ({r['figures_rendered']} rendered)"
        print(f"[OK] book {bid} ({r['title']}): {r['pages']} pages -> {r['output_pdf']} "
              f"({r['size_mb']} MB, missing_chars={r['missing_chars_count']}, "
              f"overfull>25pt={r['big_overfull_25pt_count']}, {r['passes_run']} passes{'' if r['converged'] else ' (not converged)'}"
              f"{figs}, {r['elapsed_sec']}s)", flush=True)
        sys.exit(0)
    print(json.dumps(r, ensure_ascii=False, indent=2), file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
