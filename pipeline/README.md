# OCR and Swarm Proofreading Pipeline Archive

This directory archives the OCR, page-planning, figure-cropping, and parallel swarm proofreading scripts and guidelines used to produce `books/<id>/tex/` and `books/<id>/figures/` from the scanned source PDFs.

They were preserved from the retired `retypeset/` working directory before it was removed.

## Contents

- `scripts/` — 18 Python scripts from the original pipeline:
  - Page rendering and local/cloud OCR: `render_pages.py`, `local_ocr.py` (OpenVINO RapidOCR PP-OCRv6 + RapidLayout), `cloud_ocr.py` (MinerU pipeline / VLM), `run_ocr.py`, `plan_chunks.py`, `prep_book.py`, `prep_unified.py`.
  - Task planning and swarm dispatch bookkeeping: `master_plan.py`, `plan_tasks.py`, `claim_tasks.py`, `collect_ready.py`, `merge_done.py`.
  - Part verification, figure cropping, compression and build helpers: `check_part.py`, `crop_fig.py`, `compress_pdf.py`, `build_book.py` (the earlier pipeline version; the maintained production builder is `../scripts/build_book.py`), plus model/timer helpers `run_2350_timer.py`, `switch_subagent_model.py`.
- `SWARM_GUIDE.md` and `SWARM_GUIDE_V2.md` — the proofreading guidelines given to parallel swarm agents (LaTeX conventions, formula/equation numbering rules, footnote and figure restoration rules, cross-checking against page images).

## Usage note

These are archived provenance/reference scripts. Several of them reference the original workspace directory layout (`retypeset/books/<old_scan_id>/...`, `retypeset/ocr/...`, `retypeset/toolchain/venv`, and third-party packages such as `rapidocr`, `rapid_layout`, `cv2`, `openvino`, `pymupdf`). They are **not** part of the standard book build.

To build the re-typeset PDFs from the checked-in LaTeX sources, use the repository root `Makefile` and `scripts/build_book.py` (standard-library Python 3 + `xelatex` + `gs`).

## Per-book source provenance

Each `books/<id>/source_map.json` records, for the matching original scan PDF:

- original scan filename and SHA-256, `old_scan_id`, total source PDF page count, body start PDF page, and table-of-contents PDF pages;
- `parts_source_pages`: source PDF page ranges (`start_pdf_page`–`end_pdf_page`, inclusive) for each LaTeX `part_XX.tex`;
- `referenced_figures_source`: for each figure file referenced by the book's LaTeX, its source PDF page number and (where recorded) bounding box in per-mille (0–1000) page coordinates.

If `original_pdfs/` is populated locally (see the main `README.md`), `original_pdfs/<id>.pdf` can be opened directly to page `source_pdf_page` to compare any part or figure with the original page image.
