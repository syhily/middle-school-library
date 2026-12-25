#!/usr/bin/env python3
import json, subprocess
from pathlib import Path
import sys

RT = Path(__file__).resolve().parents[1]
PY = str(RT / "toolchain" / "venv" / "bin" / "python")

def check_book(bid):
    mf_p = RT / "books" / bid / "work" / "parts_manifest.json"
    if not mf_p.exists():
        return False, "no manifest"
    mf = json.loads(mf_p.read_text())
    newest = 0
    for p in mf:
        fp = RT / "books" / bid / "tex" / f"{p}.tex"
        wp = RT / "books" / bid / "build" / p / "wrapper.pdf"
        wl = RT / "books" / bid / "build" / p / "wrapper.log"
        if not fp.exists():
            return False, f"missing {p}.tex"
        s = fp.read_text(encoding="utf-8", errors="replace")
        newest = max(newest, fp.stat().st_mtime)
        if "PART_END" not in s:
            return False, f"{p} has no end marker"
        if not (wp.exists() and wl.exists() and wp.stat().st_mtime >= fp.stat().st_mtime - 2 and "\n!" not in wl.read_text(encoding="utf-8", errors="replace")):
            return False, f"{p} not compiled fresh"
    dists = list((RT / "dist").glob(f"{bid}_*_重排版.pdf"))
    if dists and dists[0].stat().st_mtime >= newest - 5:
        return False, "up to date"
    return True, "ready"

def main():
    books = json.loads((RT / "books_index.json").read_text())
    built = []
    for b in books:
        ok, msg = check_book(b["id"])
        if ok:
            r = subprocess.run([PY, str(RT / "scripts" / "build_book.py"), b["id"], "--passes", "3"], capture_output=True, text=True, timeout=600)
            try:
                rep = json.loads(r.stdout[r.stdout.index("{"):])
                if rep.get("status") == "OK":
                    subprocess.run([PY, str(RT / "scripts" / "compress_pdf.py"), rep["dist_pdf"]], capture_output=True, text=True, timeout=200)
                    built.append((b["id"], rep["pages"], rep["dist_pdf"]))
                    print(f"BUILT {b['id']}: {rep['pages']} pages -> {rep['dist_pdf']}", flush=True)
                else:
                    print(f"FAIL {b['id']}: {rep.get('errors')}", flush=True)
            except Exception as e:
                print(f"FAIL {b['id']} parse: {e} out={r.stdout[-500:]}", flush=True)
    print(f"collect_ready done: built {len(built)} books -> {[x[0] for x in built]}")

if __name__ == "__main__":
    main()
