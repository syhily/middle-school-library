# Middle School Library (《中学生文库》) — LaTeX Re-typeset Edition

A complete LaTeX re-typesetting of the **48 volumes** of the classic Chinese popular-mathematics and general-knowledge series *Middle School Library* (《中学生文库》, Shanghai Educational Publishing House). The text was recovered from scanned PDFs by OCR and parallel proofreading against the page images; formulas, footnotes and figures were restored in LaTeX and TikZ, and the covers redrawn as vector graphics.

Each book is set at **130 × 184 mm** with Roman-numbered front matter, an auto-generated table of contents, hyperlinked PDF bookmarks and Arabic-numbered body pages.

## Books

Volumes are numbered `01`–`48` in the order in which they appear in the scanned publisher catalog. [`CATALOG.md`](CATALOG.md) holds the OCR-transcribed catalog and the complete mapping between new IDs, official catalog serials and original scan numbers; the same three identifiers are recorded in every `books/<id>/book.json` (`id`, `catalog_id`, `old_id`). Authors and page counts are in `books.json` (`make list`).

| ID | Title | ID | Title | ID | Title |
|----|-------|----|-------|----|-------|
| `01` | 思维的技巧 | `17` | 从平面到空间 | `33` | 反射和反演 |
| `02` | 怎样列方程解应用题 | `18` | 平面向量和空间向量 | `34` | 极坐标与三角函数 |
| `03` | 面积关系帮你解题 | `19` | 几何变换 | `35` | 反证法 |
| `04` | 怎样用配方法解题 | `20` | 一些不像“几何”的几何学 | `36` | 棋盘上的数学 |
| `05` | 根与系数的关系及其应用 | `21` | 复合推理与真值表 | `37` | 谈谈数学中的无限 |
| `06` | 怎样添辅助线 | `22` | 数学归纳法 | `38` | 模糊数学 |
| `07` | 圆和二次方程 | `23` | 凸图形 | `39` | 人造卫星轨道的分析和计算 |
| `08` | 几何作图不能问题 | `24` | 三角恒等式及应用 | `40` | 谈谈怎样学好数学 |
| `09` | 从勾股定理谈起 | `25` | 三角不等式及应用 | `41` | 世界数学名题选 |
| `10` | 从√2谈起 | `26` | 抽屉原则及其他 | `42` | 生物数学趣谈 |
| `11` | 不等式 | `27` | 初等极值问题 | `43` | 漫话电子计算机 |
| `12` | 不等式的证明 | `28` | 图论中的几个极值问题 | `44` | 运动场上的数学 |
| `13` | 奇数和偶数 | `29` | 趣味的图论问题 | `45` | SOS：编码纵横谈 |
| `14` | 射影几何趣谈 | `30` | 矩阵对策初步 | `46` | 数学探奇 |
| `15` | 数学万花镜 | `31` | 从单位根谈起 | `47` | 三角形趣谈 |
| `16` | 递归数列 | `32` | 形形色色的曲线 | `48` | 魔方 |

## Repository layout

All file and directory names are ASCII-only.

```text
.
├── books/<id>/            # One directory per volume (01 .. 48)
│   ├── book.json          # Volume metadata (id, catalog_id, old_id, chapters, typeset_pages)
│   ├── source_map.json    # Source PDF page ranges per part and per figure
│   ├── toc_original.json  # OCR'd table of contents of the scan (used by the review tool)
│   ├── toc_map.json        # Verified link between the scan's TOC and the typeset TOC (original page per typeset entry)
│   ├── tex/               # Proofread LaTeX sources in reading order: 00_front.tex, 01_chapter.tex, 02_chapter.tex, ...
│   ├── tikz/              # Vector TikZ figure sources (dig_p<page>_<n>.tex, same name as the crop they replace)
│   └── figures/           # Original cropped raster figures (dig_p<page>_<n>.png: page in the scan, n-th figure on that page)
├── fonts/                 # Bundled MiSans and OPPO Serif SC + licenses
├── pipeline/              # Archived OCR / figure-cropping / swarm proofreading scripts + guide
├── scripts/
│   ├── build/             # Book builder (build_book.py: concatenate the source files, page breaks, xelatex, compression) + TikZ figure cache (figcache.py)
│   └── tools/             # review/ (side-by-side review tool), vectorize/ (figure vectorization toolkit), layout audit and helper scripts
├── template/              # Series template: zxsw.sty package + emblem (zxsw_logo.tex/.pdf)
├── .github/workflows/     # CI smoke build; tag pushes publish all PDFs as a Release
├── books.json             # Series index (id, title, author, pages, ...)
├── original_scans.json    # New ID -> original scan filename, old_id, SHA-256
├── CATALOG.md             # Publisher catalog + book numbering mapping
├── SOURCE_DEFECTS.md      # Source-scan defects and missing text
├── Makefile               # Build entry point (`make help`)
└── LICENSE                # MIT (does not cover the bundled fonts)
```

`original_pdfs/` (the scans), `build/`, `output/` and `review/` are git-ignored; everything needed to compile the books is committed.

## Requirements

- **Python 3.9+**, standard library only.
- **TeX Live 2022 or newer** (or MacTeX / MiKTeX) with `xelatex` and standard packages (`ctex`/`xeCJK`, `tikz`, `newtxmath`, `tex-gyre`, `lm`, `titlesec`, …). No system Chinese fonts are needed: MiSans and OPPO Serif SC are bundled in `fonts/`.
- **Ghostscript (`gs`)** — optional, compresses grayscale figures in the output PDFs; disable with `COMPRESS=0`.

## Building

```bash
make                       # build all 48 books -> output/01.pdf .. output/48.pdf
make 01 02 48              # specific books (1..9 are aliases for 01..09)
make -j8 JOBS=4 all        # 8 books at a time, 4 parallel xelatex workers each for figures
python3 scripts/build/build_book.py 01   # same build without make
make list                  # book IDs, titles and page counts
make help                  # all targets and options (PASSES, COMPRESS, FIGCACHE, JOBS, PYTHON, ...)
make clean                 # remove build/ and output/
```

The TeX sources of a book are complete units in reading order: `00_front.tex` (cover, title page, imprint, prefaces, table of contents) and one file per chapter, `01_chapter.tex`, `02_chapter.tex`, …, following the table of contents (`\zxswchapter`, or `\zxswsec` in books without chapters). Each book is built in `build/<id>/`: `scripts/build/build_book.py` concatenates the files in name order (nothing else is needed at the seams; the one-time split that baked the old merge repairs into the files is `scripts/tools/split_chapters.py`), strips document-level commands, and starts every chapter and top-level section on a new page (sub-sections flow continuously). The book's TikZ figures are pre-rendered once into `build/<id>/figcache/` and re-rendered only when a figure, `zxsw.sty` or a font changes (`FIGCACHE=0` typesets them inline instead); `xelatex` then runs until `.aux`/`.toc`/`.out` stop changing (at most `PASSES` passes), the log is checked for errors and missing characters, and Ghostscript compresses the result into `output/<id>.pdf`.

### Reviewing against the original scans

Place the scans at `original_pdfs/01.pdf` … `original_pdfs/48.pdf` (same IDs as `output/`; git-ignored, `original_scans.json` maps each ID to its original filename and SHA-256), then:

```bash
make review                         # side-by-side viewer at http://127.0.0.1:8765/
make review PORT=9000 NO_BROWSER=1  # another port (busy ports are skipped); do not open a browser
```

`scripts/tools/review/server.py` (Python standard library only, bundled [pdf.js](https://mozilla.github.io/pdf.js/)) shows the original scan next to the typeset PDF with linked scrolling, anchored on the entries of the scan's table of contents (**目录** panel; extra anchors via **添加锚点**). Rectangle annotations can be drawn on either pane (the typeset page, the scan, or both: a drag with the dialog open refines that side). A typeset selection is traced to its source with SyncTeX (`xelatex -synctex=1`; `build/<id>/linemap.json` maps the hit in `merged_body.tex` to the chapter file) — the prompt names `books/<id>/tex/NN_chapter.tex`, the line range of the selected text and the surrounding lines; when the selection is a figure, the figure macro at that line is resolved to `books/<id>/tikz/dig_…tex`, the crop `books/<id>/figures/dig_…png` and, from `source_map.json`, its page and bounding box in the scan, which becomes the original-side selection (dashed, adjustable by dragging on the scan). A selection made on the scan is matched against the figure bounding boxes recorded for that page and leads to the same TikZ file and TeX line. Every annotation can then be copied as a prompt for an AI assistant that carries both PDF pages with their rectangles, the source file and lines, the figure files and both screenshots (**导出 Markdown** writes them to `review/prompts/<id>.md`); you can also reload the PDF, rebuild the book in the background, or open the chapter file behind the current page. `books/<id>/toc_original.json` holds the OCR'd table of contents of each scan and `books/<id>/toc_map.json` the verified link to the typeset TOC (for every typeset entry the page of the scan where its heading starts, with how that page was found and checked: every page was OCR'd for the heading, the rest confirmed visually); both are committed like `source_map.json`, and the typeset entries are looked up in the map by title, so a rebuilt book gets its new page numbers automatically; annotations, anchors, exports and build logs live under `review/` (git-ignored).

## Vector TikZ figures

Every figure file is named `dig_p<page>_<n>`: the page of the original scan it comes from and its position among the figures of that page (top to bottom, left to right); the raster crop `figures/dig_p034_001.png` and its TikZ version `tikz/dig_p034_001.tex` share the name, and `source_map.json` records the crop's bounding box on that page. Nearly all illustrations are standalone TikZ sources in `books/<id>/tikz/*.tex`: book `32` was decompiled from a vector reference PDF, book `01` redrawn from an EPUB, the rest traced from the scanned crops and visually reviewed against the originals. `\zxswfiggraphic{width}{path}` inputs `<path>.tex` when it exists and otherwise falls back to `\includegraphics`; only a few photographs and illegible historical diagrams remain raster (books `39`–`43`). Re-running the vectorization needs extra Python packages plus `potrace` and `tesseract` — see [`scripts/tools/vectorize/README.md`](scripts/tools/vectorize/README.md).

### Geometry OCR and compiled TikZ verification

All models and subagents must follow the [figure redrawing and acceptance golden standard](scripts/tools/geo_ocr/GOLDEN_STANDARD.md). Use `visual_compare.py <book> <stem>` for full original/TikZ images, a blue overlay and a structured report, or `visual_compare.py <book> --limit <N>` for a batch audit. Candidate TikZ files can be rendered with `--candidate <path>` before any source edit.

`scripts/tools/geo_ocr/` provides a local, candidate-based pipeline for straight-line and circle figures. It detects fitted primitives and labels, extracts nearby text constraints (currently midpoint/extension constructions), generates a TikZ candidate, compiles figures with the book's preamble, reads the resulting vector PDF, and reports geometric differences. Outputs go to `build/geo_ocr/<book>/<figure>/`; book sources are never rewritten by these commands.

Use the Python environment described in `scripts/tools/vectorize/README.md` (NumPy, OpenCV and PyMuPDF), then run from the repository root:

```bash
PY=scripts/tools/geo_ocr/python.sh
# Optional: GEO_OCR_PYTHON=/absolute/path/to/python (otherwise .venv-vectorize, then python3)
$PY scripts/tools/geo_ocr/cli.py extract 06 dig_p007_002
$PY scripts/tools/geo_ocr/cli.py verify  06 dig_p007_002
$PY scripts/tools/geo_ocr/cli.py audit   06 --limit 12
```

`extract` writes `geometry.json`, `candidate.tex`, `candidate-verification.json`, `candidate-detected.png` and `candidate-overlay.png`. `verify` checks the current book TikZ and writes `current-verification.json` plus `repair-prompt.md`. `audit` processes every crop (or the first `--limit` crops) and writes a score-sorted `build/geo_ocr/<book>/audit.json`. The score is a bidirectional centerline distance after similarity registration; it is a triage aid, and the generated names, labels and text constraints remain hypotheses requiring review against the scan and text.

For stage-three model comparison, install the pinned CPU llama.cpp runtime and quantized weights (about 5.3 GB downloaded, plus the local C++ build):

```bash
$PY scripts/tools/geo_ocr/setup_models.py
$PY scripts/tools/geo_ocr/cli.py compare 06 dig_p007_002
```

This runs GDP-4B for geometric relations, Qwen3-VL-2B for approximate point grounding and direct TikZ generation, and compares the current, model-assisted and direct-model outputs after compilation. Model weights, logs and generated candidates stay in `build/`; `setup_models.py` verifies model SHA-256 checksums. `--llama /path/to/llama-mtmd-cli` selects an existing runtime. Extraction and verification do not require model downloads.

The extended comparison also runs PGDPNet's fitted primitives and DeTikZify's direct TikZ output through the same verifier. It needs Docker, the two images below, and about 4.5 GB of additional model downloads. The default is DeTikZify TinyLlama 1.1B; DeTikZify v2.5-8B is also supported but is slow for single-figure CPU generation:

```bash
docker build -f scripts/tools/geo_ocr/pgdp.Dockerfile -t geo-ocr/pgdp scripts/tools/geo_ocr
docker build -f scripts/tools/geo_ocr/detikzify.Dockerfile -t geo-ocr/detikzify scripts/tools/geo_ocr
$PY scripts/tools/geo_ocr/setup_models.py --models extended --skip-build
$PY scripts/tools/geo_ocr/cli.py extended 06 dig_p007_002
# on a Mac with an MPS-capable GPU:
$PY scripts/tools/geo_ocr/setup_models.py --models detikzify1b --mps --skip-build
$PY scripts/tools/geo_ocr/cli.py extended 06 dig_p007_002 --mps
# optional large model: append --large-model; setup: --models detikzify
```

Results and model logs are saved in `extended-comparison.json` and the figure's work directory. Add `--reuse` to the `extended` command to compile and verify existing model outputs without rerunning inference. PGDPNet uses the public `PeijieWang/PGDPNet` checkpoint; its text labels remain separate candidates because upstream does not provide character OCR.

## Footnotes

All 48 volumes share one footnote style, defined centrally in `template/zxsw.sty` (black circle marker, numbering restarts on every page), so individual books need no footnote settings. Always use `\footnotemark` bare: wrapping it in `\text{...}` steps the counter several times and corrupts the per-page numbers.

## Source defects

All 48 scans were audited page by page; missing or torn pages, absent front matter and original misprints are catalogued in [`SOURCE_DEFECTS.md`](SOURCE_DEFECTS.md). Missing text is marked with a note in the book and never fabricated; original misprints are corrected with `\zxswerrata` (a 校订注 footnote) or kept verbatim with a footnote.

## Fonts

Bundled unmodified under `fonts/` and loaded by relative path:

- **MiSans** (sans-serif, headings) — © Xiaomi, free for commercial use under the MiSans Font License (`fonts/LICENSE-MiSans.txt`). This project uses MiSans as its sans-serif font (本项目使用了 MiSans 字体作为非衬线字体).
- **OPPO Serif SC** (serif, body CJK) — © Guangdong OPPO Mobile Telecommunications Corp., Ltd. / Beijing Hanyi Innovation Technology Co., Ltd., free for commercial use under the OPPO Sans Fonts License Agreement (`fonts/LICENSE-OPPOSerif.txt`). This project uses OPPO Serif as its serif font (本项目使用了 OPPO Serif 字体作为衬线字体).
- TeX Gyre Termes, Latin Modern Mono and `newtxmath` for Latin text and math (from TeX Live).

## License

- Build scripts, `template/zxsw.sty`, the Makefile and CI configuration are released under the **MIT License** (`LICENSE`).
- The bundled fonts remain under their own licenses (see [Fonts](#fonts)).
- The re-typeset manuscripts, covers and figures are provided for research, preservation and study; the original texts and illustrations remain the copyright of their authors, translators and Shanghai Educational Publishing House. Please do not use this repository for unauthorized commercial distribution of copyrighted content.
