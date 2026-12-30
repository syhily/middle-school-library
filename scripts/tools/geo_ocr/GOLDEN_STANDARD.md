# Golden Standard for Mathematical Figure Redrawing and Acceptance

**Mandatory for every model and subagent working on the Middle School Library figures.**

This document defines the required evidence, tools, repair workflow, and acceptance criteria. It applies to geometry extraction, TikZ generation, visual comparison, model-assisted redrawing, independent review, and book builds.

## 1. Objective and Non-Negotiable Rules

The objective is a TikZ rendering that faithfully reproduces the original book illustration while remaining mathematically consistent with the surrounding text.

Faithfulness includes:

- Geometry and topology.
- Endpoints, intersections, tangencies, centers, radii, and directions.
- Solid and dashed lines, arrows, marks, fills, and shading.
- Labels, mathematical notation, subfigures, and layout.
- Readability and absence of clipping or overlap.

The following rules are mandatory:

1. **Preserve correct work.** Do not modify a figure without a specific, evidenced defect.
2. **Inspect the actual images.** Source code, model confidence, OCR scores, and successful compilation are insufficient by themselves.
3. **Use candidates before writing.** Generate and evaluate candidate TikZ before changing `books/<id>/tikz/*.tex`.
4. **Use multiple kinds of evidence.** Geometry measurements, source text, full rendering, overlay comparison, independent review, and book builds have different roles.
5. **Do not accept model self-certification.** A model cannot approve its own output merely because it looks plausible.
6. **Do not force every figure through one recognizer.** Straight-line figures, circles, free curves, 3D diagrams, shaded illustrations, and photographs require different methods.
7. **Never hide unresolved defects.** Report every uncovered, failed, or review-needed stem explicitly.
8. **Do not modify existing work blindly.** Inspect current files and `git diff` before editing. Never overwrite another agent's or the user's work without evidence.
9. **No git mutation without explicit user authorization.** Do not commit, push, revert, reset, or clean existing work as part of this workflow.

## 2. Evidence Required for Every Figure

Before editing, collect and actually inspect:

1. `books/<id>/figures/<stem>.png`, the original crop.
2. `books/<id>/tikz/<stem>.tex`, the current source.
3. The current **complete rendering**, including labels, fills, shading, arrows, and line styles.
4. The original/TikZ side-by-side comparison and the blue overlay.
5. Nearby text, figure number, caption, and mathematical statements in `books/<id>/tex/`.
6. `books/<id>/source_map.json` when original-page provenance or crop coordinates are needed.
7. OCR geometry and text constraints when used, including their confidence and failure modes.

OCR output is candidate evidence, not ground truth. A model must not invent a mathematical relation from a blurry line or an uncertain label.

## 3. The Complete Toolchain

### 3.1 Source provenance and original-image inspection

| Tool | Purpose and appropriate use |
|---|---|
| `original_pdfs/<id>.pdf` and `books/<id>/source_map.json` | Verify the original page and crop provenance. Use when a crop or figure mapping is uncertain. |
| `pipeline/scripts/crop_fig.py` | Re-crop an illustration from the scanned page at 220 DPI using per-mille coordinates. This is an archived provenance utility, not an acceptance test. |
| `scripts/tools/render_pages.py` | Render selected pages of the typeset PDF or comparison sheets for visual review. It does not assess geometry. |
| `scripts/tools/review/server.py` (`make review`) | Original scan beside the typeset PDF, synchronized scrolling, SyncTeX source lookup, annotations, and copy-ready AI prompts. Use for independent human or model review. |
| `scripts/tools/review/locate.py` | Resolve a typeset position to its source TeX line, TikZ file, original crop, and original-page bounding box. Used by the review app. |

Example commands:

```bash
python3 scripts/tools/render_pages.py 07 --pages 1-3 --per-row 2
python3 scripts/tools/render_pages.py 07 --pages 7-10 --dpi 160 --per-row 2
make review
# or:
python3 scripts/tools/review/server.py --port 9000 --no-browser
```

### 3.2 Geometry extraction and numerical checks

| Tool | Purpose and limitations |
|---|---|
| `scripts/tools/geo_ocr/detect.py` | Fits straight lines, circles, vertices, strokes, and label candidates. Results require verification against the scan. |
| `scripts/tools/geo_ocr/construct.py` | Extracts nearby text context and midpoint/extension candidates; fits constrained coordinates and generates candidate TikZ. |
| `scripts/tools/geo_ocr/pdf_geometry.py` | Reads compiled PDF paths, text, lines, circles, and computes similarity registration and geometric differences. Registration errors must be reviewed separately from figure errors. |
| `scripts/tools/geo_ocr/cli.py extract` | Produces geometry JSON and a TikZ candidate for straight-line/circle figures. |
| `scripts/tools/geo_ocr/cli.py verify` | Compiles the current or candidate TikZ and performs geometry checks. This is supporting evidence, not final acceptance. |
| `scripts/tools/geo_ocr/cli.py audit` | Triages figures by detector score. It is not a correction workflow and does not establish completion. |
| `scripts/tools/geo_ocr/cli.py compare` | Compares current, GDP/Qwen-assisted, and direct-model outputs through the same compiled geometry checks. |
| `scripts/tools/geo_ocr/cli.py extended` | Evaluates PGDPNet and DeTikZify candidates; `--mps` enables macOS Metal and `--reuse` avoids repeated inference. Model output is only a candidate. |

The interpreter wrapper `scripts/tools/geo_ocr/python.sh` uses `GEO_OCR_PYTHON` when set, then `.venv-vectorize/bin/python` when present, then `python3`. It works from any checkout without machine-specific `/tmp` paths.

Examples:

```bash
scripts/tools/geo_ocr/python.sh scripts/tools/geo_ocr/cli.py extract 07 dig_p013_001
$PY scripts/tools/geo_ocr/cli.py verify  07 dig_p013_001
$PY scripts/tools/geo_ocr/cli.py extended 07 dig_p013_001 --mps --reuse
$PY scripts/tools/geo_ocr/cli.py audit 07 --limit 10
```

#### Measurement pitfalls observed in review

Every numeric claim must state its unit scale (scan px per TikZ unit, or mm) and its reference frame. The following errors have produced wrong verdicts and wasted review rounds:

- **Scale mixing.** Rendering and scan have different px/u. Convert before comparing sizes (fonts, dash patterns, radii, label offsets). A zoomed crop is for inspection, not measurement.
- **Eyeballed estimates.** Arc radii and font sizes estimated by eye on magnified crops have been off by 25–50%. Fit the arc stroke, or measure glyph ink height in scan pixels and compare with a same-scale rendering.
- **Crop coordinate flips.** Cropped panels with a y-axis flip invert solid/dashed arc layouts. Judge arc layout by direct side-by-side viewing of large images without coordinate mapping, and cross-check with per-segment duty cycle.
- **Circle-center drift.** In multi-circle figures, fitted centers drift 50–80 px between runs and corrupt any window-angle classification derived from them. Lock centers from one verified fit or do not use the derived classification.
- **Contaminated fits.** Fitting boxes that include right-angle marks, dashed construction lines, or label ink bias line and circle fits. Mask known ink before fitting and check residuals.
- **Registration artifacts.** A globally misaligned overlay (non-rigid shift) is a tool problem. Use side-by-side comparison and direct numeric measurement, and record it as such.

When a later round reverses an earlier verdict, add an erratum to `independent-review.json`; never silently overwrite the earlier record.

### 3.3 Full-image and blue-overlay comparison

`visual_compare.py` is the required rendering/overlay utility for this workflow:

```bash
$PY scripts/tools/geo_ocr/visual_compare.py 07 dig_p013_001
$PY scripts/tools/geo_ocr/visual_compare.py 07 --limit 10
$PY scripts/tools/geo_ocr/visual_compare.py 07 dig_p013_001 \
  --candidate build/geo_ocr/07/dig_p013_001/candidate.tex
```

Each `build/geo_ocr/<id>/<stem>/visual/` directory contains:

- `original.png`: original scan.
- `rendered.png`: complete TikZ rendering.
- `rendered-blue.png`: complete blue TikZ rendering.
- `overlay.png`: grayscale scan plus blue TikZ.
- `comparison.png`: original and TikZ side by side.
- `report.json`: geometry counts, registration, labels, constraints, and output locations.

`possibly_missing_ascii_labels` is a review signal for labels that may have disappeared through clipping or bounding-box errors. It is not an automatic defect verdict; confirm it against the rendering and overlay.

A registration score is for triage. A high score or visibly incorrect blue registration requires registration review before judging the TikZ itself. Registration candidates whose rotation exceeds 15 degrees are rejected because the source and redraw are expected to have the same orientation; symmetric figures otherwise frequently produce spurious 90-degree or 180-degree alignments. If no plausible transform remains, the tool falls back to direct page scaling, which must also be reviewed.

Circle-based registration evaluates directed source/target circle pairs independently rather than enumerating a full assignment of every circle. This preserves the same similarity candidates while avoiding factorial runtime on multi-panel, multi-circle figures. The resulting transform still requires the same visual and numerical review.

When residuals are nontrivial, independently check direct page-to-crop scaling, circle centers/radii, arrow endpoints, label bounding boxes, and stroke-to-ink distances; do not explain them away as generic registration error.

### 3.4 Existing vectorization and comparison utilities

These are useful at different stages and must not be confused with final acceptance:

| Tool | Appropriate use |
|---|---|
| `scripts/tools/vectorize/raster_to_tikz.py` | Creates contour-based TikZ candidates from raster figures. Use for initial candidates, not for unreviewed batch replacement. |
| `scripts/tools/vectorize/pdf_to_tikz.py` | Extracts native vector paths and text from suitable vector reference PDFs, with clipping and raster fallback. Use only when such a reference exists. |
| `scripts/tools/vectorize/preview.py` | Produces original/TikZ comparison sheets for converted slots using the vectorization manifest. |
| `scripts/tools/vectorize/rework_preview.py` | Standalone original/TikZ comparison sheets for a supplied `slots.json`. Useful for rework batches without a shared manifest. |
| `scripts/tools/vectorize/audit_book_figures.py` | Renders comparisons using the actual book figure macros and physical text width. Useful for checking macro-specific scale, captions, and missing characters. |
| `scripts/tools/vectorize/audit_layout_pages.py` | Checks page size, margin violations, suspicious blank pages, and caption/figure separation; renders selected original/typeset page comparisons. |
| `scripts/tools/vectorize/apply_refs.py` | Updates figure path arguments only after accepted TikZ files exist. Never use it to bypass visual acceptance. |
| `scripts/tools/vectorize/common.py` | Shared figure macro parser and geometry/SVG conversion utilities. A library, not an acceptance tool. |

Examples:

```bash
$PY scripts/tools/vectorize/preview.py 07 --per-page 9 --dpi 100
$PY scripts/tools/vectorize/audit_book_figures.py 07 \
  --out-dir build/vec_work/book_audit/07/figs --per-page 2 --dpi 160
$PY scripts/tools/vectorize/audit_layout_pages.py 07 \
  --out-dir build/vec_work/book_audit/07/layout --dpi 120
$PY scripts/tools/vectorize/rework_preview.py \
  --slots-json build/geo_ocr/07/rework-slots.json \
  --out-dir build/geo_ocr/07/rework-preview --per-page 6 --dpi 100
python3 scripts/tools/vectorize/apply_refs.py 07
```

### 3.5 Layout, text, and build checks

| Tool | Checks and role |
|---|---|
| `scripts/build/build_book.py` | Standard whole-book build, XeLaTeX passes, missing-character check, overfull summary, and figure-cache integration. Required after accepted modifications. |
| `scripts/build/figcache.py` | Pre-renders TikZ into isolated cached PDF pages with the real book preamble. Reuse through the standard build; do not treat cache success as visual acceptance. |
| `scripts/tools/audit_layout.py` | Detects overfull boxes, wrap-figure warnings, margin intrusion, near-blank pages, wrap placement, and footnote presence in the built book. |
| `scripts/tools/locate_overfull.py` | Locates overfull hbox/vbox warnings in `build/<id>/main.log` and traces them to merged source lines and chapter files. |
| `scripts/tools/render_pages.py` | Verifies the final page appearance after the whole-book build. |

Examples:

```bash
python3 scripts/build/build_book.py 07
python3 scripts/tools/audit_layout.py 07 --min-overfull 5 --tol 5
python3 scripts/tools/audit_layout.py 07 --json build/07/layout-audit.json
python3 scripts/tools/locate_overfull.py 07 --min 5 --context 2
python3 scripts/tools/render_pages.py 07 --pages 7-10 --per-row 2
```

`audit_prep.py`, `convert_math_macros.py`, `split_chapters.py`, and `fn_strips.py` address text preparation or unrelated maintenance. They are not required figure-acceptance tools and must not replace any visual gate.

### 3.6 Model adapters and local inference

GDP-4B, Qwen3-VL, PGDPNet, DeTikZify, GLM, DeepSeek, and other models can propose labels, relations, coordinates, or candidate TikZ. Their outputs are candidates only.

- `compare` evaluates GDP-4B/Qwen-assisted and direct-model outputs.
- `extended` evaluates PGDPNet/DeTikZify outputs.
- `--mps` uses a supported macOS Metal GPU. CPU execution is also supported but can be slow.
- Every subagent, including GLM and DeepSeek subagents, must follow this document. Model identity does not relax acceptance.
- A model that cannot inspect the original and rendered images is not allowed to certify a figure.

## 4. Required Single-Figure Workflow

### Step 1: Establish the baseline

- Read the original, current TikZ, current rendering, and nearby text.
- Check `git diff` to understand existing changes.
- List specific defects: missing/extra objects, geometry, line style, label content, clipping, overlap, shading, and mathematical inconsistencies.
- If no defect is supported by evidence, leave the figure unchanged.

### Step 2: Select the appropriate method

| Figure type | Primary evidence and method |
|---|---|
| Straight segments and polygons | Robust line fitting, intersections, named coordinates, and `calc`/`intersections`. |
| Circles and arcs | Circle fitting, radius checks, angular spans, tangent and center relations. |
| Coordinate plots and functions | Axis calibration, source equations, function plots or PGFPlots; never infer a function solely from pixels. |
| 3D geometry | Projection, occlusion, visible/hidden lines, and text context. Validate spatial incidence rather than treating every crossing as a vertex. |
| Hand-drawn curves and shading | Full-image comparison and curve-specific approximation; record residual differences explicitly. |
| Photographs and historical illustrations | Keep the original raster when appropriate; do not invent vector geometry. |

### Step 3: Produce a minimal candidate

- Prefer `build/` for candidate files.
- Change only evidenced defects; preserve correct geometry and labels.
- Use named coordinates and exact constructions when the text supplies them.
- Do not replace exact geometry with freehand approximations for convenience.

### Step 4: Run the full acceptance suite

The author must inspect original, candidate, comparison, and blue overlay and verify:

1. Structure and topology.
2. Geometry and proportions.
3. Line styles, arrows, fills, and shading.
4. Label content, placement, legibility, and clipping.
5. Mathematical relations stated in the text.
6. Registration correctness and the absence of false differences caused by alignment.

Run compilation and appropriate geometry checks. Keep failures and uncertainties in the report; do not delete negative evidence.

### Step 5: Independent review

A fresh reviewer must inspect the original and the candidate rendering independently. The reviewer must not rely only on the author's narrative.

A rejection must identify a specific remaining defect. Two unsuccessful correction attempts on the same issue require stopping and recording `review-needed.json`; repeated blind rewrites are prohibited.

### Step 6: Write back and build

Only after the candidate passes visual and independent review may it replace the book source. Re-render and run:

```bash
python3 scripts/build/build_book.py <id>
python3 scripts/tools/audit_layout.py <id>
```

When page layout or macro-specific appearance is relevant, also run `audit_book_figures.py` and/or `audit_layout_pages.py`.

## 5. Acceptance Gates

A figure is acceptable only when all applicable gates pass:

- **Structure:** no missing, incorrect, or extra objects.
- **Geometry:** correct endpoints, intersections, centers, tangencies, and proportions.
- **Style:** correct solid/dashed lines, arrows, fills, and shading.
- **Text:** complete and correct labels with no missing text, clipping, or harmful overlap.
- **Mathematics:** explicit relations in the book are satisfied; visual approximation is not used to contradict them.
- **Readability:** the figure remains legible and does not copy harmful scanning artifacts.
- **Registration:** any mismatch is attributable to the figure, not to an unreviewed faulty transform.
- **Independent review:** the complete rendering and overlay are accepted by a fresh reviewer.
- **Build:** single-figure and whole-book builds pass with no missing characters or broken references.

No OCR score, registration score, model assertion, or successful build alone constitutes acceptance.

## 6. Status and Completion Reporting

Use exactly one status per stem:

- `accepted`: the original was correct or the candidate passed every gate.
- `fixed`: an evidenced defect was corrected and the result passed every gate.
- `review-needed`: a concrete unresolved defect remains; include reason and candidate path.
- `not-covered`: the figure has not been processed.

`ready_for_visual_review` is never equivalent to `accepted`.

Every report must include:

- Modified stems and the evidence for each modification.
- Unmodified stems that passed review.
- Failed, uncovered, and review-needed stems.
- Paths to comparison images, overlays, structured reports, and build results.

A batch is complete only when every stem in scope has been covered and every remaining defect has been fixed or explicitly recorded. Starting a batch, finishing an audit, or passing a build is not proof of completion.

### Dispatch ownership and role separation

Dispatch files are shared state:

- Only the agent currently assigned a stem may change its entry, and only for the stems named in that assignment. A revision round sets `candidate_ready` / `pending` / `write_back=false` only for the stems being revised.
- A reviewer's `fixed` / `pass` / `write_back=true` verdict is never reset by an author. A rejected candidate never overwrites a passed status.
- Reviewers do not edit candidates or book sources. A reviewer who finds a defect returns it to the author with evidence. If a reviewer does modify a candidate, the written-back figure requires a second independent review of those edits.

## 7. Current Reference Cases

- `07/dig_p013_001`: overlapping `X₁/B` and `X₁/B′` labels; `M/N` missing from the rendered text and require bounding/clipping review.
- `07/dig_p015_001`: the left `(\omega)` label intersects a vertical dashed line.
- Several other opening figures differ mainly in font and scan noise and do not justify batch-wide redrawing.

These examples test whether the toolchain finds real defects. They do not authorize edits without the full acceptance workflow.

## 8. Change Control

The tools and acceptance process have been validated on the opening batches. Authorized batch correction may proceed only under the workflow and acceptance gates above.

- Preserve current work and all negative evidence.
- Keep candidates, comparisons, registration data, reports, and review records under `build/`.
- Never use an audit score to conceal an incorrect drawing.
- Book-source write-back requires explicit authorization, an accepted independent review, and the required build checks.
- Do not commit, push, revert, reset, or clean without explicit authorization.
