# Figure Vectorization Pipeline (Raster / Vector PDF to TikZ)

This toolkit converts the scanned figure slots in `books/<id>/tex/` into pure-vector TikZ `.tex` files stored under `books/<id>/tikz/<slot_id>.tex` (slot ids are the figure file names `dig_p<page>_<n>`, see `scripts/tools/rename_figures.py`), and points the LaTeX figure macros at them.

## How integration works

- `template/zxsw.sty` defines `\zxswfiggraphic{width}{path}`. When a path argument in `\zxswfig`, `\zxswfigpair`, `\zxswfigtriple`, `\zxswwrapr` or `\zxswwrapl` is extensionless (for example `tikz/part_01_s000`) and `<path>.tex` exists, the figure is typeset directly as scaled TikZ via `\resizebox`; otherwise it falls back to `\includegraphics[width=...]{<path>}`.
- `scripts/build/build_book.py` symlinks `books/<id>/tikz` into `build/<id>/tikz` before compiling, so `\input` inside TikZ figures resolves per book in isolated build directories.
- Unconverted slots can safely keep their original raster `figures/*.png` path. Original raster figure files in `books/<id>/figures/` are kept untouched for provenance.

## Files

- `common.py` — brace-aware parser for all figure macros (`iter_figure_slots`), per-book slot manifest generator (`scan_book_slots`, preserving original image provenance across re-scans), safe path-argument-only rewriter (`rewrite_book_slots`), Unicode math-text to LaTeX conversion, and an SVG path `d` parser / TikZ converter.
- `pdf_to_tikz.py` — decompiles vector figures from `original_pdfs/32_重排版.pdf` (a reference LaTeX typeset of book `32` whose figures are mostly native vector paths with embedded PDF clip scissor rects and native 7.5bp text labels). Uses `page.get_drawings(extended=True)` to track active `clip` scissor rectangles and emits native TikZ `\begin{scope}\clip ...\n...\end{scope}` groups, Bézier `\draw`/`\fill` commands and LaTeX `\node` labels; falls back to extracting embedded raster images for reference slots that are raster.
- `raster_to_tikz.py` — converts blurry raster figure images to compact TikZ: OpenCV grayscale smoothing + Otsu binarization + ink bounding-box trim + small speckle removal, optional tesseract `eng` high-confidence isolated letter/digit label replacement (skipped where Hough line segments cross the label box), contour extraction (`RETR_CCOMP`) with `approxPolyDP` simplification and `--cycle` closed subpaths grouped by outer/hole units into `\path[fill=black,even odd rule]` commands (integer pixel coordinates with `x=...mm,y=...mm` unit scaling).
- `preview.py` — compiles side-by-side comparison sheets (left = original raster, right = compiled TikZ `.tex`) using `xelatex` in an isolated directory, rasterizes them to `sheet_XXX.png` via PyMuPDF, and writes `sheets_index.json` (sheet -> slot IDs) plus a `missing_chars` report for visual review by agents.
- `apply_refs.py` — idempotently rewrites figure path arguments in `books/<id>/tex/part_*.tex` to `tikz/<slot_id>` only for slots whose `.tex` file exists, and prints how many non-TikZ slots remain.

## Intermediate and output locations

- Per-book slot manifest: `build/vec_work/<id>/manifest.json` (git-ignored via `/build/`). Fields: `slot_id`, `part`, `macro`, `path_value` (original image reference), `current_tex_ref`, `orig_image` (absolute path to raster source), `tikz_base` (`tikz/<slot_id>`), `tikz_tex`, `caption`.
- Generated TikZ sources (tracked in Git): `books/<id>/tikz/<slot_id>.tex`; the slot id is the stem of the figure file (`dig_p<page>_<n>`), so a TikZ file keeps the name of the raster crop it replaces.
- Intermediate caches, OCR images, preview sheets: `build/vec_work/<id>/...` (git-ignored).

## Dependencies

Python 3.10+ packages in `requirements.txt` plus external CLIs `potrace` and `tesseract` (`eng` language data).

Recreate an environment if needed:

```bash
python3 -m venv .venv-vectorize
.venv-vectorize/bin/pip install -r scripts/tools/vectorize/requirements.txt
# brew install potrace tesseract   # macOS; apt equivalents on Linux
```

(For full book compilation, only Python standard library + `xelatex` + `gs` are needed — see root `README.md`.)

## Per-book workflow

```bash
PY=.venv-vectorize/bin/python   # or an existing venv with requirements installed

# 1. Raster batch conversion (convert only slots without an existing .tex; never overwrites manual edits)
$PY scripts/tools/vectorize/raster_to_tikz.py <id> --workers 3 --only-missing

# Re-run specific slots with different settings without touching manual edits elsewhere:
$PY scripts/tools/vectorize/raster_to_tikz.py <id> --slots-file flagged_ids.txt --no-ocr

# 2. Side-by-side visual review sheets (4, 6 or 9 pairs per landscape page)
$PY scripts/tools/vectorize/preview.py <id> --per-page 9 --dpi 100
$PY scripts/tools/vectorize/preview.py <id> --per-page 4 --slots-file fixed_ids.txt --out-dir build/vec_work/<id>/preview_fixed

# 3. Rewrite figure path arguments in part_*.tex for slots that now have a .tex file
python3 scripts/tools/vectorize/apply_refs.py <id>

# 4. Full 3-pass book build verification
python3 scripts/build/build_book.py <id>
```

TikZ conventions: every `.tex` is a standalone `\begin{tikzpicture}[x=...,y=...]...\end{tikzpicture}` (plus unique prefixed `\definecolor` definitions above it if custom colors are needed); connect polygon vertices with explicit `--`; math labels use `$...$` (`$\alpha$` etc.) and Chinese labels are plain CJK text in node braces.

## Practical notes from converting all 48 volumes

- **Vector sources and provenance tiers**:
  - Book `32`: figures decompiled from the all-vector reference PDF `original_pdfs/32_重排版.pdf` (`extract_lib.py` in the book's work directory, handling PDF clipping scopes and native labels), with embedded-raster exceptions traced to TikZ.
  - Book `01`: figures redrawn from the higher-resolution images in `original_pdfs/01.epub` as clean semantic TikZ.
  - Remaining volumes: converted from the existing scanned figure crops with `raster_to_tikz.py` and then visually reviewed side by side against the originals. Where contour tracing degraded the figure (dashed auxiliary lines turned solid, letters turned into hollow outlines, Chinese labels mangled by `eng`-only OCR, chess/grid/board layouts, flowcharts and circuit diagrams), slots were redrawn by hand-written parametric TikZ (often generated by Python geometry scripts that compute intersections, centres, tangents and reflections exactly) or re-traced with `--no-ocr` to preserve original glyph outlines. Continuum-tone photographs (portraits, early computer rooms, electron micrographs) are intentionally left as original PNGs.
- **Custom figure macros outside `common.py`'s default macro list**: scan `books/<id>/tex/` with `grep -rhoE '\\zxswfig[A-Za-z]*' books/<id>/tex/*.tex | sort | uniq -c` and `grep -rn 'figures/' books/<id>/tex/`. Volume-local wrappers such as `\zxswfigpII` / `\zxswfigpairpII` (book `06`), `\zxswfigPartIV` (book `03`) and `\zxswfigpartb` (book `23`) were converted and their call-site paths rewritten too. If a wrapper definition calls `\includegraphics` directly on its path argument, change that inner line to `\zxswfiggraphic{<width expr>}{<path arg>}` so extensionless `tikz/...` paths resolve to `.tex`.
- **Never point `\includegraphics` at `tikz/...`**: after `apply_refs.py`, run `grep -rn "includegraphics.*tikz/" books/<id>/tex/`. Any native `\includegraphics` (e.g. inside hand-built `minipage` blocks or `tabular` cells) must be changed to `\zxswfiggraphic{<original width>}{tikz/...}` or TeX will try to read the `.tex` file as an image.
- **Do not blind-overwrite hand-edited files**: once slots have been manually redrawn or fixed, never run `raster_to_tikz.py --overwrite` without `--slots-file` restricting it to the specific slots you want regenerated.
- **Intentionally retained PNG whitelist** (the only non-TikZ figure references left in `tex/` after completion, besides any small volume-specific photo set reported by the converter): photographs and severely illegible historical diagrams whose captions identify them as such; these are listed in the root `README.md`.
