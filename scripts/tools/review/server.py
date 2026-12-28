#!/usr/bin/env python3
"""Side-by-side review server: original scan (left pane) vs. re-typeset PDF (right pane).

Starts a small local web app (the browser renders both PDFs with the bundled
pdf.js) to proof-read the typeset books against the scans: the two panes scroll
in sync, the typeset pane accepts drag-rectangle annotations, and every
annotation becomes a copy-ready prompt (original PDF page, typeset PDF page,
selected text / screenshot, note) to hand to an AI assistant.

Scroll alignment is driven by the table of contents: books/<id>/toc_original.json
holds the TOC of the scan, books/<id>/toc_map.json the verified link between its
entries and build/<id>/main.toc (see tocmap.py), and every linked entry is an
alignment anchor.

Usage:
  make review                                  # start on the default port and open a browser
  python3 scripts/tools/review/server.py             # same, without make
  python3 scripts/tools/review/server.py --port 9000 --no-browser

Dependencies: Python 3.9+ (standard library only).
Runtime data is written to review/ (git-ignored):
  review/annotations/<id>.json   annotations per book
  review/anchors/<id>.json       manual scroll-alignment anchors per book
  review/exports/<id>/*.png      cropped screenshots of annotated regions
  review/prompts/<id>.md         exported prompts
  review/build/<id>.log          output of builds started from the web UI
"""

import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[3]
STATIC_DIR = Path(__file__).resolve().parent / "static"
DATA_DIR = ROOT / "review"
BUILD_DIR = DATA_DIR / "build"
PDF_DIRS = {"original": ROOT / "original_pdfs", "typeset": ROOT / "output"}
SOURCE_SUFFIXES = {".tex", ".sty", ".tikz", ".pdf", ".png", ".jpg", ".jpeg"}
EDITOR_APPS = [
    ("Visual Studio Code", "VS Code"), ("Cursor", "Cursor"), ("Windsurf", "Windsurf"),
    ("Sublime Text", "Sublime Text"), ("Zed", "Zed"), ("TeXShop", "TeXShop"),
    ("TeXstudio", "TeXstudio"), ("Texifier", "Texifier"), ("MacVim", "MacVim"),
    ("Emacs", "Emacs"), ("BBEdit", "BBEdit"), ("Nova", "Nova"),
]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import locate  # noqa: E402
import tocmap  # noqa: E402

for ext, ctype in ((".mjs", "text/javascript"), (".wasm", "application/wasm"),
                   (".ttf", "font/ttf"), (".pfb", "application/octet-stream"),
                   (".bcmap", "application/octet-stream")):
    mimetypes.add_type(ctype, ext)

_io_lock = threading.Lock()
_build_lock = threading.Lock()
BUILDS = {}
_editors = None


def load_books():
    books = json.loads((ROOT / "books.json").read_text(encoding="utf-8"))
    return {b["id"]: b for b in books}


BOOKS = load_books()


def pdf_path(side, bid):
    return PDF_DIRS[side] / f"{bid}.pdf"


def pdf_info(side, bid):
    path = pdf_path(side, bid)
    info = {"url": f"/pdf/{side}/{bid}", "path": path.relative_to(ROOT).as_posix(),
            "exists": path.is_file()}
    if info["exists"]:
        stat = path.stat()
        info["bytes"] = stat.st_size
        info["mtime"] = stat.st_mtime
    return info


def source_map_info(bid):
    path = ROOT / "books" / bid / "source_map.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    keys = ("files_source_pages", "body_start_pdf_page", "source_pdf_pages")
    return {k: data[k] for k in keys if k in data}


def toc_original_path(bid):
    return ROOT / "books" / bid / "toc_original.json"


def toc_payload(bid):
    """Linked TOC (scanned TOC ↔ LaTeX toc) plus the state of the TOC data files."""
    book_dir = ROOT / "books" / bid
    toc = tocmap.build_toc(book_dir)
    inputs = [ROOT / "original_pdfs" / f"{bid}.pdf", book_dir / "source_map.json"]
    data = {}
    for key, name in (("original", "toc_original.json"), ("map", "toc_map.json")):
        path = book_dir / name
        stale = path.is_file() and any(p.is_file() and p.stat().st_mtime > path.stat().st_mtime for p in inputs)
        data[key] = {"exists": path.is_file(), "stale": stale, "path": path.relative_to(ROOT).as_posix()}
    toc["data"] = data["original"]
    toc["map"] = data["map"]
    return toc


def source_files(bid):
    """Source files of a book (00_front.tex, 01_chapter.tex, ... in reading order)
    with the original-PDF page range each one covers."""
    book_dir = ROOT / "books" / bid
    found = []
    for path in (book_dir / "tex").glob("*.tex"):
        m = re.match(r"^(\d{2,3})_", path.stem)
        if m:
            found.append((int(m.group(1)), path))
    ranges = source_map_info(bid).get("files_source_pages", {})
    return [{
        "name": path.stem,
        "path": path.relative_to(ROOT).as_posix(),
        "absPath": str(path),
        "exists": True,
        "start": (ranges.get(path.name) or {}).get("start_pdf_page"),
        "end": (ranges.get(path.name) or {}).get("end_pdf_page"),
    } for _, path in sorted(found)]


def source_mtime(bid):
    """Newest modification time among the inputs that feed the typeset PDF."""
    latest = 0.0
    for folder in (ROOT / "books" / bid, ROOT / "template"):
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix.lower() in SOURCE_SUFFIXES:
                latest = max(latest, path.stat().st_mtime)
    return latest


def available_editors():
    global _editors
    if _editors is None:
        found = [{"id": "default", "name": "默认应用"}, {"id": "finder", "name": "Finder 中显示"}]
        if sys.platform == "darwin":
            for app_dir in (Path("/Applications"), Path.home() / "Applications"):
                for app_id, label in EDITOR_APPS:
                    if (app_dir / f"{app_id}.app").is_dir() and not any(e["id"] == app_id for e in found):
                        found.append({"id": app_id, "name": label})
        _editors = found
    return _editors


def open_in_app(path, app):
    target = (ROOT / path).resolve()
    if ROOT not in target.parents or not target.exists():
        raise FileNotFoundError(path)
    if app not in {e["id"] for e in available_editors()}:
        raise ValueError(f"unknown app: {app}")
    if sys.platform == "darwin":
        cmd = ["open", "-R", str(target)] if app == "finder" else \
            ["open", str(target)] if app == "default" else ["open", "-a", app, str(target)]
    elif app in ("default", "finder") and shutil.which("xdg-open"):
        cmd = ["xdg-open", str(target)]
    else:
        raise RuntimeError("opening files is only supported on macOS")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip()[:300] or f"exit {result.returncode}")


class Build:
    def __init__(self, proc, log_path, command):
        self.proc = proc
        self.log_path = log_path
        self.command = command
        self.status = "running"
        self.started = time.time()
        self.finished = None
        self.returncode = None

    def payload(self, tail=40):
        if self.status == "running" and self.proc.poll() is not None:
            self.returncode = self.proc.poll()
            self.status = "done" if self.returncode == 0 else "failed"
            self.finished = time.time()
        lines = []
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            pass
        return {
            "status": self.status,
            "command": self.command,
            "started": self.started,
            "finished": self.finished,
            "returncode": self.returncode,
            "elapsed": round((self.finished or time.time()) - self.started, 1),
            "log_tail": "\n".join(lines[-tail:]),
            "log_path": self.log_path.relative_to(ROOT).as_posix(),
        }


def start_build(bid):
    with _build_lock:
        current = BUILDS.get(bid)
        if current and current.status == "running":
            return current, False
        if shutil.which("make"):
            command = ["make", bid]
        else:
            command = [sys.executable, str(ROOT / "scripts" / "build" / "build_book.py"), bid]
        BUILD_DIR.mkdir(parents=True, exist_ok=True)
        log_path = BUILD_DIR / f"{bid}.log"
        with open(log_path, "w", encoding="utf-8") as log:
            log.write(f"$ {' '.join(command)}\n")
            log.flush()
            proc = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL)
        BUILDS[bid] = Build(proc, log_path, command)
        return BUILDS[bid], True


def data_file(kind, bid):
    return DATA_DIR / kind / f"{bid}.json"


def read_list(kind, bid):
    path = data_file(kind, bid)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []


def write_list(kind, bid, items):
    path = data_file(kind, bid)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def sanitize_rect(rect):
    rect = rect or {}
    return {k: float(rect.get(k, 0.0)) for k in ("x", "y", "w", "h")}


def sanitize_tex(tex):
    """Source location stored with an annotation (see locate.py)."""
    if not isinstance(tex, dict) or not tex.get("file"):
        return None
    figures = []
    for f in tex.get("figures") or []:
        if isinstance(f, dict) and f.get("name"):
            figures.append({
                "name": str(f["name"])[:64], "tikz": str(f.get("tikz", ""))[:160],
                "tikz_lines": int(f.get("tikz_lines") or 0), "png": str(f.get("png", ""))[:160],
                "page": int(f["page"]) if f.get("page") else None,
                "bbox": [float(v) for v in f["bbox"]][:4] if isinstance(f.get("bbox"), list) else None,
                "ref_file": str(f.get("ref_file", ""))[:32], "ref_line": int(f.get("ref_line") or 0),
                "call": str(f.get("call", ""))[:300],
            })
    return {"file": re.sub(r"[^\w-]", "", str(tex["file"]))[:32], "line": int(tex.get("line") or 0),
            "line_end": int(tex.get("line_end") or tex.get("line") or 0),
            "snippet": str(tex.get("snippet", ""))[:2000], "figures": figures[:12]}


def sanitize_annotation(item):
    rect = item.get("rect") or {}
    left_rect = item.get("leftRect")
    return {
        "id": str(item.get("id", ""))[:32],
        "rightPage": int(item.get("rightPage", 1)),
        "leftPage": int(item.get("leftPage") or item.get("rightPage") or 1),
        "rect": sanitize_rect(rect),
        "leftRect": sanitize_rect(left_rect) if isinstance(left_rect, dict) and left_rect.get("w") else None,
        "text": str(item.get("text", "")),
        "note": str(item.get("note", "")),
        "kind": str(item.get("kind", "")),
        "image": str(item.get("image", "")),
        "imageLeft": str(item.get("imageLeft", "")),
        "tex": sanitize_tex(item.get("tex")),
        "createdAt": str(item.get("createdAt", "")),
        "updatedAt": str(item.get("updatedAt", "")),
    }


def sanitize_anchors(items):
    if not isinstance(items, list):
        raise ValueError("anchors must be a list")
    out = []
    for a in items:
        out.append({"left": float(a["left"]), "right": float(a["right"])})
    return sorted(out, key=lambda a: a["right"])


def books_payload():
    items = []
    for bid, b in BOOKS.items():
        items.append({
            "id": bid,
            "title": b["title"],
            "author": b.get("author", ""),
            "pages": b.get("pages"),
            "original": pdf_path("original", bid).is_file(),
            "typeset": pdf_path("typeset", bid).is_file(),
            "toc": toc_original_path(bid).is_file(),
            "annotations": len(read_list("annotations", bid)),
        })
    return items


def book_payload(bid):
    book = dict(BOOKS[bid])
    book["original"] = pdf_info("original", bid)
    book["typeset"] = pdf_info("typeset", bid)
    book["typeset"]["stale"] = book["typeset"]["exists"] and source_mtime(bid) > book["typeset"]["mtime"] + 1
    book["source_map"] = source_map_info(bid)
    book["sources"] = source_files(bid)
    book["annotations"] = read_list("annotations", bid)
    book["anchors"] = read_list("anchors", bid)
    book["toc"] = toc_payload(bid)
    return book


class ReviewHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "zxsw-review/1.0"

    def log_request(self, code="-", size="-"):
        if str(code).startswith(("4", "5")):
            super().log_request(code, size)

    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("HEAD")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_DELETE(self):
        self.dispatch("DELETE")

    def dispatch(self, method):
        try:
            # Always consume the body so a keep-alive connection stays in sync
            # even when the handler ignores it.
            length = int(self.headers.get("Content-Length") or 0)
            self.body = self.rfile.read(length) if length > 0 else b""
            self.route(method)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # defensive: report instead of killing the thread silently
            traceback.print_exc()
            try:
                self.send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)
            except OSError:
                pass

    # -- responses ----------------------------------------------------------

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_file(self, path, content_type=None, cache="no-cache"):
        """Serve a file with HTTP Range support (pdf.js fetches PDFs in chunks)."""
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        if match and (match[1] or match[2]):
            if match[1]:
                start = int(match[1])
                end = min(int(match[2]), size - 1) if match[2] else size - 1
            else:
                start = max(size - int(match[2]), 0)
            if start >= size or start > end:
                self.send_error(416, "Requested Range Not Satisfiable")
                return
            status = 206
        length = max(end - start + 1, 0)
        self.send_response(status)
        self.send_header("Content-Type", content_type or mimetypes.guess_type(path.name)[0]
                         or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if cache:
            self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def read_json(self):
        if not getattr(self, "body", b""):
            return {}
        return json.loads(self.body.decode("utf-8"))

    # -- routing ------------------------------------------------------------

    def route(self, method):
        path = unquote(urlsplit(self.path).path)

        if method in ("GET", "HEAD"):
            if path == "/":
                return self.send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            if path == "/favicon.ico":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                return self.end_headers()

            m = re.fullmatch(r"/static/([\w./-]+)", path)
            if m:
                target = (STATIC_DIR / m[1]).resolve()
                if STATIC_DIR.resolve() in target.parents and target.is_file():
                    cache = "public, max-age=604800, immutable" if m[1].startswith("pdfjs/") else "no-cache"
                    return self.send_file(target, cache=cache)
                return self.send_error(404)

            m = re.fullmatch(r"/pdf/(original|typeset)/(\d{2})", path)
            if m:
                if m[2] not in BOOKS:
                    return self.send_error(404)
                target = pdf_path(m[1], m[2])
                if not target.is_file():
                    return self.send_error(404, f"{target.relative_to(ROOT).as_posix()} not found"
                                            + (f" - run: make {m[2]}" if m[1] == "typeset" else ""))
                return self.send_file(target, "application/pdf", cache="no-store")

            m = re.fullmatch(r"/exports/(\d{2})/([\w.-]+\.png)", path)
            if m:
                target = DATA_DIR / "exports" / m[1] / m[2]
                if not target.is_file():
                    return self.send_error(404)
                return self.send_file(target, "image/png", cache="no-store")

            if path == "/api/books":
                return self.send_json(books_payload())

            if path == "/api/editors":
                return self.send_json(available_editors())

            m = re.fullmatch(r"/api/book/(\d{2})/build/log", path)
            if m and method == "GET":
                if m[1] not in BOOKS:
                    return self.send_error(404)
                log_path = BUILD_DIR / f"{m[1]}.log"
                if not log_path.is_file():
                    return self.send_error(404, "no build log yet")
                return self.send_file(log_path, "text/plain; charset=utf-8", cache="no-store")

            m = re.fullmatch(r"/api/book/(\d{2})/?", path)
            if m and method == "GET":
                if m[1] not in BOOKS:
                    return self.send_error(404)
                return self.send_json(book_payload(m[1]))

        if path == "/api/open" and method == "POST":
            payload = self.read_json()
            try:
                open_in_app(str(payload.get("path", "")), str(payload.get("app", "default")))
            except (FileNotFoundError, ValueError, RuntimeError) as exc:
                return self.send_error(400, str(exc))
            return self.send_json({"ok": True})

        m = re.fullmatch(r"/api/book/(\d{2})/build", path)
        if m:
            if m[1] not in BOOKS:
                return self.send_error(404)
            if method == "POST":
                try:
                    build, _ = start_build(m[1])
                except OSError as exc:
                    return self.send_error(500, f"could not start build: {exc}")
                return self.send_json(build.payload(), 202)
            if method == "GET":
                build = BUILDS.get(m[1])
                return self.send_json(build.payload() if build else {"status": "idle"})

        m = re.fullmatch(r"/api/book/(\d{2})/export", path)
        if m and method == "POST":
            if m[1] not in BOOKS:
                return self.send_error(404)
            payload = self.read_json()
            name = str(payload.get("name", ""))
            data_url = str(payload.get("dataUrl", ""))
            data = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=\s]+)", data_url)
            if not re.fullmatch(r"[A-Za-z0-9_.-]+\.png", name) or not data:
                return self.send_error(400, "expected {name: '*.png', dataUrl: 'data:image/png;base64,...'}")
            target = DATA_DIR / "exports" / m[1] / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(base64.b64decode(re.sub(r"\s", "", data[1])))
            return self.send_json({"path": target.relative_to(ROOT).as_posix(),
                                   "url": f"/exports/{m[1]}/{name}"})

        m = re.fullmatch(r"/api/book/(\d{2})/prompt", path)
        if m and method == "POST":
            if m[1] not in BOOKS:
                return self.send_error(404)
            text = str(self.read_json().get("text", ""))
            target = DATA_DIR / "prompts" / f"{m[1]}.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            return self.send_json({"path": target.relative_to(ROOT).as_posix()})

        m = re.fullmatch(r"/api/book/(\d{2})/locate", path)
        if m and method == "POST":
            if m[1] not in BOOKS:
                return self.send_error(404)
            payload = self.read_json()
            try:
                page = int(payload["page"])
                rect = {k: float((payload.get("rect") or {}).get(k, 0)) for k in ("x", "y", "w", "h")}
                size = [float(v) for v in payload.get("size") or []] if len(payload.get("size") or []) == 2 else None
            except (KeyError, TypeError, ValueError) as exc:
                return self.send_error(400, f"expected {{page, rect: {{x, y, w, h}}, size: [w, h]}}: {exc}")
            if payload.get("side") == "original":
                return self.send_json(locate.locate_original(m[1], page, rect))
            return self.send_json(locate.locate_typeset(m[1], page, rect, str(payload.get("text") or ""), size))

        m = re.fullmatch(r"/api/book/(\d{2})/(annotations|anchors)(?:/([\w-]+))?", path)
        if m:
            bid, kind, item_id = m[1], m[2], m[3]
            if bid not in BOOKS:
                return self.send_error(404)
            if method == "GET" and not item_id:
                return self.send_json(read_list(kind, bid))
            if method in ("POST", "PUT"):
                payload = self.read_json()
                with _io_lock:
                    items = read_list(kind, bid)
                    if kind == "annotations":
                        ann = sanitize_annotation(payload)
                        if not ann["id"]:
                            return self.send_error(400, "annotation needs an id")
                        now = datetime.now().astimezone().isoformat(timespec="seconds")
                        ann["createdAt"] = ann["createdAt"] or now
                        ann["updatedAt"] = now
                        items = [a for a in items if a["id"] != ann["id"]] + [ann]
                        items.sort(key=lambda a: (a["rightPage"], a["createdAt"]))
                    else:
                        try:
                            items = sanitize_anchors(payload)
                        except (KeyError, TypeError, ValueError) as exc:
                            return self.send_error(400, f"invalid anchors: {exc}")
                    write_list(kind, bid, items)
                return self.send_json(items)
            if method == "DELETE" and item_id:
                with _io_lock:
                    items = read_list(kind, bid)
                    kept = [a for a in items if a.get("id") != item_id]
                    for a in items:
                        if a.get("id") != item_id:
                            continue
                        for image in (a.get("image"), a.get("imageLeft")):
                            if image and image.startswith("review/exports/"):
                                (ROOT / image).unlink(missing_ok=True)
                    write_list(kind, bid, kept)
                return self.send_json(kept)

        return self.send_error(404)


def make_server(host, port):
    for candidate in [port] + list(range(port + 1, port + 21)) + [0]:
        try:
            return ThreadingHTTPServer((host, candidate), ReviewHandler)
        except OSError:
            continue
    return None


def main():
    ap = argparse.ArgumentParser(description="Side-by-side review server for the re-typeset books.")
    ap.add_argument("--port", type=int, default=8765, help="first port to try (default 8765)")
    ap.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1)")
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    args = ap.parse_args()

    server = make_server(args.host, args.port)
    if server is None:
        sys.exit(f"could not bind {args.host}:{args.port}-{args.port + 20}")
    port = server.server_address[1]
    url = f"http://{args.host}:{port}/"
    print(f"对比审阅: {url}   (Ctrl+C 停止)", flush=True)
    if port != args.port:
        print(f"  端口 {args.port} 被占用，已改用 {port}", flush=True)
    if not args.no_browser:
        threading.Timer(0.4, webbrowser.open, (url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
