#!/usr/bin/env python3
"""Cloud MinerU OCR runner for missing pipeline / vlm chunks.

Uses 15-page sub-chunks with 30-minute server timeout and 6 concurrent workers.
Writes into retypeset/ocr/<NN>/<mode>/chunks/<start>-<end>/ so it interoperates
with existing MinerU outputs.
"""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

RT = Path(__file__).resolve().parents[1]
OCR_DIR = RT / "ocr"
SUB = 15


def covered_pages(bid, mode, pages):
    covered = set()
    croot = OCR_DIR / bid / mode / "chunks"
    if croot.exists():
        for cdir in croot.iterdir():
            if not cdir.is_dir():
                continue
            mp = cdir / "chunk.md"
            jp = cdir / "chunk.json"
            if mp.exists() and jp.exists():
                try:
                    its = json.loads(jp.read_text(encoding="utf-8"))
                    for it in its:
                        p = it.get("page_idx", -1) + 1
                        if 1 <= p <= pages:
                            covered.add(p)
                    # Also mark range covered from dir name if json has page_idx=0-based correct
                    name = cdir.name
                    if "-" in name:
                        a, b = name.split("-")[:2]
                        try:
                            ia, ib = int(a), int(b)
                            # only trust range marking if directory has done.ok or reasonable item count
                            if (cdir / "done.ok").exists() or len(its) > (ib - ia + 1) * 2:
                                for p in range(ia, ib + 1):
                                    if 1 <= p <= pages:
                                        covered.add(p)
                        except ValueError:
                            pass
                except Exception:
                    pass
    return covered


def run_subchunk(bid, pdf_path, mode, start, end, retries=3):
    cid = f"{start:03d}-{end:03d}"
    cdir = OCR_DIR / bid / mode / "chunks" / cid
    merged_md = cdir / "chunk.md"
    merged_json = cdir / "chunk.json"
    if merged_md.exists() and merged_json.exists():
        return f"{bid} {mode} {cid} cached"

    cdir.mkdir(parents=True, exist_ok=True)
    lock = cdir / ".cloud_running"
    # clear stale lock older than 45 min
    if lock.exists() and time.time() - lock.stat().st_mtime < 2700:
        return f"{bid} {mode} {cid} locked"
    lock.write_text(str(os.getpid()))

    raw_dir = cdir / "raw"
    raw_dir.mkdir(exist_ok=True)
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
            for p in raw_dir.glob("*"):
                if p.is_file():
                    p.unlink()
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1950)
            except subprocess.TimeoutExpired:
                err_msg = "subprocess timeout 1950s"
                continue
            err_msg = (proc.stdout + "\n" + proc.stderr).strip()
            (cdir / "last_run.log").write_text(err_msg, encoding="utf-8")
            mds = list(raw_dir.glob("*.md"))
            js = list(raw_dir.glob("*.json"))
            if proc.returncode == 0 and mds and js:
                md_text = mds[0].read_text(encoding="utf-8")
                items = json.loads(js[0].read_text(encoding="utf-8"))
                for it in items:
                    if isinstance(it, dict) and "page_idx" in it:
                        it["page_idx"] = it["page_idx"] + start - 1
                img_dest = OCR_DIR / bid / mode / "images"
                img_dest.mkdir(parents=True, exist_ok=True)
                for ext in ("*.jpg", "*.png"):
                    for p in raw_dir.rglob(ext):
                        shutil.copy2(p, img_dest / p.name)
                norm_md = md_text.replace("](images/", "](../images/").replace("](/images/", "](../images/")
                merged_md.write_text(norm_md, encoding="utf-8")
                merged_json.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
                (cdir / "done.ok").write_text("ok\n")
                return f"{bid} {mode} {cid} OK ({len(items)} blocks)"
            time.sleep(min(30 * attempt, 120))
        return f"{bid} {mode} {cid} FAILED: {err_msg[-200:]}"
    finally:
        lock.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    books = json.loads((RT / "books_index.json").read_text(encoding="utf-8"))
    tasks = []
    # priority 1: pipeline for books lacking pipeline coverage
    # priority 2: vlm for all books lacking vlm coverage (including those getting pipeline now)
    for mode in ("pipeline", "vlm"):
        for b in books:
            bid, pages = b["id"], b["pages"]
            cov = covered_pages(bid, mode, pages)
            for s in range(1, pages + 1, SUB):
                e = min(s + SUB - 1, pages)
                missing = [p for p in range(s, e + 1) if p not in cov]
                if len(missing) >= max(1, int(0.6 * (e - s + 1))):
                    # run full sub-chunk (s..e); if partially covered, overwrite fresh 15p chunk in new dir
                    # avoid collision with an existing larger dir name: if exact dir name exists with partial data, use sub dir
                    cid_dir = OCR_DIR / bid / mode / "chunks" / f"{s:03d}-{e:03d}"
                    run_start, run_end = s, e
                    if cid_dir.exists() and (cid_dir / "chunk.json").exists():
                        # write to non-colliding suffix dir? Keep dir naming numeric only so loader parses start-end:
                        # shift start forward to first missing page to avoid overlapping finished chunk dirs
                        run_start = min(missing)
                        run_end = max(missing)
                        # ensure target dir does not already exist
                        if (OCR_DIR / bid / mode / "chunks" / f"{run_start:03d}-{run_end:03d}" / "chunk.json").exists():
                            continue
                    tasks.append((bid, b["pdf"], mode, run_start, run_end))

    print(f"Cloud OCR sub-chunk tasks (15 pages each): {len(tasks)}", flush=True)
    t0 = time.time()
    done = 0
    ok = 0
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(run_subchunk, bid, pdf, mode, s, e) for (bid, pdf, mode, s, e) in tasks]
        for fut in cf.as_completed(futs):
            msg = fut.result()
            done += 1
            if " OK " in msg or msg.endswith("cached"):
                ok += 1
            el = (time.time() - t0) / 60
            print(f"[{done}/{len(tasks)} | ok={ok} | {el:.1f}min] {msg}", flush=True)
    print(f"Cloud OCR runner finished: ok={ok}/{len(tasks)}", flush=True)


if __name__ == "__main__":
    main()
