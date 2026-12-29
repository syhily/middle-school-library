# Figure Redrawing and Acceptance Rules

Every model and subagent that redraws, reviews, or modifies figures in this repository must follow [`scripts/tools/geo_ocr/GOLDEN_STANDARD.md`](scripts/tools/geo_ocr/GOLDEN_STANDARD.md).

Core requirements:

- Preserve correct figures and correct parts. Do not edit without a specific, evidenced defect.
- Inspect the original scan, complete TikZ rendering, side-by-side comparison, blue overlay, and nearby book text.
- Work on candidates first. Write back only after geometry, structure, labels, line styles, mathematical consistency, readability, independent review, and build checks pass.
- OCR scores, registration scores, model confidence, and successful compilation do not individually prove that a figure is correct.
- Do not produce audit reports without correcting evidenced defects. `ready_for_visual_review` is not acceptance.
- Cover every stem in scope. List uncovered, failed, and review-needed stems explicitly; never claim completion from partial work.
- Check current files and `git diff` before editing so existing work is not overwritten.

Comparison tools:

```bash
scripts/tools/geo_ocr/python.sh scripts/tools/geo_ocr/visual_compare.py 07 dig_p013_001
$PY scripts/tools/geo_ocr/visual_compare.py 07 --limit 10
$PY scripts/tools/geo_ocr/visual_compare.py 07 dig_p013_001 \
  --candidate build/geo_ocr/07/dig_p013_001/candidate.tex
```

The interpreter wrapper `scripts/tools/geo_ocr/python.sh` uses `GEO_OCR_PYTHON` when set, then `.venv-vectorize/bin/python` when present, then `python3`. It can be used from any checkout without machine-specific `/tmp` paths.

Artifacts are written under `build/geo_ocr/`; these commands do not modify book sources. Do not commit, push, revert, or clean without explicit user authorization.
