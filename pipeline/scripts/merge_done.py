#!/usr/bin/env python3
import json, sys
from pathlib import Path
RT = Path(__file__).resolve().parents[1]
CHUNK = 150
for bid in sys.argv[1:]:
    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    b = next(b for b in books if b["id"] == bid)
    for mode in ("pipeline", "vlm"):
        items = []
        croot = RT / "ocr" / bid / mode / "chunks"
        if not croot.exists(): continue
        for s in range(1, b["pages"] + 1, CHUNK):
            e = min(s + CHUNK - 1, b["pages"])
            cdir = croot / f"{s:03d}-{e:03d}"
            jp = cdir / "chunk.json"
            mp = cdir / "chunk.md"
            if jp.exists():
                its = json.loads(jp.read_text(encoding="utf-8"))
                for it in its:
                    # page_idx already offset when run_chunk saved it
                    pass
                items.extend(its)
        items.sort(key=lambda x: (x.get("page_idx", 0), x.get("bbox", [0, 0])[1], x.get("bbox", [0, 0])[0]))
        mdir = RT / "ocr" / bid / mode / "merged"
        mdir.mkdir(parents=True, exist_ok=True)
        (mdir / "content_list.json").write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
print("merged")
