# OCR and Swarm Proofreading Pipeline Archive

This directory archives the OCR, reference-building, task-planning, figure-cropping and parallel swarm proofreading scripts and guide that produced `books/<id>/tex/` and `books/<id>/figures/` from the scanned source PDFs. They were preserved from the retired `retypeset/` working directory before it was removed.

## Contents

`scripts/`, in pipeline order:

- Page rendering and OCR: `render_pages.py` (120-DPI page images), `run_ocr.py` (MinerU cloud OCR in pipeline and vlm modes, with resume and merge), `cloud_ocr.py` (MinerU re-run for missing chunks), `local_ocr.py` (local OpenVINO RapidOCR PP-OCRv6 + RapidLayout, enhanced figure crops and hi-res page images).
- Reference building: `prep_book.py` (crops the figures located by the cloud OCR into `figures/`), `prep_unified.py` (per-page reference `work/dual_pages.md` combining every OCR source).
- Task planning and dispatch: `plan_tasks.py` (page-range tasks with per-part reference and section plan), `master_plan.py` (final part manifests and a queue of uncovered page ranges), `claim_tasks.py` (atomic task claims for swarm dispatch).
- Agent tools: `check_part.py` (compiles one fragment in isolation and renders previews), `crop_fig.py` (re-crops a figure).

`SWARM_GUIDE.md` — the guide given to every proofreading sub-agent: iron rules, materials, proofreading standard, LaTeX conventions, `part_00` front matter, test compilation and report format.

## Usage note

These are archived provenance/reference scripts. They reference the original workspace directory layout (`retypeset/books/<old_scan_id>/...`, `retypeset/ocr/...`, `retypeset/toolchain/venv`) and third-party packages such as `rapidocr`, `rapid_layout`, `cv2`, `openvino` and `pymupdf`. They are **not** part of the standard book build.

To build the re-typeset PDFs from the checked-in LaTeX sources, use the repository root `Makefile` and `scripts/build/build_book.py` (standard-library Python 3 + `xelatex` + `gs`).

## Per-book source provenance

Each `books/<id>/source_map.json` records, for the matching original scan PDF:

- original scan filename and SHA-256, `old_scan_id`, total source PDF page count, body start PDF page, and table-of-contents PDF pages;
- `parts_source_pages`: source PDF page ranges (`start_pdf_page`–`end_pdf_page`, inclusive) for each LaTeX `part_XX.tex`;
- `referenced_figures_source`: for each figure file referenced by the book's LaTeX, its source PDF page number and (where recorded) bounding box in per-mille (0–1000) page coordinates.

If `original_pdfs/` is populated locally (see the main `README.md`), `original_pdfs/<id>.pdf` can be opened directly to page `source_pdf_page` to compare any part or figure with the original page image.
