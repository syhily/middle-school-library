#!/usr/bin/env python3
"""Mechanical layout audit of built books (run after `make NN`).

Checks, per book, against build/NN/main.pdf, main.log, main.toc:
  * Overfull boxes beyond --min-overfull pt (default 5), with page estimate
  * wrapfig warnings (Collision / Stationary) and WRAPBREAK lines
  * margin intrusion at --dpi: ink outside the text block, measured from the
    text edge out to the paper edge; anything deeper than --tol px is listed
  * near-blank pages: body-region ink height below --near-blank px, each
    classified as chapter end (next page starts a TOC entry), last page, or
    neither
  * pages carrying a wrap figure (one diagnostic xelatex pass that hooks
    wrapfig's placement routine; build/NN is left as it was found)
  * pages carrying a footnote (heuristic: footnote separator rule + mark)

Usage:
    python3 scripts/tools/audit_layout.py 07 [07 13 ...] [--min-overfull 5] [--tol 5]
                                      [--near-blank 330] [--dpi 150] [--skip-diag]
                                      [--verbose] [--json PATH]
    python3 scripts/tools/audit_layout.py all          # every book with build/NN/main.pdf

Dependencies: Python 3.9+ (standard library only), Ghostscript (`gs`),
xelatex for the wrap-figure diagnostic pass.
Results go to build/NN/audit.json unless --json is given.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Page geometry of template/zxsw.sty (\geometry), in mm.
PAPER_W, PAPER_H = 130.0, 184.0
MARGIN_L, MARGIN_R, MARGIN_T, MARGIN_B = 14.0, 14.0, 15.5, 18.5
# Bands just outside the text block that the audit scans (at 150 dpi).
LEFT_BAND = (-23, -1)    # relative to the left text edge, inclusive
RIGHT_BAND = (2, 26)     # relative to the right text edge, inclusive
INK = 200                # pixel darker than this counts as ink
TRANS = bytes(1 if v < INK else 0 for v in range(256))


def run(cmd, cwd=None, timeout=1800, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError("command failed: %s\n%s" % (" ".join(cmd), r.stderr[-2000:]))
    return r


def px(mm, dpi):
    return mm / 25.4 * dpi


# ---------------------------------------------------------------- rendering

def render_pgm(pdf, outdir, dpi):
    outdir.mkdir(parents=True, exist_ok=True)
    run(["gs", "-q", "-sDEVICE=pgmraw", "-r%d" % dpi, "-dNOPAUSE", "-dBATCH", "-dSAFER",
         "-o%s/p%%04d.pgm" % outdir, str(pdf)])
    return sorted(outdir.glob("p*.pgm"))


def extract_text(pdf, outdir):
    outdir.mkdir(parents=True, exist_ok=True)
    run(["gs", "-q", "-sDEVICE=txtwrite", "-o%s/p%%04d.txt" % outdir, str(pdf)])
    return sorted(outdir.glob("p*.txt"))


def read_pgm(path):
    data = path.read_bytes()
    m = re.match(rb"P5\s+(?:#[^\n]*\n\s*)?(\d+)\s+(\d+)\s+(\d+)\s", data)
    return int(m.group(1)), int(m.group(2)), data[m.end():]


def rule_width_px(text_w):
    # \footnoterule in this class is 0.4 of the column width
    return 0.4 * text_w


def analyze_page(w, h, data, geo):
    """Measure one page. Returns a dict; all values in pixels."""
    L, R, T, B = geo["L"], geo["R"], geo["T"], geo["B"]
    li, ri = int(L), int(R)
    lx0, lx1 = max(0, li + LEFT_BAND[0]), li + LEFT_BAND[1] + 1
    rx0, rx1 = ri + RIGHT_BAND[0], min(w, ri + RIGHT_BAND[1] + 1)
    body_x0, body_x1 = li + 1, ri
    res = {"left": None, "right": None, "left_rows": None, "right_rows": None,
           "top": None, "bottom": None, "fn_rule": None}
    left_max, right_max = 0, 0
    left_rows, right_rows = [], []
    top = bottom = None
    y0, y1 = int(T), min(int(B) + 1, h)
    rule_min, rule_max = int(rule_width_px(R - L) * 0.85), int(rule_width_px(R - L) * 1.15)
    for y in range(y0, y1):
        row = data[y * w:(y + 1) * w]
        if row[body_x0:body_x1].translate(TRANS).strip(b"\x00"):
            if top is None:
                top = y
            bottom = y
        if res["fn_rule"] is None and y >= y0 + (y1 - y0) // 2:
            seg = row[li:li + rule_max + 12].translate(TRANS)
            if seg[:12].find(b"\x01") >= 0:
                run_len, gap = 0, 0
                for v in seg:
                    if v:
                        run_len, gap = run_len + 1, 0
                    else:
                        gap += 1
                        if gap > 2:
                            break
                if rule_min <= run_len <= rule_max:
                    # footnote mark: a dark blob right below the rule at the left edge
                    for yy in range(y + 1, min(y + 40, y1)):
                        below = data[yy * w + li:yy * w + li + 32].translate(TRANS)
                        if below.find(b"\x01" * 10) >= 0:
                            res["fn_rule"] = y
                            break
        if lx1 > lx0:
            seg = row[lx0:lx1].translate(TRANS)
            i = seg.rfind(b"\x01")
            if i >= 0:
                d = L - (lx0 + i)
                left_rows.append(y)
                left_max = max(left_max, d)
        if rx1 > rx0:
            seg = row[rx0:rx1].translate(TRANS)
            i = seg.find(b"\x01")
            if i >= 0:
                d = (rx0 + i) - R
                right_rows.append(y)
                right_max = max(right_max, d)
    res["left"] = round(left_max, 1) if left_rows else None
    res["right"] = round(right_max, 1) if right_rows else None
    res["left_rows"] = (left_rows[0], left_rows[-1], len(left_rows)) if left_rows else None
    res["right_rows"] = (right_rows[0], right_rows[-1], len(right_rows)) if right_rows else None
    if top is not None:
        res["top"], res["bottom"] = top, bottom
        res["height"] = bottom - top + 1
    else:
        res["height"] = 0
    return res


# ------------------------------------------------------------------- logs

def parse_log(text):
    lines = text.splitlines()
    overfull, wrap_warn, wrapbreak = [], [], []
    page = 0
    for i, ln in enumerate(lines):
        for m in re.finditer(r"\[(\d+)[\]\s]", ln):
            page = int(m.group(1))
        m = re.match(r"Overfull \\([hv])box \(([0-9.]+)pt too (?:wide|high)\)(.*)", ln)
        if m:
            ctx, fname = [], None
            for j in range(i - 1, max(0, i - 600), -1):
                fm = re.search(r"\((\./[^\s()]+\.(?:tex|sty))", lines[j])
                if fm:
                    fname = fm.group(1)
                    break
            for k in range(i + 1, min(len(lines), i + 8)):
                s = lines[k]
                if re.match(r"(Overfull|Underfull|Missing|LaTeX|Package|\[\d|\[ |<)", s):
                    break
                ctx.append(s.strip())
            overfull.append({
                "amount": float(m.group(2)),
                "kind": "vbox" if m.group(1) == "v" else "hbox",
                "where": m.group(3).strip(),
                "page_after": page,
                "file": fname,
                "context": " | ".join(ctx)[:700],
            })
        if "Collision" in ln or "Stationary" in ln:
            wrap_warn.append(ln.strip())
        m = re.match(r"WRAPBREAK: fig=(\S+)", ln)
        if m:
            wrapbreak.append({"fig": m.group(1), "page_after": page})
    missing = re.findall(r"Missing character: ([^\n]+)", text)
    pages = re.findall(r"Output written on main\.pdf \((\d+) pages?", text)
    return overfull, wrap_warn, wrapbreak, missing, (int(pages[-1]) if pages else None)


def toc_starts(toc_path):
    starts, titles = set(), {}
    if toc_path.exists():
        text = toc_path.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"\\contentsline \{(zxsw\w+)\}\{(.*)\}\{(\d+)\}", text):
            pg = int(m.group(3))
            starts.add(pg)
            titles.setdefault(pg, re.sub(r"\\[a-zA-Z]+\s*", "", m.group(2))[:40])
    return starts, titles


def body_page_offset(txt_pages):
    """Physical index (1-based) of arabic page 1, from the footer text."""
    for idx in range(3, len(txt_pages) + 1):
        last = footer_line(txt_pages[idx - 1])
        prev = footer_line(txt_pages[idx - 2]) if idx >= 2 else ""
        if last == "1" and re.fullmatch(r"[IVXLC]+", prev or ""):
            return idx
    for idx in range(1, len(txt_pages) + 1):
        if footer_line(txt_pages[idx - 1]) == "1":
            return idx
    return None


def footer_line(txt_path):
    lines = [l.strip() for l in txt_path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    return lines[-1] if lines else ""


# ------------------------------------------------- wrap figures (diag pass)

WRAP_RE = re.compile(r"\\zxswwrap([rl])\b\{[^}]*\}\{([^}]*)\}")
DIAG_HOOK = ("\\makeatletter\\let\\zxswaudit@putfig\\WF@putfigmaybe"
             "\\def\\WF@putfigmaybe{\\typeout{WRAPPLACE: \\zxswauditwrapname\\space side=\\zxswauditwrapside"
             "\\space page=\\thepage}\\zxswaudit@putfig}\\makeatother\n")


def diag_wrap_pages(bdir):
    """One xelatex pass on a copy of the body that reports where each wrap
    figure is actually placed. Returns (list of dicts, error or None)."""
    body = (bdir / "merged_body.tex").read_text(encoding="utf-8")
    n = [0]

    def repl(m):
        n[0] += 1
        return "\\def\\zxswauditwrapname{%s}\\def\\zxswauditwrapside{%s}" % (m.group(2), m.group(1)) + m.group(0)
    diag_body = DIAG_HOOK + WRAP_RE.sub(repl, body)
    if n[0] == 0:
        return [], None
    main_tex = (bdir / "main.tex").read_text(encoding="utf-8")
    names = ["diag.tex", "diag.aux", "diag.log", "diag.pdf", "diag.out", "diag.toc", "merged_body_diag.tex"]
    try:
        (bdir / "merged_body_diag.tex").write_text(diag_body, encoding="utf-8")
        (bdir / "diag.tex").write_text(
            main_tex.replace("\\input{merged_body}", "\\input{merged_body_diag}"), encoding="utf-8")
        if (bdir / "main.aux").exists():
            (bdir / "diag.aux").write_bytes((bdir / "main.aux").read_bytes())
        r = run(["xelatex", "-interaction=nonstopmode", "diag.tex"], cwd=str(bdir), check=False)
        log = (bdir / "diag.log")
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else r.stdout
        placed = [{"fig": m.group(1), "side": m.group(2), "body_page": int(m.group(3))}
                  for m in re.finditer(r"WRAPPLACE: (\S+) side=(\w) page=(\d+)", text)]
        err = None
        if not placed or re.search(r"^!", text, re.M):
            errs = [l for l in text.splitlines() if l.startswith("!")]
            err = errs[0] if errs else "no WRAPPLACE lines in diag.log"
        return placed, err
    finally:
        for name in names:
            f = bdir / name
            if f.exists():
                f.unlink()


# ------------------------------------------------------------------ audit

def audit(bid, args):
    bdir = ROOT / "build" / bid
    pdf, log_path, toc_path = bdir / "main.pdf", bdir / "main.log", bdir / "main.toc"
    if not pdf.exists() or not log_path.exists():
        raise SystemExit("book %s: build/%s/main.pdf or main.log missing; run `make %s` first" % (bid, bid, bid))
    dpi = args.dpi
    geo = {"L": px(MARGIN_L, dpi), "R": px(PAPER_W - MARGIN_R, dpi),
           "T": px(MARGIN_T, dpi), "B": px(PAPER_H - MARGIN_B, dpi)}
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    overfull, wrap_warn, wrapbreak, missing, pages = parse_log(log_text)

    work = bdir / "audit_tmp"
    pages_info, margin_l, margin_r, margin_front, near_blank, footnote = [], [], [], [], [], []
    try:
        txt_pages = extract_text(pdf, work / "txt")
        pgm_pages = render_pgm(pdf, work / "pgm", dpi)
        if pages is None:
            pages = len(pgm_pages)
        offset = body_page_offset(txt_pages)
        starts, titles = toc_starts(toc_path)
        for i, f in enumerate(pgm_pages, start=1):
            w, h, data = read_pgm(f)
            r = analyze_page(w, h, data, geo)
            r["page"] = i
            r["body_page"] = i - offset + 1 if offset else None
            pages_info.append(r)
            front = bool(offset) and i < offset
            if r["left"] is not None and r["left"] > args.tol:
                (margin_front if front else margin_l).append(
                    {"page": i, "body_page": r["body_page"], "px": r["left"], "rows": r["left_rows"]})
            if r["right"] is not None and r["right"] > args.tol:
                (margin_front if front else margin_r).append(
                    {"page": i, "body_page": r["body_page"], "px": r["right"], "rows": r["right_rows"]})
            if r["fn_rule"] is not None:
                footnote.append(i)
            if not front and r["height"] < args.near_blank:
                nxt = r["body_page"] + 1
                raw = txt_pages[i - 1].read_text(encoding="utf-8", errors="replace")
                lines = [re.sub(r"[^\u3000-\u9fff\u3001-\u303f\uff00-\uffefA-Za-z0-9 .,;:()\[\-]", "", l).strip()
                         for l in raw.splitlines()]
                lines = [l for l in lines if l]
                last = i == pages
                kind = "last page" if last else ("chapter end" if nxt in starts else "mid-chapter")
                near_blank.append({"page": i, "body_page": r["body_page"], "height": r["height"], "kind": kind,
                                   "next_title": titles.get(nxt), "first_lines": lines[1:3]})
    finally:
        for f in pgm_pages:
            f.unlink()
        for f in (work / "txt").glob("*.txt"):
            f.unlink()
        for d in (work / "pgm", work / "txt", work):
            try:
                d.rmdir()
            except OSError:
                pass

    merged = bdir / "merged_body.tex"
    wrap_count = len(WRAP_RE.findall(merged.read_text(encoding="utf-8", errors="replace"))) if merged.exists() else None
    placed, diag_err = ([], None)
    if not args.skip_diag and wrap_count:
        placed, diag_err = diag_wrap_pages(bdir)
        for p in placed:
            p["page"] = p["body_page"] + offset - 1 if offset else None

    result = {
        "book": bid,
        "pages": pages,
        "page_size": [w, h],
        "body_page_offset": offset,
        "missing_chars": len(missing),
        "missing_chars_sample": sorted(set(missing))[:10],
        "overfull_gt_min": [o for o in overfull if o["amount"] > args.min_overfull],
        "overfull_gt25": len([o for o in overfull if o["amount"] > 25]),
        "wrap_warnings": wrap_warn,
        "wrap_count": wrap_count,
        "wrap_placed": placed,
        "wrapbreak": wrapbreak,
        "wrap_pages": sorted(set(p["page"] for p in placed if p["page"])),
        "diag_error": diag_err,
        "margin_left": margin_l,
        "margin_right": margin_r,
        "margin_front_matter": margin_front,
        "near_blank": near_blank,
        "footnote_pages": [p for p in footnote if not offset or p >= offset],
    }
    out = Path(args.json) if args.json else bdir / "audit.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def summarize(r, args):
    def ok(cond):
        return "ok" if cond else "FAIL"
    print("== %s pages=%d missing=%d | overfull>%gpt=%d %s | wrapwarn=%d %s | margin L%d/R%d %s | near-blank=%d (%s) | wrap pages=%s%s"
          % (r["book"], r["pages"], r["missing_chars"], args.min_overfull, len(r["overfull_gt_min"]),
             ok(not r["overfull_gt_min"]), len(r["wrap_warnings"]), ok(not r["wrap_warnings"]),
             len(r["margin_left"]), len(r["margin_right"]), ok(not r["margin_left"] and not r["margin_right"]),
             len(r["near_blank"]), ",".join(sorted(set(n["kind"] for n in r["near_blank"]))) or "-",
             r["wrap_pages"], (" DIAG-ERROR: %s" % r["diag_error"]) if r["diag_error"] else ""))
    if args.verbose:
        for o in r["overfull_gt_min"]:
            print("   overfull %.1fpt %s after page %d :: %s" % (o["amount"], o["kind"], o["page_after"], o["context"][:160]))
        for w in r["wrap_warnings"]:
            print("   wrapfig: %s" % w)
        for k in ("margin_left", "margin_right", "margin_front_matter"):
            for p in r[k]:
                print("   %s p%s depth=%.1fpx rows=%s" % (k, p["page"], p["px"], p["rows"]))
        for n in r["near_blank"]:
            print("   near-blank p%s (body %s) h=%d %s next=%s :: %s"
                  % (n["page"], n["body_page"], n["height"], n["kind"], n["next_title"], " / ".join(n["first_lines"])[:80]))
        for p in r["wrap_placed"]:
            print("   wrap %s side=%s body p%s (physical %s)" % (p["fig"], p["side"], p["body_page"], p["page"]))
        for b in r["wrapbreak"]:
            print("   WRAPBREAK %s after page %d" % (b["fig"], b["page_after"]))
        print("   footnote pages (%d): %s" % (len(r["footnote_pages"]), r["footnote_pages"]))


def main():
    ap = argparse.ArgumentParser(description="Mechanical layout audit of built books.")
    ap.add_argument("books", nargs="+", help="book ids (01..48) or 'all'")
    ap.add_argument("--min-overfull", type=float, default=5.0, help="report Overfull boxes beyond this many pt (default 5)")
    ap.add_argument("--tol", type=float, default=5.0, help="allowed margin intrusion in px (default 5)")
    ap.add_argument("--near-blank", type=int, default=330, help="body ink height below this many px flags a page (default 330)")
    ap.add_argument("--dpi", type=int, default=150, help="render resolution for the pixel checks (default 150)")
    ap.add_argument("--skip-diag", action="store_true", help="skip the xelatex pass that locates wrap figures")
    ap.add_argument("--json", help="write results to this path instead of build/NN/audit.json")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    books = []
    for b in args.books:
        if b == "all":
            books += sorted(p.name for p in (ROOT / "build").iterdir() if (p / "main.pdf").exists())
        else:
            books.append(b.zfill(2))
    failures = 0
    for bid in books:
        r = audit(bid, args)
        summarize(r, args)
        if r["overfull_gt_min"] or r["wrap_warnings"] or r["margin_left"] or r["margin_right"] or r["diag_error"]:
            failures += 1
    if failures:
        print("%d book(s) need attention" % failures)
        sys.exit(1)


if __name__ == "__main__":
    main()
