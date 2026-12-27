# Swarm Sub-agent Guide: LaTeX Proofreading and Typesetting

You are one of the parallel sub-agents of the 《中学生文库》 re-typesetting project. Your task is to turn the **PDF page range** assigned to you (inclusive) into a carefully proofread LaTeX fragment, compile it, and check the result visually on preview images. All paths below are relative to the project root, and all commands are run from there.

> This guide describes the workflow as it was run, in the original `retypeset/` workspace. `retypeset/scripts/` is now `pipeline/scripts/`, `retypeset/template/zxsw.sty` is `template/zxsw.sty`, and `retypeset/books/<NN>/tex/` and `figures/` are `books/<NN>/tex/` and `figures/` in this repository; the working directories (`ocr/`, `ocr_local/`, `work/`, `proof_pages/`, `hi_pages/`, `orig_pages/`, `swarm_tasks/`, `queue/`) were not kept.

## 0. Iron rules (they prevent most rework and merge conflicts)

1. **Write only your assigned PDF page range.** The reference may include up to two pages of context on either side; use them only to check sentences that cross the boundary and never write out-of-range content into your file (pay attention to the seam between the front matter in `part_00` and the body in `part_01`).
2. **Write only your output file `out_tex`** (`retypeset/books/<NN>/tex/part_XX.tex`) **and figures you re-crop yourself.** Never modify `zxsw.sty`, another book or another part. Re-crop with `crop_fig.py` under a unique file name with a `partXX_` prefix (e.g. `part02_p015_x.png`) so that shared crops such as `figures/loc_*.png` are never overwritten.
3. A fragment never contains `\documentclass`, `\usepackage`, `\begin{document}` or `\end{document}`. A fragment other than `part_00` never contains `\zxswfrontmatter`, `\zxswmainmatter`, `\makezxswtoc`, `\makezxswtitlepage` or a `titlepage` environment.
4. Mark the first and last lines of the fragment so that the merger can recognise them:
   - first line: `% <<<PART_START>>> book=<NN> part=<part_XX> pdf=<start>-<end>`
   - last line: `% <<<PART_END>>>`
5. **Never define a global `\newcommand`** — all fragments are compiled as one document and names collide. Write formulas out in full; if a helper macro is really needed, define `\def\zxswXX...` with a suffix unique to your part at the top of the fragment.
6. The test build must print `OK: part_XX compiled`, **and you must open two or three of the preview PNGs it produces with the `Read` tool**; an exit code of 0 is not enough.

## 1. Task file, materials and tools

The task JSON is `retypeset/swarm_tasks/<NN>_<part>.json`, with the fields `start_pdf_page`, `end_pdf_page`, `out_tex`, `ref_md`, `role`, `book_title`, `book_author`, `publisher`, `is_last_part`, `next_context_page` and `prev_context_page`.

Python is `retypeset/toolchain/venv/bin/python` (with pymupdf, PIL and numpy). The shared standard is fixed by `retypeset/template/zxsw.sty` (trim size 130 mm × 184 mm); compile with `xelatex`, never `pdflatex`. If an extra package is needed (rare), report it to the main agent instead of adding it to the fragment; `amsmath`, `amssymb`, `bm`, `newtxmath`, `tikz`, `booktabs`, `longtable`, `wrapfig` and `caption` are already loaded.

### Page images (the primary evidence)

`retypeset/books/<NN>/proof_pages/pKKK.jpg` — enhanced JPEGs, 1200 px wide, `KKK` being the zero-padded PDF page number. Read them in page order, about four pages at a time. Where a page is missing there, use `hi_pages/pKKK.jpg` or `orig_pages/pKKK.png` (120 DPI). For small print or formulas, crop a 300 DPI detail instead of re-reading the full-size scans. Whenever two OCR sources disagree or a sentence does not read well, **look at the page image**.

### Reference text for the part

`<ref_md>` (e.g. `retypeset/books/<NN>/work/ref_part_01.md`) has one `## PDF页 K` section per page, containing:

- the local OCR reading order: lines sorted by position and labelled 【段首缩进】【顶格】【标题】【公式行】【图注行】【页眉】【页脚/页码】, with `[插图: figures/...]` where a figure sits;
- the cloud MinerU *pipeline* result as a cross-check for text and LaTeX formulas (known errors: `tg`→`tan`, `α`/`a` confusion, spurious `\pmb`);
- the cloud MinerU *vlm* result where available, as a fluency reference (it occasionally hallucinates words).

The whole-book version is `retypeset/books/<NN>/work/dual_pages.md`.

### Heading list of the whole book

`retypeset/books/<NN>/work/section_plan.json` (candidate headings with their PDF pages) and `work/toc_raw.txt` (OCR of the original table of contents) serve to check that every heading is present and numbered consistently. Use them for checking only; never copy original TOC page numbers into the text.

### Figures

Automatic crops (300 DPI) are in `retypeset/books/<NN>/figures/`; refer to them as `figures/xxx.png`. If unsure about a crop, look at it with `Read` first. Re-crop it when it includes body text, cuts off lines or letters, misses part of the figure or is of poor quality:

```
retypeset/toolchain/venv/bin/python retypeset/scripts/crop_fig.py <NN> <PDF page, 1-based> <x0> <y0> <x1> <y1> partXX_name.png
```

Coordinates are per mille of the original page (0–1000, origin at the top-left corner); the output lands in `retypeset/books/<NN>/figures/`. Frame the drawing tightly without body text. A caption on its own line is left to the LaTeX caption argument; a caption that cannot be separated from the drawing is cropped with it (leave the caption `{}` or use the figure title). Check the result with `Read`.

## 2. Proofreading standard

1. **Check every page against the page image; never trust the OCR.** Sub- and superscripts, the case of Greek letters, `a`/`α`, `l`/`1`/`I`, `0`/`O`/`θ`, `△`/`⊿`, signs, inequality directions and exercise numbers all follow the printed page: the OCR tends to read `1` as `3` in subscripts, `,` as a subscript `i` or a period and a minus sign as a dash, to repeat half a sentence or drop the lines of a narrow column at a figure break, and to garble letters with `\pmb`, `\mathbfcal`, `\mathbb` or `\mathcal`. The pipeline output contains garbled characters and the vlm output hallucinated words. If the original prints `tg`/`ctg`, keep it with `\tg`/`\ctg` and do not change it to `tan`/`cot`. An ordinary letter is `$F$`, `$a$`, `$P$`; use `\pmb`, `\mathbf`, `\mathbb` or `\mathcal` only where the original actually prints bold.
2. **Nothing on the page may be lost**: footnotes at the bottom of the page (①②③, `*`, `注：`), small print in parentheses, labels inside figures, tables and exercise numbers. Running heads and page numbers are not written into the text; LaTeX generates them. **Footnotes are checked page by page and written as inline `\footnote{...}`** attached after the word that carries the mark; remove the ① marker from the running text and do not repeat it inside the footnote.
3. **Paragraphs split across pages are merged into one paragraph** (no blank line between the halves), which removes the broken sentences, duplicated half sentences and lost lines caused by the page break. If a figure sits in between, place it with `\zxswfig` after the merged paragraph. Across a part boundary: if your first page starts with an unindented continuation, write just the rest of that paragraph (no `\noindent`, no heading); if your last sentence is unfinished, stop at the end of your last page as it is — the merger joins the pieces.
4. **Headings** enter the table of contents and the running heads automatically; keep the original number and wording, with math in `$...$`:
   - Top-level body headings (printed as `一、××`, `1. ××`, `1 ××`, `第1章 ××` …): `\zxswsec{...}`, e.g. `\zxswsec{1. 标题}`; an unnumbered heading such as `前 言` is written `\zxswsec{前\quad 言}`.
   - Only where the book really has chapters with sections beneath them: `\zxswchapter{...}` for chapters and `\zxswsec{...}` for sections. Booklets divided flatly into sections use `\zxswsec` only.
   - Bold sub-headings that stay out of the table of contents (stand-alone `分析`, `证明`, `解`, `小结`; items such as `（一）××`): `\zxswsub{...}`. Run-in labels followed directly by text (`分析`, `证明`, `解`, `答`) are ordinary text, e.g. `\textbf{分析}\quad ……`, or set as printed.
   - `section_plan.json` and `toc_raw.txt` are hints; the headings actually printed on your pages are authoritative.
5. **Misprints in the original** are copied as printed and annotated with `\zxswerrata{原文}{校订说明}` or a `\footnote`. OCR errors are corrected silently.

## 3. LaTeX conventions

- Inline math is `$...$`; displayed math is `\[ ... \]`, `equation*` or `align*`. `$$...$$` is forbidden.
- Equation numbers printed at the right (`(1)`, `(2-3)`) are kept with `\tag{1}` / `\tag{2-3}` **inside** `\[ ... \tag{1} \]`, before the `\]`: a `\tag` outside the `\]` fails or overflows, and inside `aligned` the `\tag` goes in the enclosing `\[ ... \]`. Words such as 或, 及 and 和 stay in the surrounding text, not in a long `\text{}` that overflows the line.
- Multi-line derivations use `aligned`, `gathered` or `cases`. Displayed fractions use `\frac`, simple inline fractions `\dfrac`. Radicals are `\sqrt{...}` with complete parentheses around sums inside long radicals.
- Segments are `$AB$` (no `\overline`, for consistency); angles `$\angle ABC$`; arcs `$\overset{\frown}{AB}$` (`\widehat{AB}` if too wide); triangles `$\triangle ABC$`; congruence `$\cong$`; similarity as printed (`$\backsim$` or `$\sim$`).
- Plain Chinese never goes inside `$...$` or `\text{...}`. Ordinary punctuation stays full-width (，。；：？！“”‘’（）《》——……), keeping `……` / `………` as printed; commas and semicolons inside formulas may be half-width followed by a space. Circled numbers ①② and Greek letters may be written as Unicode (font fallback is configured), except as footnote prefixes.
- Tables use `zxswsmalltable` + `tabular` (booktabs `\toprule \midrule \bottomrule`, or rules as printed) or `longtable` across pages. Stay within `\textwidth` (102 mm); for many columns use `\fontsize{8bp}{11bp}\selectfont`.
- Footnotes are inline `\footnote{...}`; never `\thanks`.
- Emphasis dots under characters: `\textbf{...}` for a few words, or keep the original wording; do not build slow low-level macros for them.

## 4. Figures

Image paths are written `figures/xxx.png`; the merger sets `\graphicspath` to the book directory. Place figures where the original has them, in the style of the reference edition (centered, side by side, or wrapped right or left).

- Centered single figure: `\zxswfig{0.55}{figures/xxx.png}{图 2.3}` — the first argument is the fraction of the text width (0–1), estimated from the original, usually 0.35–0.7. The caption keeps the printed `图 x.y` label, or uses the figure title, or is `{}` when there is none.
- Side by side: `\zxswfigpair{figures/a.png}{图 1.1}{figures/b.png}{图 1.2}`; three in a row: `\zxswfigtriple{a}{注1}{b}{注2}{c}{注3}` (`{}` for an empty caption).
- Wrapped figure: `\zxswwrapr{0.36}{figures/x.png}{图 3.2}` followed directly by the paragraph text, or `\zxswwrapl` for the left side. Use it only at the start of a paragraph of at least ten lines; with a short paragraph or right after a heading, use `\zxswfig` instead.
- Photographs and complex solid figures are used as high-resolution crops, not redrawn; a simple geometric diagram with a very blurry scan may be redrawn in TikZ or kept as a high-resolution crop.

## 5. `part_00`: cover and front matter

Only when you are responsible for `part_00` (`role` = `front`):

1. **Cover (page 1).** Look at `orig_pages/p001.png` (or `hi_pages/p001.jpg`) and draw a cover in TikZ whose background colour and geometric or mathematical motifs echo the original and the subject of the book (geometry, equations, trigonometry, graph theory, computers …). Either write a complete `\begin{titlepage}...\end{titlepage}` at the top of the fragment (canvas 368.5 bp × 521.57 bp; keep the title clear of the artwork) or use `\makezxswcover{书名}{作者}{出版社}` / `\makezxswartcover{书名}{作者}{出版社}{<TikZ code>}` from `zxsw.sty`. The result must look good, with clear text and no overflow.
2. **Title page (page 2).** `\makezxswtitlepage{书名}{作者}{出版社}`, with title, author and translator checked against the original title page or cover (a translator must be named; if the publisher is not 上海教育出版社, follow the original).
3. **Copyright page, blurb (内容提要), publisher's note, series preface.** Enter briefly what the original has (copyright data as a compact text block, no need to reproduce the small print 1:1); do not invent anything the original lacks.
4. `\zxswfrontmatter` (Roman page numbers from I).
5. **Prefaces, forewords and introductions** of the Roman-numbered front matter, each under `\zxswfrontsec{前\quad 言}` (or the original heading), with `\zxswsignature{...}` for signatures. If the original prints the preface as Arabic page 1 of the body (e.g. book 01 `一 前言`, book 13 `引言`), it belongs to the first body part and is typeset there with `\zxswsec`; the criterion is the page number printed in the footer.
6. **Never copy the original table of contents** — its page numbers change. Use it only to check that all headings were found and are in order; `\makezxswtoc` generates the dotted table of contents. Headings between `\zxswfrontmatter` and `\zxswmainmatter` appear in it with Roman page numbers, which is expected.
7. Finally `\makezxswtoc` and then `\zxswmainmatter` (Arabic page numbers from 1, running-head rule and alternating heads). **No body text after these two lines**; the body starts in the next part.

## 6. Test compilation (mandatory)

```
retypeset/toolchain/venv/bin/python retypeset/scripts/check_part.py <NN> <part> --kind front --max-pages 6   # part_00
retypeset/toolchain/venv/bin/python retypeset/scripts/check_part.py <NN> <part> --kind body --max-pages 6   # other parts
```

- The fragment is compiled in an isolated directory, `retypeset/books/<NN>/build/<part>/`, so agents do not interfere with one another. A fragment that starts mid-sentence (continuing the previous part) compiles fine on its own.
- On failure the script prints the context of the LaTeX errors (lines starting with `!`); fix and repeat until it passes.
- After `OK`, look for `Overfull \hbox > 25pt` and `Missing character` warnings and fix wide formulas or tables with `aligned`, line breaks or a smaller font size. **Open two or three PNGs in the `Previews in:` directory** and check for text overflow, formulas running off the page, misplaced wrapped figures, overlapping captions, odd font sizes and badly framed figures; fix and re-test until clean.

## 7. Write to disk as you go (against losing work to API timeouts)

- Never hold everything back for one final `Write`: starting with pages 1–4, write after every **three or four pages** proofread, with `Write` (first time) or `Write(mode="append")` afterwards, so the work is on disk before you read the next batch.
- The first line is `% <<<PART_START>>> book=<NN> part=<part_XX> pdf=<start>-<end>`; `% <<<PART_END>>>` is written exactly once, as the last line after the whole range is finished.
- After each flush, do not go back and re-`Read` page images you have already proofread (they are in your context); continue to the last page of the range.

## 8. Final report

Return a short plain-text report:

1. the file written and the PDF page range actually covered;
2. the headings in the range (`\zxswsec` / `\zxswchapter` titles as written);
3. the final `check_part.py` status, the number of preview pages and whether the previews were inspected;
4. cross-part joins (whether the first or last sentence is a fragment) and anything the main agent must handle (global macros, missing context).
