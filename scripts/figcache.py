#!/usr/bin/env python3
r"""Pre-render the TikZ figure sources of a book to PDF so builds can include them.

Every figure that reaches \zxswfiggraphic (styles/zxsw.sty) as ``tikz/<name>`` is
compiled once as a standalone page that uses the same class options and zxsw
preamble as the book, cached under ``build/<id>/figcache/`` and included by
xelatex on every later pass and build.  The cache file name carries a hash of
the figure source, zxsw.sty and the bundled font files, so a figure is rendered
again only when one of them changes.  Figures that fail to render standalone
stay unmapped and fall back to the normal in-document rendering.

The exact size of the picture box (in scaled points) is recorded together with
the PDF so that \zxswfigcached in zxsw.sty can reproduce the very same box
dimensions as the in-document rendering; the PDF page box itself is not
precise enough (xdvipdfmx rounds it to 0.01bp).

Dependencies: Python 3.9+ (standard library only) and xelatex.
"""

import hashlib
import os
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Bump when WRAPPER or the rendering rules change, so every cached PDF is redone.
WRAPPER_VERSION = "3"

FIG_REF_RE = re.compile(r"\{tikz/([A-Za-z0-9_./-]+)\}")

# The picture is typeset in an \hbox exactly like \resizebox does in the book, its
# size is reported on the terminal, then the box alone is shipped on a page of
# its own size (XeTeX: the page bottom-left corner is the box reference point).
WRAPPER = (
    "\\documentclass[twoside,openany,fontset=none,UTF8]{ctexart}\n"
    "\\usepackage{zxsw}\n"
    "\\begin{document}\n"
    "\\setbox0=\\hbox{\\ignorespaces\\input{@ref@}\\unskip}%\n"
    "\\typeout{ZXSWBOX \\number\\wd0/\\number\\ht0/\\number\\dp0}%\n"
    "\\hoffset=-1in \\voffset=-1in \\pdfpagewidth=\\wd0 \\pdfpageheight=\\dimexpr\\ht0+\\dp0\\relax\n"
    "\\shipout\\box0\n"
    "\\end{document}\n"
)

BOX_RE = re.compile(r"^ZXSWBOX (\d+)/(\d+)/(\d+)\s*$", re.M)

FONT_SUFFIXES = (".ttf", ".otf", ".ttc")


def collect_figure_refs(text: str) -> list:
    """Return the tikz/... paths referenced as macro arguments in the merged body, in order."""
    refs = []
    for m in FIG_REF_RE.finditer(text):
        ref = "tikz/" + m.group(1)
        if ref not in refs:
            refs.append(ref)
    return refs


def _environment_signature() -> bytes:
    h = hashlib.sha1()
    h.update(WRAPPER_VERSION.encode())
    h.update((ROOT / "styles" / "zxsw.sty").read_bytes())
    fonts = [f for f in (ROOT / "fonts").iterdir() if f.suffix.lower() in FONT_SUFFIXES]
    for f in sorted(fonts):
        st = f.stat()
        h.update(f"{f.name}:{st.st_size}:{st.st_mtime_ns};".encode())
    return h.digest()


def _cache_name(ref: str) -> str:
    return ref[len("tikz/"):].replace("/", "__")


def _render_one(bbuild: Path, ref: str, key: str, timeout: int):
    """Render one figure. Returns (ref, (pdf path, wd, ht, dp) or None, error or None, seconds)."""
    t0 = time.time()
    try:
        return _render_figure(bbuild, ref, key, timeout, t0)
    except Exception as exc:  # unexpected I/O or process errors: fall back to in-document rendering
        return ref, None, f"{type(exc).__name__}: {exc}", time.time() - t0


def _render_figure(bbuild: Path, ref: str, key: str, timeout: int, t0: float):
    cache_dir = bbuild / "figcache"
    tmp_rel = Path("figcache") / "tmp" / f"{_cache_name(ref)}.{key[:8]}"
    tmp = bbuild / tmp_rel
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "fig.tex").write_text(WRAPPER.replace("@ref@", ref), encoding="utf-8")
    try:
        proc = subprocess.run(
            ["xelatex", "-interaction=nonstopmode", "-halt-on-error",
             f"-output-directory={tmp_rel}", f"{tmp_rel}/fig.tex"],
            cwd=str(bbuild), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp, ignore_errors=True)
        return ref, None, f"timeout after {timeout}s", time.time() - t0
    log_path = tmp / "fig.log"
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else proc.stdout
    pdf = tmp / "fig.pdf"
    box = BOX_RE.search(log)
    if proc.returncode != 0 or "\n!" in log or not pdf.exists() or box is None:
        m = re.search(r"\n! .*", log)
        err = m.group(0).strip() if m else f"xelatex exited with status {proc.returncode}, box size missing={box is None}"
        shutil.rmtree(tmp, ignore_errors=True)
        return ref, None, err, time.time() - t0
    if box.group(3) != "0":  # a baseline-shifted picture would be clipped on its own page
        shutil.rmtree(tmp, ignore_errors=True)
        return ref, None, f"picture has depth {box.group(3)}sp", time.time() - t0
    wd, ht, dp = box.groups()
    dst_rel = Path("figcache") / f"{_cache_name(ref)}.{key}.pdf"
    os.replace(pdf, bbuild / dst_rel)
    (bbuild / dst_rel).with_suffix(".size").write_text(f"{wd} {ht} {dp}\n")
    shutil.rmtree(tmp, ignore_errors=True)
    for old in cache_dir.glob(f"{_cache_name(ref)}.*.pdf"):
        if old != bbuild / dst_rel:
            old.unlink()
            old.with_suffix(".size").unlink(missing_ok=True)
    return ref, (str(dst_rel), wd, ht, dp), None, time.time() - t0


def ensure_figure_cache(bdir: Path, bbuild: Path, refs, jobs: int, timeout: int, log=None):
    """Make sure every referenced figure has a current cached PDF.

    Returns (mapping ref -> (pdf path relative to bbuild, width, height, depth in sp),
    failures, rendered count, seconds).  Rendering runs in parallel with `jobs` xelatex
    processes.
    """
    cache_dir = bbuild / "figcache"
    env = _environment_signature()
    mapping, pending, keys = {}, [], {}
    for ref in refs:
        src = bdir / f"{ref}.tex"
        if not src.exists():
            continue
        h = hashlib.sha1(env)
        h.update(src.read_bytes())
        key = h.hexdigest()[:12]
        keys[ref] = key
        pdf_rel = Path("figcache") / f"{_cache_name(ref)}.{key}.pdf"
        size_rel = pdf_rel.with_suffix(".size")
        if (bbuild / pdf_rel).exists() and (bbuild / size_rel).exists():
            wd, ht, dp = (bbuild / size_rel).read_text().split()
            mapping[ref] = (str(pdf_rel), wd, ht, dp)
        else:
            pending.append(ref)
    if not pending:
        return mapping, [], 0, 0.0

    cache_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(cache_dir / "tmp", ignore_errors=True)
    if log:
        log(f"figcache: rendering {len(pending)} figure(s) with {jobs} worker(s)")
    failures = []
    t0 = time.time()
    workers = max(1, min(jobs, len(pending)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for ref, entry, err, _ in ex.map(lambda r: _render_one(bbuild, r, keys[r], timeout), pending):
            if entry is None:
                failures.append(f"{ref}: {err}")
            else:
                mapping[ref] = entry
    sec = time.time() - t0
    if log:
        failed = f", {len(failures)} failed -> rendered inline" if failures else ""
        log(f"figcache: {len(pending) - len(failures)} figure(s) rendered in {sec:.1f}s{failed}")
        for f in failures:
            log(f"figcache: {f}")
    return mapping, failures, len(pending) - len(failures), sec


def write_figure_map(bbuild: Path, mapping) -> None:
    lines = ["% generated by scripts/figcache.py - tikz/<name>.tex -> pre-rendered PDF and its box size (sp)"]
    lines += [f"\\zxswfigcachemap{{{ref}}}{{{pdf}}}{{{wd}}}{{{ht}}}{{{dp}}}"
              for ref, (pdf, wd, ht, dp) in sorted(mapping.items())]
    (bbuild / "zxswfigmap.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
