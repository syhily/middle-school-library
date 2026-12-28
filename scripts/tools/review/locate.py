"""Locate the LaTeX source behind a position of the typeset PDF, and the
figures behind a region of the original scan.

Used by server.py (review app).  Two directions:

  typeset -> source   SyncTeX (xelatex -synctex=1, see scripts/build/build_book.py)
                      maps a point of output/<id>.pdf to a line of
                      build/<id>/merged_body.tex; build/<id>/linemap.json maps
                      that line to the real chapter file books/<id>/tex/NN_*.tex.
                      If the hit is in (or right next to) a figure macro, the
                      figure's files are resolved: the TikZ source
                      books/<id>/tikz/<name>.tex, the crop books/<id>/figures/<name>.png
                      and, from books/<id>/source_map.json, the page and bounding
                      box of the figure in the scan.
  scan -> figure      figures recorded in source_map.json whose bounding box lies
                      in the selected region of a scan page, with the TeX lines
                      that include them.

All coordinates are fractions of the page (0..1 from its top-left corner) in the
API; bounding boxes from source_map.json are per mille.
"""

import bisect
import json
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts" / "tools" / "vectorize"))
import common  # noqa: E402  (iter_figure_slots: brace-aware figure macro parser)

_cache = {}
SYNCTEX = "synctex"
STRIP = re.compile(r"[\s\W_]+")


def _cached(key, path, load):
    """Cache parsed file content keyed by path + mtime."""
    if not path.exists():
        return None
    stamp = path.stat().st_mtime_ns
    hit = _cache.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    value = load()
    _cache[key] = (stamp, value)
    return value


# ---------------------------------------------------------------- files

def build_dir(bid):
    return ROOT / "build" / bid


def book_dir(bid):
    return ROOT / "books" / bid


def line_map(bid):
    return _cached(("linemap", bid), build_dir(bid) / "linemap.json",
                   lambda: json.loads((build_dir(bid) / "linemap.json").read_text(encoding="utf-8")))


def source_lines(bid, name):
    path = book_dir(bid) / "tex" / f"{name}.tex"
    return _cached(("src", bid, name), path, lambda: path.read_text(encoding="utf-8").splitlines()) or []


def source_map(bid):
    path = book_dir(bid) / "source_map.json"
    return _cached(("smap", bid), path, lambda: json.loads(path.read_text(encoding="utf-8"))) or {}


def figure_slots(bid, name):
    """Figure macro calls of a source file with their line spans."""
    def load():
        text = "\n".join(source_lines(bid, name))
        starts = [0]
        for m in re.finditer(r"\n", text):
            starts.append(m.end())
        slots = []
        for slot in common.iter_figure_slots(text):
            first = bisect.bisect_right(starts, slot["start"])
            last = bisect.bisect_right(starts, slot["end"] - 1)
            slots.append({"macro": slot["macro"], "line": first, "line_end": last,
                          "start": slot["start"], "end": slot["end"],
                          "paths": [p for _, p, _, _ in slot["path_args"]],
                          "captions": [c.strip() for c in slot["captions"]],
                          "call": text[slot["start"]:slot["end"]]})
        return slots
    return _cached(("slots", bid, name), book_dir(bid) / "tex" / f"{name}.tex", load) or []


def figure_info(bid, path_value):
    """Files and scan position of one figure (tikz/<name> or figures/<name>[.png])."""
    name = path_value.rsplit("/", 1)[-1]
    name = name[:-4] if name.endswith(".png") else name
    info = {"name": name, "ref": path_value}
    tikz = book_dir(bid) / "tikz" / f"{name}.tex"
    png = book_dir(bid) / "figures" / f"{name}.png"
    if tikz.is_file():
        info["tikz"] = tikz.relative_to(ROOT).as_posix()
        info["tikz_lines"] = len(tikz.read_text(encoding="utf-8", errors="replace").splitlines())
    if png.is_file():
        info["png"] = png.relative_to(ROOT).as_posix()
    src = (source_map(bid).get("referenced_figures_source") or {}).get(f"{name}.png") or {}
    if src.get("source_pdf_page"):
        info["page"] = int(src["source_pdf_page"])
    if src.get("bbox_per_mille"):
        info["bbox"] = [v / 1000 for v in src["bbox_per_mille"]]   # x0, y0, x1, y1 as fractions
    return info


def figure_refs(bid, name):
    """Source lines that include the figure (searched in all source files)."""
    refs = []
    for path in sorted((book_dir(bid) / "tex").glob("*.tex")):
        if not re.match(r"^\d{2,3}_", path.stem):
            continue
        for slot in figure_slots(bid, path.stem):
            if any(p.rsplit("/", 1)[-1].removesuffix(".png") == name for p in slot["paths"]):
                refs.append({"file": path.stem, "line": slot["line"], "macro": slot["macro"], "call": slot["call"]})
    return refs


# ---------------------------------------------------------------- typeset -> source

def source_of_line(bid, merged_line):
    """Chapter file and line for a line of build/<id>/merged_body.tex."""
    lm = line_map(bid)
    if not lm:
        return None
    entry = None
    for e in lm:
        if e["header_line"] <= merged_line:
            entry = e
    if entry is None:
        return None
    anchors = entry["anchors"]
    best = None
    for m_line, s_line, size in anchors:
        if m_line <= merged_line <= m_line + size - 1:
            return entry["name"], s_line + (merged_line - m_line)
        if m_line <= merged_line:
            best = (m_line, s_line, size)
    # inserted page-break line or inside the header: the next anchored line
    for m_line, s_line, size in anchors:
        if m_line > merged_line:
            return entry["name"], s_line
    return entry["name"], max(1, len(source_lines(bid, entry["name"])))


def synctex_lines(bid, page, x, y, size):
    """Lines of merged_body.tex at a point of the typeset PDF given as fractions
    of the page; size = (width, height) of the page in bp."""
    pdf = build_dir(bid) / "main.pdf"
    if not (build_dir(bid) / "main.synctex.gz").exists() or not pdf.exists() or not size:
        return []
    x_bp, y_bp = x * size[0] * 72.27 / 72, y * size[1] * 72.27 / 72
    try:
        out = subprocess.run([SYNCTEX, "edit", "-o", f"{page}:{x_bp:.3f}:{y_bp:.3f}:{pdf.name}"],
                             cwd=pdf.parent, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({int(m) for m in re.findall(r"^Line:(\d+)", out, re.M)})


def norm(s):
    return STRIP.sub("", s)


def text_lines(bid, name, text):
    """Start and end line of the selected text inside a source file (longest
    common run of the whitespace/punctuation-stripped strings)."""
    lines = source_lines(bid, name)
    if not lines or not text or len(norm(text)) < 6:
        return None
    parts = [norm(line) for line in lines]
    index = []
    for i, part in enumerate(parts, 1):
        index.extend([i] * len(part))
    joined = "".join(parts)
    match = SequenceMatcher(None, norm(text), joined, autojunk=False).find_longest_match(0, len(norm(text)), 0, len(joined))
    if match.size < 6:
        return None
    return index[match.b], index[match.b + match.size - 1]


def snippet(bid, name, line, line_end=None, context=2, limit=900):
    lines = source_lines(bid, name)
    a, b = max(1, line - context), min(len(lines), (line_end or line) + context)
    out, total = [], 0
    for n in range(a, b + 1):
        out.append(f"{n:>5}{'>' if line <= n <= (line_end or line) else ' '} {lines[n - 1][:200]}")
        total += len(out[-1])
        if total > limit:
            out.append("      ...")
            break
    return "\n".join(out)


def figures_near(bid, name, line, reach=6):
    """Figures whose macro call lies within `reach` lines of the hit."""
    found = []
    for slot in figure_slots(bid, name):
        if slot["line"] - reach <= line <= slot["line_end"] + reach:
            for path in slot["paths"]:
                info = figure_info(bid, path)
                info.update({"ref_file": name, "ref_line": slot["line"], "macro": slot["macro"],
                             "call": slot["call"], "caption": slot["captions"][0] if slot["captions"] else ""})
                found.append(info)
    return found


def locate_typeset(bid, page, rect, text="", size=None):
    """Source locations for a rectangle on a typeset page (rect in page fractions,
    size = page size in bp)."""
    x0, y0, x1, y1 = rect["x"], rect["y"], rect["x"] + rect["w"], rect["y"] + rect["h"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    points = [(cx, cy), (x0 + (x1 - x0) * 0.15, y0 + (y1 - y0) * 0.15), (x1 - (x1 - x0) * 0.15, y1 - (y1 - y0) * 0.15),
              (cx, y0 + (y1 - y0) * 0.15), (cx, y1 - (y1 - y0) * 0.15)]
    merged = set()
    for x, y in points:
        merged.update(synctex_lines(bid, page, x, y, size))
    hits, seen, order = [], set(), []
    for x, y in points:                      # the centre of the rectangle is the primary hit
        for m in synctex_lines(bid, page, x, y, size):
            if m not in order:
                order.append(m)
    spans = {}
    for m in order:
        loc = source_of_line(bid, m)
        if not loc or loc in seen:
            continue
        seen.add(loc)
        name, line = loc
        if name not in spans:
            spans[name] = text_lines(bid, name, text) if text else None
        span = spans[name]
        hit = {"file": name, "path": f"books/{bid}/tex/{name}.tex", "line": line,
               "line_end": line, "snippet": snippet(bid, name, line, line), "figures": figures_near(bid, name, line)}
        if span and span[0] - 3 <= line <= span[1] + 3:
            hit["line"], hit["line_end"] = span
            hit["snippet"] = snippet(bid, name, span[0], span[1])
        hits.append(hit)
    if hits:
        hits[0]["primary"] = True
    if not hits and text:
        # no synctex (book built before the line map existed): search the text directly
        for path in sorted((book_dir(bid) / "tex").glob("*.tex")):
            if not re.match(r"^\d{2,3}_", path.stem):
                continue
            span = text_lines(bid, path.stem, text)
            if span:
                hits.append({"file": path.stem, "path": f"books/{bid}/tex/{path.stem}.tex", "line": span[0], "line_end": span[1],
                             "snippet": snippet(bid, path.stem, span[0], span[1]),
                             "figures": figures_near(bid, path.stem, span[0], reach=0) + figures_near(bid, path.stem, span[1], reach=0)})
                break
    return {"page": page, "hits": hits}


# ---------------------------------------------------------------- scan -> figure

def locate_original(bid, page, rect):
    """Figures of source_map.json on a scan page that meet the selected rectangle."""
    out = []
    for png, src in (source_map(bid).get("referenced_figures_source") or {}).items():
        if src.get("source_pdf_page") != page or not src.get("bbox_per_mille"):
            continue
        bx0, by0, bx1, by1 = [v / 1000 for v in src["bbox_per_mille"]]
        ix = max(0, min(bx1, rect["x"] + rect["w"]) - max(bx0, rect["x"]))
        iy = max(0, min(by1, rect["y"] + rect["h"]) - max(by0, rect["y"]))
        if ix * iy <= 0:
            continue
        info = figure_info(bid, png)
        info["overlap"] = round(ix * iy / max(1e-9, rect["w"] * rect["h"]), 3)
        info["refs"] = figure_refs(bid, info["name"])
        if info["refs"]:  # the first place that includes the figure, as the typeset-side lookup reports it
            first = info["refs"][0]
            info.update({"ref_file": first["file"], "ref_line": first["line"], "macro": first["macro"], "call": first["call"]})
        out.append(info)
    out.sort(key=lambda f: -f["overlap"])
    return {"page": page, "figures": out}
