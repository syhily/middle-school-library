#!/usr/bin/env python3
"""Locate Overfull box warnings of a built book in its merged source.

Reads build/NN/main.log, lists every Overfull \\hbox / \\vbox beyond --min pt,
and shows the corresponding lines of build/NN/merged_body.tex together with
the part file they come from (the merged file carries a
"% ===== NN_name =====" header per source file).

Note: the "at lines A--B" of a warning refer to whichever file TeX was
reading when the paragraph ended. For body text that is merged_body.tex even
when the log's file stack shows a ./tikz/... file that was \\input earlier;
the dumped box content usually makes clear which formula is meant.

Usage:
    python3 scripts/tools/locate_overfull.py 07 [--min 5] [--context 2]
    python3 scripts/tools/locate_overfull.py 05 --min 25 --context 0

Dependencies: Python 3.9+ (standard library only).
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OVERFULL_RE = re.compile(r"Overfull \\([hv])box \(([0-9.]+)pt too (?:wide|high)\)(.*)")
LINES_RE = re.compile(r"(?:at lines (\d+)--(\d+)|at line (\d+))")
PART_RE = re.compile(r"^% =+ (\S+) =+")


def find_warnings(log_lines):
    page, out = 0, []
    for i, ln in enumerate(log_lines):
        for m in re.finditer(r"\[(\d+)[\]\s]", ln):
            page = int(m.group(1))
        m = OVERFULL_RE.match(ln)
        if not m:
            continue
        fname = None
        for j in range(i - 1, max(0, i - 600), -1):
            fm = re.search(r"\((\./[^\s()]+\.(?:tex|sty))", log_lines[j])
            if fm:
                fname = fm.group(1)
                break
        content = []
        for k in range(i + 1, min(len(log_lines), i + 8)):
            s = log_lines[k]
            if re.match(r"(Overfull|Underfull|Missing|LaTeX|Package|\[\d|\[ |<)", s):
                break
            if s.strip():
                content.append(s.strip())
        out.append({
            "amount": float(m.group(2)),
            "kind": "vbox" if m.group(1) == "v" else "hbox",
            "where": m.group(3).strip(),
            "page_after": page,
            "file": fname,
            "content": content,
            "lines": None,
        })
        lm = LINES_RE.search(m.group(3))
        if lm:
            a = int(lm.group(1) or lm.group(3))
            b = int(lm.group(2) or lm.group(3))
            out[-1]["lines"] = (a, b)
    return out


def part_of(merged, line_no):
    name = None
    for l in merged[:line_no]:
        m = PART_RE.match(l)
        if m:
            name = m.group(1)
    return name


def main():
    ap = argparse.ArgumentParser(description="Map Overfull warnings to merged_body.tex lines.")
    ap.add_argument("book", help="book id, e.g. 05")
    ap.add_argument("--min", type=float, default=5.0, help="only warnings beyond this many pt (default 5)")
    ap.add_argument("--context", type=int, default=2, help="extra source lines shown before and after (default 2)")
    args = ap.parse_args()
    bid = args.book.zfill(2)
    bdir = ROOT / "build" / bid
    log_path, merged_path = bdir / "main.log", bdir / "merged_body.tex"
    if not log_path.exists():
        sys.exit("build/%s/main.log missing; run `make %s` first" % (bid, bid))
    merged = merged_path.read_text(encoding="utf-8", errors="replace").splitlines() if merged_path.exists() else []
    warnings = [w for w in find_warnings(log_path.read_text(encoding="utf-8", errors="replace").splitlines())
                if w["amount"] > args.min]
    if not warnings:
        print("book %s: no Overfull box beyond %gpt" % (bid, args.min))
        return
    for w in warnings:
        print("\n#### %s: Overfull \\%s %.2fpt  %s   [after page %d]%s"
              % (bid, w["kind"], w["amount"], w["where"], w["page_after"],
                 ("   file stack top: %s" % w["file"]) if w["file"] else ""))
        if w["content"]:
            print("   box content: " + " / ".join(w["content"])[:600])
        a, b = w["lines"] if w["lines"] else (None, None)
        if a is None:
            continue
        if b <= len(merged):
            print("   merged_body.tex lines %d-%d  (%s)" % (a, b, part_of(merged, a) or "front"))
            for n in range(max(1, a - args.context), min(len(merged), b + args.context) + 1):
                mark = ">" if a <= n <= b else " "
                print("   %s %5d: %s" % (mark, n, merged[n - 1][:170]))
        else:
            print("   line numbers exceed merged_body.tex (%d lines); the warning is inside an \\input file" % len(merged))


if __name__ == "__main__":
    main()
