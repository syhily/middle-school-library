#!/usr/bin/env python3
"""Run MinerU dual-mode OCR (pipeline + vlm) for all 48 books with resume & merge."""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RT = ROOT / "retypeset"
OCR_DIR = RT / "ocr"
CHUNK = 150
MAX_WORKERS = 6
MODES = ("pipeline", "vlm")


def run_chunk(book: dict, mode: str, start: int, end: int, retries: int = 5) -> str:
    cid = f"{start:03d}-{end:03d}"
    cdir = OCR_DIR / book["id"] / mode / "chunks" / cid
    merged_md = cdir / "chunk.md"
    merged_json = cdir / "chunk.json"
    if merged_md.exists() and merged_json.exists():
        return f"{book['id']} {mode} {cid} cached"

    cdir.mkdir(parents=True, exist_ok=True)
    lock = cdir / ".running"
    if lock.exists() and time.time() - lock.stat().st_mtime < 1800:
        return f"{book['id']} {mode} {cid} locked-by-other"
    lock.write_text(str(os.getpid()))

    raw_dir = cdir / "raw"
    raw_dir.mkdir(exist_ok=True)
    pdf_path = book["pdf"]
    cmd = [
        "mineru-open-api", "extract", pdf_path,
        "--pages", f"{start}-{end}",
        "--ocr",
        "--model", mode,
        "-f", "md,json",
        "-o", str(raw_dir),
        "--timeout", "1800",
    ]
    err_msg = ""
    try:
        for attempt in range(1, retries + 1):
            # clean raw outputs before retry
            for p in raw_dir.glob("*"):
                if p.is_file():
                    p.unlink()
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=2400)
            err_msg = (proc.stdout + "\n" + proc.stderr).strip()
            (cdir / "last_run.log").write_text(err_msg)
            mds = list(raw_dir.glob("*.md"))
            js = list(raw_dir.glob("*.json"))
            if proc.returncode == 0 and mds and js:
                md_text = mds[0].read_text(encoding="utf-8")
                items = json.loads(js[0].read_text(encoding="utf-8"))
                for it in items:
                    if isinstance(it, dict) and "page_idx" in it:
                        it["page_idx"] = it["page_idx"] + start - 1
                # copy images into shared mode images dir (hash filenames are unique per content)
                img_dest = OCR_DIR / book["id"] / mode / "images"
                img_dest.mkdir(parents=True, exist_ok=True)
                for p in raw_dir.rglob("*.jpg"):
                    shutil.copy2(p, img_dest / p.name)
                for p in raw_dir.rglob("*.png"):
                    shutil.copy2(p, img_dest / p.name)
                # normalize image paths to ../images/<name>
                norm_md = md_text.replace("](images/", "](../images/")
                norm_md = norm_md.replace("](/images/", "](../images/")
                merged_md.write_text(norm_md, encoding="utf-8")
                merged_json.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
                (cdir / "done.ok").write_text("ok\n")
                return f"{book['id']} {mode} {cid} OK ({len(items)} blocks)"
            wait = min(60 * attempt, 300)
            time.sleep(wait)
        return f"{book['id']} {mode} {cid} FAILED: {err_msg[-300:]}"
    finally:
        if lock.exists():
            lock.unlink()


def merge_book(book: dict, mode: str) -> dict:
    bdir = OCR_DIR / book["id"] / mode
    mdir = bdir / "merged"
    mdir.mkdir(parents=True, exist_ok=True)
    pages = book["pages"]
    all_items = []
    md_parts = []
    missing = []
    for start in range(1, pages + 1, CHUNK):
        end = min(start + CHUNK - 1, pages)
        cid = f"{start:03d}-{end:03d}"
        mp = bdir / "chunks" / cid / "chunk.md"
        jp = bdir / "chunks" / cid / "chunk.json"
        if not (mp.exists() and jp.exists()):
            missing.append(cid)
            continue
        all_items.extend(json.loads(jp.read_text(encoding="utf-8")))
        md_parts.append(f"<!-- SLICE PDF_PAGES {start}-{end} -->\n\n" + mp.read_text(encoding="utf-8"))
    if missing:
        return {"book": book["id"], "mode": mode, "complete": False, "missing": missing}
    all_items.sort(key=lambda x: (x.get("page_idx", 0), x.get("bbox", [0, 0])[1], x.get("bbox", [0, 0])[0]))
    (mdir / "content_list.json").write_text(json.dumps(all_items, ensure_ascii=False, indent=1), encoding="utf-8")
    # Also emit a page-indexed markdown so humans/agents can jump straight to PDF page N
    by_page = {}
    for it in all_items:
        p = it.get("page_idx", 0) + 1  # 1-based PDF page
        by_page.setdefault(p, []).append(it)
    # Full concatenated markdown (original MinerU flow)
    (mdir / "full.md").write_text("\n\n".join(md_parts), encoding="utf-8")

    # Page-annotated readable markdown reconstructed from JSON blocks
    lines = []
    for p in range(1, pages + 1):
        lines.append(f"\n\n===== [PDF页 {p}] =====\n")
        for it in by_page.get(p, []):
            t = it.get("type")
            if t in ("text", "ref_text"):
                if it.get("text_level"):
                    lines.append(f"{'#' * min(int(it['text_level']) + 1, 6)} {it.get('text', '')}\n")
                else:
                    lines.append(it.get("text", "") + "\n")
            elif t == "equation":
                lines.append(it.get("text", "") + "\n")
            elif t == "image":
                caps = " / ".join(it.get("image_caption") or [])
                lines.append(f"![{caps}]({it.get('img_path', '')})  {{bbox={it.get('bbox')}}}\n")
                if caps:
                    lines.append(f"图注: {caps}\n")
            elif t == "table":
                lines.append(it.get("text", "") or it.get("table_body", "") or f"[表格]({it.get('img_path', '')})\n")
                for cap in it.get("table_caption") or []:
                    lines.append(f"表注: {cap}\n")
            elif t == "page_number":
                lines.append(f"[页码: {it.get('text', '')}]\n")
            elif t in ("header", "footer", "aside_text", "page_footnote"):
                lines.append(f"[{t}: {it.get('text', '')}]\n")
            elif t == "list":
                for sub in it.get("list_items") or [it.get("text", "")]:
                    lines.append("- " + sub + "\n")
            else:
                if it.get("text"):
                    lines.append(f"[{t}] {it['text']}\n")
    (mdir / "pages.md").write_text("\n".join(lines), encoding="utf-8")
    return {"book": book["id"], "mode": mode, "complete": True, "blocks": len(all_items)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--books", default="")  # e.g. "01,02,03"
    ap.add_argument("--modes", default="pipeline,vlm")
    args = ap.parse_args()

    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    if args.books:
        wanted = set(args.books.split(","))
        books = [b for b in books if b["id"] in wanted]
    modes = args.modes.split(",")

    tasks = []
    for b in books:
        for m in modes:
            for s in range(1, b["pages"] + 1, CHUNK):
                e = min(s + CHUNK - 1, b["pages"])
                tasks.append((b, m, s, e))

    print(f"Total chunk tasks: {len(tasks)} across {len(books)} books x {modes}", flush=True)
    results = []
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = {ex.submit(run_chunk, b, m, s, e): (b["id"], m, s, e) for (b, m, s, e) in tasks}
        done_count = 0
        for fut in cf.as_completed(futs):
            msg = fut.result()
            done_count += 1
            elapsed = time.time() - t0
            print(f"[{done_count}/{len(tasks)} | {elapsed/60:.1f}min] {msg}", flush=True)
            results.append(msg)

    print("\n=== MERGING ===", flush=True)
    summary = []
    for b in books:
        for m in modes:
            r = merge_book(b, m)
            summary.append(r)
            print(r, flush=True)
    (RT / "ocr_status.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
