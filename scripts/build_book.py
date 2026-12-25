#!/usr/bin/env python3
"""Merge per-book LaTeX parts and compile a complete book PDF with XeLaTeX.

Usage:
  python3 scripts/build_book.py 01 [--passes 3] [--no-compress]

Dependencies: Python 3.9+ (standard library only) and TeX Live with xelatex.
Optional: Ghostscript (`gs`) for compressing embedded grayscale images.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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

    # Rename colliding \newcommand definitions and \def names with part-specific suffix
    cmds = set(re.findall(r"\\(?:newcommand|providecommand|renewcommand)\s*\{?\s*\\([A-Za-z@]+)", s))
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
                warnings.append("moved makezxswtoc after trailing frontsec sections in part_00")
    return s.strip(), warnings

def last_visible_char(s):
    lines = []
    for l in s.splitlines():
        if l.strip().startswith("%"):
            continue
        lines.append(re.sub(r"(?<!\\)%.*", "", l))
    t = "\n".join(lines).strip()
    if not t:
        return "", ""
    # Structural endings that always imply a break
    tail_struct = bool(re.search(r"(\\end\{[A-Za-z*]+\}|\\\[|\\makezxswtoc|\\zxswmainmatter|\\zxswsub\{.*\}|\\zxswfig[a-z]*\{.*)$", t.strip(), re.S))
    if tail_struct and not t.rstrip().endswith("$"):
        return "\n\n", t[-60:]
    last = t.rstrip()[-1]
    return last, t[-60:]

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
                ms = _re.search(r"\\begin\{scope\}\[shift=\{\(current page\.south west\)\}[^\]]*\](.*?)\\end\{scope\}", inner, _re.S)
                inner_body = ms.group(1) if ms else inner
                safe_cov = (
                    "\\begin{titlepage}\n  \\thispagestyle{empty}%\n  \\null\n"
                    "  \\begin{tikzpicture}[remember picture,overlay]\n"
                    "    \\begin{scope}[shift={(current page.south west)},x=1bp,y=1bp]\n"
                    + inner_body +
                    "\n    \\end{scope}\n  \\end{tikzpicture}%\n  \\vspace*{\\fill}\n\\end{titlepage}"
                )
                s = s[:first.start()] + safe_cov + s[first.end():]
                warnings.append("normalized cover to page-anchored overlay")
    return s

def merge_book_tex(parts_data):
    # Normalize a common cross-part inconsistency: titles like "1. ..." that are subsections of a "一、..." hierarchy
    # Use each book's dominant convention: if book has Chinese-numeral zxswsec (一、 / 1. / 第X章), demote numbered minor zxswsec to zxswsub
    # when its siblings elsewhere are zxswsub. We do a lightweight rule: if a \zxswsec title matches r"^\d+\. " and is NOT preceded in its part or neighboring structure as main,
    # check overall book ratio of zxswsec with Chinese numerals.
    full = "\n".join(b for _, b, _ in parts_data)
    cn_secs = len(re.findall(r"\\zxswsec\{\s*(?:[一二三四五六七八九十]{1,3}[、\s]|第[一二三四五六七八九十0-9]+[章节编])", full))
    if cn_secs >= 3:
        # demote isolated numeric "3. xxx" sections ONLY if same book mostly uses \zxswsub for "1. xxx"
        sub_num = len(re.findall(r"\\zxswsub\{\s*\d+\s*[.．]", full))
        sec_num = len(re.findall(r"\\zxswsec\{\s*\d+\s*[.．]", full))
        if sub_num > sec_num:
            for i, (name, b, w) in enumerate(parts_data):
                b2 = re.sub(r"\\zxswsec\{(\s*\d+\s*[.．][^}]*)\}", r"\\zxswsub{\1}", b)
                if b2 != b:
                    w.append("demoted numeric sub-section zxswsec->zxswsub for book consistency")
                    parts_data[i] = (name, b2, w)

    # Anchor heading hierarchy conventions from first body part (part_01) to harmonize later parts
    import re as _re
    anchor_body = None
    for name, b, _w in parts_data:
        if name != "part_00" and len(b) > 500:
            anchor_body = b
            break
    if anchor_body is not None:
        # 1) Chapter vs section for 第X章 / 第X节
        ch_in_anchor = bool(_re.search(r"\\zxswchapter\{[ \u3000]*第[一二三四五六七八九十0-9]+章", anchor_body))
        sec_ch_in_anchor = bool(_re.search(r"\\zxswsec\{[ \u3000]*第[一二三四五六七八九十0-9]+章", anchor_body))
        if ch_in_anchor and not sec_ch_in_anchor:
            for i, (name, b, w) in enumerate(parts_data):
                b2 = _re.sub(r"\\zxswsec\{(\s*第[一二三四五六七八九十0-9]+章[^}]*)\}", r"\\zxswchapter{\1}", b)
                if b2 != b:
                    parts_data[i] = (name, b2, w + ["aligned 第X章 to zxswchapter per part_01"])
        # Follow part_01's convention for Chinese-numeral top-level headings (一、):
        cn_main_secs = len(_re.findall(r"\\zxswsec\{\s*[一二三四五六七八九十]{1,3}[、\s]", "\n".join(bb for _, bb, _ in parts_data)))
        anchor_cn_ch = bool(_re.search(r"\\zxswchapter\{\s*[一二三四五六七八九十]{1,3}[、\s]", anchor_body))
        anchor_cn_sec = bool(_re.search(r"\\zxswsec\{\s*[一二三四五六七八九十]{1,3}[、\s]", anchor_body))
        if anchor_cn_ch and not anchor_cn_sec:
            # part_01 uses zxswchapter for 一、 (two-level book with 1. subsections as zxswsec): promote others to zxswchapter
            for i, (name, b, w) in enumerate(parts_data):
                b2 = _re.sub(r"\\zxswsec\{(\s*[一二三四五六七八九十]{1,3}[、\s][^}]*)\}", r"\\zxswchapter{\1}", b)
                if b2 != b:
                    parts_data[i] = (name, b2, w + ["promoted 一、 to zxswchapter per part_01"])
        elif cn_main_secs >= 2 or anchor_cn_sec:
            for i, (name, b, w) in enumerate(parts_data):
                b2 = _re.sub(r"\\zxswchapter\{(\s*[一二三四五六七八九十]{1,3}[、\s][^}]*)\}", r"\\zxswsec{\1}", b)
                if b2 != b:
                    parts_data[i] = (name, b2, w + ["unified 一、 to zxswsec per part_01"])
        # 2) Numeric "1. xxx" as zxswsub vs zxswsec: follow part_01's dominant style
        anchor_sub_n = len(_re.findall(r"\\zxswsub\{\s*\d+\s*[.．]\s*\S", anchor_body))
        anchor_sec_n = len(_re.findall(r"\\zxswsec\{\s*\d+\s*[.．]\s*\S", anchor_body))
        # Only apply when anchor clearly distinguishes (e.g. anchor uses one form for numeric sub-items and Chinese numerals for main sections)
        if anchor_sub_n > 0 and anchor_sub_n > anchor_sec_n:
            for i, (name, b, w) in enumerate(parts_data):
                b2 = _re.sub(r"\\zxswsec\{(\s*\d+\s*[.．][^}]*)\}", r"\\zxswsub{\1}", b)
                if b2 != b:
                    parts_data[i] = (name, b2, w + ["demoted numeric sub-items to zxswsub per part_01"])
        elif anchor_sec_n >= 2 and anchor_sec_n > anchor_sub_n:
            # Numeric main numbering like 1. 2. ... used as main sections in part_01 -> keep zxswsec across parts
            for i, (name, b, w) in enumerate(parts_data):
                b2 = _re.sub(r"\\zxswsub\{(\s*\d+\s*[.．][^}]*)\}", r"\\zxswsec{\1}", b)
                if b2 != b:
                    parts_data[i] = (name, b2, w + ["promoted numeric main sections to zxswsec per part_01"])

    # Unify "练习一 / 练习二 ... / 练习1" subsection headings across parts
    import re as _re
    sub_ex = sum(len(_re.findall(r"\\zxswsub\{[ \u3000]*练[ \u3000]*习", b)) for _, b, _ in parts_data)
    sec_ex = sum(len(_re.findall(r"\\zxswsec\{[ \u3000]*练[ \u3000]*习(?![^}]*答案)", b)) for _, b, _ in parts_data)
    # Keep standalone "练习题" / "练习题解答概要" sections as zxswsec (top-level back matter),
    # only unify numbered "练习一".."练习十" or "练习1" when book mostly uses zxswsub for them
    if sub_ex > 0 and sub_ex >= sec_ex:
        pat_num_ex = _re.compile(r"\\zxswsec\{([ \u3000]*练[ \u3000]*习[ \u3000]*[一二三四五六七八九十百0-9]+)\}")
        for i, (name, b, w) in enumerate(parts_data):
            b2 = pat_num_ex.sub(r"\\zxswsub{\1}", b)
            if b2 != b:
                w.append("unified numbered exercise headings to zxswsub")
                parts_data[i] = (name, b2, w)
    elif sec_ex > sub_ex and sub_ex > 0:
        # If standalone numbered exercises are treated as main sections (some books' TOC lists them), promote consistently
        pat_num_sub = _re.compile(r"\\zxswsub\{([ \u3000]*练[ \u3000]*习[ \u3000]*[一二三四五六七八九十百0-9]+)\}")
        for i, (name, b, w) in enumerate(parts_data):
            b2 = pat_num_sub.sub(r"\\zxswsec{\1}", b)
            if b2 != b:
                w.append("unified numbered exercise headings to zxswsec")
                parts_data[i] = (name, b2, w)

    # Move dangling headings at end of part i to beginning of part i+1 so they don't sit alone on a page
    for i in range(len(parts_data) - 1):
        name, body, w = parts_data[i]
        nname, nbody, nw = parts_data[i + 1]
        tail_match = re.search(r"(\n[ \t]*\\(?:zxswsec|zxswsub|zxswchapter)\{[^\n]+\}[ \t]*)$", "\n" + body)
        if tail_match:
            heading_line = tail_match.group(1).strip()
            body_cut = body[:tail_match.start()].rstrip()
            parts_data[i] = (name, body_cut, w + [f"moved trailing heading {heading_line[:20]} to next part"])
            parts_data[i + 1] = (nname, heading_line + "\n" + nbody.lstrip(), nw)

    # Overlap check between adjacent parts based on shared 10-char text runs at end/start
    merged = []
    for i, (name, body, warns) in enumerate(parts_data):
        body = strip_part_markers(body)
        parts_data[i] = (name, body, warns)
        prev_name, prev_body, _ = parts_data[i - 1] if i > 0 else (None, "", [])
        header = f"% ================= {name} =================\n"
        if i == 0:
            merged.append(header + body + "\n\n")
            continue

        tprev = prev_body.rstrip()
        cur_stripped = body.lstrip()
        starts_with_heading = bool(re.match(r"^\\(zxswsec|zxswfrontsec|zxswchapter|zxswsub|footnote)\b", cur_stripped))
        starts_with_fig_or_env = bool(re.match(r"^\\(zxswfig|zxswfigpair|zxswfigtriple|begin\{(align|equation|gather|itemize|enumerate|longtable|tabular|center|titlepage|footnotesize))", cur_stripped))

        prev_ends_env = bool(re.search(r"\\end\{[A-Za-z*]+\}\s*$", tprev)) or (
            bool(re.search(r"\\zxsw(fig|figpair|figtriple)\{", tprev[-120:])) and not tprev.endswith(("。", "！", "？", "."))
        )
        last_char = tprev[-1] if tprev else ""
        mid_sentence = (
            last_char in ("，", "、", "；", "—", "（", "-", "=", "+", "〈", "「", "“")
            or ("\u4e00" <= last_char <= "\u9fff")
        ) and (last_char not in "。") and not prev_ends_env

        # Also merge if prev ends with comma/Chinese char and current starts with closing punctuation
        cur_starts_punct = cur_stripped[:1] in ("。", "，", "、", "！", "？", "）", "”")
        # Inline merge when current part starts with a display formula that continues the previous clause
        m_disp = re.match(r"^\\\[(.*?)\\\]\s*$", cur_stripped, re.S)
        can_inline_disp = bool(m_disp) and not starts_with_heading and (last_char in ("，", "、", "；", "—", "（") or last_char == "$" or (len(tprev) > 0 and "\u4e00" <= last_char <= "\u9fff"))
        # Only inline if formula is short (single line / under 140 chars) and doesn't contain \begin{align} / multi-line environments
        if can_inline_disp and len(m_disp.group(1)) < 160 and "\\begin" not in m_disp.group(1) and (mid_sentence or last_char not in ("。", "！")):
            inline_f = "$" + m_disp.group(1).strip() + "$"
            if merged:
                merged[-1] = merged[-1].rstrip() + "% [cross-part inline formula join]\n" + inline_f + "\n\n"
                continue
        if (mid_sentence or cur_starts_punct) and not starts_with_heading and not starts_with_fig_or_env:
            if merged:
                merged[-1] = merged[-1].rstrip() + "% [cross-part continuous]\n" + cur_stripped + "\n\n"
                continue
        merged.append(header + cur_stripped + "\n\n")
    return "\n".join(merged)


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


def build(bid: str, timeout: int = 1200, passes: int = 3, compress: bool = True) -> dict:
    t0 = time.time()
    bid = str(bid).zfill(2)
    bdir = ROOT / "books" / bid
    meta_path = bdir / "book.json"
    if not meta_path.exists():
        raise SystemExit(f"Unknown book id {bid}: missing {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    expected = meta["parts"]

    tdir = bdir / "tex"
    bbuild = ROOT / "build" / bid
    bbuild.mkdir(parents=True, exist_ok=True)

    missing = []
    raw_parts = {}
    for p in expected:
        fp = tdir / f"{p}.tex"
        if not fp.exists():
            missing.append(p)
            continue
        s_txt = fp.read_text(encoding="utf-8")
        if "PART_END" not in s_txt:
            missing.append(f"{p} (missing end marker)")
        else:
            raw_parts[p] = s_txt
    if missing:
        return {"book": bid, "status": "INCOMPLETE", "missing_parts": missing}

    parts_data = []
    defined_names = set()
    seen_mainmatter = False
    all_warns = []
    for i, name in enumerate(expected):
        body, warns = sanitize_part(raw_parts[name], name, i == 0, i == len(expected) - 1, defined_names)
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
            if not re.search(r"\\zxswfrontsec", body[:500]) or name != "part_00":
                parts_data[i] = (name, "\\zxswmainmatter\n\n" + body, warns)
                break

    merged_text = merge_book_tex(parts_data)
    (bbuild / "merged_body.tex").write_text(merged_text, encoding="utf-8")

    for fname in ("zxsw.sty", "zxsw_logo.pdf"):
        shutil.copy2(ROOT / "styles" / fname, bbuild / fname)

    fig_link = bbuild / "figures"
    if fig_link.is_symlink() or fig_link.exists():
        if fig_link.is_dir() and not fig_link.is_symlink():
            shutil.rmtree(fig_link)
        else:
            fig_link.unlink()
    os.symlink(os.path.relpath(bdir / "figures", bbuild), fig_link)

    title = meta.get("title", f"Book {bid}")
    author = meta.get("author", "")
    title_tex = title.replace("√", r"$\surd$") if "$" not in title else title
    author_tex = author.replace("  ", r"\quad ")

    main_tex = (
        "\\documentclass[twoside,openany,fontset=none,UTF8]{ctexart}\n"
        "\\usepackage{zxsw}\n"
        "\\graphicspath{{./}}\n"
        f"\\renewcommand{{\\zxswbooktitle}}{{{title_tex}}}\n"
        f"\\hypersetup{{pdftitle={{ {title} }}, pdfauthor={{ {author} }}}}\n"
        "\\begin{document}\n"
        "\\input{merged_body}\n"
        "\\end{document}\n"
    )
    (bbuild / "main.tex").write_text(main_tex, encoding="utf-8")

    cmd = ["xelatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"]
    last_log = ""
    for pno in range(passes):
        proc = subprocess.run(cmd, cwd=str(bbuild), capture_output=True, text=True, timeout=timeout)
        log_path = bbuild / "main.log"
        last_log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else proc.stdout
        if proc.returncode != 0 or "\n!" in last_log:
            lns = last_log.splitlines()
            ctx = ""
            for idx, ln in enumerate(lns):
                if ln.startswith("!"):
                    ctx = "\n".join(lns[max(0, idx - 2):idx + 10])
                    break
            return {"book": bid, "status": "FAIL", "pass": pno + 1, "errors": ctx, "warnings": all_warns}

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
        "parts": len(parts_data),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    (bbuild / "build_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    ap = argparse.ArgumentParser(description="Build one re-typeset book of the series.")
    ap.add_argument("book_id", help="Two-digit book number, e.g. 01 (integers 1-48 also accepted, zero-padded to 2 digits)")
    ap.add_argument("--timeout", type=int, default=1200, help="Per-pass xelatex timeout in seconds")
    ap.add_argument("--passes", type=int, default=3, help="Number of xelatex passes (default: 3)")
    ap.add_argument("--no-compress", action="store_true", help="Skip Ghostscript PDF compression")
    args = ap.parse_args()
    bid = args.book_id.zfill(2)
    r = build(bid, timeout=args.timeout, passes=args.passes, compress=not args.no_compress)
    if r.get("status") == "OK":
        print(f"[OK] book {bid} ({r['title']}): {r['pages']} pages -> {r['output_pdf']} "
              f"({r['size_mb']} MB, missing_chars={r['missing_chars_count']}, "
              f"overfull>25pt={r['big_overfull_25pt_count']}, {r['elapsed_sec']}s)", flush=True)
        sys.exit(0)
    print(json.dumps(r, ensure_ascii=False, indent=2), file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
