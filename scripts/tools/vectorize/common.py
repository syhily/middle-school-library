#!/usr/bin/env python3
"""Shared helpers for converting book figure slots to TikZ (.tex) figures.

Pure standard library for path parsing/rewriting; optional cv2/potrace used in raster_to_tikz.py.
"""
import argparse
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORK_ROOT = ROOT / "build" / "vec_work"

FIG_MACROS = {
    "zxswfig": (3, 1),          # (num_args, path_arg_index)
    "zxswfigpair": (4, None),   # pair: path args at indices 0, 2
    "zxswfigtriple": (6, None), # triple: path args at indices 0, 2, 4
    "zxswwrapr": (3, 1),
    "zxswwrapl": (3, 1),
    "includegraphics": (1, 0),
}

MACRO_RE = re.compile(r"\\(zxswfigtriple|zxswfigpair|zxswwrapr|zxswwrapl|zxswfig|includegraphics)\b")


def _skip_ws(text, pos):
    while pos < len(text) and text[pos].isspace():
        pos += 1
    return pos


def _read_braced(text, pos):
    pos = _skip_ws(text, pos)
    if pos >= len(text) or text[pos] != "{":
        raise ValueError(f"expected '{{' at {pos}")
    depth = 0
    start = pos
    while pos < len(text):
        ch = text[pos]
        if ch == "\\":
            pos += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:pos], pos + 1
        pos += 1
    raise ValueError(f"unclosed brace at {start}")


def iter_figure_slots(text):
    """Yield dicts describing each figure slot in a .tex source string.

    Each slot has start/end offsets of the full macro call (or includegraphics call),
    macro name, list of (arg_index, value, val_start, val_end) for path arguments, and all args.
    """
    for m in MACRO_RE.finditer(text):
        name = m.group(1)
        # includegraphics optional [..]
        pos = m.end()
        if name == "includegraphics":
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] == "[":
                while pos < len(text) and text[pos] != "]":
                    pos += 1
                pos += 1
        nargs, path_idx = FIG_MACROS[name]
        args = []
        path_args = []
        try:
            for ai in range(nargs):
                a, end_pos = _read_braced(text, pos)
                a_start = end_pos - len(a) - 1
                args.append((a, a_start, end_pos - 1))
                is_path = (path_idx is not None and ai == path_idx) or (
                    name == "zxswfigpair" and ai in (0, 2)
                ) or (name == "zxswfigtriple" and ai in (0, 2, 4))
                if is_path:
                    # skip non-figure macro parameters like literal #1
                    if not a.strip().startswith("#"):
                        path_args.append((ai, a.strip(), a_start, end_pos - 1))
                pos = end_pos
            end_call = pos
            # advance end_call to after last arg
            end_call = max(e for _, _, e in args) + 1
        except ValueError:
            continue
        if not path_args:
            continue
        captions = []
        if name in ("zxswfig", "zxswwrapr", "zxswwrapl"):
            captions = [args[2][0]]
        elif name == "zxswfigpair":
            captions = [args[1][0], args[3][0]]
        elif name == "zxswfigtriple":
            captions = [args[1][0], args[3][0], args[5][0]]
        yield {
            "macro": name,
            "start": m.start(),
            "end": end_call,
            "args": [a for a, _, _ in args],
            "path_args": path_args,
            "captions": captions,
        }


def resolve_book_image_path(bid, rel):
    bdir = ROOT / "books" / bid
    cand = bdir / rel
    if cand.exists():
        return cand.resolve()
    if not rel.startswith("figures/") and (bdir / "figures" / rel).exists():
        return (bdir / "figures" / rel).resolve()
    # try with .png appended
    if (bdir / (rel + ".png")).exists():
        return (bdir / (rel + ".png")).resolve()
    return None


def source_files(book_dir):
    """TeX source files of a book in reading order: 00_front.tex, 01_chapter.tex, ..."""
    found = []
    for p in (book_dir / "tex").glob("*.tex"):
        m = re.match(r"^(\d{2,3})_", p.stem)
        if m:
            found.append((int(m.group(1)), p))
    return [p for _, p in sorted(found)]


def scan_book_slots(bid):
    """Return list of slot entries per part file for book bid, with unique slot ids."""
    old_by_id = {}
    old_mp = WORK_ROOT / bid / "manifest.json"
    if old_mp.exists():
        try:
            old_by_id = {x["slot_id"]: x for x in json.loads(old_mp.read_text(encoding="utf-8"))}
        except Exception:
            old_by_id = {}
    out = []
    for fp in source_files(ROOT / "books" / bid):
        text = fp.read_text(encoding="utf-8")
        for k, slot in enumerate(iter_figure_slots(text)):
            for pidx in range(len(slot["path_args"])):
                ai, val, _, _ = slot["path_args"][pidx]
                # skip slots that are already tikz/<name> with matching .tex (still record for idempotency)
                img_path = resolve_book_image_path(bid, val)
                cap = slot["captions"][pidx] if pidx < len(slot["captions"]) else ""
                # Figure files are named dig_p<page>_<n> (scripts/tools/rename_figures.py); the
                # TikZ version of a crop shares its name, so the slot id is the file stem.
                stem = Path(val).name
                if val.startswith(("figures/", "tikz/")):
                    slot_id = stem[:-4] if stem.endswith(".png") else stem
                else:
                    slot_id = f"{fp.stem}_s{len(out):03d}"
                old = old_by_id.get(slot_id)
                if old and (not img_path or not str(val).startswith("figures/")):
                    if old.get("orig_image"):
                        img_path = Path(old["orig_image"])
                orig_path_val = (old["path_value"] if old and old.get("path_value", "").startswith("figures/") else val)
                out.append({
                    "slot_id": slot_id,
                    "part": fp.name,
                    "macro": slot["macro"],
                    "path_value": orig_path_val,
                    "current_tex_ref": val,
                    "caption": cap.strip(),
                    "orig_image": str(img_path) if img_path else None,
                    "tikz_base": f"tikz/{slot_id}",
                    "tikz_tex": str(ROOT / "books" / bid / "tikz" / f"{slot_id}.tex"),
                    "occurrence": len(out),
                })
    return out


def rewrite_book_slots(bid, mapping, only_tikz_names=None):
    """Rewrite image path arguments in the TeX sources to mapping[path_value] (new base path).

    mapping: dict original path_value -> new base path (e.g. 'tikz/dig_p012_001').
    Returns number of path arguments replaced.
    """
    replaced = 0
    for fp in source_files(ROOT / "books" / bid):
        text = fp.read_text(encoding="utf-8")
        edits = []
        for slot in iter_figure_slots(text):
            for ai, val, vs, ve in slot["path_args"]:
                v = val.strip()
                if v in mapping:
                    nv = mapping[v]
                    if nv != v:
                        edits.append((vs, ve, nv))
                        replaced += 1
        if edits:
            edits.sort(key=lambda e: e[0], reverse=True)
            for vs, ve, nv in edits:
                text = text[:vs] + nv + text[ve:]
            fp.write_text(text, encoding="utf-8")
    return replaced


# ---------------- Unicode math symbol -> LaTeX conversion ----------------

GREEK_MAP = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\varepsilon",
    "ϵ": r"\epsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "ϑ": r"\vartheta",
    "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu",
    "ξ": r"\xi", "ο": "o", "π": r"\pi", "ρ": r"\rho", "ϱ": r"\varrho", "σ": r"\sigma",
    "ς": r"\varsigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\varphi", "ϕ": r"\phi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Α": "A", "Β": "B", "Γ": r"\Gamma", "Δ": r"\Delta", "Ε": "E", "Ζ": "Z", "Η": "H",
    "Θ": r"\Theta", "Ι": "I", "Κ": "K", "Λ": r"\Lambda", "Μ": "M", "Ν": "N", "Ξ": r"\Xi",
    "Π": r"\Pi", "Ρ": "P", "Σ": r"\Sigma", "Τ": "T", "Υ": r"\Upsilon", "Φ": r"\Phi",
    "Χ": "X", "Ψ": r"\Psi", "Ω": r"\Omega",
}


def span_text_to_latex(raw):
    """Convert a PDF text span (possibly mathematical Unicode italic) into LaTeX for a TikZ node."""
    norm = unicodedata.normalize("NFKC", raw).strip()
    if not norm:
        return ""
    # Remove NBSP/ideographic spaces only if surrounding math
    has_cjk = bool(re.search(r"[一-鿿]", norm))
    if has_cjk:
        # Wrap contiguous non-CJK math-looking chunks in $...$
        def repl(m):
            seg = m.group(0)
            body = _mathify_ascii(seg)
            return f"${body}$"
        out = re.sub(r"[A-Za-z0-9α-ωΑ-Ω'′.,+\-−=<>()\[\] ]+", lambda m: repl(m) if re.search(r"[A-Za-zα-ωΑ-Ω]", m.group(0)) else m.group(0), norm)
        return out.strip()
    body = _mathify_ascii(norm)
    return f"${body}$"


def _mathify_ascii(s):
    s = s.replace("−", "-").replace("–", "-").replace("′", "'")
    out = []
    for ch in s:
        if ch in GREEK_MAP:
            g = GREEK_MAP[ch]
            out.append(g if g.startswith("\\") else g)
        elif "a" <= ch <= "z" or "A" <= ch <= "Z" or ch.isdigit() or ch in " '()+-=<>.,/[]|":
            out.append(ch)
        else:
            out.append(ch)
    # escape special latex chars minimally
    joined = "".join(out)
    return joined.strip()


# ---------------- SVG path parser (potrace output) -> TikZ ----------------

TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def parse_svg_path(d, transform_pt=(1.0, 0.0, 1.0, 0.0)):
    """Parse SVG path d into list of closed/open subpaths in viewBox user coordinates.

    Each subpath is list of segments: [('M', (x,y)), ('L', (x,y)), ('C', (c1x,c1y),(c2x,c2y),(x,y)), ('Z',)].
    transform_pt: (sx, tx, sy, ty) affine scale/translate to viewBox coordinates.
    """
    toks = TOKEN_RE.findall(d)
    subs = []
    cur = None
    start = None
    cx = cy = 0.0
    i = 0
    cmd = None
    n = len(toks)

    def nums(k):
        nonlocal i
        vals = [float(toks[i + j]) for j in range(k)]
        i += k
        return vals

    while i < n:
        t = toks[i]
        if re.fullmatch(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in ("Z", "z"):
                if cur is not None:
                    cur.append(("Z",))
                    subs.append(cur)
                    cur = None
                    cx, cy = start if start else (cx, cy)
                continue
        if cmd is None:
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            x, y = nums(2)
            if rel: x += cx; y += cy
            if cur is not None:
                subs.append(cur)
            cur = [("M", (x, y))]
            start = (x, y)
            cx, cy = x, y
            cmd = "l" if rel else "L"
        elif c == "L":
            x, y = nums(2)
            if rel: x += cx; y += cy
            if cur is None: cur = [("M", (cx, cy))]
            cur.append(("L", (x, y)))
            cx, cy = x, y
        elif c == "H":
            (x,) = nums(1)
            if rel: x += cx
            if cur is None: cur = [("M", (cx, cy))]
            cur.append(("L", (x, cy)))
            cx = x
        elif c == "V":
            (y,) = nums(1)
            if rel: y += cy
            if cur is None: cur = [("M", (cx, cy))]
            cur.append(("L", (cx, y)))
            cy = y
        elif c == "C":
            x1, y1, x2, y2, x, y = nums(6)
            if rel:
                x1 += cx; y1 += cy; x2 += cx; y2 += cy; x += cx; y += cy
            if cur is None: cur = [("M", (cx, cy))]
            cur.append(("C", (x1, y1), (x2, y2), (x, y)))
            cx, cy = x, y
        elif c == "S":
            x2, y2, x, y = nums(4)
            if rel: x2 += cx; y2 += cy; x += cx; y += cy
            if cur and cur[-1][0] == "C":
                px2, py2 = cur[-1][2]
                x1, y1 = 2 * cx - px2, 2 * cy - py2
            else:
                x1, y1 = cx, cy
            if cur is None: cur = [("M", (cx, cy))]
            cur.append(("C", (x1, y1), (x2, y2), (x, y)))
            cx, cy = x, y
        elif c == "Q":
            x1, y1, x, y = nums(4)
            if rel: x1 += cx; y1 += cy; x += cx; y += cy
            # convert quadratic to cubic
            c1x, c1y = cx + 2.0 / 3 * (x1 - cx), cy + 2.0 / 3 * (y1 - cy)
            c2x, c2y = x + 2.0 / 3 * (x1 - x), y + 2.0 / 3 * (y1 - y)
            if cur is None: cur = [("M", (cx, cy))]
            cur.append(("C", (c1x, c1y), (c2x, c2y), (x, y)))
            cx, cy = x, y
        else:
            # unsupported command; skip safely
            break
    if cur is not None:
        subs.append(cur)
    return subs


def subs_to_tikz_paths(subs, affine, close_all=False):
    """Convert parsed subpaths to a single TikZ path string using affine fn(x,y)->(X,Y).

    affine maps SVG viewBox coords to target TikZ mm coordinates. Consecutive coordinates are
    rounded to 2 decimals. Open subpaths still close if close_all (for filled potrace shapes).
    """
    parts = []
    for s in subs:
        if not s:
            continue
        seg_out = []
        for seg in s:
            if seg[0] == "M":
                x, y = affine(*seg[1])
                seg_out.append(f"({x:.2f},{y:.2f})")
            elif seg[0] == "L":
                x, y = affine(*seg[1])
                seg_out.append(f"--({x:.2f},{y:.2f})")
            elif seg[0] == "C":
                x1, y1 = affine(*seg[1])
                x2, y2 = affine(*seg[2])
                x, y = affine(*seg[3])
                seg_out.append(f"..controls({x1:.2f},{y1:.2f})and({x2:.2f},{y2:.2f})..({x:.2f},{y:.2f})")
            elif seg[0] == "Z":
                seg_out.append("--cycle")
        if not seg_out:
            continue
        last_closed = any(seg[0] == "Z" for seg in s)
        if (close_all or last_closed) and seg_out[-1] != "--cycle":
            seg_out.append("--cycle")
        parts.append(" ".join(seg_out))
    return parts


def run_cli():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("slots")
    p.add_argument("bid")
    p.add_argument("--write-manifest", action="store_true")
    args = ap.parse_args()
    if args.cmd == "slots":
        s = scan_book_slots(args.bid)
        print(json.dumps(s, ensure_ascii=False, indent=2))
        if args.write_manifest:
            w = WORK_ROOT / args.bid
            w.mkdir(parents=True, exist_ok=True)
            (w / "manifest.json").write_text(json.dumps(s, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_cli()
