import * as pdfjsLib from "/static/pdfjs/pdf.min.mjs";

pdfjsLib.GlobalWorkerOptions.workerSrc = "/static/pdfjs/pdf.worker.min.mjs";

const PDF_OPTIONS = {
  cMapUrl: "/static/pdfjs/cmaps/",
  cMapPacked: true,
  standardFontDataUrl: "/static/pdfjs/standard_fonts/",
  wasmUrl: "/static/pdfjs/wasm/",
  rangeChunkSize: 262144,
};
const SIDES = ["original", "typeset"];
const PAGE_PAD = 16;
const PAGE_GAP = 16;

const $ = (sel, root = document) => root.querySelector(sel);
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
const r4 = (v) => Math.round(v * 10000) / 10000;
const other = (side) => (side === "original" ? "typeset" : "original");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const newId = () => (crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "").slice(0, 8) : Math.random().toString(16).slice(2, 10));

const state = {
  books: [],
  book: null,
  views: {},
  sync: true,
  selectMode: true,
  anchors: [],
  annotations: [],
  toc: null,
  tocDest: {},
  tocActive: -1,
  anchorCache: null,
  selection: null,
  leftSel: null,
  locate: null,
  locateOrig: null,
  editingId: null,
  dialogPage: null,
  dialogRect: null,
  panelOpen: false,
  toastTimer: 0,
  buildTimer: 0,
};

/* ------------------------------------------------------------------ misc */

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
}

async function copyText(text) {
  let ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.cssText = "position:fixed;opacity:0";
    document.body.append(ta);
    ta.select();
    ok = document.execCommand("copy");
    ta.remove();
  }
  toast(ok ? "已复制到剪贴板" : "复制失败，请手动复制");
  return ok;
}

async function api(path, options = {}) {
  const res = await fetch(path, { cache: "no-store", ...options });
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`);
  return data;
}

const jsonBody = (payload) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(payload),
});

/* ------------------------------------------------------------------ DocView */

class DocView {
  constructor(side, scroller, pagesEl, { annotatable = false } = {}) {
    this.side = side;
    this.scroller = scroller;
    this.pagesEl = pagesEl;
    this.annotatable = annotatable;
    this.pdf = null;
    this.pages = [];
    this.zoom = 1;
    this.fit = true;
    this.lastSetTop = null;
    this.active = 0;
    this.queue = [];
    this.raf = 0;
    this.drag = null;
    this.destroyed = false;

    this.scroller.addEventListener("scroll", () => this.onScroll(), { passive: true });
    this.ro = new ResizeObserver(() => this.onResize());
    this.ro.observe(this.scroller);
    if (annotatable) this.bindSelection();
  }

  async load() {
    const info = state.book[this.side];
    this.showLoading(`正在加载 ${info.path} …`);
    try {
      if (!info.exists) {
        const hint = this.side === "typeset"
          ? `请先构建重排版：<code>make ${esc(state.book.id)}</code>`
          : "请把原书扫描 PDF 放到该路径。";
        this.showMessage(`${esc(info.path)} 不存在。${hint}`);
        return;
      }
      this.pdf = await pdfjsLib.getDocument({ url: info.url, ...PDF_OPTIONS }).promise;
      this.labels = await this.pdf.getPageLabels().catch(() => null);
      const proxies = await Promise.all(
        Array.from({ length: this.pdf.numPages }, (_, i) => this.pdf.getPage(i + 1)));
      if (this.destroyed) return;
      this.pages = proxies.map((page, i) => {
        const vp = page.getViewport({ scale: 1 });
        const el = document.createElement("div");
        el.className = "page";
        el.dataset.index = String(i);
        const canvas = document.createElement("canvas");
        const overlay = document.createElement("div");
        overlay.className = "overlay";
        const label = document.createElement("span");
        label.className = "pglabel";
        label.textContent = String(i + 1);
        el.append(canvas, overlay, label);
        this.pagesEl.append(el);
        return { index: i, num: i + 1, page, w: vp.width, h: vp.height, el, canvas, overlay,
          top: 0, cssW: 0, cssH: 0, state: "empty", task: null, renderZoom: 0, text: null, annKey: "" };
      });
      this.applyZoom("fit");
      this.renderWindow();
    } catch (err) {
      console.error(err);
      this.showMessage(`无法打开 <code>${esc(info.path)}</code>：${esc(err.message || err)}`);
    } finally {
      this.hideLoading();
    }
  }

  showLoading(text) {
    this.hideLoading();
    const el = document.createElement("div");
    el.className = "pane-loading";
    el.id = `loading-${this.side}`;
    el.textContent = text;
    this.scroller.append(el);
  }

  hideLoading() {
    $(`#loading-${this.side}`)?.remove();
  }

  async reload() {
    this.unload();
    await this.load();
  }

  unload() {
    for (const p of this.pages) p.task?.cancel();
    Promise.resolve(this.pdf?.loadingTask?.destroy()).catch(() => { /* already gone */ });
    this.pdf = null;
    this.labels = null;
    this.pages = [];
    this.queue = [];
    this.active = 0;
    this.drag = null;
    this.pagesEl.innerHTML = "";
  }

  destroy() {
    this.destroyed = true;
    this.ro.disconnect();
    this.unload();
  }

  showMessage(html) {
    const label = this.side === "typeset" ? "重排版" : "原书";
    this.pagesEl.insertAdjacentHTML("beforeend",
      `<div class="msg-card"><h3>${label}无法显示</h3><p>${html}</p></div>`);
  }

  /* layout ------------------------------------------------------------- */

  fitZoom() {
    const maxW = Math.max(...this.pages.map((p) => p.w));
    const avail = this.scroller.clientWidth - PAGE_PAD * 2;
    return clamp(avail / maxW, 0.05, 8);
  }

  applyZoom(mode, factor = 1.2) {
    if (!this.pages.length) return;
    const keep = this.coordAt(this.scroller.scrollTop).coord;
    if (mode === "fit") {
      this.fit = true;
      this.zoom = this.fitZoom();
    } else {
      this.fit = false;
      this.zoom = clamp(this.zoom * factor, 0.15, 8);
    }
    let y = PAGE_PAD;
    for (const p of this.pages) {
      p.cssW = Math.round(p.w * this.zoom);
      p.cssH = Math.round(p.h * this.zoom);
      p.el.style.width = `${p.cssW}px`;
      p.el.style.height = `${p.cssH}px`;
      p.el.style.top = `${y}px`;
      p.canvas.style.width = `${p.cssW}px`;
      p.canvas.style.height = `${p.cssH}px`;
      p.top = y;
      y += p.cssH + PAGE_GAP;
    }
    this.pagesEl.style.height = `${y - PAGE_GAP + PAGE_PAD}px`;
    this.totalHeight = y - PAGE_GAP + PAGE_PAD;
    this.scroller.scrollTop = this.scrollTopFor(keep);
    this.lastSetTop = this.scroller.scrollTop;
    this.renderWindow();
  }

  onResize() {
    if (!this.fit || !this.pages.length || this.resizeTimer) return;
    this.resizeTimer = setTimeout(() => {
      this.resizeTimer = 0;
      if (this.fit) this.applyZoom("fit");
    }, 80);
  }

  /* coordinates -------------------------------------------------------- */

  coordAt(scrollTop) {
    if (!this.pages.length) return { coord: 1, page: 1, frac: 0 };
    let lo = 0, hi = this.pages.length - 1, idx = 0;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (this.pages[mid].top <= scrollTop) { idx = mid; lo = mid + 1; } else hi = mid - 1;
    }
    const p = this.pages[idx];
    const raw = p.cssH > 0 ? (scrollTop - p.top) / p.cssH : 0;
    // The gap below a page counts as frac > 1 of that page, so coordAt/scrollTopFor stay invertible.
    const limit = (idx + 1 < this.pages.length ? this.pages[idx + 1].top : this.totalHeight);
    const frac = clamp(raw, 0, Math.max(1, (limit - p.top) / p.cssH));
    const page = raw >= 0.995 ? Math.min(p.num + 1, this.pages.length) : p.num;
    return { coord: p.num + frac, page, frac };
  }

  scrollTopFor(coord) {
    if (!this.pages.length) return 0;
    const i = Number.isFinite(coord) ? clamp(Math.floor(coord) - 1, 0, this.pages.length - 1) : 0;
    const frac = Number.isFinite(coord) ? coord - Math.floor(coord) : 0;
    return this.pages[i].top + frac * this.pages[i].cssH;
  }

  /* Programmatic scrolling. The scroll events it produces are recognised by
     position (isEcho) and never echoed back to the other pane. */
  setScrollTop(top) {
    const max = this.scroller.scrollHeight - this.scroller.clientHeight;
    this.scroller.scrollTop = clamp(top, 0, Math.max(0, max));
    this.lastSetTop = this.scroller.scrollTop;
    this.scheduleFrame();
  }

  isEcho() {
    return this.lastSetTop != null && Math.abs(this.scroller.scrollTop - this.lastSetTop) <= 1;
  }

  scrollToPage(num, { silent = false } = {}) {
    const p = this.pages[num - 1];
    if (!p) return;
    this.scroller.scrollTop = Math.max(0, p.top - PAGE_PAD);
    // A user-initiated jump must drive the other pane, so forget the echo marker.
    this.lastSetTop = silent ? this.scroller.scrollTop : null;
    this.scheduleFrame();
  }

  scrollToCoord(coord, { silent = false } = {}) {
    this.scroller.scrollTop = clamp(this.scrollTopFor(coord) - PAGE_PAD / 2, 0, this.scroller.scrollHeight);
    this.lastSetTop = silent ? this.scroller.scrollTop : null;
    this.scheduleFrame();
  }

  /* Printed page label ("6", "II") -> PDF page number; the body restarts at "1". */
  pageForLabel(label) {
    const labels = this.labels;
    if (!Array.isArray(labels) || label == null) return null;
    if (/^\d+$/.test(label)) {
      const i = labels.lastIndexOf("1") + parseInt(label, 10) - 1;
      return labels[i] === label ? i + 1 : null;
    }
    const i = labels.indexOf(label);
    return i >= 0 ? i + 1 : null;
  }

  pageAtReferenceLine() {
    return this.coordAt(this.scroller.scrollTop).page;
  }

  /* scrolling ---------------------------------------------------------- */

  onScroll() {
    this.scheduleFrame();
  }

  scheduleFrame() {
    if (this.raf) return;
    this.raf = requestAnimationFrame(() => {
      this.raf = 0;
      this.renderWindow();
      updateIndicator(this);
      if (!this.destroyed && !this.isEcho()) onUserScroll(this);
    });
  }

  /* rendering ---------------------------------------------------------- */

  renderWindow() {
    if (!this.pages.length || this.destroyed) return;
    const st = this.scroller.scrollTop;
    const vh = this.scroller.clientHeight;
    const lo = st - vh, hi = st + vh * 2;
    const want = [];
    for (const p of this.pages) {
      const visible = p.top + p.cssH >= lo && p.top <= hi;
      if (!visible) {
        if (p.state !== "empty") this.evict(p);
        continue;
      }
      if (p.state === "done" && p.renderZoom !== this.zoom) this.evict(p);
      if (p.state === "empty") want.push(p);
    }
    const center = st + vh / 2;
    want.sort((a, b) => Math.abs(a.top + a.cssH / 2 - center) - Math.abs(b.top + b.cssH / 2 - center));
    this.queue = want;
    this.pump();
  }

  pump() {
    while (this.active < 2 && this.queue.length && !this.destroyed) {
      const p = this.queue.shift();
      if (p.state === "empty") this.renderPage(p);
    }
  }

  async renderPage(p) {
    p.state = "rendering";
    this.active++;
    const zoom = this.zoom;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    try {
      const viewport = p.page.getViewport({ scale: zoom });
      p.canvas.width = Math.max(1, Math.floor(viewport.width * dpr));
      p.canvas.height = Math.max(1, Math.floor(viewport.height * dpr));
      p.task = p.page.render({
        canvasContext: p.canvas.getContext("2d", { alpha: false }),
        viewport,
        transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : null,
        background: "#ffffff",
      });
      await p.task.promise;
      if (p.state !== "rendering") return;
      p.state = "done";
      p.renderZoom = zoom;
      p.el.classList.add("rendered");
    } catch (err) {
      if (p.state === "rendering") {
        p.state = "empty";
        if (err?.name !== "RenderingCancelledException") console.error("render failed", p.num, err);
      }
      if (p.task) {
        try { p.page.cleanup(); } catch { /* page busy */ }
      }
    } finally {
      p.task = null;
      this.active--;
      this.pump();
    }
  }

  evict(p) {
    const task = p.task;
    p.task = null;
    p.state = "empty";
    p.el.classList.remove("rendered");
    p.canvas.width = 0;
    p.canvas.height = 0;
    if (task) {
      task.cancel();
    } else {
      try { p.page.cleanup(); } catch { /* page busy */ }
    }
  }

  /* text + crops ------------------------------------------------------- */

  async textInRect(p, rect) {
    if (!p.text) p.text = await p.page.getTextContent();
    const vp = p.page.getViewport({ scale: 1 });
    const sel = { x0: rect.x * vp.width, y0: rect.y * vp.height,
      x1: (rect.x + rect.w) * vp.width, y1: (rect.y + rect.h) * vp.height };
    const picked = [];
    for (const item of p.text.items) {
      if (typeof item.str !== "string" || !item.str.length) continue;
      const tx = pdfjsLib.Util.transform(vp.transform, item.transform);
      const height = Math.abs(item.height) || Math.hypot(tx[2], tx[3]) || 10;
      const box = { x0: tx[4], y0: tx[5] - height, x1: tx[4] + Math.abs(item.width), y1: tx[5] };
      const ix = Math.max(0, Math.min(box.x1, sel.x1) - Math.max(box.x0, sel.x0));
      const iy = Math.max(0, Math.min(box.y1, sel.y1) - Math.max(box.y0, sel.y0));
      const area = Math.max((box.x1 - box.x0) * (box.y1 - box.y0), 1e-6);
      const cx = (box.x0 + box.x1) / 2, cy = (box.y0 + box.y1) / 2;
      const inside = cx >= sel.x0 && cx <= sel.x1 && cy >= sel.y0 && cy <= sel.y1;
      if ((ix * iy) / area >= 0.35 || inside) picked.push(item);
    }
    let out = "", line = [];
    for (const item of picked) {
      line.push(item.str);
      if (item.hasEOL) { out += line.join("") + "\n"; line = []; }
    }
    out += line.join("");
    return out.replace(/\u00a0/g, " ").split("\n").map((s) => s.trim()).filter(Boolean).join("\n");
  }

  async cropToDataUrl(p, rect) {
    const scale = clamp(1400 / Math.max(1, rect.w * p.w), 2, 4);
    const viewport = p.page.getViewport({ scale });
    const full = document.createElement("canvas");
    full.width = Math.ceil(viewport.width);
    full.height = Math.ceil(viewport.height);
    const ctx = full.getContext("2d", { alpha: false });
    await p.page.render({ canvasContext: ctx, viewport, background: "#ffffff" }).promise;
    const pad = viewport.width * 0.015;
    const sx = rect.x * viewport.width, sy = rect.y * viewport.height;
    const sw = rect.w * viewport.width, sh = rect.h * viewport.height;
    const px = clamp(sx - pad, 0, viewport.width), py = clamp(sy - pad, 0, viewport.height);
    const pw = clamp(sx + sw + pad, 0, viewport.width) - px;
    const ph = clamp(sy + sh + pad, 0, viewport.height) - py;
    const out = document.createElement("canvas");
    out.width = Math.max(1, Math.ceil(pw));
    out.height = Math.max(1, Math.ceil(ph));
    const octx = out.getContext("2d");
    octx.fillStyle = "#ffffff";
    octx.fillRect(0, 0, out.width, out.height);
    octx.drawImage(full, px, py, pw, ph, 0, 0, out.width, out.height);
    octx.strokeStyle = "#d97706";
    octx.lineWidth = 2;
    octx.strokeRect(sx - px, sy - py, sw, sh);
    full.width = full.height = 0;
    return out.toDataURL("image/png");
  }

  /* drag selection ----------------------------------------------------- */

  drawRect(page, rect, cls) {
    const el = document.createElement("div");
    el.className = cls;
    Object.assign(el.style, { left: `${rect.x * 100}%`, top: `${rect.y * 100}%`,
      width: `${rect.w * 100}%`, height: `${rect.h * 100}%` });
    page.overlay.append(el);
    return el;
  }

  bindSelection() {
    const sc = this.scroller;
    sc.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || !state.selectMode || this.drag) return;
      if (e.target.closest(".ann-box, button, a, input, select, textarea")) return;
      const pageEl = e.target.closest(".page");
      if (!pageEl) return;
      e.preventDefault();
      this.drag = { p: this.pages[+pageEl.dataset.index], x0: e.clientX, y0: e.clientY,
        pointerId: e.pointerId, moved: false, rectEl: null, rect: null };
      try { sc.setPointerCapture(e.pointerId); } catch { /* synthetic event */ }
    });
    sc.addEventListener("pointermove", (e) => {
      const d = this.drag;
      if (!d) return;
      const pr = d.p.el.getBoundingClientRect();
      if (!d.moved) {
        if (Math.hypot(e.clientX - d.x0, e.clientY - d.y0) < 6) return;
        d.moved = true;
        d.x0 = clamp(d.x0 - pr.left, 0, pr.width);
        d.y0 = clamp(d.y0 - pr.top, 0, pr.height);
        d.rectEl = document.createElement("div");
        d.rectEl.className = "sel-rect";
        d.p.overlay.append(d.rectEl);
      }
      const x1 = clamp(e.clientX - pr.left, 0, pr.width), y1 = clamp(e.clientY - pr.top, 0, pr.height);
      const left = Math.min(d.x0, x1), top = Math.min(d.y0, y1);
      const w = Math.abs(x1 - d.x0), h = Math.abs(y1 - d.y0);
      Object.assign(d.rectEl.style, { left: `${left}px`, top: `${top}px`, width: `${w}px`, height: `${h}px` });
      d.rect = { x: left / pr.width, y: top / pr.height, w: w / pr.width, h: h / pr.height };
    });
    const finish = (e) => {
      const d = this.drag;
      if (!d) return;
      this.drag = null;
      try { if (sc.hasPointerCapture(e.pointerId)) sc.releasePointerCapture(e.pointerId); } catch { /* synthetic event */ }
      if (!d.moved) return;
      if (!d.rect || d.rect.w * d.rect.h < 0.0004) { d.rectEl?.remove(); return; }
      d.rectEl.classList.add(this.side === "original" ? "left" : "right");
      onSelection(this, d.p, d.rect, d.rectEl);
    };
    sc.addEventListener("pointerup", finish);
    sc.addEventListener("pointercancel", (e) => {
      const d = this.drag;
      if (d) { d.rectEl?.remove(); }
      finish(e);
    });
  }
}

/* ------------------------------------------------------------------ sync */

function mapCoord(coord, from) {
  const fromKey = from === "original" ? "left" : "right";
  const toKey = from === "original" ? "right" : "left";
  const pts = [...effectiveAnchors()].sort((a, b) => a[fromKey] - b[fromKey]);
  if (!pts.length) return coord;
  const slope = (a, b) => (b[fromKey] === a[fromKey] ? 1 : (b[toKey] - a[toKey]) / (b[fromKey] - a[fromKey]));
  if (coord <= pts[0][fromKey]) return pts[0][toKey] + (coord - pts[0][fromKey]) * slope(pts[0], pts[1] ?? pts[0]);
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1];
    if (coord <= b[fromKey]) return a[toKey] + (coord - a[fromKey]) * slope(a, b);
  }
  const last = pts[pts.length - 1];
  return last[toKey] + (coord - last[fromKey]) * slope(pts[pts.length - 2] ?? last, last);
}

/* The pane the user scrolls drives the other one; the driven pane's own scroll
   events are echoes and never trigger a sync back (see DocView.isEcho). */
function syncFrom(source) {
  if (!state.sync) return;
  const from = state.views[source], to = state.views[other(source)];
  if (!from?.pages.length || !to?.pages.length || from.destroyed || to.destroyed) return;
  const coord = from.coordAt(from.scroller.scrollTop).coord;
  to.setScrollTop(to.scrollTopFor(mapCoord(coord, source)));
}

function onUserScroll(view) {
  if (state.sync) syncFrom(view.side);
}

function setSync(on) {
  state.sync = on;
  const btn = $("#sync-toggle");
  btn.setAttribute("aria-pressed", String(on));
  btn.textContent = `同步：${on ? "开" : "关"}`;
  if (on) syncFrom("typeset");
}

/* ------------------------------------------------------------------ anchors */

/* Alignment anchors = built-in (first / body start / last page) + every linked
   TOC entry + the manual anchors of review/anchors/<id>.json.  Manual anchors
   override TOC anchors at the same typeset position. */
function effectiveAnchors() {
  if (state.anchorCache) return state.anchorCache;
  const L = state.views.original, R = state.views.typeset;
  const nl = L?.pages.length || 0, nr = R?.pages.length || 0;
  const byRight = new Map();
  const add = (a) => {
    if (![a.left, a.right].every(Number.isFinite)) return;
    if (a.left < 1 || a.right < 1 || a.left > nl + 1 || a.right > nr + 1) return;
    byRight.set(Math.round(a.right * 50), a);
  };
  add({ left: 1, right: 1 });
  const bodyLeft = state.book?.source_map?.body_start_pdf_page;
  const bodyRight = R ? firstBodyPage(R) : null;
  if (bodyLeft > 1 && bodyRight > 1) add({ left: bodyLeft, right: bodyRight });
  if (nl > 1 && nr > 1) add({ left: nl, right: nr });
  for (const a of tocAnchors()) add(a);
  for (const a of state.anchors) add(a);
  state.anchorCache = [...byRight.values()].sort((a, b) => a.right - b.right);
  return state.anchorCache;
}

function invalidateAnchors() {
  state.anchorCache = null;
}

function firstBodyPage(view) {
  // Front matter is Roman-numbered and the body restarts at label "1";
  // the first three pages (cover, title, imprint) still carry the default "1","2","3".
  const page = view.pageForLabel("1");
  return page > 1 ? page : null;
}

function tocEntries() {
  return state.toc?.entries || [];
}

/* Typeset position of a TOC entry: the destination of its PDF bookmark
   (page + fraction down the page) when available, else its printed page label. */
function texPos(entry) {
  const R = state.views.typeset;
  if (!R?.pages.length || !entry?.tex) return null;
  const d = state.tocDest[entry.tex.index];
  const page = d?.page ?? R.pageForLabel(entry.tex.page_label);
  return page ? { page, frac: d?.frac ?? 0 } : null;
}

function tocAnchors() {
  const out = [];
  for (const e of tocEntries()) {
    const pos = texPos(e);
    if (pos && e.orig?.pdf_page) out.push({ left: e.orig.pdf_page, right: pos.page + pos.frac });
  }
  return out;
}

function normTitle(s) {
  return String(s ?? "").normalize("NFKC").replace(/[\W_]+/g, "").toLowerCase();
}

async function resolveTocDestinations() {
  const R = state.views.typeset;
  const entries = tocEntries().filter((e) => e.tex);
  if (!R?.pdf || !entries.length) return;
  const outline = flattenOutline(await R.pdf.getOutline().catch(() => null));
  const dest = {};
  for (const e of entries) {
    // Bookmarks and main.toc come from the same \addcontentsline calls, so try the
    // same index first and fall back to the title for PDFs built from other sources.
    const item = outline[e.tex.index] && normTitle(outline[e.tex.index].title) === normTitle(e.title)
      ? outline[e.tex.index] : outline.find((o) => normTitle(o.title) === normTitle(e.title));
    if (!Array.isArray(item?.dest)) continue;
    try {
      const idx = await R.pdf.getPageIndex(item.dest[0]);
      const h = R.pages[idx]?.h;
      const top = item.dest[1]?.name === "XYZ" ? item.dest[3] : null;
      dest[e.tex.index] = { page: idx + 1, frac: h && top != null ? clamp(1 - top / h, 0, 1) : 0 };
    } catch { /* bookmark without a usable destination */ }
  }
  if (state.views.typeset !== R) return;
  state.tocDest = dest;
  invalidateAnchors();
}

function flattenOutline(items) {
  const out = [];
  const walk = (list) => (list || []).forEach((o) => { out.push(o); walk(o.items); });
  walk(items);
  return out;
}

function anchorLabel(coord, pageCount) {
  const page = Math.floor(coord);
  return page >= pageCount ? `第 ${pageCount} 页（末尾）` : `第 ${page} 页`;
}

function renderAnchors() {
  const ol = $("#anchor-list");
  const L = state.views.original, R = state.views.typeset;
  if (!ol || !L || !R) return;
  ol.innerHTML = state.anchors.map((a, i) => `
    <li><span>原书 <b>${anchorLabel(a.left, L.pages.length)}</b> ↔ 重排 <b>${anchorLabel(a.right, R.pages.length)}</b></span>
    <button type="button" class="btn icon" data-i="${i}" aria-label="删除锚点 ${i + 1}">×</button></li>`).join("")
    || `<li class="muted">没有手工锚点（目录条目已自动对齐）</li>`;
  ol.querySelectorAll("button[data-i]").forEach((btn) => btn.addEventListener("click", () => {
    state.anchors.splice(+btn.dataset.i, 1);
    saveAnchors();
  }));
}

async function saveAnchors() {
  state.anchors.sort((a, b) => a.right - b.right);
  invalidateAnchors();
  renderAnchors();
  await api(`/api/book/${state.book.id}/anchors`, { ...jsonBody(state.anchors), method: "PUT" });
}

function addAnchor() {
  const L = state.views.original, R = state.views.typeset;
  if (!L.pages.length || !R.pages.length) return;
  const right = R.coordAt(R.scroller.scrollTop).coord;
  state.anchors = state.anchors.filter((a) => Math.abs(a.right - right) > 0.01);
  state.anchors.push({ left: L.coordAt(L.scroller.scrollTop).coord, right });
  saveAnchors();
  setSync(true);
  toast(`已添加锚点：原书第 ${Math.floor(state.anchors.at(-1).left)} 页 ↔ 重排第 ${Math.floor(right)} 页，联动已恢复`);
}

async function resetAnchors() {
  if (!state.anchors.length) return;
  state.anchors = [];
  await saveAnchors();
  syncFrom("typeset");
  toast("已清除手工锚点，按目录条目对齐");
}

/* ------------------------------------------------------------------ TOC */

const TOC_INDENT = { front: 0, chapter: 0, sec: 1, sub: 2, orig: 1 };

function renderToc() {
  const ol = $("#toc-list");
  if (!ol) return;
  const toc = state.toc;
  const entries = tocEntries();
  const s = toc?.summary;
  $("#toc-summary").textContent = entries.length
    ? `已关联 ${s.matched} / ${s.tex} 条 · 章 ${s.chapters_matched} / ${s.chapters}` + (s.verified != null ? ` · 页级校验 ${s.verified}` : "")
    : "";
  const meta = toc?.orig_meta;
  const pages = ranges(meta?.toc_pages || []);
  const mapped = toc?.map_meta?.generated_at ? formatTime(Date.parse(toc.map_meta.generated_at) / 1000) : null;
  $("#toc-meta").textContent = !toc?.data?.exists && !mapped
    ? `这本书还没有原书目录数据（books/${state.book.id}/toc_original.json）。`
    : toc?.data?.stale
      ? `原书目录页 ${pages} · 目录数据早于当前的原书 PDF 或 source_map.json`
      : `目录映射 ${mapped ?? "自动匹配"} · 原书目录页 ${pages}`;
  if (!entries.length) {
    ol.innerHTML = `<li class="muted">${toc?.data?.exists ? `重排版没有目录条目（build/${state.book.id}/main.toc 为空，请重新构建）` : ""}</li>`;
    return;
  }
  ol.innerHTML = entries.map((e, i) => {
    const pos = texPos(e);
    const linked = !!(pos && e.orig?.pdf_page);
    const cls = ["toc-item", `toc-${e.level}`, linked ? "linked" : "unlinked", i === state.tocActive ? "active" : ""].join(" ");
    const src = e.orig?.source;
    const mark = linked && e.orig.verified == null && src !== "auto" ? "?" : "";
    const how = { toc: "原书目录页码，已在原书页面核对标题", page_ocr: "在原书页面识别标题定位", inferred: "按相邻条目推算页码", auto: "按标题自动匹配", part: "按分段起始页" }[src];
    const tip = [how, e.orig?.note].filter(Boolean).join(" · ");
    const orig = e.orig?.pdf_page
      ? `<span title="原书 PDF 第 ${e.orig.pdf_page} 页${tip ? " · " + esc(tip) : ""}">原 ${mark}${e.orig.pdf_page}</span>`
      : `<span class="dim" title="原书页码未知${e.note ? " · " + esc(e.note) : ""}">原 —</span>`;
    const right = pos ? `<span title="重排版 PDF 第 ${pos.page} 页">重 ${pos.page}</span>` : `<span class="dim" title="重排版中没有对应条目">重 —</span>`;
    return `<li class="${cls}" data-i="${i}" title="点击跳转"><span class="toc-title" style="--indent:${TOC_INDENT[e.level] ?? 1}">${esc(e.title)}</span><span class="toc-pages">${orig}${right}</span></li>`;
  }).join("");
  ol.querySelectorAll("li[data-i]").forEach((li) => li.addEventListener("click", () => jumpToTocEntry(+li.dataset.i)));
}

function ranges(pages) {
  const out = [];
  for (const p of pages) {
    const last = out.at(-1);
    if (last && last[1] === p - 1) last[1] = p; else out.push([p, p]);
  }
  return out.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(", ") || "—";
}

function jumpToTocEntry(i) {
  const e = tocEntries()[i];
  const R = state.views.typeset, L = state.views.original;
  if (!e) return;
  const pos = texPos(e);
  if (pos && R.pages.length) R.scrollToCoord(pos.page + pos.frac, { silent: !!e.orig?.pdf_page });
  if (e.orig?.pdf_page && L.pages.length) L.scrollToPage(e.orig.pdf_page, { silent: !!pos });
  state.tocActive = i;
  renderToc();
}

/* Highlight the entry the typeset pane is currently in. */
function updateTocActive() {
  const R = state.views.typeset;
  if (!R?.pages.length) return;
  const coord = R.coordAt(R.scroller.scrollTop).coord;
  let active = -1;
  tocEntries().forEach((e, i) => {
    const pos = texPos(e);
    if (pos && pos.page + pos.frac <= coord + 0.02) active = i;
  });
  if (active === state.tocActive) return;
  state.tocActive = active;
  renderToc();
  $(`#toc-list li[data-i="${active}"]`)?.scrollIntoView({ block: "nearest" });
}

/* ------------------------------------------------------------------ prompts */

const pct = (v) => `${(v * 100).toFixed(1)}%`;

function annIndex(id) {
  return state.annotations.findIndex((a) => a.id === id);
}

function sortAnnotations() {
  state.annotations.sort((x, y) => (x.rightPage - y.rightPage) || x.createdAt.localeCompare(y.createdAt));
}

function sourceFileFor(leftPage) {
  const files = state.book.source_map?.files_source_pages;
  if (!files || !leftPage) return null;
  for (const [file, range] of Object.entries(files)) {
    if (leftPage >= range.start_pdf_page && leftPage <= range.end_pdf_page) return `books/${state.book.id}/tex/${file}`;
  }
  return null;
}

function leftPageForRight(rightPage, frac = 0) {
  const L = state.views.original;
  if (!L?.pages.length) return 1;
  return clamp(Math.floor(mapCoord(rightPage + frac, "right")), 1, L.pages.length);
}

const perMille = (v) => Math.round(v * 1000);

function rectText(rect) {
  return `左上 (${pct(rect.x)}, ${pct(rect.y)})，右下 (${pct(rect.x + rect.w)}, ${pct(rect.y + rect.h)})`;
}

function annBlock(ann, index) {
  const b = state.book;
  const text = ann.text ? "\n  > " + ann.text.replace(/\n/g, "\n  > ") : "（无文字，应为图片或公式）";
  const lines = [
    `## ${index}. 重排版第 ${ann.rightPage} 页${ann.leftPage ? `（原书第 ${ann.leftPage} 页）` : ""}`,
    ``,
    `- 重排版 PDF：${b.typeset.path} 第 ${ann.rightPage} 页`,
    `- 圈选位置（重排版）：${rectText(ann.rect)}，相对页面宽高的比例`,
  ];
  if (ann.leftPage) {
    lines.push(`- 原书 PDF：${b.original.path} 第 ${ann.leftPage} 页`);
    if (ann.leftRect) {
      lines.push(`- 圈选位置（原书）：${rectText(ann.leftRect)}，相对页面宽高的比例；页面坐标 [${perMille(ann.leftRect.x)}, ${perMille(ann.leftRect.y)}, ${perMille(ann.leftRect.x + ann.leftRect.w)}, ${perMille(ann.leftRect.y + ann.leftRect.h)}]‰（千分比，与 source_map.json 一致）`);
    } else {
      lines.push(`- 原书位置：第 ${ann.leftPage} 页（按目录对应推算，未框选）`);
    }
  }
  const tex = ann.tex || {};
  if (tex.file) {
    const span = tex.line_end && tex.line_end !== tex.line ? `第 ${tex.line}–${tex.line_end} 行` : `第 ${tex.line} 行`;
    lines.push(`- LaTeX 源码：books/${b.id}/tex/${tex.file}.tex ${span}（圈选区域在源码中的位置，按 SyncTeX 定位）：`);
    lines.push("  ```", ...String(tex.snippet || "").split("\n").map((l) => "  " + l), "  ```");
  } else {
    const src = sourceFileFor(ann.leftPage);
    lines.push(`- LaTeX 源文件：${src ? `${src}（按原书页码对应 books/${b.id}/source_map.json 的 files_source_pages，未能定位到行）` : "未能定位源文件"}`);
  }
  for (const f of tex.figures || []) {
    const parts = [];
    if (f.tikz) parts.push(`TikZ 源文件 ${f.tikz}${f.tikz_lines ? `（${f.tikz_lines} 行）` : ""}`);
    if (f.png) parts.push(`原书裁切图 ${f.png}`);
    if (f.page) parts.push(`原书 PDF 第 ${f.page} 页` + (f.bbox ? `，框 [${f.bbox.map(perMille).join(", ")}]‰` : ""));
    lines.push(`- 图片 ${f.name}：${parts.join("；") || "无文件记录"}`);
    if (f.ref_file) lines.push(`  引用处：books/${b.id}/tex/${f.ref_file}.tex 第 ${f.ref_line} 行 \`${f.call || ""}\``);
  }
  lines.push(
    `- 圈选文字（自动提取，可能有误）：${text}`,
    `- 圈选截图：${ann.image || "（无）"}${ann.imageLeft ? `；原书截图：${ann.imageLeft}` : ""}`,
    `- 问题类型：${ann.kind || "未分类"}`,
    `- 修改要求：${ann.note.replace(/\n/g, "\n  ")}`,
  );
  return lines.join("\n");
}

function buildPrompt(ann) {
  const b = state.book;
  return [
    `请修改《中学生文库》重排版中的一处问题。`,
    ``,
    `书籍：${b.id}《${b.title}》（${b.author}）`,
    annBlock(ann, annIndex(ann.id) + 1),
    ``,
    `请先打开原书该页与圈选截图核对问题，再修改对应的 LaTeX 源文件（图片问题修改对应的 TikZ 源文件），运行 \`make ${b.id}\` 重新编译，并在 ${b.typeset.path} 中确认结果。`,
  ].join("\n");
}

function buildPromptAll() {
  const b = state.book;
  if (!state.annotations.length) return "";
  if (state.annotations.length === 1) return buildPrompt(state.annotations[0]);
  return [
    `请修改《中学生文库》重排版中的 ${state.annotations.length} 处问题。`,
    ``,
    `书籍：${b.id}《${b.title}》（${b.author}）`,
    `原书 PDF：${b.original.path}；重排版 PDF：${b.typeset.path}`,
    ``,
    state.annotations.map((a, i) => annBlock(a, i + 1)).join("\n\n"),
    ``,
    `请逐条处理：打开原书对应页与圈选截图核对问题，修改对应的 LaTeX 源文件，运行 \`make ${b.id}\` 重新编译，并在重排版中逐条确认结果。`,
  ].join("\n");
}

/* ------------------------------------------------------------------ annotations UI */

function updateAnnCount() {
  const n = state.annotations.length;
  for (const sel of ["#ann-count", "#panel-ann-count"]) {
    const el = $(sel);
    el.textContent = String(n);
    el.toggleAttribute("data-zero", n === 0);
  }
}

function renderAnnotations() {
  const R = state.views.typeset, L = state.views.original;
  if (!R || !L) return;
  const draw = (view, pageOf, rectOf, cls, keyName) => {
    const byPage = new Map();
    state.annotations.forEach((a, i) => {
      const page = pageOf(a);
      if (!page) return;
      if (!byPage.has(page)) byPage.set(page, []);
      byPage.get(page).push([i, a]);
    });
    for (const p of view.pages) {
      const list = byPage.get(p.num) || [];
      const key = list.map(([i, a]) => `${i}:${a.id}:${a.kind}:${a.note}:${JSON.stringify(rectOf(a))}`).join("|");
      if (p[keyName] === key) continue;
      p[keyName] = key;
      p.overlay.querySelectorAll(".ann-box" + (cls ? "." + cls : "")).forEach((e) => e.remove());
      for (const [i, a] of list) {
        const rect = rectOf(a);
        const box = document.createElement("div");
        box.className = "ann-box" + (cls ? " " + cls : "");
        box.dataset.id = a.id;
        Object.assign(box.style, { left: `${rect.x * 100}%`, top: `${rect.y * 100}%`, width: `${rect.w * 100}%`, height: `${rect.h * 100}%` });
        box.title = `#${i + 1}${a.kind ? ` [${a.kind}]` : ""}\n${a.note}`;
        const badge = document.createElement("span");
        badge.className = "ann-badge";
        badge.textContent = String(i + 1);
        box.append(badge);
        box.addEventListener("pointerdown", (e) => e.stopPropagation());
        box.addEventListener("click", (e) => {
          e.stopPropagation();
          openAnnotationDialog(R.pages[a.rightPage - 1], a.rect, null, a);
        });
        p.overlay.append(box);
      }
    }
  };
  draw(R, (a) => a.rightPage, (a) => a.rect, "", "annKey");
  draw(L, (a) => (a.leftRect ? a.leftPage : null), (a) => a.leftRect, "left", "annKeyLeft");
  updateAnnCount();
  renderAnnList();
}

function renderAnnList() {
  const ol = $("#ann-list");
  if (!ol) return;
  ol.innerHTML = state.annotations.map((a, i) => `
    <li data-id="${esc(a.id)}">
      <div class="ann-item-head"><b>#${i + 1}</b><span>重排第 ${a.rightPage} 页 · 原书第 ${a.leftPage} 页</span>${a.kind ? `<span class="chip">${esc(a.kind)}</span>` : ""}</div>
      <div class="ann-note">${esc(a.note)}</div>
      <div class="ann-item-actions">
        <button type="button" class="btn" data-act="jump">定位</button>
        <button type="button" class="btn" data-act="edit">编辑</button>
        <button type="button" class="btn" data-act="copy">复制 Prompt</button>
        <button type="button" class="btn danger" data-act="delete">删除</button>
      </div>
    </li>`).join("") || `<li class="muted">还没有批注。在任一栏拖动鼠标圈选即可新建。</li>`;
  ol.querySelectorAll("button[data-act]").forEach((btn) => btn.addEventListener("click", () => {
    const li = btn.closest("li");
    const ann = state.annotations.find((a) => a.id === li.dataset.id);
    if (!ann) return;
    const act = btn.dataset.act;
    if (act === "jump") jumpToAnnotation(ann);
    else if (act === "edit") editAnnotation(ann);
    else if (act === "copy") copyText(buildPrompt(ann));
    else if (act === "delete") deleteAnnotation(ann);
  }));
}

function jumpToAnnotation(ann) {
  const R = state.views.typeset, L = state.views.original;
  if (R.pages[ann.rightPage - 1]) R.scrollToPage(ann.rightPage, { silent: true });
  if (L.pages[ann.leftPage - 1]) L.scrollToPage(ann.leftPage, { silent: true });
  for (const view of [R, L]) {
    for (const box of view.pages.flatMap((p) => [...p.overlay.querySelectorAll(`.ann-box[data-id="${CSS.escape(ann.id)}"]`)])) {
      box.classList.remove("flash");
      void box.offsetWidth;
      box.classList.add("flash");
    }
  }
}

function editAnnotation(ann) {
  const R = state.views.typeset;
  const p = R.pages[ann.rightPage - 1];
  if (!p) return;
  openAnnotationDialog(p, ann.rect, null, ann);
}

async function deleteAnnotation(ann) {
  if (!confirm(`删除批注 #${annIndex(ann.id) + 1}？`)) return;
  state.annotations = await api(`/api/book/${state.book.id}/annotations/${encodeURIComponent(ann.id)}`, { method: "DELETE" });
  sortAnnotations();
  renderAnnotations();
  toast("已删除");
}

/* ------------------------------------------------------------------ dialog */

function selectionRect(page, rect) {
  const pr = page.el.getBoundingClientRect();
  return { left: pr.left + rect.x * pr.width, top: pr.top + rect.y * pr.height,
    width: rect.w * pr.width, height: rect.h * pr.height };
}

function positionDialog(sel) {
  const dlg = $("#ann-dialog");
  const w = dlg.offsetWidth, h = dlg.offsetHeight, gap = 12, m = 8;
  const right = sel.left + sel.width;
  let left = sel.left - w - gap;
  if (left < m) left = right + gap;
  if (left + w > innerWidth - m) left = clamp(sel.left + sel.width / 2 - w / 2, m, Math.max(m, innerWidth - w - m));
  const top = clamp(sel.top, m, Math.max(m, innerHeight - h - m));
  dlg.style.left = `${Math.round(left)}px`;
  dlg.style.top = `${Math.round(top)}px`;
}

/* ------------------------------------------------------------------ selection flow */

/* A drag on either pane: with no dialog open it starts an annotation from that
   side; with the dialog open it refines the side it was made on. */
function onSelection(view, page, rect, rectEl) {
  if (!$("#ann-dialog").open) {
    if (view.side === "typeset") openAnnotationDialog(page, rect, rectEl);
    else openAnnotationDialog(null, null, null, null, { page: page.num, rect, rectEl });
    return;
  }
  if (view.side === "typeset") setDialogTypesetRect(page, rect, rectEl);
  else setDialogLeftRect(page.num, rect, rectEl, false);
}

function setDialogTypesetRect(page, rect, rectEl) {
  const dlg = $("#ann-dialog");
  if (state.selection?.rectEl) state.selection.rectEl.remove();
  if (!rectEl) rectEl = state.views.typeset.drawRect(page, rect, "sel-rect right");
  state.selection = { page, rect, rectEl };
  state.dialogPage = page;
  state.dialogRect = rect;
  state.locate = null;
  renderDialogMeta();
  $("#ann-text").value = "";
  dlg.show();  // no-op when already open
  positionDialog(selectionRect(page, rect));
  updatePromptPreview();
  extractAndLocate(page, rect);
}

/* The original side of the annotation: a rect drawn by the user, or one taken
   from the figure record (auto) that the user may replace by dragging. */
function setDialogLeftRect(page, rect, rectEl, auto) {
  const L = state.views.original;
  page = page?.num ?? page;
  if (state.leftSel?.rectEl && state.leftSel.rectEl !== rectEl) state.leftSel.rectEl.remove();
  if (!rectEl) rectEl = L.drawRect(L.pages[page - 1], rect, "sel-rect left" + (auto ? " auto" : ""));
  rectEl.classList.add("left");
  state.leftSel = { page, rect, rectEl, auto };
  $("#ann-left-page").value = String(page);
  renderDialogMeta();
  updatePromptPreview();
  locateOriginalSide(page, rect);
  if (!auto || state.dialogPage) return;
  L.scrollToPage(page, { silent: true });
}

function renderDialogMeta() {
  if (!state.dialogPage && !state.leftSel) return;
  const b = state.book;
  $("#ann-dialog-title").textContent = state.editingId ? `编辑批注 #${annIndex(state.editingId) + 1}` : "新建批注";
  const right = state.dialogPage
    ? `重排版 ${b.typeset.path} 第 ${state.dialogPage.num} 页 · 圈选 ${pct(state.dialogRect.w)} × ${pct(state.dialogRect.h)}`
    : "重排版：尚未圈选 —— 请在右栏拖动框选对应区域";
  $("#ann-dialog-meta").textContent = right;
  const status = $("#ann-left-sel");
  if (state.leftSel) {
    status.textContent = `第 ${state.leftSel.page} 页 ${rectText(state.leftSel.rect)}${state.leftSel.auto ? "（自动：来自图片记录，可在左栏重新框选）" : ""}`;
    status.classList.toggle("auto", !!state.leftSel.auto);
  } else {
    status.textContent = $("#ann-left-page").value ? `第 ${$("#ann-left-page").value} 页（页码按目录推算，可在左栏拖动框选）` : "未框选";
    status.classList.remove("auto");
  }
  $("#ann-save").disabled = !state.dialogPage;
  $("#ann-save-copy").disabled = !state.dialogPage;
  $("#ann-text").disabled = !state.dialogPage;
  renderLocate();
}

/* What the located source and figures look like in the dialog. */
function renderLocate() {
  const box = $("#ann-locate");
  if (!box) return;
  const hits = state.locate?.hits || [];
  const primary = hits.find((h) => h.primary) || hits[0];
  const figures = [];
  for (const h of hits) for (const f of h.figures || []) if (!figures.some((x) => x.name === f.name)) figures.push(f);
  for (const f of state.locateOrig?.figures || []) if (!figures.some((x) => x.name === f.name)) figures.push(f);
  const parts = [];
  if (primary) {
    const span = primary.line_end && primary.line_end !== primary.line ? `第 ${primary.line}–${primary.line_end} 行` : `第 ${primary.line} 行`;
    parts.push(`源码：<code>${esc(primary.file)}.tex</code> ${span}` + (hits.length > 1 ? `（另有 ${hits.length - 1} 处邻近命中）` : ""));
  } else if (state.dialogPage) {
    parts.push(state.locate ? "源码：未能定位（请重新构建以生成 SyncTeX 数据）" : "源码：定位中…");
  }
  for (const f of figures.slice(0, 3)) {
    parts.push(`图片 <code>${esc(f.name)}</code>` + (f.page ? `，原书第 ${f.page} 页` : "") + (f.tikz ? "，TikZ" : "") + (f.ref_file ? `，引用于 ${esc(f.ref_file)}.tex:${f.ref_line}` : ""));
  }
  box.innerHTML = parts.map((t, i) => `<div>${i === 0 && primary ? `<button type="button" class="link" id="ann-open-source" title="在所选编辑器中打开源码">${t}</button>` : t}</div>`).join("");
  $("#ann-open-source")?.addEventListener("click", () => openSourceFile(`books/${state.book.id}/tex/${primary.file}.tex`));
  if (primary) {
    $("#ann-prompt-preview").closest("details")?.setAttribute("open", "");
  }
}

async function extractAndLocate(page, rect) {
  const dlg = $("#ann-dialog");
  const token = {};
  state.locateToken = token;
  renderLocate();
  let text = "";
  try { text = await state.views.typeset.textInRect(page, rect); } catch (err) { console.error("text extraction failed", err); }
  if (state.locateToken !== token || state.dialogPage !== page) return;
  if (!$("#ann-text").value) $("#ann-text").value = text;
  try {
    const res = await api(`/api/book/${state.book.id}/locate`, jsonBody({ page: page.num, rect, text,
      size: [page.w, page.h] }));
    if (state.locateToken !== token) return;
    state.locate = res;
    renderLocate();
    updatePromptPreview();
    // the figure's recorded place in the scan becomes the original selection unless the user set one
    const fig = (res.hits || []).flatMap((h) => h.figures || []).find((f) => f.page && f.bbox && f.bbox.length === 4);
    if (fig && !state.leftSel && !$("#ann-left-page").dataset.touched) {
      const [x0, y0, x1, y1] = fig.bbox;
      setDialogLeftRect(fig.page, { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }, null, true);
      if (!state.sync) state.views.original.scrollToPage(fig.page, { silent: true });
    }
  } catch (err) {
    console.error("locate failed", err);
    if (state.locateToken === token) { state.locate = { hits: [] }; renderLocate(); }
  }
}

async function locateOriginalSide(page, rect) {
  const token = {};
  state.locateOrigToken = token;
  try {
    const res = await api(`/api/book/${state.book.id}/locate`, jsonBody({ side: "original", page, rect }));
    if (state.locateOrigToken !== token) return;
    state.locateOrig = res;
    renderLocate();
    updatePromptPreview();
  } catch (err) {
    console.error("locate (original) failed", err);
  }
}

function openAnnotationDialog(page, rect, rectEl, existing = null, leftFirst = null) {
  const dlg = $("#ann-dialog");
  closeDialog();
  const L = state.views.original;
  // typeset side
  if (page) {
    if (!rectEl) rectEl = state.views.typeset.drawRect(page, rect, "sel-rect right");
    state.selection = { page, rect, rectEl };
  }
  state.editingId = existing?.id ?? null;
  state.dialogPage = page;
  state.dialogRect = rect;
  state.locate = null;
  state.locateOrig = null;
  // original side: the saved one, the one just drawn, or none (page inferred from the TOC)
  delete $("#ann-left-page").dataset.touched;
  const leftRect = existing?.leftRect, leftPage = existing ? existing.leftPage : leftFirst?.page ?? leftPageForRight(page.num, rect.y);
  $("#ann-left-page").max = String(L.pages.length || 9999);
  $("#ann-left-page").value = String(leftPage);
  state.leftSel = null;
  if (leftFirst) setDialogLeftRect(leftFirst.page, leftFirst.rect, leftFirst.rectEl, false);
  else if (leftRect && L.pages[leftPage - 1]) setDialogLeftRect(leftPage, leftRect, null, false);
  $("#ann-kind").value = existing?.kind ?? "";
  $("#ann-text").value = existing?.text ?? "";
  $("#ann-note").value = existing?.note ?? "";
  $("#ann-error").hidden = true;
  $("#ann-delete").hidden = !existing;
  if (!dlg.open) dlg.show();
  if (page) positionDialog(selectionRect(page, rect));
  else if (state.leftSel) positionDialog(selectionRect(L.pages[leftPage - 1], state.leftSel.rect));
  renderDialogMeta();
  updatePromptPreview();
  $("#ann-note").focus();
  if (page) extractAndLocate(page, rect);
  if (state.leftSel) locateOriginalSide(state.leftSel.page, state.leftSel.rect);
}

function closeDialog() {
  const dlg = $("#ann-dialog");
  if (dlg?.open) dlg.close();
  if (state.selection?.rectEl) state.selection.rectEl.remove();
  if (state.leftSel?.rectEl) state.leftSel.rectEl.remove();
  state.selection = null;
  state.leftSel = null;
  state.locate = null;
  state.locateOrig = null;
  state.editingId = null;
  state.dialogPage = null;
}

function dialogAnnotation() {
  const existing = state.annotations.find((a) => a.id === state.editingId);
  const rect = state.dialogRect || { x: 0, y: 0, w: 0, h: 0 };
  const pageInput = clamp(parseInt($("#ann-left-page").value, 10) || 1, 1, state.views.original.pages.length || 1);
  const leftSel = state.leftSel && state.leftSel.page === pageInput ? state.leftSel : null;
  const hits = state.locate?.hits || [];
  const primary = hits.find((h) => h.primary) || hits[0];
  const figures = [];
  for (const h of hits) for (const f of h.figures || []) if (!figures.some((x) => x.name === f.name)) figures.push(f);
  for (const f of state.locateOrig?.figures || []) if (f.refs?.length && !figures.some((x) => x.name === f.name)) {
    const ref = f.refs[0];
    figures.push({ ...f, ref_file: ref.file, ref_line: ref.line, call: ref.call });
  }
  return {
    id: existing?.id ?? newId(),
    rightPage: state.dialogPage?.num ?? existing?.rightPage ?? 1,
    leftPage: pageInput,
    rect: { x: r4(rect.x), y: r4(rect.y), w: r4(rect.w), h: r4(rect.h) },
    leftRect: leftSel ? { x: r4(leftSel.rect.x), y: r4(leftSel.rect.y), w: r4(leftSel.rect.w), h: r4(leftSel.rect.h) } : null,
    text: $("#ann-text").value.trim(),
    note: $("#ann-note").value.trim(),
    kind: $("#ann-kind").value,
    tex: primary ? { file: primary.file, line: primary.line, line_end: primary.line_end, snippet: primary.snippet,
                     figures: figures.map((f) => ({ name: f.name, tikz: f.tikz || "", tikz_lines: f.tikz_lines || 0, png: f.png || "",
                       page: f.page || null, bbox: f.bbox || null, ref_file: f.ref_file || "", ref_line: f.ref_line || 0, call: f.call || "" })) }
                : (existing?.tex ?? null),
    image: existing?.image ?? "",
    imageLeft: existing?.imageLeft ?? "",
    createdAt: existing?.createdAt ?? "",
    updatedAt: "",
  };
}

function updatePromptPreview() {
  if (!state.dialogPage && !state.leftSel) return;
  const ann = dialogAnnotation();
  if (!ann.note) { $("#ann-prompt-preview").textContent = "（填写批注内容后生成）"; return; }
  const saved = state.annotations.some((a) => a.id === ann.id);
  const backup = state.annotations;
  const view = saved ? state.annotations.map((a) => (a.id === ann.id ? ann : a)) : [...state.annotations, ann];
  view.sort((x, y) => (x.rightPage - y.rightPage) || x.createdAt.localeCompare(y.createdAt));
  state.annotations = view;
  $("#ann-prompt-preview").textContent = buildPrompt(ann);
  state.annotations = backup;
}

function showAnnError(message) {
  const el = $("#ann-error");
  el.textContent = message;
  el.hidden = false;
}

async function exportCrop(view, page, rect, name) {
  const dataUrl = await view.cropToDataUrl(page, rect);
  const out = await api(`/api/book/${state.book.id}/export`, jsonBody({ name, dataUrl }));
  return out.path;
}

async function saveAnnotation({ copyAfter = false } = {}) {
  const ann = dialogAnnotation();
  if (!state.dialogPage) { showAnnError("请先在右栏（重排版）框选对应区域。"); return; }
  if (!ann.note) { showAnnError("请填写批注内容。"); $("#ann-note").focus(); return; }
  const existing = state.annotations.find((a) => a.id === ann.id);
  const buttons = document.querySelectorAll("#ann-dialog button");
  buttons.forEach((b) => { b.disabled = true; });
  try {
    const stem = `p${String(ann.rightPage).padStart(3, "0")}-${ann.id}`;
    if (!existing?.image) ann.image = await exportCrop(state.views.typeset, state.dialogPage, ann.rect, `${stem}.png`);
    else ann.image = existing.image;
    const leftChanged = !existing || JSON.stringify(existing.leftRect) !== JSON.stringify(ann.leftRect) || existing.leftPage !== ann.leftPage;
    if (state.leftSel && (leftChanged || !existing.imageLeft)) {
      ann.imageLeft = await exportCrop(state.views.original, state.views.original.pages[state.leftSel.page - 1], state.leftSel.rect, `${stem}-original.png`);
    } else ann.imageLeft = existing?.imageLeft ?? "";
    state.annotations = await api(`/api/book/${state.book.id}/annotations`, jsonBody(ann));
    sortAnnotations();
    const prompt = buildPrompt(ann);
    closeDialog();
    renderAnnotations();
    toast(copyAfter ? "已保存，Prompt 已复制" : "已保存");
    if (copyAfter) await copyText(prompt);
  } catch (err) {
    console.error(err);
    showAnnError(`保存失败：${err.message || err}`);
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

/* ------------------------------------------------------------------ views */

function updateIndicator(view) {
  if (!view?.pages.length) return;
  const page = view.pageAtReferenceLine();
  const ind = $(`#ind-${view.side}`);
  if (ind) ind.textContent = `第 ${page} / ${view.pages.length} 页`;
  const jump = $(`#jump-${view.side}`);
  if (jump && document.activeElement !== jump) jump.value = String(page);
  if (view.side === "original") followSourcePart();
  else updateTocActive();
}

async function showList() {
  document.title = "书目 · 对比审阅";
  $("#book-nav").hidden = true;
  $("#tools").hidden = true;
  $("#back-link").hidden = true;
  const view = $("#view");
  view.innerHTML = `
    <section class="list">
      <div class="list-head">
        <h2>书目 <span class="muted" id="book-total"></span></h2>
        <input id="book-filter" type="search" placeholder="筛选书名 / 作者 / 编号" aria-label="筛选书目">
      </div>
      <div class="grid" id="book-grid"></div>
    </section>`;
  if (!state.books.length) {
    try {
      state.books = await api("/api/books");
    } catch (err) {
      view.innerHTML = `<p class="error">加载书目失败：${esc(err.message)}</p>`;
      return;
    }
  }
  $("#book-total").textContent = `${state.books.length} 本`;
  const input = $("#book-filter");
  const render = () => renderGrid(input.value.trim());
  input.addEventListener("input", render);
  render();
  input.focus();
}

function renderGrid(query) {
  const q = query.toLowerCase();
  const items = state.books.filter((b) => !q || [b.id, b.title, b.author].some((s) => String(s).toLowerCase().includes(q)));
  $("#book-grid").innerHTML = items.map((b) => `
    <a class="card ${b.original && b.typeset ? "" : "incomplete"}" href="#/book/${b.id}">
      <div class="card-top"><span>${b.id}</span><span>${b.pages ?? "?"} 页</span></div>
      <div class="card-title">${esc(b.title)}</div>
      <div class="card-author">${esc(b.author)}</div>
      <div class="card-chips">
        <span class="chip ${b.original ? "ok" : "missing"}">${b.original ? "原书" : "缺原书"}</span>
        <span class="chip ${b.typeset ? "ok" : "missing"}">${b.typeset ? "重排版" : `未构建 · make ${b.id}`}</span>
        ${b.original && b.typeset ? `<span class="chip ${b.toc ? "ok" : "missing"}">${b.toc ? "目录已 OCR" : "目录未 OCR"}</span>` : ""}
        ${b.annotations ? `<span class="chip note">批注 ${b.annotations}</span>` : ""}
      </div>
    </a>`).join("") || `<p class="muted empty">没有匹配的书目。</p>`;
}

function formatTime(seconds) {
  if (!seconds) return "";
  const d = new Date(seconds * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function renderCompareShell() {
  const b = state.book;
  document.title = `${b.id} ${b.title} · 对比审阅`;
  $("#book-nav").hidden = false;
  $("#tools").hidden = false;
  $("#back-link").hidden = false;
  $("#book-id").textContent = b.id;
  $("#book-title").textContent = b.title;
  $("#book-author").textContent = b.author;

  const pane = (side, label, extra) => `
    <section class="pane pane-${side}">
      <div class="pane-head">
        <span class="pane-label">${label}</span>
        ${extra}
        <span class="page-ind" id="ind-${side}"></span>
        <label class="jump">跳至 <input type="number" min="1" step="1" id="jump-${side}" aria-label="${label}页码"> 页</label>
      </div>
      <div class="scroller" id="scroll-${side}" tabindex="-1">
        <div class="pages" id="pages-${side}"></div>
      </div>
    </section>`;
  $("#view").innerHTML = `
    <div class="compare-wrap">
      <div class="toolbar">
        <div class="toolbar-group">
          <span class="toolbar-label">源码</span>
          <select id="source-part" class="select" title="当前原书页码对应的 LaTeX 源文件（按 source_map.json）"></select>
          <select id="editor-select" class="select" title="用来打开源码的应用"></select>
          <button type="button" class="btn" id="open-source" title="在所选应用中打开该源文件">打开</button>
          <button type="button" class="btn" id="reveal-source" title="在 Finder 中显示该源文件">Finder</button>
          <button type="button" class="btn" id="copy-source-path" title="复制源文件的绝对路径">复制路径</button>
        </div>
        <div class="toolbar-group">
          <span class="build-status" id="build-status" hidden></span>
          <button type="button" class="btn" id="reload-typeset" title="重新加载 output/${b.id}.pdf（外部重新构建后使用）">重载 PDF</button>
          <button type="button" class="btn" id="rebuild" title="运行 make ${b.id} 重新构建重排版，完成后自动重新加载">重新构建</button>
          <button type="button" class="btn" id="show-log" hidden>查看日志</button>
        </div>
      </div>
      <div class="compare">
        ${pane("original", "原书扫描", `<span class="pane-sub">${esc(b.original.path)}</span>`)}
        ${pane("typeset", "重排版", `<span class="pane-sub" id="sub-typeset"></span><span class="chip stale" id="stale-chip" hidden title="tex/tikz/figures/styles 中有比 PDF 更新的文件">源码已更新</span>
          <label class="check" title="拖动鼠标圈选右栏页面即可新建批注"><input type="checkbox" id="select-mode" checked> 圈选批注</label>`)}
      </div>
    </div>`;

  state.views.original = new DocView("original", $("#scroll-original"), $("#pages-original"));
  state.views.typeset = new DocView("typeset", $("#scroll-typeset"), $("#pages-typeset"));
  for (const view of Object.values(state.views)) view.bindSelection();

  for (const side of SIDES) {
    const scroller = $(`#scroll-${side}`);
    scroller.addEventListener("mousedown", () => scroller.focus());
    $(`#jump-${side}`).addEventListener("change", (e) => {
      const view = state.views[side];
      const n = parseInt(e.target.value, 10);
      if (view && n >= 1 && n <= view.pages.length) {
        view.scrollToPage(n);
        view.scheduleFrame();
      }
    });
  }
  $("#select-mode").addEventListener("change", (e) => { state.selectMode = e.target.checked; });
  $("#open-source").addEventListener("click", () => openSource($("#editor-select").value));
  $("#reveal-source").addEventListener("click", () => openSource("finder"));
  $("#copy-source-path").addEventListener("click", () => {
    const part = selectedPart();
    if (part) copyText(part.absPath);
  });
  $("#editor-select").addEventListener("change", (e) => localStorage.setItem("review.editor", e.target.value));
  $("#reload-typeset").addEventListener("click", () => reloadView("typeset"));
  $("#rebuild").addEventListener("click", rebuild);
  $("#show-log").addEventListener("click", showLogDialog);
  renderCompareMeta();
}

function renderCompareMeta() {
  const t = state.book.typeset;
  const built = formatTime(t.mtime);
  $("#sub-typeset").textContent = `${t.path}${built ? ` · 构建于 ${built}` : ""}`;
  $("#stale-chip").hidden = !t.stale;
  $("#rebuild").classList.toggle("accent", !!t.stale);
}

/* ------------------------------------------------------------------ source files */

function currentPartName(leftPage) {
  const sources = state.book?.sources || [];
  return sources.find((p) => p.start && leftPage >= p.start && leftPage <= p.end)?.name
    ?? sources[0]?.name
    ?? null;
}

function renderSourceSelect(selected) {
  const sel = $("#source-part");
  const sources = state.book?.sources || [];
  sel.innerHTML = sources.map((p) => `<option value="${esc(p.name)}">${esc(p.name)}${p.start ? `（原书 p.${p.start}–${p.end}）` : ""}</option>`).join("");
  sel.value = selected
    ?? currentPartName(state.views.original?.pageAtReferenceLine() ?? 1)
    ?? sources[0]?.name
    ?? "";
}

function followSourcePart() {
  const sel = $("#source-part");
  const view = state.views.original;
  if (!sel || !view?.pages.length) return;
  const name = currentPartName(view.pageAtReferenceLine());
  if (name && sel.value !== name) sel.value = name;
}

async function initEditors() {
  const editors = await api("/api/editors");
  const sel = $("#editor-select");
  sel.innerHTML = editors.map((e) => `<option value="${esc(e.id)}">${esc(e.name)}</option>`).join("");
  const saved = localStorage.getItem("review.editor");
  sel.value = editors.some((e) => e.id === saved)
    ? saved
    : (editors.find((e) => e.id === "Visual Studio Code")?.id ?? "default");
}

function selectedPart() {
  const name = $("#source-part")?.value;
  return state.book?.sources?.find((p) => p.name === name) ?? null;
}

async function openSourceFile(path, app = $("#editor-select").value) {
  try {
    await api("/api/open", jsonBody({ path, app }));
    const label = app === "finder" ? "Finder" : $("#editor-select").selectedOptions[0]?.textContent ?? "应用";
    toast(`已在 ${label} 中打开 ${path.split("/").pop()}`);
  } catch (err) {
    toast(`打开失败：${err.message}`);
  }
}

async function openSource(app) {
  const part = selectedPart();
  if (!part) return;
  try {
    await api("/api/open", jsonBody({ path: part.path, app }));
    const label = app === "finder" ? "Finder" : $("#editor-select").selectedOptions[0]?.textContent ?? "应用";
    toast(`已在 ${label} 中打开 ${part.name}`);
  } catch (err) {
    toast(`打开失败：${err.message}`);
  }
}

/* ------------------------------------------------------------------ reload + build */

async function reloadView(side) {
  const view = state.views[side];
  if (!view || !state.book) return;
  const keep = view.pages.length ? view.pageAtReferenceLine() : 1;
  const id = state.book.id;
  try {
    const book = await api(`/api/book/${id}`);
    if (state.book?.id !== id) return;
    state.book = book;
    state.annotations = book.annotations || [];
    state.toc = book.toc || null;
    sortAnnotations();
    renderCompareMeta();
  } catch (err) {
    toast(`刷新书籍信息失败：${err.message}`);
  }
  await view.reload();
  if (state.book?.id !== id) return;
  if (view.pages.length) view.scrollToPage(Math.min(keep, view.pages.length), { silent: side === "original" });
  invalidateAnchors();
  if (side === "typeset") await resolveTocDestinations();
  renderAnnotations();
  renderSourceSelect();
  renderToc();
  syncFrom("typeset");
  toast(side === "typeset" ? "重排版 PDF 已重新加载" : "原书 PDF 已重新加载");
}

async function rebuild() {
  const btn = $("#rebuild");
  btn.disabled = true;
  try {
    await api(`/api/book/${state.book.id}/build`, jsonBody({}));
    toast(`已开始构建：make ${state.book.id}`);
    pollBuild();
  } catch (err) {
    toast(`无法启动构建：${err.message}`);
    btn.disabled = false;
  }
}

function pollBuild() {
  clearInterval(state.buildTimer);
  const tick = async () => {
    const id = state.book?.id;
    if (!id) { clearInterval(state.buildTimer); return; }
    let st;
    try {
      st = await api(`/api/book/${id}/build`);
    } catch {
      return;
    }
    if (state.book?.id !== id) { clearInterval(state.buildTimer); return; }
    renderBuildStatus(st);
    if (st.status === "running") return;
    clearInterval(state.buildTimer);
    state.buildTimer = 0;
    $("#rebuild").disabled = false;
    if (st.status === "done") {
      await reloadView("typeset");
    } else if (st.status === "failed") {
      toast("构建失败，请查看日志");
      showLogDialog();
    }
  };
  tick();
  state.buildTimer = setInterval(tick, 1000);
}

function renderBuildStatus(st) {
  const el = $("#build-status");
  const logBtn = $("#show-log");
  if (!el) return;
  if (st.status === "idle") {
    el.hidden = true;
    logBtn.hidden = true;
    return;
  }
  el.hidden = false;
  logBtn.hidden = false;
  if (st.status === "running") {
    el.className = "build-status running";
    el.innerHTML = `<span class="spinner" aria-hidden="true"></span>构建中 ${Math.floor(st.elapsed)}s`;
  } else {
    const time = formatTime(st.finished ?? st.started);
    el.className = `build-status ${st.status}`;
    el.textContent = st.status === "done"
      ? `上次构建 ${time} 成功（${st.elapsed}s）`
      : `上次构建 ${time} 失败（${st.elapsed}s）`;
  }
}

async function checkBuildStatus() {
  try {
    const st = await api(`/api/book/${state.book.id}/build`);
    if (st.status === "running") {
      $("#rebuild").disabled = true;
      pollBuild();
    } else {
      renderBuildStatus(st);
    }
  } catch { /* ignore */ }
}

async function showLogDialog() {
  const dlg = $("#log-dialog");
  $("#log-path").textContent = `review/build/${state.book.id}.log`;
  try {
    const res = await fetch(`/api/book/${state.book.id}/build/log`, { cache: "no-store" });
    $("#log-text").textContent = res.ok ? await res.text() : "（暂无日志）";
  } catch (err) {
    $("#log-text").textContent = `（读取日志失败：${err.message}）`;
  }
  if (!dlg.open) dlg.showModal();
  $("#log-text").scrollTop = $("#log-text").scrollHeight;
}

async function openBook(id, params) {
  let book;
  try {
    book = await api(`/api/book/${id}`);
  } catch (err) {
    $("#view").innerHTML = `<p class="error">加载书籍 ${esc(id)} 失败：${esc(err.message)}</p>`;
    return;
  }
  state.book = book;
  state.annotations = book.annotations || [];
  state.anchors = book.anchors || [];
  state.toc = book.toc || null;
  sortAnnotations();
  renderCompareShell();
  setSync(true);
  renderSourceSelect();
  initEditors().catch(() => { /* optional */ });
  updateAnnCount();
  checkBuildStatus();

  await Promise.all([state.views.original.load(), state.views.typeset.load()]);
  if (state.book !== book) return;
  await resolveTocDestinations();
  renderAnchors();
  renderToc();
  const start = parseInt(params.get("p"), 10);
  const R = state.views.typeset;
  if (R.pages.length) R.scrollToPage(start >= 1 ? Math.min(start, R.pages.length) : 1);
  syncFrom("typeset");
  renderAnnotations();
  renderAnnList();
  followSourcePart();
  updateTocActive();
}

function destroyViews() {
  clearInterval(state.buildTimer);
  for (const view of Object.values(state.views)) view?.destroy();
  state.views = {};
  state.book = null;
  state.annotations = [];
  state.anchors = [];
  state.toc = null;
  state.tocDest = {};
  state.tocActive = -1;
  invalidateAnchors();
}

/* ------------------------------------------------------------------ panel */

function openPanel(scrollTo) {
  state.panelOpen = true;
  $("#panel").hidden = false;
  renderToc();
  renderAnchors();
  renderAnnList();
  if (scrollTo) $(scrollTo)?.scrollIntoView({ block: "start" });
}

function closePanel() {
  state.panelOpen = false;
  const panel = $("#panel");
  if (panel) panel.hidden = true;
}

/* ------------------------------------------------------------------ routing */

async function route() {
  const hash = location.hash || "#/";
  const m = hash.match(/^#\/book\/(\d{2})(?:\?([^#]*))?$/);
  closeDialog();
  closePanel();
  destroyViews();
  if (m) await openBook(m[1], new URLSearchParams(m[2] || ""));
  else await showList();
}

/* ------------------------------------------------------------------ wiring */

function wire() {
  $("#zoom-in").addEventListener("click", () => zoomAll("delta", 1.2));
  $("#zoom-out").addEventListener("click", () => zoomAll("delta", 1 / 1.2));
  $("#zoom-fit").addEventListener("click", () => zoomAll("fit"));
  $("#sync-toggle").addEventListener("click", () => setSync(!state.sync));
  $("#open-panel").addEventListener("click", () => openPanel());
  $("#open-toc").addEventListener("click", () => openPanel(".toc-section"));
  $("#close-panel").addEventListener("click", closePanel);
  $("#add-anchor").addEventListener("click", addAnchor);
  $("#reset-anchors").addEventListener("click", resetAnchors);
  $("#log-close").addEventListener("click", () => $("#log-dialog").close());
  $("#log-copy").addEventListener("click", () => copyText($("#log-text").textContent));

  $("#copy-all").addEventListener("click", async () => {
    if (!state.annotations.length) { toast("还没有批注"); return; }
    await copyText(buildPromptAll());
  });
  $("#export-md").addEventListener("click", async () => {
    if (!state.annotations.length) { toast("还没有批注"); return; }
    try {
      const out = await api(`/api/book/${state.book.id}/prompt`, jsonBody({ text: buildPromptAll() + "\n" }));
      toast(`已导出：${out.path}`);
    } catch (err) {
      toast(`导出失败：${err.message}`);
    }
  });

  const form = $("#ann-form");
  form.addEventListener("submit", (e) => { e.preventDefault(); saveAnnotation(); });
  form.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      saveAnnotation();
    }
  });
  for (const sel of ["#ann-note", "#ann-text", "#ann-kind", "#ann-left-page"]) {
    $(sel).addEventListener("input", updatePromptPreview);
    $(sel).addEventListener("change", updatePromptPreview);
  }
  $("#ann-left-page").addEventListener("input", (e) => {
    e.target.dataset.touched = "1";
    const page = clamp(parseInt(e.target.value, 10) || 1, 1, state.views.original.pages.length || 1);
    if (state.leftSel && page !== state.leftSel.page) {
      const rect = state.leftSel.rect;
      setDialogLeftRect(page, rect, null, false);
    }
    renderDialogMeta();
  });
  $("#ann-cancel").addEventListener("click", closeDialog);
  $("#ann-save-copy").addEventListener("click", () => saveAnnotation({ copyAfter: true }));
  $("#ann-delete").addEventListener("click", async () => {
    const ann = state.annotations.find((a) => a.id === state.editingId);
    if (!ann) return closeDialog();
    closeDialog();
    await deleteAnnotation(ann);
  });
  $("#ann-dialog").addEventListener("close", (e) => {
    if (e.target.open) return;
    if (state.selection?.rectEl) state.selection.rectEl.remove();
    state.selection = null;
    state.editingId = null;
  });

  document.addEventListener("keydown", (e) => {
    const dlg = $("#ann-dialog");
    if (e.key === "Escape") {
      if (dlg.open) { closeDialog(); return; }
      if (state.panelOpen) { closePanel(); return; }
      if (state.selection) { closeDialog(); return; }
      return;
    }
    if (dlg.open || !state.book) return;
    if (e.target.closest("input, textarea, select")) return;
    const k = e.key.toLowerCase();
    if (k === "s") { e.preventDefault(); setSync(!state.sync); }
    else if (k === "a") { e.preventDefault(); addAnchor(); }
    else if (k === "t") { e.preventDefault(); state.panelOpen ? closePanel() : openPanel(".toc-section"); }
    else if (k === "+" || k === "=") zoomAll("delta", 1.2);
    else if (k === "-") zoomAll("delta", 1 / 1.2);
    else if (k === "0") zoomAll("fit");
  });

  window.addEventListener("hashchange", route);
}

function zoomAll(mode, factor) {
  for (const view of Object.values(state.views)) {
    if (view?.pages.length) view.applyZoom(mode, factor);
  }
  syncFrom("typeset");
}

wire();
route();
