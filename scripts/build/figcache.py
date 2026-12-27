#!/usr/bin/env python3
r"""Pre-render the TikZ figure sources of a book to PDF so builds can include them.

Every figure that reaches \zxswfiggraphic (template/zxsw.sty) as ``tikz/<name>`` is
typeset once with the same class options and zxsw preamble as the book and
cached under ``build/<id>/figcache/``; later passes and builds include the
cached pages instead of running TikZ again.

Figures are grouped into fixed chunks by a hash of their name (so adding or
removing a figure never moves other figures between chunks) and every chunk is
compiled into ONE multi-page PDF, one figure per page.  xdvipdfmx shares the
embedded font subsets between all pages it imports from the same file, so the
final book stays nearly as small as with in-document rendering, and editing one
figure only re-rendenders its own chunk.  A chunk is rendered again when any of
its figure sources, zxsw.sty or the bundled fonts change (hash key).

The exact size of every picture box (in scaled points) is recorded next to the
chunk so that \zxswfigcached in zxsw.sty can reproduce the very same box
dimensions as the in-document rendering; the PDF page boxes are not precise
enough for that (xdvipdfmx rounds them to 0.01bp).

Multi-line TikZ nodes take their line spacing from \baselineskip at the call
site, and \@parboxrestore resets that to \normalbaselineskip inside the
minipages/parboxes used by \zxswfigpair, \zxswfigtriple, the wrap and block
macros (or by hand-written minipages).  Every figure is therefore rendered twice
per chunk, once with the body \baselineskip ("b") and once with
\normalbaselineskip ("p"), in two separate xelatex runs per chunk (a figure
may define named patterns or macros, which cannot be declared twice in one
document); zxsw.sty picks the page matching the current \baselineskip and
typesets figures in any other context inline.  Figures that
fail to render standalone stay unmapped and fall back to in-document rendering.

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

ROOT = Path(__file__).resolve().parents[2]

# Bump when the rendering rules below change, so every cached PDF is redone.
WRAPPER_VERSION = "6"
CHUNKS = 16
VARIANTS = ("b", "p")

FIG_REF_RE = re.compile(r"\{tikz/([A-Za-z0-9_./-]+)\}")

# Per figure: typeset in an \hbox exactly like \resizebox does in the book, report the
# box size, then ship the box alone on a page of its own size (XeTeX puts the page's
# bottom-left corner at the box reference point).
FIG_BLOCK = (
    "\\setbox0=\\hbox{\\ignorespaces\\input{@ref@}\\unskip}%\n"
    "\\typeout{ZXSWBOX @var@ @ref@ \\number\\wd0/\\number\\ht0/\\number\\dp0}%\n"
    "\\hoffset=-1in \\voffset=-1in \\pdfpagewidth=\\wd0 \\pdfpageheight=\\dimexpr\\ht0+\\dp0\\relax\n"
    "\\shipout\\box0\n"
)
PARBOX_SETUP = "\\baselineskip=\\normalbaselineskip\\relax\n"
WRAPPER = (
    "\\documentclass[twoside,openany,fontset=none,UTF8]{ctexart}\n"
    "\\usepackage{zxsw}\n"
    "\\begin{document}\n"
    "%s"
    "\\end{document}\n"
)

BOX_RE = re.compile(r"^ZXSWBOX ([bp]) (\S+) (\d+)/(\d+)/(\d+)\s*$", re.M)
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
    h.update((ROOT / "template" / "zxsw.sty").read_bytes())
    fonts = [f for f in (ROOT / "fonts").iterdir() if f.suffix.lower() in FONT_SUFFIXES]
    for f in sorted(fonts):
        st = f.stat()
        h.update(f"{f.name}:{st.st_size}:{st.st_mtime_ns};".encode())
    return h.digest()


def _chunk_of(ref: str) -> str:
    return hashlib.sha1(ref.encode()).hexdigest()[:1]


def _render_variant(bbuild: Path, chunk: str, var: str, refs: list, key: str, timeout: int):
    """Render one chunk for one baselineskip variant.

    Returns (chunk, var, {ref: (page, wd, ht, dp)} or None, failures, seconds).
    """
    t0 = time.time()
    try:
        return _compile_variant(bbuild, chunk, var, refs, key, timeout, t0)
    except Exception as exc:  # unexpected I/O or process errors: fall back to in-document rendering
        return chunk, var, None, [f"chunk {chunk} ({var}): {type(exc).__name__}: {exc}"], time.time() - t0


def _compile_variant(bbuild: Path, chunk: str, var: str, refs: list, key: str, timeout: int, t0: float):
    cache_dir = bbuild / "figcache"
    tmp_rel = Path("figcache") / "tmp" / f"{chunk}.{key[:8]}.{var}"
    tmp = bbuild / tmp_rel
    tmp.mkdir(parents=True, exist_ok=True)
    body = (PARBOX_SETUP if var == "p" else "") + "".join(FIG_BLOCK.replace("@ref@", ref).replace("@var@", var) for ref in refs)
    (tmp / "figs.tex").write_text(WRAPPER % body, encoding="utf-8")
    try:
        proc = subprocess.run(
            ["xelatex", "-interaction=nonstopmode", "-halt-on-error",
             f"-output-directory={tmp_rel}", f"{tmp_rel}/figs.tex"],
            cwd=str(bbuild), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp, ignore_errors=True)
        return chunk, var, None, [f"chunk {chunk} ({var}, {len(refs)} figures incl. {refs[0]}): timeout after {timeout}s"], time.time() - t0
    log_path = tmp / "figs.log"
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else proc.stdout
    pdf = tmp / "figs.pdf"
    boxes = {m.group(2): m.groups()[2:] for m in BOX_RE.finditer(log) if m.group(1) == var}
    missing = [ref for ref in refs if ref not in boxes]
    if proc.returncode != 0 or "\n!" in log or not pdf.exists() or missing:
        m = re.search(r"\n! .*", log)
        err = m.group(0).strip() if m else f"xelatex exited with status {proc.returncode}"
        opened = re.findall(r"\((?:\./)?(tikz/[^\s()]+)", log[:m.start()] if m else log)
        if opened:
            err += f" (while typesetting {opened[-1]})"
        if missing:
            err += f" (no box size for {', '.join(missing[:3])}{'...' if len(missing) > 3 else ''})"
        shutil.rmtree(tmp, ignore_errors=True)
        return chunk, var, None, [f"chunk {chunk} ({var}, {len(refs)} figures incl. {refs[0]}): {err}"], time.time() - t0
    pdf_rel = Path("figcache") / f"figs-{chunk}.{key}.{var}.pdf"
    size_rel = Path("figcache") / f"figs-{chunk}.{key}.{var}.size"
    os.replace(pdf, bbuild / pdf_rel)
    sizes, failed = {}, []
    for page, ref in enumerate(refs, 1):
        wd, ht, dp = boxes[ref]
        if dp != "0":  # a baseline-shifted picture would be clipped on its own page
            failed.append(f"{ref}: picture has depth {dp}sp")
            continue
        sizes[ref] = (str(page), wd, ht, dp)
    (bbuild / size_rel).write_text("".join(
        f"{ref} {page} {wd} {ht} {dp}\n" for ref, (page, wd, ht, dp) in sorted(sizes.items())))
    shutil.rmtree(tmp, ignore_errors=True)
    for old in cache_dir.glob(f"figs-{chunk}.*.{var}.pdf"):
        if old != bbuild / pdf_rel:
            old.unlink()
            old.with_suffix(".size").unlink(missing_ok=True)
    return chunk, var, sizes, failed, time.time() - t0


def ensure_figure_cache(bdir: Path, bbuild: Path, refs, jobs: int, timeout: int, log=None):
    """Make sure every referenced figure has a current cached page for each baselineskip variant.

    Returns (mapping ref -> {variant: (pdf path relative to bbuild, page, width, height, depth)},
    failures, number of rendered chunk variants, seconds).  Pending variants are rendered in
    parallel by up to `jobs` xelatex processes.
    """
    cache_dir = bbuild / "figcache"
    env = _environment_signature()
    sources = {ref: (bdir / f"{ref}.tex").read_bytes() for ref in refs if (bdir / f"{ref}.tex").exists()}
    chunks = {}
    for ref in sorted(sources):
        chunks.setdefault(_chunk_of(ref), []).append(ref)
    mapping, pending, keys = {}, [], {}
    for chunk, crefs in sorted(chunks.items()):
        h = hashlib.sha1(env)
        for ref in crefs:
            h.update(ref.encode())
            h.update(sources[ref])
        key = h.hexdigest()[:12]
        keys[chunk] = key
        for var in VARIANTS:
            pdf_rel = Path("figcache") / f"figs-{chunk}.{key}.{var}.pdf"
            size_rel = Path("figcache") / f"figs-{chunk}.{key}.{var}.size"
            if (bbuild / pdf_rel).exists() and (bbuild / size_rel).exists():
                for line in (bbuild / size_rel).read_text().splitlines():
                    ref, page, wd, ht, dp = line.split()
                    mapping.setdefault(ref, {})[var] = (str(pdf_rel), page, wd, ht, dp)
            else:
                pending.append((chunk, var))
    if not pending:
        _prune_stale(cache_dir, chunks, keys)
        return mapping, [], 0, 0.0

    cache_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(cache_dir / "tmp", ignore_errors=True)
    if log:
        log(f"figcache: rendering {len(pending)} chunk variant(s) ({len(chunks)} chunks) with {jobs} worker(s)")
    failures = []
    t0 = time.time()
    workers = max(1, min(jobs, len(pending)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for chunk, var, sizes, errors, _ in ex.map(
                lambda cv: _render_variant(bbuild, cv[0], cv[1], chunks[cv[0]], keys[cv[0]], timeout), pending):
            failures.extend(errors)
            if sizes is not None:
                pdf_rel = str(Path("figcache") / f"figs-{chunk}.{keys[chunk]}.{var}.pdf")
                for ref, entry in sizes.items():
                    mapping.setdefault(ref, {})[var] = (pdf_rel,) + tuple(entry)
    sec = time.time() - t0
    _prune_stale(cache_dir, chunks, keys)
    if log:
        failed = f", {len(failures)} figure(s) rendered inline instead" if failures else ""
        log(f"figcache: {len(pending)} chunk variant(s) rendered in {sec:.1f}s{failed}")
        for f in failures:
            log(f"figcache: {f}")
    return mapping, failures, len(pending), sec


def _prune_stale(cache_dir: Path, chunks: dict, keys: dict) -> None:
    """Drop cached files left behind by earlier wrapper versions or figure sets."""
    if not cache_dir.exists():
        return
    keep = {f"figs-{chunk}.{keys[chunk]}.{var}.{ext}"
            for chunk in chunks for var in VARIANTS for ext in ("pdf", "size")}
    for old in cache_dir.iterdir():
        if old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
        elif old.suffix in (".pdf", ".size") and old.name not in keep:
            old.unlink()


def write_figure_map(bbuild: Path, mapping) -> None:
    lines = ["% generated by scripts/build/figcache.py - tikz/<name>.tex -> cached PDF page and box size (sp);",
             "% keys end in |b (body \\baselineskip) or |p (\\normalbaselineskip, i.e. inside minipages)"]
    lines += [f"\\zxswfigcachemap{{{ref}|{var}}}{{{pdf}}}{{{page}}}{{{wd}}}{{{ht}}}{{{dp}}}"
              for ref, variants in sorted(mapping.items())
              for var, (pdf, page, wd, ht, dp) in sorted(variants.items())]
    (bbuild / "zxswfigmap.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
