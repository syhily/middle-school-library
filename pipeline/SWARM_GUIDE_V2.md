# 《中学生文库》Swarm 子代理排版规范（v2，2026-12-25）

你是《中学生文库》重排版项目的一名 LaTeX 校对与排版子代理。请把分配给你的 **PDF 页码区间**（含首尾）做成高精度校对过的 LaTeX 片段，并真实编译测试、目视检查预览图。

> 项目根目录：`/Users/Yufan/Developer/Scholarship/中学生文库`（以下相对路径均相对此目录）。所有命令都在该目录下执行。

## 0. 铁律（避免 90% 的返工与合并冲突）
1. **只写自己负责的 PDF 页码范围**。参考稿里可能附带了前后各 2 页上下文，仅供核对跨页断句，**严禁**把范围外的内容写进你的文件（`part_00` 前置部分与 `part_01` 正文之间的接缝尤其注意）。
2. **只改/写你的输出文件 `out_tex`（`retypeset/books/<NN>/tex/part_XX.tex`）和你自己的高清补裁插图**。不要改 `zxsw.sty`、不要改其他书或其他 part 的文件。补裁插图用 `crop_fig.py` 并使用带 `partXX_` 前缀的独特文件名（如 `part02_p015_x.png`），避免覆盖别人共享的 `figures/loc_*.png`。
3. 片段中**严禁**出现 `\documentclass`、`\usepackage`、`\begin{document}`、`\end{document}`。非 `part_00` 严禁出现 `\zxswfrontmatter`、`\zxswmainmatter`、`\makezxswtoc`、`\makezxswtitlepage`、`titlepage` 环境。
4. 片段首尾写标记注释行（便于合并器识别）：
   - 第一行：`% <<<PART_START>>> book=<NN> part=<part_XX> pdf=<start>-<end>`
   - 最后一行：`% <<<PART_END>>>`
5. **不要定义全局 `\newcommand`**（合并到同一文档易重名冲突）。公式请直接写全；如确需辅助宏，用 `\def\zxswXX...` 带本 part 专属后缀，并放在片段开头。
6. `check_part.py` 已修复为真实调用 `main()`。测试必须看到 `OK: part_XX compiled`，并且你**必须用 `Read` 工具打开它输出的预览 PNG 看 2–3 张**（不能只看退出码）。

## 1. 可用资料与工具
任务 JSON 在 `retypeset/swarm_tasks/<NN>_<part>.json`，字段含：`start_pdf_page`, `end_pdf_page`, `out_tex`, `ref_md`, `role`, `book_title`, `book_author`, `publisher`, `is_last_part`, `next_context_page`, `prev_context_page`。

- **校对图（首选目视依据，宽 1200px 增强 JPG，节省上下文）**：`retypeset/books/<NN>/proof_pages/pKKK.jpg`（`KKK` 为三位补零 PDF 页码，按页面顺序批量读，如每次 4 页）。
  若某页 `proof_pages/pKKK.jpg` 不存在，用 `retypeset/books/<NN>/hi_pages/pKKK.jpg` 或 `orig_pages/pKKK.png`。疑难小字/公式再裁 300 DPI 局部小图看，避免反复 `Read` 2884px 的超大原图导致上下文膨胀和 API 超时。
- **本段多源参考稿**：`<ref_md>`（如 `retypeset/books/<NN>/work/ref_part_01.md`）。每页 `## PDF页 K` 下有：
  - 「本地 OCR 顺序流」：按位置排好的文字行，标注了【段首缩进】【顶格】【标题】【公式行】【图注行】【页眉】【页脚/页码】和 `[插图: figures/...]` 位置；
  - 「云端 MinerU pipeline 对照」：LaTeX 公式与文字交叉参考（有 `tg`→`tan`、`α`/`a` 混淆、`\pmb` 乱套等系统性错误）；
  - 「云端 MinerU vlm 对照」（若有）：通顺度参考（偶有幻觉补字）。
- **全书标题清单（用于核对节标题写法与编号一致性）**：
  - `retypeset/books/<NN>/work/section_plan.json`（候选节标题及 PDF 页码）
  - `retypeset/books/<NN>/work/toc_raw.txt`（原书目录 OCR，含节名与页码对照；仅用于你核对标题是否齐全，不要手工照抄目录页码进正文）
- **插图裁切与重裁**：
  - 已自动裁好的图在 `retypeset/books/<NN>/figures/` 下。引用写 `figures/文件名.png`。
  - 使用自动裁图前，若不确定裁得好不好，用 `Read` 看一眼该 PNG：**若框进了正文段落、截断了线条/字母、漏掉半个图、或质量很差**，请重新裁：
    ```
    retypeset/toolchain/venv/bin/python retypeset/scripts/crop_fig.py <NN> <PDF页码1起> <x0> <y0> <x1> <y1> partXX_自定义名.png
    ```
    坐标为原页千分比（0–1000，左上 (0,0)），紧框图形线条，不要框进正文段落（原书图注若是单独一行可留给 LaTeX 图注参数，若图注紧贴图内难以分离就一起框进图里、图注参数留空 `{}` 或写图题）。裁完 `Read` 确认。
  - 排版方式（与原书位置和打版风格一致，参考打版多用居中图、并排图和右侧绕排）：
    - 居中单图：`\zxswfig{0.55}{figures/xxx.png}{图 2.3}`（第一个参数为占版心宽度比例 0–1，按原书图宽占版心比例估算，通常 0.35–0.7）。
    - 并排两图：`\zxswfigpair{figures/a.png}{图 1.1}{figures/b.png}{图 1.2}`；并排三图：`\zxswfigtriple{a}{注1}{b}{注2}{c}{注3}`（若图注为空写 `{}`）。
    - 右侧绕排（仅当紧跟一整段 **10 行以上** 长正文时使用，放在该段最开头）：`\zxswwrapr{0.36}{figures/x.png}{图 3.2}正文文字……`；左侧同理 `\zxswwrapl`。段落短或紧跟标题时用 `\zxswfig`，不要冒险绕排。
- 测试编译 Python：`retypeset/toolchain/venv/bin/python`。

## 2. 校对标准（质量核心）
1. **逐页核对原页图，不盲信 OCR**：公式、上下标、希腊字母大小写、`a`/`α`、`l`/`1`/`I`、`0`/`O`/`θ`、`△`/`⊿`、正负号、不等号方向、`tg`/`ctg`（若原书印 `tg`/`ctg` 就用 `\tg`/`\ctg` 保留原记号，不要改成 `tan`/`cot`）都要以原页图为准。普通斜体字母写 `$F$`、`$a$`，除非原书明确印黑体，否则不要 `\pmb`/`\mathbf`/`\mathbb`/`\mathcal`。
2. **页眉、页码不写进正文**（由 LaTeX 自动产生）。**页底脚注（①②③、*、注：）必须逐页检查并写为行内 `\footnote{...}`**（挂在对应脚注标记所在的词后；去掉正文中原有的 ① 圈码符号，脚注正文里也不要再带 `①` 前缀）。
3. **跨页断段合并**：同一自然段跨页时合并成一个自然段（中间不要空行），消除因分页造成的断句、重复半句或漏行。若跨页中间插有图，图用 `\zxswfig` 放在合并后的自然段之后。跨 part 边界的句子：你的首页开头若是不缩进的上段延续，直接写这段剩余文字（不要加 `\noindent`、不要另加标题）；末尾若句子未完，原样写到本段最后一页末尾停下即可，合并器会拼接。
4. **章节标题层级与格式**（会自动进目录并更新奇偶页眉）：
   - 正文一级节标题（原书「一、××」「1. ××」「1 ××」「第1章 ××」等）：统一用 `\zxswsec{...}`，**保留原书编号和文字**（如原书是 `1. 标题` 就写 `\zxswsec{1. 标题}`；原书无编号「前 言」作为正文第一章时也写 `\zxswsec{前\quad 言}` 或原题）。标题中数学式写 `$...$`。
   - 若原书确有「编/章」二级结构且章下还有节：章用 `\zxswchapter{...}`，节用 `\zxswsec{...}`。一般小册子扁平分节直接 `\zxswsec`。
   - 不进目录的黑体小标题（如「分析」「证明」「解」「小结」独立成行标题、「（一）××」、条目标题等）：短标题可用 `\zxswsub{...}`；而行首引导词（「分析」「证明」「解」「答」紧跟正文的）按普通正文写，可 `\textbf{分析}\quad ……` 或照原书普通字体。
   - 标题参考 `section_plan.json` 和 `toc_raw.txt`，但以你负责页的原书图实际印出的标题文字为准。
5. **公式书写**：
   - 行内 `$...$`，独立公式用 `\[ ... \]` 或 `align*`。严禁 `$$...$$`。
   - 原书公式右侧编号 `(1)`、`(2-3)` 用 `\tag{1}`、`\tag{2-3}` 保留在 `\[ ... \tag{1} \]` 内部（**`\tag` 必须放在 `\]` 之前**，写在 `\]` 之外会报错或跑版；`aligned` 内部不要单独套 `\tag`，把 `\tag` 放在外层 `\[ ... \]`）。含「或」「及」「和」的文字说明放在公式外正文中或 `$...$` 外的汉字，不要写进 `\text{}` 长句里导致超宽。
   - 多行方程组/推导用 `aligned`、`gathered`、`cases`。分式独立式用 `\frac`，行内简单分数用 `\dfrac`。
   - 线段写 `$AB$`（不用 `\overline`，干净统一）；角 `$\angle ABC$`；弧 `$\overset{\frown}{AB}$`；三角形 `$\triangle ABC$`；全等 `$\cong$`；相似按原书（`$\backsim$` 或 `$\sim$`）。
   - 不要把纯中文放进 `$...$` 或 `\text{...}`；正文标点用中文全角，公式内逗号分号可用半角加空格。`①②` 等圈码、希腊字母直接写 Unicode 即可（模板已配好字体回退），但脚注正文不要带圈码。
   - 表格用 `zxswsmalltable` + `tabular`（`booktabs` 的 `\toprule \midrule \bottomrule` 或竖线按原书）或跨页 `longtable`。确保不超 `\textwidth`（102mm），列多时用 `\fontsize{8bp}{11bp}\selectfont`。
   - 原书误植：照录原样并用 `\zxswerrata{原文}{校订说明}` 或 `\footnote` 说明；OCR 误识直接改正，不加脚注。

## 3. `part_00`（前置部分，含封面扉页）特别规范
仅当你负责 `part_00`（`role` 为 `front`）时执行本节：
1. **封面（第 1 页）**：先 `Read` 原书封面 `orig_pages/p001.png` 或 `hi_pages/p001.jpg`，根据本书主题用 TikZ 绘制美观专属封面，背景色和几何/数学图案呼应原书风格。可以直接在片段开头写完整的 `\begin{titlepage}...\end{titlepage}`（画布 368.5bp × 521.57bp；注意标题文字避开重叠）。也可以参考已有打版风格：`zxsw.sty` 里有 `\makezxswcover` / `\makezxswartcover`。
2. **扉页（第 2 页）**：调用 `\makezxswtitlepage{书名}{作者}{上海教育出版社}`（从原书扉页/封面核对真实书名、作者与译者，译者要写；出版社若非上海教育出版社以原书为准）。
3. **版权页/内容提要/出版说明/丛书序**：原书有的简要录入（版权页出版信息可整理成简洁文字块，不必 1:1 挤小字；若原书无就不造）。
4. 然后写 `\zxswfrontmatter`（启用罗马页码 I 起）。
5. **前言/序/引言（仅前置罗马页码部分）**：原书前言、序、代序等写在这里，用 `\zxswfrontsec{前\quad 言}`（或原题），落款用 `\zxswsignature{...}`。注意：如果原书把「前言/引言/一 前言」编在正文阿拉伯第 1 页（像第 01 本「一 前言」、第 13 本「引言」那样原书页码为 1），**不要**写进 `part_00`，它属于正文范围，由正文第一个 part 用 `\zxswsec` 排版。判断依据是原书页脚印刷页码是否为阿拉伯 1。
6. 最后依次写 `\makezxswtoc` 和 `\zxswmainmatter`。这两行之后不要再写任何正文段落！正文从下一个 part 开始。

## 3.5 边做边落盘铁律（防 API 超时丢稿）
- **严禁把全部内容憋到最后一次性 Write**：从第 1–4 页开始，每校对完 **3–4 页** 就立刻用 `Write`（首次）或 `Write(mode="append")`（后续追加）写入你的 `out_tex`，**先把内容存到磁盘上再读下一批页**。
- 追加写入时不要在中间写 `% <<<PART_END>>>`，只在全部范围完成后的文件最末尾写一次 `% <<<PART_END>>>`。第一行先写 `% <<<PART_START>>> book=<NN> part=<part_XX> pdf=<start>-<end>`。
- 每 3–4 页落盘一次后，不要回头重新 `Read` 你已经校对过的原页整图（上下文里已有），继续前进直到范围内最后一页。

## 4. 独立编译测试（必做）
- `role == "front"`（`part_00`）：
  ```
  retypeset/toolchain/venv/bin/python retypeset/scripts/check_part.py <NN> <part> --kind front --max-pages 6
  ```
- `role == "body"`：
  ```
  retypeset/toolchain/venv/bin/python retypeset/scripts/check_part.py <NN> <part> --kind body --max-pages 6
  ```
  注意：非 `part_00` 的片段若开头是承接上一 part 的不完整句子，单独测试时开头直接写半句也能编译（正常）。
- 编译失败：脚本会打印 `!` 开头的 LaTeX 错误上下文，改到通过为止。
- 编译显示 `OK` 后：检查是否提示 `Overfull \hbox > 25pt` 或 `Missing character` 警告，若有宽公式/宽表格溢出就用 `aligned`/换行/调小字号解决；**务必 `Read` 2–3 张 `Previews in:` 目录下的 PNG** 检查文字溢出、公式跑版、绕排错位、图注重叠、字号异常、插图框错。发现问题改到满意并重新测试通过。

## 5. 返回报告格式（简短）
完成后返回纯文本简报（≤300 字）：
1. 写入文件路径、实际覆盖 PDF 页码范围；
2. 范围内包含的节标题列表（`\zxswsec` / `\zxswchapter` 原样标题）；
3. `check_part.py` 最终状态、编译预览页数、是否已目视查看预览图；
4. 跨 part 衔接说明（开头/末尾是否半截句）及需要主代理注意的事项。
