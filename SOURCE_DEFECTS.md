# Source Scan and Text Defects

This file records all verified defects and omissions in the source scans and the resulting re-typeset texts of the 48 volumes in this repository.

- Book `ID` (`01`–`48`) is the repository's new numbering (directory `books/<ID>/`, source directory `books/<id>/tex/`, built PDF `output/<ID>.pdf`, and original scan local copy `original_pdfs/<ID>.pdf`).
- `old_id` is the original scan filename prefix (`<old_id>、<title> <author>.pdf`). The exact original filename and SHA-256 of every source PDF are listed in [`original_scans.json`](original_scans.json). Local copies of the scans are git-ignored; see the main `README.md`.
- For mapping between LaTeX parts / figures and source PDF pages, see each volume's `books/<ID>/source_map.json`.

## 1. Missing body or preface text caused by source defects

Five volumes have verified source-level gaps that remove readable text. Page positions below are given both as **source PDF page number** (1-based page index inside the PDF file) and **printed page number** (the number printed in the footer) where applicable.

### `01` — 思维的技巧 (`old_id` = `47`): truncated scan image of preface page 1

- Source PDF **page 5** (preface page 1) contains a truncated CCITT image stream: rendering the page shows only the heading “前 言”, with the body of the page unreadable/missing.
- Surviving preface text resumes on source PDF **page 6** (preface page 2) starting mid-sentence (`值1的新分支。…`), so the body of preface page 1 and the opening part of that paragraph are missing.
- The LaTeX text records this explicitly in a footnote on the first preface page and does not fabricate the missing passage.
- **Body text is complete**: printed pages 1–231 are continuous from source PDF page 13 (`offset = -12`, verified on high-resolution page-foot crops). The final section `三十五 解答题目有窍门吗？` starts on printed page 223 per the original TOC and concludes naturally on printed page 231 (source PDF page 243), with normal trailing page whitespace. No body pages are missing.

### `04` — 怎样用配方法解题 (`old_id` = `03`): torn printed page 3 and corrupted cover image stream

- **Printed page 3 (source PDF page 8)** has the **lower half of the original paper page torn away**. Text stops mid-sentence at `一般地，可以`, and the ripped lower area contains only scattered paper/ink fragments before source PDF page 9 (printed page 4), which begins with display formulas `ax²+bx+c=(mx+n)² …` in section `一、完全平方式`. Approximately ten-plus lines of derivation between `一般地，可以` and the page-4 formulas are lost. The re-typeset text marks the gap with `……` and a footnote (`books/04/tex/part_01.tex`) rather than inventing text.
- **Source PDF page 1** (scan cover image) has a corrupted embedded JPEG stream (`Not a JPEG file: starts with 0x65 0x6e`, truncated stream padding; MuPDF renders the page almost solid black, with zero OCR text). The re-typeset cover is drawn anew in TikZ, so `output/04.pdf` page 1 is clean and complete.

### `29` — 趣味的图论问题 (`old_id` = `28`): printed page 115 missing from the scan

- Source PDF page 120 is printed **`·114·`** and source PDF page 121 jumps directly to printed **`·116·`** (page numbers confirmed on rendered page images, not OCR guesswork).
- Missing **printed page 115** falls inside the back-of-book exercise solutions (`习题五解答`): page 114 ends inside the solution block around item 5 (`…(3)(a)…不是平面图。这里从略。`), and page 116 begins mid-formula (`n−2 ≥ …`) immediately followed by item `10` and items `11`–`15`. One full page of solutions (roughly items 6–9 and surrounding formulas) is absent from the source scan.
- Adjacent PDF pages are consecutive (no placeholder or blank page inserted), and text on page 116 starts mid-expression, confirming a skipped leaf in the scan.

### `31` — 从单位根谈起 (`old_id` = `30`): final printed page 66 missing; the scan carries a “原书缺页” notice page

- Source PDF page 67 is printed **`·64·`** and source PDF page 68 is printed **`·65·`** (continuous body pages 1–65, verified on 260-dpi footer crops; body page 1 is source PDF page 4).
- Source PDF **page 69** is a large-print notice page reading **`原 书 缺 页`** inserted into the PDF, followed on source PDF **page 70** by a cover image (`www.kongfz.com` watermark).
- Therefore **printed page 66 (the final body page)** is missing from the original scan. The gap is at the end of the answer section (`练习题答案与提示`, which starts on printed page 59): page 65 ends with item 24's proof derivation (`…则四边形 M,A,B,C 共圆…即等式 MA = MB+MC` context), whose closing material on page 66 is lost.
- The notice page and trailing cover image are not typeset as body text.

### `44` — 运动场上的数学 (`old_id` = `43`): printed page 97 missing from the scan

- Source PDF page 99 is printed **`·96·`** and source PDF page 100 is printed **`·98·`** (page numbers verified on page images).
- Missing **printed page 97** falls in section `十三、谁是冠军？` during the derivation of match strength vectors: page 96 ends with the adjacency matrix of tournament graph `T₅` and the definition of adjacency-matrix entries, while page 98 starts mid-sentence (`…们的初始强度之和，设 αᵢ⁽³⁾…`). Approximately one page of formulas and explanation is absent from the source scan.

## 2. Front matter missing from source scans

Five source PDFs lack a title page and copyright page, and therefore contain **no price or book-number information anywhere in the scan** (verified by full-document OCR search for `定价`, `统一书号`, `ISBN` and `书号`).

| ID | Title (`old_id`) | First pages of source PDF | Missing from source scan | Handling in the uniform copyright page |
|----|------------------|---------------------------|--------------------------|-----------------------------------------|
| `19` | 几何变换 (`18`) | PDF p1 is directly the `前言` page `·1·` (not a cover) | cover, title page, copyright page | Standard layout lists the title, the author `蒋 声` and `上海教育出版社出版`; adds the note `原书扫描件缺版权页…` and omits the unknown book number and price |
| `30` | 矩阵对策初步 (`29`) | PDF p1 cover (`www.kongfz.com` watermark), PDF p2 directly `目录`, PDF p3 `引言` | title page, copyright page | Same: known fields only, with an explicit `缺载` note for edition, printing, size, print run, book number and price |
| `31` | 从单位根谈起 (`30`) | PDF p1 cover (`www.kongfz.com` watermark), PDF p2 directly `前言`, PDF p3 `目录` | title page, copyright page (and the final body page p. 66, see Section 1) | Same: known fields only, with an explicit note |
| `35` | 反证法 (`34`) | PDF p1 cover (printed series `初中学生数学课外阅读系列`), PDF p2 directly `序` | title page, copyright page | Known fields plus the series line `初中学生数学课外阅读系列`, with an explicit note |
| `43` | 漫话电子计算机 (`42`) | PDF p1 cover, PDF p2 directly `寄语青少年读者` | title page, copyright page | Known fields only, with an explicit note |

Other placement notes about copyright and blurb pages in the scans (the data is **not** missing; only the placement differs and is normalized in this edition):

- **`32` 形形色色的曲线 (`old_id` = `31`)**: the copyright block and the blurb (`内容提要`) are printed at the **end of the book, on the last page of the source PDF (PDF page 193)**, after the curve-name appendix (printed page 184 on PDF page 192). Its data is complete on the page image: editor `赵 斌`, cover design `韩希塘` and `姜品珠`, 6 printing sheets, 124,000 characters, first edition and first printing February 1985, print run 1–27,000, standard book number `7150·3320`, price 0.58 yuan. These fields are now used on page 3 of `output/32.pdf`. The short blurb on that last scan page is not typeset as a separate front section.
- Several other volumes print their copyright block together with the blurb on one page, or at the bottom of the blurb page (e.g. `07`, `10`, `24`, `25`, `28`, `48`), or after `\zxswfrontmatter` (`08`). All 48 volumes now have a dedicated copyright page in the exact style of `01`'s page 3, placed immediately after the inner title page (page 3 of the PDF), with the blurb preserved as its own front section.

## 3. Other scan anomalies, watermarks and non-book pages

- **`www.kongfz.com` (Kongfz used-book marketplace) watermarks and library stamps**: visible on covers of several source PDFs (e.g. `26` 抽屉原则及其他, `29` 趣味的图论问题, `30` 矩阵对策初步, `31` 从单位根谈起; library stamps reading `图书馆` or `图书专用章` also appear on covers such as `03` and `26`). Re-typeset covers are drawn in vector TikZ and are unaffected.
- **Tight bottom cropping on `30` 矩阵对策初步**: several pages are scanned/cropped with little bottom margin, so footer page numbers are partially clipped or hard to read; body text coverage checks show the pages' text is present and continuous through the final scanned body page.
- **Non-book index page at the end of `17` 从平面到空间 (`old_id` = `16`)**: source PDF page 112 is not a page of the book; it contains only the labels `书名 / 版权 / 前言 / 目录 / 正文` (title / copyright / preface / contents / body — a digitizer's navigation card). The book's body ends cleanly on source PDF page 111 (printed `·106·`). This index page is not typeset.

## 4. Original page-number and date misprints with no missing pages

- **`11` 不等式 (`old_id` = `10`)**: source PDF page 87's footer is misprinted as **`—86—`** instead of `83`. The footer sequence on consecutive source PDF pages 86–89 is **`82, 86, 84, 85`**, while body text and exercise numbering (`例7` → exercises 1, 2 → 3, 4, 5 → 6, 7) flow continuously across these pages. This is an original page-number misprint on one page, **not** missing pages 83–85.
- **`20` 一些不像“几何”的几何学 (`old_id` = `19`)**: the original copyright page prints September 1939 as the date of the first edition, while the same page gives September 1989 for the first printing and the preface is dated 1987. Corrected to September 1989 on the uniform copyright page; the original misprint is documented here.

## 5. Original mathematical and typographical misprints

The original editions contain numerous misprinted symbols, signs, coefficients, subscripts, exponents and exercise numbers. During proofreading these were either corrected with an explicit `\zxswerrata{...}{...}` macro (renders the corrected text with a footnote labelled `校订注`, "proofreading note") or annotated with `\footnote{...}`; a few doubtful items were kept verbatim with a note saying so.

Across the 48 books' current LaTeX sources there are **160 `\zxswerrata` items** and **98 additional errata/misprint footnotes** (**258 annotated items in total**). These are original printing errors, not scan omissions. Per-book counts of these annotated items:

| ID | Annotated | ID | Annotated | ID | Annotated | ID | Annotated |
|---|---|---|---|---|---|---|---|
| `01` | 9 | `13` | 0 | `25` | 8 | `37` | 4 |
| `02` | 0 | `14` | 5 | `26` | 6 | `38` | 3 |
| `03` | 11 | `15` | 4 | `27` | 2 | `39` | 3 |
| `04` | 13 | `16` | 6 | `28` | 5 | `40` | 0 |
| `05` | 15 | `17` | 2 | `29` | 8 | `41` | 16 |
| `06` | 3 | `18` | 2 | `30` | 7 | `42` | 4 |
| `07` | 3 | `19` | 5 | `31` | 7 | `43` | 3 |
| `08` | 2 | `20` | 2 | `32` | 5 | `44` | 1 |
| `09` | 1 | `21` | 3 | `33` | 3 | `45` | 8 |
| `10` | 5 | `22` | 2 | `34` | 7 | `46` | 8 |
| `11` | 3 | `23` | 8 | `35` | 5 | `47` | 13 |
| `12` | 14 | `24` | 3 | `36` | 9 | `48` | 2 |

## 6. What was checked and found not to be defective

1. **Missing font glyphs in built PDFs**: all 48 rebuilt books report `missing_chars_count = 0` in their `build/<id>/build_report.json` (no LaTeX `Missing character` log entries). All CJK fonts are bundled MiSans / OPPO Serif SC; math uses `newtxmath`. Missing characters in the texts are therefore source-text omissions (Section 1), not missing font glyphs.
2. **Full body page-number continuity scan**: all ~12,000 source PDF pages were checked using local RapidOCR bottom-of-page labels plus MinerU `page_number` blocks (where available), tracking the 5–8-page median page-number offset (`printed_page − pdf_page`). Persistent offset shifts were separated from temporary OCR digit misreads (e.g. `3x` misread as `8x` on books `01`, `22`, `26`, `31`, verified by 300-dpi crops to read `129–131` etc. correctly). Excluding front-matter-to-body page-number restarts, the only genuine body missing pages are `29` (p. 115), `31` (p. 66) and `44` (p. 97), plus the preface scan corruption on `01` and torn page 3 on `04`.
3. **Page-to-LaTeX coverage check**: every source PDF page with ≥16 Chinese characters was sliced into 4-character CJK shingles and matched against the book's full LaTeX sources (comments excluded). Only a handful of pages scored low, and each was checked: they were figure-label pages, numeric tables or flowcharts whose graphics are embedded as `figures/` images, or prose confirmed present verbatim in TeX (e.g. `16` salt-water problem on PDF page 131 is present in `books/16/tex/part_06.tex`). **No complete prose page present in a source scan was omitted from the re-typeset LaTeX.**
4. **Part-merge integrity**: `scripts/build/build_book.py` joins parts without deleting body text; cross-part sentences/formulas are concatenated in full.

## 7. Local side-by-side comparison with the original scans

- Put or keep the original scans at `original_pdfs/01.pdf` … `original_pdfs/48.pdf` (already populated locally in this workspace; git-ignored so binary scans are not pushed to GitHub). `original_pdfs/catalog.pdf` is the publisher catalog scan.
- `output/01.pdf` … `output/48.pdf` use the **same two-digit ID** (`original_pdfs/19.pdf` ↔ `output/19.pdf` ↔ `books/19/`).
- Because front matter is rebuilt uniformly (drawn cover on PDF p.1, inner title page on p.2, uniform copyright page on p.3, Roman-numbered prefaces/blurbs, TOC, Arabic-numbered body starting at 1), PDF page indices differ from the scan. Use `books/<ID>/source_map.json` (`body_start_pdf_page`, `toc_pdf_pages`, `parts_source_pages`, `referenced_figures_source`) and `original_scans.json` (original Chinese scan filenames and SHA-256) to jump to exact source pages.
