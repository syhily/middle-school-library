# Middle School Library (《中学生文库》) — LaTeX Re-typeset Edition

This repository contains a complete LaTeX re-typesetting of **48 volumes** of the classic Chinese popular-mathematics and general-knowledge series *Middle School Library* (《中学生文库》, Shanghai Educational Publishing House).

The manuscripts were recovered from scanned PDFs using OCR (local OpenVINO PP-OCRv6 / RapidLayout plus MinerU cloud cross-checking) and parallel swarm proofreading against page images. Formulas, equation numbering, footnotes and figures were restored in LaTeX, and vector TikZ covers were drawn in the visual style of a reference re-typeset edition.

Each book is formatted at **130 × 184 mm** trim size with Roman-numbered front matter, an auto-generated table of contents, hyperlinked PDF bookmarks, Arabic-numbered body pages, cropped figures from the scans, and page breaks before chapters and top-level sections.

## Publisher catalog (`CATALOG.md`)

The OCR-transcribed publisher catalog is included **inside this repository** as **[`CATALOG.md`](CATALOG.md)** (ASCII file name, UTF-8 Markdown; section text and book titles are in Chinese as printed in the original catalog).

`CATALOG.md` was recovered from a 10-page scanned publisher catalog PDF (no text layer) using local RapidOCR and manual verification against page images. It contains four sections:

1. **主目录（序号 `001`–`306`）** — the complete official publisher serial table as a Markdown table with three columns (`序号 | 书名 | 编著`), preserving all 22 blank reserved serials (`（空号）`). Price and selected-edition marker columns from the original catalog are omitted. Handwritten marks on the scan are excluded; blank or illegible printed author cells are recorded as `—`.
2. **中学生文库精选（盒装）目录** — the boxed-set catalog from pages 9–10 (set contents, counts and prices).
3. **邮购注意事项** — the mail-order instructions from page 8.
4. **本仓库重排版图书的新旧序号对照** — the explicit mapping among new sequential IDs (`01`–`48`), original scan numbers and official catalog serials for all 48 volumes.

## Book numbering (by catalog order, then remaining books)

The source catalog is incomplete relative to our 48 volumes, so **we do NOT use official catalog serials as book IDs**. Instead, books are numbered sequentially **`01`–`48` in the order they appear in the catalog**, with unlisted books appended in their original scan-number order:

1. **The 41 volumes present in the official catalog** come first, ordered by their official serial in `CATALOG.md`:
   - `01` — *思维的技巧* (official catalog serial `010`, original scan number `47`);
   - `02`–`41` — the 40 mathematics volumes at catalog serials `150`–`189` (original scan numbers `01`–`40`, so original `01` becomes `02`, ..., original `40` becomes `41`).
2. **The 7 volumes absent from the catalog PDF** (*生物数学趣谈*, *漫话电子计算机*, *运动场上的数学*, *SOS：编码纵横谈*, *数学探奇*, *三角形趣谈*, *魔方*; original scan numbers `41`, `42`, `43`, `44`, `45`, `46`, `48`) are appended in ascending original scan-number order as **`42`–`48`**:
   - `42` = 生物数学趣谈 (original `41`), `43` = 漫话电子计算机 (original `42`), `44` = 运动场上的数学 (original `43`), `45` = SOS：编码纵横谈 (original `44`), `46` = 数学探奇 (original `45`), `47` = 三角形趣谈 (original `46`), `48` = 魔方 (original `48`).

Each `book.json` records three identifiers for traceability: `id` (new sequential ID `01`–`48`), `catalog_id` (official catalog serial or `null`), and `old_id` (original scan filename number). The same mapping is tabulated in [`CATALOG.md`](CATALOG.md) (Section 三) and in the [Series catalog](#series-catalog) table below.

## Repository layout

All file and directory names in this repository are ASCII-only.

```text
.
├── .github/workflows/    # CI smoke-build workflow (TeX Live container)
├── books/                # One subdirectory per volume (books/01 .. books/48, by new sequence ID)
│   ├── 01/               # Example: book 01 (思维的技巧, catalog serial 010, old scan ID 47)
│   ├── 02/               # Example: book 02 (怎样列方程解应用题, catalog serial 150, old scan ID 01)
│   │   ├── book.json     # Volume metadata (id, catalog_id, old_id, parts, typeset_pages)
│   │   ├── source_map.json # Provenance: source PDF page ranges per part and per figure, SHA-256
│   │   ├── toc_original.json # OCR'd table of contents of the scan (entries + page mapping), used by the review tool
│   │   ├── tex/          # Proofread LaTeX parts (part_00.tex .. part_XX.tex)
│   │   ├── tikz/         # Vector TikZ figure sources (<slot_id>.tex), auto-used when present
│   │   └── figures/      # Original cropped raster figures (provenance + retained photos)
│   ├── ...
│   └── 48/
├── fonts/                # Bundled open/free fonts: MiSans (sans) and OPPO Serif SC (serif) + licenses
├── original_pdfs/        # Local original scan PDFs (01.pdf..48.pdf, catalog.pdf) — git-ignored
├── pipeline/             # Archived OCR / figure-cropping scripts and swarm proofreading guides
├── scripts/
│   ├── build_book.py     # Merges parts, applies page-break policy, compiles with xelatex, compresses PDF
│   ├── figcache.py       # Pre-renders TikZ figure sources to cached PDFs (used by build_book.py)
│   ├── review/           # Side-by-side review tool (`make review`): stdlib HTTP server + pdf.js web app, TOC linking (tocmap.py)
│   └── vectorize/        # Figure vectorization toolkit (PDF decompilation, raster tracing, TikZ preview)
├── styles/
│   ├── zxsw.sty          # Custom book style (layout, fonts, chapter/page-break & copyright macros)
│   ├── zxsw_logo.tex     # TikZ source of the emblem (compile with pdflatex to regenerate zxsw_logo.pdf)
│   └── zxsw_logo.pdf     # Emblem used on front-matter title pages (compiled from zxsw_logo.tex)
├── .gitignore
├── books.json            # Series index (id, catalog_id, old_id, title, pages, ...)
├── original_scans.json   # Tracked mapping: new ID -> original Chinese scan filename, old_id, SHA-256
├── CATALOG.md            # OCR-proofread publisher catalog + book renumbering mapping
├── SOURCE_DEFECTS.md     # Complete catalogue of source-scan missing pages/chars and defects
├── LICENSE               # MIT License
├── Makefile              # Build entry point
└── README.md
```

Scanned source PDFs and OCR intermediate dumps are **not** tracked in Git: `/original_pdfs/`, `/build/` and `/output/` (all built PDFs) are listed in `.gitignore`. Everything needed to compile the books from LaTeX sources (`tex/`, `figures/`, `styles/` and `fonts/`) is committed.

## Requirements

- **Python 3.9+** — standard library only (`build_book.py` and `figcache.py` have no third-party Python dependencies).
- **TeX Live 2022 or newer** (or MacTeX / MiKTeX) with `xelatex` and standard packages (`ctex` / `xeCJK` with `fontset=none`, `tex-gyre` (`texgyretermes*`), `lm` (Latin Modern), `newtxmath`, `tikz`, `etoolbox`, `needspace`, `titlesec`, etc.). **No system Chinese font package is required**: MiSans and OPPO Serif SC are bundled in `fonts/` (see [Fonts](#fonts-open--free-for-commercial-use)) and loaded by relative path.
- **Ghostscript (`gs`)** — optional, used to compress grayscale figure images in output PDFs. Disable with `COMPRESS=0` if unavailable.

## Building

### By book number

```bash
make 01          # build book 01 -> output/01.pdf (books are numbered 01..48)
make 01 02 48    # build several specific books
make 7           # 1..9 are aliases for 01..09
```

### All books

```bash
make             # default target is `all` (builds all 48 books sequentially)
make all         # same as above
make -j8 JOBS=4 all   # run 8 books concurrently, each pre-rendering figures with 4 workers (isolated build/<id>/ directories)
```

Each book is built in an isolated `build/<id>/` directory: the TikZ figures are pre-rendered once into `build/<id>/figcache/`, then `xelatex` runs until `.aux`/`.toc`/`.out` stop changing (two passes for a settled book, at most `PASSES=3`) and Ghostscript compresses the result. Final PDFs are written to `output/01.pdf` … `output/48.pdf` with ASCII names.

**TikZ figure cache.** The `books/<id>/tikz/*.tex` figures of a book are typeset once with the book's class and `zxsw.sty` preamble into a few multi-page PDFs under `build/<id>/figcache/` (each figure is one page; the PDFs are produced in parallel, `JOBS` workers), keyed by a hash of the figure sources, `styles/zxsw.sty` and the bundled font files. A chunk is rendered again only when one of its figures changes; later passes and builds include the cached pages instead of re-running TikZ (`\zxswfigcachemap` in `styles/zxsw.sty`). Figures are cached for both line-spacing contexts (body text and the `\normalbaselineskip` used inside minipages/parboxes) and the page matching the call site is used; figures placed in any other context, or that fail to render standalone, fall back to in-document rendering automatically. Set `FIGCACHE=0` to always typeset figures inline (the previous behaviour); `make clean` also drops the cache.

### Other targets and options

```bash
make list        # print all 48 book IDs, titles and typeset page counts
make help        # usage summary
make clean       # remove build/ and output/ (including the figure cache)

make 01 PASSES=3 COMPRESS=0     # cap xelatex at 3 passes, skip Ghostscript compression
make 15 JOBS=8                  # pre-render figures with 8 parallel xelatex processes
make 03 FIGCACHE=0              # typeset TikZ figures in-document on every pass (no cache)
PYTHON=python3.11 make 02       # choose a specific Python interpreter

# Direct script invocation (zero-pads integers 1..48 to two digits):
python3 scripts/build_book.py 01
python3 scripts/build_book.py 1    # equivalent to 01
python3 scripts/build_book.py 01 --no-figcache --passes 3 --jobs 8
```

### Reviewing against the original scans (`make review`)

```bash
make review                 # start the side-by-side review tool on http://127.0.0.1:8765/ and open the browser
make review PORT=9000      # use another port (busy ports are skipped automatically)
make review NO_BROWSER=1   # do not open a browser window
```

`scripts/review/server.py` (Python standard library only) serves a small local web app that renders `original_pdfs/<id>.pdf` (left) and `output/<id>.pdf` (right) with the bundled [pdf.js](https://mozilla.github.io/pdf.js/) (Apache-2.0, vendored under `scripts/review/static/pdfjs/`). The book list shows all 48 volumes; pick one to open the comparison view:

- **TOC linking** — `books/<id>/toc_original.json` holds the table of contents of each scan (title, printed page and PDF page of every entry, produced once by offline OCR of the TOC pages and committed like `source_map.json`). `scripts/review/tocmap.py` links these entries with the typeset TOC (`build/<id>/main.toc`) by title and order every time a book is opened, so a rebuilt book picks up its new page numbers automatically. The **目录** panel (`T`) lists the entries with their original and typeset PDF pages; clicking one jumps both panes, and the entry you are currently reading is highlighted while you scroll. Entries that could not be linked (prefaces the scan's TOC does not list, sub-items the typeset TOC omits, OCR misses) are shown greyed out and jump only the side they belong to.
- **Linked scrolling** — whichever pane you scroll drives the other one immediately (frame by frame); the driven pane never feeds back, so scrolling feels free in both panes. Scrolling the left (original) pane moves the typeset pane to the matching position and vice versa. Page correspondence is interpolated between *alignment anchors*: every linked TOC entry is an anchor (chapters and sections start on known pages in both PDFs, so drift never accumulates beyond one section), plus the first / body start / last page. If a stretch between two TOC entries is still off, pause sync, scroll both panes to matching positions and click **添加锚点** (`A`) to add a manual anchor; manual anchors are saved per book under `review/anchors/` and override TOC anchors at the same position.
- **Rectangle annotations** — drag a rectangle over the typeset page. The dialog extracts the selected text with the pdf.js text layer, pre-fills the original PDF page from the current mapping, and lets you enter the requested change. Each annotation is drawn on the page and listed in the side panel.
- **Prompt for an AI assistant** — every annotation (or all annotations of a book at once) can be copied as a prompt containing the original PDF page, the typeset PDF page, the LaTeX part inferred from `source_map.json`, the rectangle position, the extracted text, the path of the cropped screenshot (`review/exports/`) and the note. **导出 Markdown** writes the same text to `review/prompts/<id>.md`.
- **Reload / rebuild / jump to source** — **重载 PDF** re-reads `output/<id>.pdf` in place, **重新构建** runs `make <id>` in the background (status and log are shown in the toolbar, the PDF is reloaded automatically when the build succeeds), and the **源码** controls open the `books/<id>/tex/part_XX.tex` file that corresponds to the page currently shown (detected editors such as VS Code, Finder reveal, or copy the absolute path).

Annotations, manual anchors, screenshots, prompts and build logs live under `review/` (git-ignored).


`books/<id>/tex/part_00.tex` is the front-matter part (TikZ cover, `\makezxswtitlepage`, imprint page, prefaces in Roman-numbered front matter, `\makezxswtoc` and `\zxswmainmatter`). Subsequent parts contain the body text.

`scripts/build_book.py` performs the merge pipeline that produced the reference PDFs:

1. Reads the ordered part list from `books/<id>/book.json`.
2. Sanitizes each part (strips stray document-level commands, namespaces user macros to avoid cross-part collisions).
3. Normalizes heading levels and joins sentences/formulas split across adjacent parts.
4. Inserts page breaks so that chapters (`\zxswchapter`), front-matter prefaces (`\zxswfrontsec`) and top-level sections (`\zxswsec` in single-level books, or Chinese-numeral main sections in part-based books) start on a fresh page. Sub-sections inside chapters and continuous short-item series (such as the 101 numbered items in book `32`, which run continuously in the source book) keep flowing text; a first section immediately following a short chapter introduction stays on the chapter's opening page to avoid nearly empty title-only pages.
5. Generates a wrapper `main.tex`, links `figures/`, `fonts/` and `tikz/`, copies `zxsw.sty` into `build/<id>/`, and pre-renders the book's TikZ figures into `build/<id>/figcache/` (`scripts/figcache.py`, only those whose source, `zxsw.sty` or fonts changed; see [Building](#building)).
6. Runs `xelatex` until `.aux`/`.toc`/`.out` are stable (two passes once the book is settled, at most `PASSES`) and checks `main.log` for errors, missing characters and large overfull boxes.
7. Compresses with Ghostscript (unless disabled) into `output/<id>.pdf`.

### Footnote style (series-wide)

All 48 volumes share one footnote convention, defined centrally in `styles/zxsw.sty`:

- **Marker**: a solid black circle with a white (knocked-out) number (`\zxswfootcircnum`), superscripted in the body text and baseline-aligned in the page-bottom note block.
- **Numbering**: restarts at 1 on every page (`footmisc` `perpage`), continuing in page order across the book. A note with a deliberately blank marker (e.g. book `04`'s page-39 errata) stays unnumbered.
- **`\footnotemark` must be used bare** — never wrapped in `\text{...}`: the `\text` wrapper re-executes the mark inside math box variants, stepping the footnote counter several times per logical note and corrupting the per-page numbers. Books `17`, `22`, `31` were normalized to the bare form.
- Individual books need no footnote settings; `\footnote` / `\footnotemark` + `\footnotetext` pairs behave as in standard LaTeX.

## Vector TikZ figures

Nearly all illustrations across the series have been vectorized into standalone TikZ sources under `books/<id>/tikz/*.tex`:

- **Book `32`** (`32_重排版.pdf` reference): decompiled directly from the all-vector figures in that PDF (preserving Bézier paths, clip rectangles and native labels) into TikZ.
- **Book `01`** (`01.epub` reference): redrawn as semantic TikZ from the higher-resolution images extracted from the EPUB.
- **All other books**: converted from the scanned figure crops and visually reviewed against the originals — combining contour vectorization (with glyph-preserving `--no-ocr` re-tracing where label OCR hurt quality) and exact parametric / hand-written TikZ for geometry, function plots, chess/board diagrams, flowcharts, circuits and Rubik's cube grids.

Integration is transparent at compile time: `\zxswfiggraphic{width}{path}` (used by `\zxswfig`, `\zxswfigpair`, `\zxswfigtriple` and the wrapfigure macros in `styles/zxsw.sty`) inputs `<path>.tex` when it exists and otherwise falls back to `\includegraphics`. Because TikZ figures are pure vector graphics and text labels, PDF file sizes drop and figures stay sharp at any zoom; the build pre-renders each figure once to a cached PDF (see [Building](#building)) so xelatex does not have to run the TikZ code on every pass. Only a small number of continuum-tone photographs and severely illegible source diagrams intentionally remain raster PNGs (e.g. in books `39`, `40`, `41`, `42`, `43`).

The conversion scripts and their usage are documented in `scripts/vectorize/README.md`. Rebuilding the PDFs themselves does **not** require Python packages beyond the standard library, nor OpenCV/potrace/tesseract — those are only needed to re-run vectorization.

## Series catalog

`ID` is the new sequential directory and Makefile number (`01`–`48`). `Catalog serial` is the official serial in `CATALOG.md` (`—` if not listed in the source catalog). `Original scan ID` is the old `01`–`48` filename prefix of the source scan.

| ID | Catalog serial | Title | Author | Original scan ID | Typeset pages |
|----|----------------|-------|--------|------------------|---------------|
| `01` | `010` | 思维的技巧 | 吴宣文 | `47` | 203 |
| `02` | `150` | 怎样列方程解应用题 | 赵宪初 | `01` | 55 |
| `03` | `151` | 面积关系帮你解题 | 张景中 | `02` | 121 |
| `04` | `152` | 怎样用配方法解题 | 奚定华 | `03` | 115 |
| `05` | `153` | 根与系数的关系及其应用 | 毛鸿翔编著 | `04` | 140 |
| `06` | `154` | 怎样添辅助线 | 余振棠谢传芳 | `05` | 111 |
| `07` | `155` | 圆和二次方程 | 马明 | `06` | 67 |
| `08` | `156` | 几何作图不能问题 | 邱贤忠、沈宗华 | `07` | 56 |
| `09` | `157` | 从勾股定理谈起 | 盛立人严镇军 | `08` | 95 |
| `10` | `158` | 从√2谈起 | 张景中 | `09` | 127 |
| `11` | `159` | 不等式 | 张弛 | `10` | 95 |
| `12` | `160` | 不等式的证明 | 吴承鄫李绍宗 | `11` | 169 |
| `13` | `161` | 奇数和偶数 | 常庚哲苏淳 | `12` | 94 |
| `14` | `162` | 射影几何趣谈 | 冯克勤 | `13` | 157 |
| `15` | `163` | 数学万花镜 | 史坦因豪斯 | `14` | 242 |
| `16` | `164` | 递归数列 | 陈家声、徐惠芳 | `15` | 156 |
| `17` | `165` | 从平面到空间 | 蒋声 | `16` | 124 |
| `18` | `166` | 平面向量和空间向量 | 吕学礼 | `17` | 148 |
| `19` | `167` | 几何变换 | 蒋声 | `18` | 166 |
| `20` | `168` | 一些不像“几何”的几何学 | 沈信耀 | `19` | 69 |
| `21` | `169` | 复合推理与真值表 | 戴月仙 | `20` | 140 |
| `22` | `170` | 数学归纳法 | 华罗庚 | `21` | 68 |
| `23` | `171` | 凸图形 | 吴利生、庄亚栋 | `22` | 74 |
| `24` | `172` | 三角恒等式及应用 | 张运筹 | `23` | 197 |
| `25` | `173` | 三角不等式及应用 | 张运筹 | `24` | 165 |
| `26` | `174` | 抽屉原则及其他 | 常庚哲 | `25` | 73 |
| `27` | `175` | 初等极值问题 | 程龙 | `26` | 167 |
| `28` | `176` | 图论中的几个极值问题 | 管梅谷 | `27` | 185 |
| `29` | `177` | 趣味的图论问题 | 单墫 | `28` | 154 |
| `30` | `178` | 矩阵对策初步 | 张盛开 | `29` | 72 |
| `31` | `179` | 从单位根谈起 | 蒋声 | `30` | 86 |
| `32` | `180` | 形形色色的曲线 | 蒋声 | `31` | 210 |
| `33` | `181` | 反射和反演 | 严镇军 | `32` | 122 |
| `34` | `182` | 极坐标与三角函数 | 陈福泰 | `33` | 164 |
| `35` | `183` | 反证法 | 孙玉清 | `34` | 106 |
| `36` | `184` | 棋盘上的数学 | 单墫、程龙 | `35` | 97 |
| `37` | `185` | 谈谈数学中的无限 | 谷超豪 | `36` | 74 |
| `38` | `186` | 模糊数学 | 刘应明 | `37` | 91 |
| `39` | `187` | 人造卫星轨道的分析和计算 | 俞文鮆、陈守吉 | `38` | 79 |
| `40` | `188` | 谈谈怎样学好数学 | 苏步青 | `39` | 37 |
| `41` | `189` | 世界数学名题选 | 陆乃超、袁小明 | `40` | 316 |
| `42` | — (not in catalog) | 生物数学趣谈 | 李金平、苏淳 | `41` | 96 |
| `43` | — (not in catalog) | 漫话电子计算机 | 张根法 | `42` | 143 |
| `44` | — (not in catalog) | 运动场上的数学 | 黄国勋、李炯生 | `43` | 98 |
| `45` | — (not in catalog) | SOS：编码纵横谈 | 谈祥柏 | `44` | 141 |
| `46` | — (not in catalog) | 数学探奇 | 米盖尔·德·古斯曼周克希译 | `45` | 197 |
| `47` | — (not in catalog) | 三角形趣谈 | 杨世明 | `46` | 238 |
| `48` | — (not in catalog) | 魔方 | 朱兆毅、沈庆海 | `48` | 121 |

## Source scan defects and missing text (`SOURCE_DEFECTS.md`)

Defects in the original scanned PDFs are far more numerous than a couple of isolated pages, so all 48 scans were audited page-by-page (dual OCR page-number tracking, full-page render/ink and MuPDF stream checks, and page-to-LaTeX text coverage). Full details, exact source PDF and printed page numbers, and handling notes are documented in **[`SOURCE_DEFECTS.md`](SOURCE_DEFECTS.md)**:

- **Volumes with source-level body or preface text loss** (5): `01` (preface p. 1 scan image stream truncated), `04` (original printed page 3 lower half torn, ~10+ lines lost; also corrupted solid-black cover image on source PDF p. 1), `29` (printed page 115 missing from scan), `31` (final printed page 66 missing, replaced in the scan by an `原书缺页` notice page), and `44` (printed page 97 missing from scan). Missing text is left as noted ellipses/footnotes and never fabricated.
- **Volumes whose source scan lacks front matter / copyright page** (5): `19`, `30`, `31`, `35` and `43` lack a title page and/or copyright page and contain no book-number/price data in the scan. Book `32`'s copyright block is printed at the end of its scan (source PDF p. 193) and has been recovered from there.
- **Uniform title pages and copyright pages**: every volume's inner title page (`扉页`, PDF page 2) uses book `01`'s `\makezxswtitlepage` design, and every volume uses a single bottom-aligned copyright-page layout modeled on page 3 of book `01` (`\makezxswcopyrightpage`) with each volume's own imprint data on PDF page 3. Where the source copyright page is absent, known fields are given and missing items are explicitly marked as absent from the scan.
- **Original page-number / date misprints without missing pages**: e.g. `11` misprints the page number of printed page 83 as `86` (text continuous), and `20` misprints `1989` as `1939` in the edition line (corrected to `1989`, with the original misprint recorded in `SOURCE_DEFECTS.md`). Original mathematical misprints are separately annotated in 258 `\zxswerrata` / footnote items across the books.

## Comparing with original PDFs locally

For local side-by-side verification, the 48 original scan PDFs are placed at **`original_pdfs/01.pdf` … `original_pdfs/48.pdf`** (plus `original_pdfs/catalog.pdf` for the publisher catalog), numbered with the same new `ID` as `output/01.pdf` … `output/48.pdf` and `books/01/` … `books/48/`. `original_pdfs/` is git-ignored so the large binary scans never enter GitHub; `original_scans.json` (tracked) maps every `ID` to its original Chinese scan filename (`<old_id>、书名 作者.pdf`) and SHA-256. Each volume's `books/<ID>/source_map.json` maps LaTeX `part_XX.tex` page ranges and referenced figure files to exact pages of `original_pdfs/<ID>.pdf`.

## Fonts (open / free for commercial use)

- **Sans-serif / headings (`\sffamily`, `\heiti`)**: **MiSans** (`fonts/MiSans-Regular.ttf`, `MiSans-Bold.ttf`), © Xiaomi (Beijing Xiaomi Mobile Software Co., Ltd.), free for commercial use under the *MiSans Font Intellectual Property License Agreement* (see `fonts/LICENSE-MiSans.txt`). Attribution: **this project uses MiSans as its sans-serif font** (本项目使用了 MiSans 字体作为非衬线字体；font files are bundled unmodified).
- **Serif / body CJK (`\rmfamily` CJK, `\zhsong`, `\kaishu`)**: **OPPO Serif SC** (`fonts/OPPOSerif.ttf`, variable font with wght axis 300–700; bold uses `axis=wght:700`), © Guangdong OPPO Mobile Telecommunications Corp., Ltd. / Beijing Hanyi Innovation Technology Co., Ltd., licensed under the **OPPO Sans Fonts License Agreement** (free for commercial use; see `fonts/LICENSE-OPPOSerif.txt`). Attribution: **this project uses OPPO Serif as its serif font** (本项目使用了 OPPO Serif 字体作为衬线字体；font file is bundled unmodified). Circled numbers ⑪–⑳ and ㉑–㊱ not present in OPPO Serif are drawn with TikZ (`\zxswcirclednum`).
- **Latin serif & math**: TeX Gyre Termes (`texgyretermes`, GUST open font license), Latin Modern Mono and `newtxmath` (LPPL) from standard TeX Live.
- Fonts are loaded by explicit `Path` from `fonts/` (symlinked into `build/<id>/fonts/` during builds), so no system CJK fonts (SimSun/Fandol/Noto) are required — including in CI containers that lack Chinese font packages.

Author and title names on covers and title pages follow each book's own printed title page. Where the publisher's catalog itself differs in small printed details (e.g. catalog serial 174 prints 《抽屉原则及其它》 while the book title page prints 《抽屉原则及其他》, catalog serial 166 prints 《平面向量与空间向量》 while the book title page prints 《平面向量和空间向量》), the book follows its own title page and `CATALOG.md` preserves the catalog's printed text.

## License and copyright

- The build scripts, LaTeX style file (`styles/zxsw.sty`), Makefile and CI configuration are released under the **MIT License** (see `LICENSE`).
- Bundled font files remain under their own licenses: MiSans under the MiSans Font License (`fonts/LICENSE-MiSans.txt`) and OPPO Serif SC under the OPPO Sans Fonts License Agreement (`fonts/LICENSE-OPPOSerif.txt`); `LICENSE` (MIT) does not apply to the font binaries.
- The re-typeset LaTeX manuscripts, TikZ covers and extracted figure assets are provided for research, preservation and study. The original texts, illustrations and intellectual property remain the copyright of their respective authors, translators and Shanghai Educational Publishing House. Please do not use this repository for unauthorized commercial distribution of copyrighted content.
