"""Link the table of contents of an original scan with the re-typeset edition.

Used by server.py (review app).  Data sources per book:

  books/<id>/toc_map.json        the verified link (committed): for every typeset
                                 TOC entry the page of the scan where the heading
                                 starts, how the page was found and whether it was
                                 verified; plus the scan-only TOC entries
  books/<id>/toc_original.json   table of contents of the scan (offline OCR):
                                 {"entries": [{"title", "page_label", "pdf_page"}],
                                  "toc_pages": [...], "body_start_pdf_page": N, ...}
  build/<id>/main.toc            LaTeX table of contents of the typeset PDF
  books/<id>/source_map.json     body start page and part page ranges of the scan

toc_map.json is produced once (scan TOC linked with main.toc by title, then every
original page checked by OCR for the heading):

  {"book_id": "01", "generated_at": "...", "method": "...",
   "entries": [{"tex_title": "绪 言", "tex_level": "chapter", "tex_page_label": "1",
                "orig_title": "绪 言", "orig_pdf_page": 13, "orig_page_label": "1",
                "source": "toc|page_ocr|inferred|part", "verified": "page_ocr"|null,
                "note": null}],
   "scan_only": [{"title", "pdf_page"}], "noise": [...]}

build_toc() takes the typeset entries from the current main.toc and looks each one
up in toc_map.json by title, so a rebuilt book gets its new page numbers while the
link to the scan stays fixed.  Typeset entries that are not in the map yet (added
after the map was made) fall back to the automatic title match; without a map the
whole link is automatic.  The review app uses the result for the TOC panel and for
scroll alignment.
"""

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
ORDINAL_ANY = re.compile(r"^(?:第[一二三四五六七八九十百零〇\d]+[章部分节讲篇课]|[\(（][一二三四五六七八九十\d]+[\)）]"
                         r"|[一二三四五六七八九十]{1,3}|\d{1,3})")
# Older scans carry traditional glyph forms that the OCR reproduces
# (証明, 問題); map the common ones to simplified for title matching.
T2S = str.maketrans({
    "們": "们", "問": "问", "題": "题", "証": "证", "證": "证", "錯": "错", "嗎": "吗", "絕": "绝", "還": "还", "這": "这", "個": "个", "為": "为", "與": "与", "從": "从", "對": "对", "時": "时", "間": "间", "發": "发",
    "際": "际", "產": "产", "數": "数", "學": "学", "會": "会", "說": "说", "應": "应", "該": "该", "開": "开", "關": "关", "點": "点", "義": "义", "幾": "几", "處": "处", "條": "条", "線": "线", "麼": "么", "樣": "样", "進": "进", "過": "过",
    "選": "选", "當": "当", "種": "种", "後": "后", "係": "系", "圖": "图", "計": "计", "較": "较", "載": "载", "範": "范", "圍": "围", "變": "变", "極": "极", "連": "连", "續": "续", "導": "导", "齊": "齐", "項": "项", "運": "运", "結": "结",
    "論": "论", "確": "确", "複": "复", "雜": "杂", "習": "习", "鍵": "键", "難": "难", "類": "类", "別": "别", "訓": "训", "練": "练", "總": "总", "語": "语", "邏": "逻", "輯": "辑", "歸": "归", "納": "纳", "鄰": "邻", "區": "区", "離": "离",
    "長": "长", "寬": "宽", "圓": "圆", "錐": "锥", "體": "体", "積": "积", "環": "环", "鏈": "链", "單": "单", "雙": "双", "稱": "称", "測": "测", "頁": "页", "書": "书", "訂": "订", "閱": "阅", "讀": "读", "寫": "写", "畫": "画", "規": "规",
    "則": "则", "頂": "顶", "邊": "边", "減": "减", "兩": "两", "萬": "万", "億": "亿", "歲": "岁", "幣": "币", "張": "张", "紙": "纸", "質": "质", "責": "责", "編": "编", "設": "设", "廠": "厂", "經": "经", "銷": "销", "華": "华", "國": "国",
    "郵": "邮", "電": "电", "叢": "丛", "術": "术", "舉": "举", "轉": "转", "換": "换", "聯": "联", "繫": "系", "組": "组", "並": "并", "約": "约", "簡": "简", "廣": "广", "狹": "狭", "漸": "渐", "斂": "敛", "級": "级", "虛": "虚", "冪": "幂",
    "標": "标", "準": "准", "誤": "误", "驗": "验", "繹": "绎", "斷": "断", "競": "竞", "賽": "赛", "屜": "屉",
})

LEVELS = {"zxswfront": "front", "zxswchapter": "chapter", "zxswsec": "sec", "zxswsub": "sub"}
LEVEL_RANK = {"front": 0, "chapter": 1, "sec": 2, "sub": 3}


# -------------------------------------------------------------- LaTeX toc

def parse_toc_file(path):
    """Entries of build/<id>/main.toc: {"level", "title", "page_label", "anchor"}."""
    out = []
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for m in re.finditer(r"\\contentsline\s*\{(\w+)\}(.*)", text):
        level = LEVELS.get(m[1])
        if not level:
            continue
        args, _ = read_args(m[2])
        if len(args) < 3:
            continue
        title = re.sub(r"\\hskip\s*[\d.]+em\s*\\relax|\\hspace\*?\{[^}]*\}|\\quad|\\qquad|\\nobreakspace|~", " ", args[0])
        out.append({"level": level, "title": re.sub(r"\s+", " ", latex_plain(title)).strip(),
                    "page_label": args[1], "anchor": args[2]})
    return out


def read_args(text):
    """Read {..}{..} arguments starting at text[0]; returns (args, rest)."""
    args, i = [], 0
    while i < len(text) and text[i] == "{":
        depth, j = 0, i
        while j < len(text):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        args.append(text[i + 1:j])
        i = j + 1
        while i < len(text) and text[i] in " \n%":
            i += 1
    return args, text[i:]


def latex_plain(s):
    s = re.sub(r"\\texorpdfstring\s*\{([^{}]*)\}\{[^{}]*\}", r"\1", s)
    s = re.sub(r"\$([^$]*)\$", r"\1", s)
    return re.sub(r"\\[a-zA-Z]+\s*|[{}]", "", s)


def first_chapter_title(tex_path):
    """Title of the first \\zxswchapter{...} in a part file (None if absent)."""
    try:
        text = Path(tex_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"\\zxswchapter\*?\s*\{", text)
    if not m:
        return None
    args, _ = read_args(text[m.end() - 1:])
    if not args:
        return None
    plain = re.sub(r"\\hskip\s*[\d.]+em\s*\\relax|\\quad|\\qquad", " ", args[0])
    return re.sub(r"\s+", " ", latex_plain(plain)).strip()


# --------------------------------------------------------------- matching

def norm_title(s):
    s = unicodedata.normalize("NFKC", s or "").translate(T2S)
    return re.sub(r"[\W_]+", "", s).lower()


def seq_sim(a, b):
    sm = SequenceMatcher(None, a, b, autojunk=False)
    match = sm.find_longest_match(0, len(a), 0, len(b)).size
    return max(sm.ratio(), 2 * match / (len(a) + len(b)))


def similarity(a, b):
    """Title similarity; formulas and Latin text OCR badly, so the Chinese
    characters alone are compared as well when both sides have at least two.
    The scanned TOC often appends sub-item text to a heading, so a shared
    prefix of five or more characters counts as the same entry."""
    if not a or not b:
        return 0.0
    score = seq_sim(a, b)
    ca, cb = "".join(CJK.findall(a)), "".join(CJK.findall(b))
    if min(len(ca), len(cb)) >= 2 and (ca != a or cb != b):
        score = max(score, seq_sim(ca, cb))
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) >= 5 and long_.startswith(short):
        score = max(score, 0.85)
    return score


def align(orig, tex, gap=0.25):
    """Order-preserving alignment of scanned titles against LaTeX toc titles
    (Needleman-Wunsch).  Pairing unrelated titles costs as much as skipping
    both, so zero-similarity pairs never serve as free skips."""
    if not orig or not tex:
        return []
    a = [norm_title(o["title"]) for o in orig]
    b = [norm_title(t["title"]) for t in tex]
    score = [[similarity(x, y) for y in b] for x in a]
    n, m = len(a), len(b)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    move = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        best[i][0], move[i][0] = -gap * i, "up"
    for j in range(1, m + 1):
        best[0][j], move[0][j] = -gap * j, "left"
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            opts = {"pair": best[i - 1][j - 1] + score[i - 1][j - 1] - 2 * gap,
                    "up": best[i - 1][j] - gap, "left": best[i][j - 1] - gap}
            move[i][j] = max(opts, key=opts.get)
            best[i][j] = opts[move[i][j]]
    pairs, i, j = [], n, m
    while i or j:
        mv = move[i][j]
        if mv == "pair":
            i, j = i - 1, j - 1
            if score[i][j] >= 0.3:
                pairs.append((i, j, round(score[i][j], 3)))
        elif mv == "up":
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def accept(score, orig, tex):
    """Similarity threshold by title length; short titles that differ only in
    their ordinal (the scan lost the "二" of "二 覆盖") pass with a lower score."""
    a, b = norm_title(orig["title"]), norm_title(tex["title"])
    short = min(len(a), len(b))
    stripped = ORDINAL_ANY.sub("", a) and ORDINAL_ANY.sub("", a) == ORDINAL_ANY.sub("", b)
    if short <= 2:
        return score >= 0.99 or (stripped and score >= 0.4)
    if short <= 4:
        return score >= 0.75 or (stripped and score >= 0.5)
    return score >= 0.55


def auto_link(book_dir, toc_json=None, tex_toc=None, parts=None):
    """Match the scanned TOC entries with the LaTeX toc (no toc_map.json).

    Returns {"entries": [...], "summary": {...}, "orig_meta": {...}}.  Each
    entry is one typeset toc line with its scanned counterpart (or None), or a
    scanned entry without a typeset counterpart ("orig" side only).  Chapter
    entries whose scanned line is missing (or whose page number disagrees with
    the page range recorded in source_map.json) fall back to the range's start
    page (source "part"); matched entries without a readable page number get an
    interpolated one (source "toc", orig.inferred).
    """
    book_dir = Path(book_dir)
    if toc_json is None:
        toc_json = read_toc_original(book_dir / "toc_original.json")
    if tex_toc is None:
        tex_toc = parse_toc_file(book_dir.parents[1] / "build" / book_dir.name / "main.toc")
    for i, t in enumerate(tex_toc):
        t["index"] = i
    if parts is None:
        parts = source_parts(book_dir)
    orig = [e for e in toc_json.get("entries", []) if e.get("title")]
    entries = [None] * len(tex_toc)
    matched_orig = set()
    for i, j, score in align(orig, tex_toc):
        if entries[j] is None and accept(score, orig[i], tex_toc[j]):
            entries[j] = {"level": tex_toc[j]["level"], "title": tex_toc[j]["title"],
                          "tex": tex_entry(tex_toc[j]), "orig": orig_entry(orig[i]),
                          "score": score, "source": "toc"}
            matched_orig.add(i)
    for j, t in enumerate(tex_toc):
        if entries[j] is None:
            entries[j] = {"level": t["level"], "title": t["title"], "tex": tex_entry(t),
                          "orig": None, "score": 0, "source": None}
    part_for = {}
    for name, part in parts.items():
        if part.get("start"):
            part_for.setdefault(norm_title(part.get("chapter") or ""), name)
    for e in entries:
        if e["level"] != "chapter" or not e["tex"]["page_label"].isdigit():
            continue
        name = part_for.get(norm_title(e["title"]))
        if not name:
            continue
        start = parts[name]["start"]
        page = e["orig"] and e["orig"].get("pdf_page")
        if page and start - 2 <= page <= (parts[name].get("end") or page) + 2:
            continue
        if e["orig"]:
            e["orig"]["ocr_pdf_page"] = page
            e["orig"]["pdf_page"] = start
        else:
            e["orig"] = {"title": parts[name]["chapter"], "page_label": None, "pdf_page": start, "part": name}
        e["source"] = "part"
    infer_pages(entries, toc_json.get("body_start_pdf_page"))
    extra = [{"level": "orig", "title": o["title"], "tex": None, "orig": orig_entry(o), "score": 0, "source": None}
             for i, o in enumerate(orig) if i not in matched_orig]
    # "chapters" = the coarsest level the book uses in its body (zxswchapter or zxswsec)
    ranks = [LEVEL_RANK[e["level"]] for e in entries if e["level"] in LEVEL_RANK and e["level"] != "front"]
    top = min(ranks) if ranks else None
    chapters = [e for e in entries if LEVEL_RANK.get(e["level"]) == top]
    return {
        "entries": entries + extra,
        "summary": {
            "orig": len(orig), "tex": len(tex_toc),
            "matched": sum(1 for e in entries if e["orig"]),
            "chapters": len(chapters), "chapters_matched": sum(1 for e in chapters if e["orig"]),
            "unmatched_orig": len(extra),
        },
        "orig_meta": {k: toc_json.get(k) for k in ("generated_at", "engine", "toc_pages", "book_id")},
    }


def tex_entry(t):
    return {"index": t.get("index"), "page_label": t["page_label"], "anchor": t["anchor"]}


def orig_entry(o):
    return {"title": o["title"], "page_label": o.get("page_label"),
            "pdf_page": o.get("pdf_page"), "y": o.get("y"), "toc_page": o.get("toc_page"),
            "inferred": bool(o.get("inferred"))}


def infer_pages(entries, body_start):
    """Matched entries whose page number the OCR missed get an interpolated
    original page: the body starts at body_start (printed page 1) and the
    neighbouring matched entries give the local page ratio."""
    def known(e):
        return e["orig"] and e["orig"].get("pdf_page") and e["tex"] and e["tex"]["page_label"].isdigit()

    for idx, e in enumerate(entries):
        if not e["orig"] or e["orig"].get("pdf_page") or not e["tex"] or not e["tex"]["page_label"].isdigit():
            continue
        prev = next((entries[k] for k in range(idx - 1, -1, -1) if known(entries[k])),
                    {"orig": {"pdf_page": body_start}, "tex": {"page_label": "1"}} if body_start else None)
        nxt = next((entries[k] for k in range(idx + 1, len(entries)) if known(entries[k])), None)
        if not prev or not nxt:
            continue
        t0, t1, t = int(prev["tex"]["page_label"]), int(nxt["tex"]["page_label"]), int(e["tex"]["page_label"])
        o0, o1 = prev["orig"]["pdf_page"], nxt["orig"]["pdf_page"]
        if t1 > t0 and o1 >= o0 and t0 <= t <= t1:
            e["orig"]["pdf_page"] = o0 + round((t - t0) * (o1 - o0) / (t1 - t0))
            e["orig"]["inferred"] = True


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

read_toc_original = read_json


def build_toc(book_dir):
    """Linked TOC of a book: toc_map.json when it exists (see module docstring),
    otherwise the automatic match."""
    book_dir = Path(book_dir)
    tex_toc = parse_toc_file(book_dir.parents[1] / "build" / book_dir.name / "main.toc")
    for i, t in enumerate(tex_toc):
        t["index"] = i
    toc_original = read_toc_original(book_dir / "toc_original.json")
    toc_map = read_json(book_dir / "toc_map.json")
    if toc_map.get("entries"):
        result = linked_from_map(tex_toc, toc_map, auto_link(book_dir, toc_json=toc_original, tex_toc=tex_toc))
        result["orig_meta"] = {k: toc_original.get(k) for k in ("generated_at", "engine", "toc_pages", "book_id")}
        return result
    return auto_link(book_dir, toc_json=toc_original, tex_toc=tex_toc)


def linked_from_map(tex_toc, toc_map, auto):
    """Typeset entries looked up in toc_map.json by title."""
    # Same titles recur (a problem and its solution); consume the map entries in order.
    by_title = {}
    for m in toc_map["entries"]:
        by_title.setdefault(norm_title(m["tex_title"]), []).append(m)
    auto_by_title = {}
    for e in auto["entries"]:
        if e["tex"]:
            auto_by_title.setdefault(norm_title(e["title"]), []).append(e)
    entries = []
    for t in tex_toc:
        queue = by_title.get(norm_title(t["title"]))
        m = queue.pop(0) if queue else None
        auto_queue = auto_by_title.get(norm_title(t["title"]))
        a = auto_queue[0] if auto_queue else None
        e = {"level": t["level"], "title": t["title"], "tex": tex_entry(t),
             "orig": None, "score": 0, "source": None, "note": None}
        if m and m.get("orig_pdf_page"):
            e["orig"] = {"title": m.get("orig_title") or t["title"], "page_label": m.get("orig_page_label"),
                         "pdf_page": m["orig_pdf_page"], "source": m.get("source"),
                         "verified": m.get("verified"), "note": m.get("note")}
            e["source"], e["note"] = m.get("source") or "map", m.get("note")
        elif m:
            e["note"] = m.get("note")
        elif a and a["orig"]:
            e["orig"], e["source"] = dict(a["orig"], verified=None), "auto"
            e["note"] = "not in toc_map.json; linked automatically"
        entries.append(e)
    for item in toc_map.get("scan_only", []):
        entries.append({"level": "orig", "title": item["title"], "tex": None,
                        "orig": {"title": item["title"], "page_label": item.get("page_label"),
                                 "pdf_page": item.get("pdf_page"), "source": "scan_only"},
                        "score": 0, "source": None, "note": "listed in the scan TOC only"})
    ranks = [LEVEL_RANK[e["level"]] for e in entries if e["level"] in LEVEL_RANK and e["level"] != "front"]
    top = min(ranks) if ranks else None
    chapters = [e for e in entries if LEVEL_RANK.get(e["level"]) == top]
    return {
        "entries": entries,
        "summary": {
            "tex": len(tex_toc), "orig": len(toc_map["entries"]),
            "matched": sum(1 for e in entries if e["orig"] and e["tex"]),
            "verified": sum(1 for e in entries if e["orig"] and e["tex"] and e["orig"].get("verified")),
            "auto": sum(1 for e in entries if e["source"] == "auto"),
            "chapters": len(chapters), "chapters_matched": sum(1 for e in chapters if e["orig"]),
            "unmatched_orig": len(toc_map.get("scan_only", [])),
        },
        "map_meta": {k: toc_map.get(k) for k in ("generated_at", "method")},
    }


def source_parts(book_dir):
    """{file stem: {"start", "end", "chapter"}} from source_map.json and the chapter files."""
    book_dir = Path(book_dir)
    try:
        ranges = json.loads((book_dir / "source_map.json").read_text(encoding="utf-8")).get("files_source_pages", {})
    except (OSError, json.JSONDecodeError):
        ranges = {}
    parts = {}
    files = sorted((p for p in (book_dir / "tex").glob("*.tex") if re.match(r"^\d{2,3}_", p.stem)),
                   key=lambda p: int(p.stem.split("_", 1)[0]))
    for path in files:
        rng = ranges.get(path.name) or {}
        if not rng.get("start_pdf_page"):
            continue
        parts[path.stem] = {"start": rng["start_pdf_page"], "end": rng.get("end_pdf_page"),
                            "chapter": first_chapter_title(path)}
    return parts
