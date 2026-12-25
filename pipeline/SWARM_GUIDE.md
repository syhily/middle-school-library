# Swarm 子代理排版与校对规范（必读）

你是《中学生文库》扫描书重排版项目的一名子代理。你的任务是把分配给你的 PDF 页码区段做成**高精度校对过的 LaTeX 片段**并编译测试通过。

## 统一标准（不得修改共享文件）
- 开本：`130mm × 184mm`（由 `zxsw.sty` 已设定）。
- 编译器：`xelatex`（必须用 XeLaTeX，不要用 pdflatex）。
- 共享样式：`retypeset/template/zxsw.sty`。**绝对不要修改 `zxsw.sty` 或其他书籍目录下的任何文件**。如确需额外宏包，在测试或主文件中局部 `\usepackage`（但优先使用已有宏包：amsmath、amssymb、bm、newtxmath、tikz、booktabs、longtable、wrapfig、caption 等）。

## 可用工具路径（在项目根 `/Users/Yufan/Developer/Scholarship/中学生文库` 下执行）
- Python（含 pymupdf、PIL、numpy）：
  `/Users/Yufan/Developer/Scholarship/中学生文库/retypeset/toolchain/venv/bin/python`
- 原书整页预览图（120 DPI，可直接用 `Read` 工具查看）：
  `retypeset/books/<NN>/orig_pages/p001.png` … `p<总页数>.png`
  （编号是 PDF 页码，三位补零）
- 原书 PDF 路径、双模式 OCR 对照稿：`retypeset/books/<NN>/work/dual_pages.md`（其中每节标题 `## PDF页 K` 对应 `p<K>.png`）
- 自动裁切好的 300 DPI 插图：`retypeset/books/<NN>/figures/p<KKKK>_xxx_yyy.png`
- 高清重裁插图工具（如果自动裁切不准、漏裁、或框进了正文/图注）：
  ```
  /Users/Yufan/Developer/Scholarship/中学生文库/retypeset/toolchain/venv/bin/python \
    retypeset/scripts/crop_fig.py <NN> <PDF页码1起> <x0> <y0> <x1> <y1> <输出文件名.png>
  ```
  其中 `<x0> <y0> <x1> <y1>` 是原页千分比坐标（0–1000，左上角为 (0,0)），输出文件保存在 `retypeset/books/<NN>/figures/` 下。裁完可以用 `Read` 查看 `figures/<文件名>.png` 确认质量。

## 校对方法（质量核心）
1. **不要盲信 OCR**。MinerU 两种模式都有系统性错误：
   - 把斜体字母 `a` 认成 `α` 或 `\alpha`、把 `l` 认成 `1` 或 `\ell`、把下标 1 认成 3、把逗号 `,` 认成下标 `i` 或句号；
   - 给字母乱套 `\pmb`、`\mathbfcal`、`\mathbb`、`\mathcal`（老书正文里普通的 `F`、`a`、`P` 应当是普通斜体 `$F$`、`$a$`、`$P$`，只有原书明确印黑体时才用 `\mathbf`）；
   - 跨图断句处在两页或跨块重复半句话，或漏掉右栏/窄栏的几行字；
   - 把 `tg`/`ctg` 识成 `tan`/`cot`（原书若印 `tg`/`ctg` 就保留原书记号，宏包已定义 `\tg`、`\ctg`），把减号认成破折号，希腊字母大小写混淆。
   - `vlm` 偶有幻觉补字，`pipeline` 偶有乱字；两者不一致或读起来不通顺时，**必须 `Read` 原页图片 `pXXX.png` 目视核对**（疑难小字可用 python pymupdf 裁 300dpi 局部图再看）。
2. **逐页不漏字、不漏题、不漏注**：核对页底脚注（①②③或 * 注）、括号内小字、图内标注、表格、习题编号。页眉（书名或章节名）和页脚页码不要写进正文（由 LaTeX 自动生成）。
3. **跨页段落合并**：同一自然段跨页时合并为一个自然段；若跨页处插入居中图，把图放在该自然段之后（或用绕排放在长段开头），不要把一句话拆成两段导致莫名缩进。相邻子代理边界处的跨页断段：你的开头若是上一段的延续（原页首行不缩进、无标题），直接写这段的剩余部分（主合并脚本会处理，或前后代理片段衔接），结尾同理；在 `.tex` 片段中用 `% <<<PART_START>>> PDF pXXX` 和 `% <<<PART_END>>> PDF pYYY` 标记首尾，便于合并器识别跨片断段。
4. **原书排印笔误**：原书确实印错的字/公式，一般照录原文并用 `\zxswerrata{原文}{校订说明}` 加脚注说明；只有明显 OCR 错误才直接改正（不加脚注）。

## LaTeX 书写规范
- 中文正文中的数学量一律用 `$...$`：`$F$`、`$a$`、`$x^2+y^2=r^2$`。不要把纯中文放进 `$...$`，也不要用 `\text{中文}` 写正文句子。
- 普通汉字标点保持全角（，。；：？！“”‘’（）《》——……）；公式内部的标点可用半角加空格。连续省略号原书为 `……` 或 `………` 时按原书。
- 独立公式用 `\[ ... \]` 或 `\begin{equation*}` / `align*`（不要用 `$$...$$`）。原书有公式编号 `(1)`、`(2-3)` 等时，用 `\tag{1}` 或 `\tag{2-3}` 保留编号。
- 分式：正文简单分数可用 `\dfrac{1}{2}`，独立公式用 `\frac{...}{...}`。根号写 `\sqrt{...}`，长根号内含加减项注意括号完整。
- 线段、弧、角：线段一般直接写 `$AB$`（参考打版惯例）或按原书用 `$\overline{AB}$`（若原书有线段横线记号建议统一 `$AB$` 清爽）；角写 `$\angle ABC$`；弧写 `$\overset{\frown}{AB}$`（如太宽可用 `\widehat{AB}`）。三角形 `$\triangle ABC$`，全等 `$\cong$`，相似 `$\backsim$` 或 `$\sim$`（视原书符号）。
- 标题宏（已定义在 `zxsw.sty`，**会自动进目录并更新页眉**，无需手写目录）：
  - `\zxswsec{1. 标题文字}` —— 正文主要节标题（保持原书编号和标点风格，如原书是「一、…」或「第1章 …」按原书；标题中数学公式用 `$...$`）。
  - `\zxswfrontsec{前\quad 言}` —— 前言、序、引言、附录、结束语等独立大标题。
  - `\zxswchapter{第一章 标题}` —— 仅当书明确分「章/编」且你希望章级更大时选用（普通小册子分节直接用 `\zxswsec` 即可）。
  - `\zxswsub{（一）小标题}` 或 `\zxswsub{定义1}` —— 不进目录的黑体小节/条目标题。
- 插图排版宏（图片路径写 `figures/xxx.png`，编译包装器已设 `\graphicspath` 指向本书目录；也可写相对于主合并文件的路径 `books/NN/figures/xxx.png`？**统一写 `figures/xxx.png`**，主合并器会自动设置 `\graphicspath`）：
  - 单图居中：`\zxswfig{0.62}{figures/xxx.png}{图 1.1}` （`0.62` 是宽度占版心的比例，根据图片在原书版心中的宽度占比估计；图注写 `图 1.1` 或原书图注，**保留「图 x.y」字样**；无编号图注写图题或留 `{}`）。
  - 并排双图：`\zxswfigpair{figures/a.png}{图 2.1}{figures/b.png}{图 2.2}`；并排三图：`\zxswfigtriple{a}{注1}{b}{注2}{c}{注3}`。
  - 绕排图（参考打版很喜欢把右侧/左侧中图绕排）：`\zxswwrapr{0.38}{figures/x.png}{图 3.2}正文段落……` 或 `\zxswwrapl{0.38}{figures/x.png}{图 3.2}正文段落……`。
    **重要**：`wrapfigure` 后面必须紧跟一整段**至少 8 行以上**的正文文字（最好 10 行以上），否则绕排会失败或顶到标题下面。若对应段落太短，改用 `\zxswfig` 居中图更稳妥。
  - 若某张图特别重要且原书是照片或复杂立体图，直接高清裁切即可，不必用 TikZ 重画；若只是简单几何示意但扫描极模糊，可酌情用 TikZ 重绘或保持高清原裁。
- 表格：简单表格用 `\begin{zxswsmalltable}\begin{tabular}{...}\toprule ... \bottomrule\end{tabular}\end{zxswsmalltable}`；跨页长表用 `longtable`（表头写清）。列数多、字号密的表格把字号调小（`\fontsize{8bp}{11bp}\selectfont`），务必不超出 `\textwidth`（102mm）。
- 脚注：行内 `\footnote{...}`。不要用 `\thanks`。
- 不要在片段文件里写 `\documentclass`、`\usepackage{zxsw}`、`\begin{document}` 或 `\end{document}`（这些由主文件与测试包装器提供）。需要额外宏包（极少见，如 `\usepackage{stmaryrd}`）不要写在片段里，报告给主代理统一加。
- 原书着重号（字下点）：少量可用 `\textbf{...}` 或保留原词；不要造复杂底层宏导致编译慢。
- 自定义宏：如需定义方便本片段的简写宏（如 `\def\aa{...}`），放在**片段开头**用 `% ==== LOCAL MACROS ====` 包住，且宏名加独特前缀避免与其他片段冲突（如 `\def\bk@xx` 需 `\makeatletter`；**推荐直接写全或 `\newcommand{\zxswXa}{...}`**，每个片段用唯一后缀避免重名冲突）。注意主合并时所有片段在同一文档编译，**严禁片段之间重名定义 `\newcommand`**。

## 独立测试编译（必做）
```
/Users/Yufan/Developer/Scholarship/中学生文库/retypeset/toolchain/venv/bin/python \
  retypeset/scripts/check_part.py <NN> <part_name> --kind body --max-pages 6
```
- 对于 `part_00`（含封面、扉页、前置部分和开头正文）：用 `--kind front` 测试。
- 该脚本在独立目录 `retypeset/books/<NN>/build/<part>/` 编译，不与其他代理冲突。
- 编译显示 `OK` 后，**必须用 `Read` 查看 2–3 张生成的预览 PNG**（路径在脚本输出中 `Previews in:` 下）检查：有没有文字溢出、公式跑版、绕排错位、图注重叠、字号异常。发现问题改到满意为止。

## 特殊职责：part_00 的前置部分与封面
负责 `part_00` 的代理额外负责：
1. **自行设计封面**（第 1 页）：先 `Read` 原书封面图 `orig_pages/p001.png`，根据本书主题、原书封面色彩/图案风格，用 TikZ 绘制专属封面。可以直接在 `part_00.tex` 开头写完整的 `\begin{titlepage}...\end{titlepage}`（调用 `tikz` 绘制图案，书籍开本已由 geometry 固定为 130×184mm），也可以使用 `\makezxswartcover{书名}{作者}{出版社}{<TikZ图案代码>}` 或 `\makezxswcover{书名}{作者}{出版社}`。要求：美观、体现本书主题（如几何、方程、三角、图论、电子计算机等）、文字清晰无溢出。
2. **扉页**：调用 `\makezxswtitlepage{书名}{作者}{出版社}`。作者、译者、出版社从原书扉页/封面读取（`orig_pages/p002.png` 等；若译著写清原作者与译者）。
3. **前置部分**（版权页/内容提要、出版说明/丛书序、作者前言/译者序、目录等）：
   - 先写 `\zxswfrontmatter`（自动切为罗马页码 I 起），再写各篇前言/序（用 `\zxswfrontsec{前\quad 言}`），落款用 `\zxswsignature{...}`。
   - **不要照抄原书目录页**（目录页码在重排版后会变化），而是在前言/序之后调用 `\makezxswtoc` 生成自动点线目录！原书目录页可用于你核对全部节标题是否找齐、顺序是否正确。
   - 注意：`\zxswfrontmatter` 到 `\zxswmainmatter` 之间的前置标题都会进目录（页码自动为正文阿拉伯页码或前置罗马页码，前言若在 `\makezxswtoc` 之前会显示罗马页码，这很正常，与参考打版一致）。
   - 正文开始前写 `\zxswmainmatter`（自动切为阿拉伯页码 1 起、启用页眉细线和奇偶页眉）。
   - 若负责范围从中间开始（非 part_00），片段里**不要**调用 `\zxswfrontmatter`、`\zxswmainmatter`、`\makezxswtoc`、`\makezxswcover`、`\makezxswtitlepage`。

## 产出与交付
- 将最终校对好的 LaTeX 写入任务指定的 `out_tex`（如 `retypeset/books/01/tex/part_00.tex`）。
- 必须运行 `check_part.py` 编译通过，并目视检查预览图。
- 最终返回简短报告：完成文件路径、覆盖 PDF 页码范围、排版后的起止正文节标题、编译状态、未解决的疑问或需要主代理统一处理的事项（如建议的全局宏、缺失跨页衔接说明）。
