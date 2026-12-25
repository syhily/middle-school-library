# Middle School Library (《中学生文库》) — LaTeX Re-typeset Edition

This repository contains a complete LaTeX re-typesetting of **48 volumes** of the classic Chinese popular-mathematics and general-knowledge series *Middle School Library* (《中学生文库》, Shanghai Educational Publishing House).

The manuscripts were recovered from scanned PDFs using OCR (local OpenVINO PP-OCRv6 / RapidLayout plus MinerU cloud cross-checking) and parallel swarm proofreading against page images. Formulas, equation numbering, footnotes and figures were restored in LaTeX, and vector TikZ covers were drawn in the visual style of a reference re-typeset edition.

Each book is formatted at **130 × 184 mm** trim size with Roman-numbered front matter, an auto-generated table of contents, hyperlinked PDF bookmarks, Arabic-numbered body pages, and cropped figures from the scans.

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
│   │   ├── tex/          # Proofread LaTeX parts (part_00.tex .. part_XX.tex)
│   │   └── figures/      # Only the figures referenced by this volume's .tex files
│   ├── ...
│   └── 48/
├── scripts/
│   └── build_book.py     # Merges parts, compiles with xelatex, compresses PDF
├── styles/
│   ├── zxsw.sty          # Custom book style (layout, fonts, macros, figures)
│   └── zxsw_logo.pdf     # Emblem used on front-matter title pages
├── .gitignore
├── books.json            # Series index (id, catalog_id, old_id, title, pages, ...)
├── CATALOG.md            # OCR-proofread publisher catalog + book renumbering mapping
├── LICENSE               # MIT License
├── Makefile              # Build entry point
└── README.md
```

Scanned source PDFs and OCR intermediate dumps are **not** included in this repository; everything needed to compile the books (`tex/` and `figures/`) is already committed.

## Requirements

- **Python 3.9+** — standard library only (`build_book.py` has no third-party Python dependencies).
- **TeX Live 2022 or newer** (or MacTeX / MiKTeX) with `xelatex` and packages included in a full TeX Live installation:
  - `ctex` and `fandol` fonts
  - `tex-gyre` (`texgyretermes`), `lm` (Latin Modern), `cm-unicode` (`cmunrm.otf`)
  - `dejavu` (`DejaVuSans.ttf`, universal fallback for circled digits)
- **Ghostscript (`gs`)** — optional, used to compress grayscale figure images in output PDFs. Disable with `COMPRESS=0` if unavailable.
- Optional CJK fallback fonts: SimSun (macOS/Windows) or Noto Sans CJK / Source Han Serif (Linux, e.g. `fonts-noto-cjk`). Without SimSun, the template falls back automatically to FandolSong.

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
make -j4 all     # parallel build with 4 concurrent jobs (isolated build/<id>/ directories)
```

Each book runs `xelatex` three times (default `PASSES=3`) in an isolated `build/<id>/` directory. Final PDFs are written to `output/01.pdf` … `output/48.pdf` with ASCII names.

### Other targets and options

```bash
make list        # print all 48 book IDs, titles and typeset page counts
make help        # usage summary
make clean       # remove build/ and output/

make 01 PASSES=2 COMPRESS=0     # custom pass count, skip Ghostscript compression
PYTHON=python3.11 make 02       # choose a specific Python interpreter

# Direct script invocation (zero-pads integers 1..48 to two digits):
python3 scripts/build_book.py 01
python3 scripts/build_book.py 1    # equivalent to 01
```

## How the build works

`books/<id>/tex/part_00.tex` is the front-matter part (TikZ cover, `\makezxswtitlepage`, imprint page, prefaces in Roman-numbered front matter, `\makezxswtoc` and `\zxswmainmatter`). Subsequent parts contain the body text.

`scripts/build_book.py` performs the merge pipeline that produced the reference PDFs:

1. Reads the ordered part list from `books/<id>/book.json`.
2. Sanitizes each part (strips stray document-level commands, namespaces user macros to avoid cross-part collisions).
3. Normalizes heading levels and joins sentences/formulas split across adjacent parts.
4. Generates a wrapper `main.tex`, links `figures/` and copies `zxsw.sty` into `build/<id>/`.
5. Runs `xelatex` and checks `main.log` for errors, missing characters and large overfull boxes.
6. Compresses with Ghostscript (unless disabled) into `output/<id>.pdf`.

## Series catalog

`ID` is the new sequential directory and Makefile number (`01`–`48`). `Catalog serial` is the official serial in `CATALOG.md` (`—` if not listed in the source catalog). `Original scan ID` is the old `01`–`48` filename prefix of the source scan.

| ID | Catalog serial | Title | Author | Original scan ID | Typeset pages |
|----|----------------|-------|--------|------------------|---------------|
| `01` | `010` | 思维的技巧 | 吴宣文 | `47` | 249 |
| `02` | `150` | 怎样列方程解应用题 | 赵宪初 | `01` | 66 |
| `03` | `151` | 面积关系帮你解题 | 张景中 | `02` | 145 |
| `04` | `152` | 怎样用配方法解题 | 奚定华 | `03` | 129 |
| `05` | `153` | 根与系数的关系及其应用 | 毛鸿翔编著 | `04` | 168 |
| `06` | `154` | 怎样添辅助线 | 余振棠谢传芳 | `05` | 138 |
| `07` | `155` | 圆和二次方程 | 马明 | `06` | 74 |
| `08` | `156` | 几何作图不能问题 | 邱贤忠、沈宗华 | `07` | 65 |
| `09` | `157` | 从勾股定理谈起 | 盛立人严镇军 | `08` | 108 |
| `10` | `158` | 从√2谈起 | 张景中 | `09` | 146 |
| `11` | `159` | 不等式 | 张弛 | `10` | 112 |
| `12` | `160` | 不等式的证明 | 吴承鄫李绍宗 | `11` | 194 |
| `13` | `161` | 奇数和偶数 | 常庚哲苏淳 | `12` | 104 |
| `14` | `162` | 射影几何趣谈 | 冯克勤 | `13` | 187 |
| `15` | `163` | 数学万花镜 | 史坦因豪斯 | `14` | 275 |
| `16` | `164` | 递归数列 | 陈家声、徐惠芳 | `15` | 179 |
| `17` | `165` | 从平面到空间 | 蒋声 | `16` | 144 |
| `18` | `166` | 平面向量和空间向量 | 吕学礼 | `17` | 172 |
| `19` | `167` | 几何变换 | 蒋声 | `18` | 193 |
| `20` | `168` | 一些不像“几何”的几何学 | 沈信耀 | `19` | 81 |
| `21` | `169` | 复合推理与真值表 | 戴月仙 | `20` | 175 |
| `22` | `170` | 数学归纳法 | 华罗庚 | `21` | 73 |
| `23` | `171` | 凸图形 | 吴利生、庄亚栋 | `22` | 87 |
| `24` | `172` | 三角恒等式及应用 | 张运筹 | `23` | 219 |
| `25` | `173` | 三角不等式及应用 | 张运筹 | `24` | 189 |
| `26` | `174` | 抽屉原则及其他 | 常庚哲 | `25` | 71 |
| `27` | `175` | 初等极值问题 | 程龙 | `26` | 197 |
| `28` | `176` | 图论中的几个极值问题 | 管梅谷 | `27` | 217 |
| `29` | `177` | 趣味的图论问题 | 单墫 | `28` | 182 |
| `30` | `178` | 矩阵对策初步 | 张盛开 | `29` | 78 |
| `31` | `179` | 从单位根谈起 | 蒋声 | `30` | 95 |
| `32` | `180` | 形形色色的曲线 | 蒋声 | `31` | 239 |
| `33` | `181` | 反射和反演 | 严镇军 | `32` | 141 |
| `34` | `182` | 极坐标与三角函数 | 陈福泰 | `33` | 187 |
| `35` | `183` | 反证法 | 孙玉清 | `34` | 131 |
| `36` | `184` | 棋盘上的数学 | 单墫、程龙 | `35` | 111 |
| `37` | `185` | 谈谈数学中的无限 | 谷超豪 | `36` | 81 |
| `38` | `186` | 模糊数学 | 刘应明 | `37` | 104 |
| `39` | `187` | 人造卫星轨道的分析和计算 | 俞文鮆、陈守吉 | `38` | 89 |
| `40` | `188` | 谈谈怎样学好数学 | 苏步青 | `39` | 42 |
| `41` | `189` | 世界数学名题选 | 陆乃超、袁小明 | `40` | 336 |
| `42` | — (not in catalog) | 生物数学趣谈 | 李金平、苏淳 | `41` | 107 |
| `43` | — (not in catalog) | 漫话电子计算机 | 张根法 | `42` | 170 |
| `44` | — (not in catalog) | 运动场上的数学 | 黄国勋、李炯生 | `43` | 110 |
| `45` | — (not in catalog) | SOS：编码纵横谈 | 谈祥柏 | `44` | 152 |
| `46` | — (not in catalog) | 数学探奇 | 米盖尔·德·古斯曼周克希译 | `45` | 230 |
| `47` | — (not in catalog) | 三角形趣谈 | 杨世明 | `46` | 278 |
| `48` | — (not in catalog) | 魔方 | 朱兆毅、沈庆海 | `48` | 134 |

## Notes on source scan defects

Two volumes have defects in the original scanned PDFs, reproduced faithfully with notes rather than fabricated text:

- **44 — 运动场上的数学** (original scan ID `43`, not in catalog): printed page 97 is missing from the source scan (pagination jumps from 96 to 98).
- **01 — 思维的技巧** (original scan ID `47`, catalog serial `010`): the first page of the preface has a truncated CCITT image stream in the source PDF leaving only the heading; surviving text is transcribed with an explanatory footnote.

Author and title names on covers and title pages follow each book's own printed title page. Where the publisher's catalog itself differs in small printed details (e.g. catalog serial 174 prints 《抽屉原则及其它》 while the book title page prints 《抽屉原则及其他》, catalog serial 166 prints 《平面向量与空间向量》 while the book title page prints 《平面向量和空间向量》), the book follows its own title page and `CATALOG.md` preserves the catalog's printed text.

## License and copyright

- The build scripts, LaTeX style file (`styles/zxsw.sty`), Makefile and CI configuration are released under the **MIT License** (see `LICENSE`).
- The re-typeset LaTeX manuscripts, TikZ covers and extracted figure assets are provided for research, preservation and study. The original texts, illustrations and intellectual property remain the copyright of their respective authors, translators and Shanghai Educational Publishing House. Please do not use this repository for unauthorized commercial distribution of copyrighted content.
