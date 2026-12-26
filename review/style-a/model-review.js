// Model review, style A: viewer-first page shell.
// Layout: minimal top bar (no controls) · Settings panel on the left · 3D view · Results panel on the right.
// On phones the two panels become bottom sheets (one open at a time). The report lives on its own page.
// No build step. Needs an importmap for "three" and "three/addons/". See README.md.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

const I = {
  settings: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  results: '<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>',
  report: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 015 0c0 1.7-2.5 2-2.5 4M12 17h.01"/>',
  reset: '<path d="M3 12a9 9 0 109-9 9 9 0 00-6.4 2.6L3 8"/><path d="M3 3v5h5"/>',
  fit: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/><rect x="9" y="9" width="6" height="6" rx="1"/>',
  section: '<path d="M12 3v18"/><path d="M7 7l-4 5 4 5M17 7l4 5-4 5" opacity=".5"/>',
  full: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
  unfull: '<path d="M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5"/>',
  prev: '<path d="M15 6l-6 6 6 6"/>', next: '<path d="M9 6l6 6-6 6"/>',
  play: '<path d="M7 5l12 7-12 7z"/>', pause: '<path d="M8 5v14M16 5v14"/>', rotate: '<path d="M20 12a8 8 0 11-2.3-5.7"/><path d="M20 4v5h-5"/>',
};
export const icon = (n) => `<svg viewBox="0 0 24 24" aria-hidden="true">${I[n] || ""}</svg>`;
const h = (tag, attrs = {}, html) => { const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) { if (v == null || v === false) continue; if (k === "class") e.className = v; else if (k.startsWith("on")) e[k] = v; else e.setAttribute(k, v === true ? "" : v); }
  if (html != null) e.innerHTML = html; return e; };
const esc = (s) => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const NARROW = matchMedia("(max-width: 760px)");
const WIDE = matchMedia("(min-width: 1200px)");      // room for both panels next to the view
const store = { get: (k, d) => { try { return localStorage.getItem("mr." + k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem("mr." + k, v); } catch {} } };

/** Create the review page. See README.md for the config object. Returns the context `ctx`. */
export function createReview(cfg) {
  const root = h("div", { class: "mr", "data-left": "closed", "data-right": "closed" });
  const sLabel = cfg.settingsLabel || "Settings", rLabel = cfg.resultsLabel || "Results";
  root.innerHTML = `
  <header class="mr-top">
    <div class="mr-title"><h1>${esc(cfg.title || "Model review")}</h1>${cfg.meta ? `<p class="mr-meta">${esc(cfg.meta)}</p>` : ""}</div>
    <nav class="mr-actions" aria-label="Page">
      <button class="mr-ib" data-act="left" aria-pressed="false" aria-controls="mr-left" title="${sLabel} (A)">${icon("settings")}<span class="mr-ib-t">${sLabel}</span></button>
      <button class="mr-ib" data-act="right" aria-pressed="false" aria-controls="mr-right" title="${rLabel} (D)">${icon("results")}<span class="mr-ib-t">${rLabel}</span></button>
      ${cfg.reportUrl ? `<a class="mr-ib" href="${esc(cfg.reportUrl)}" title="Report and technical overview">${icon("report")}<span class="mr-ib-t">Report</span></a>` : ""}
      <button class="mr-ib" data-act="help" title="Keyboard shortcuts (?)" aria-label="Help">${icon("help")}</button>
      <button class="mr-ib" data-act="theme" aria-label="Toggle theme"></button>
    </nav>
  </header>
  <aside class="mr-panel mr-left" id="mr-left" aria-label="${sLabel}">
    <div class="mr-handle" aria-hidden="true"><span></span></div>
    <div class="mr-phead"><h2>${sLabel}</h2><button class="mr-ib" data-act="closeLeft" aria-label="Close ${sLabel}" title="Close (Esc)">${icon("close")}</button></div>
    <div class="mr-pbody"></div>
  </aside>
  <main class="mr-stage" aria-label="3D view">
    <div class="mr-canvas"></div>
    <div class="mr-progress indeterminate" hidden><div class="bar"><i></i></div><span>Loading…</span></div>
    <div class="mr-tools" role="toolbar" aria-label="View tools">
      <button class="mr-ib" data-act="reset" title="Reset view (R)" aria-label="Reset view">${icon("reset")}</button>
      <button class="mr-ib" data-act="fit" title="Fit model (F)" aria-label="Fit model">${icon("fit")}</button>
      ${cfg.section ? `<button class="mr-ib" data-act="section" title="${esc(cfg.section.label || "Section view")} (S)" aria-label="Section view" aria-pressed="false">${icon("section")}</button>` : ""}
      <button class="mr-ib" data-act="full" title="Fullscreen" aria-label="Fullscreen">${icon("full")}</button>
    </div>
    <div class="mr-tip" role="tooltip" hidden></div>
  </main>
  <aside class="mr-panel mr-right" id="mr-right" aria-label="${rLabel}">
    <div class="mr-handle" aria-hidden="true"><span></span></div>
    <div class="mr-phead"><h2>${rLabel}</h2><button class="mr-ib" data-act="closeRight" aria-label="Close ${rLabel}" title="Close (Esc)">${icon("close")}</button></div>
    <div class="mr-pbody"></div>
  </aside>`;
  (cfg.root || document.body).appendChild(root);
  const q = (s) => root.querySelector(s), stage = q(".mr-stage"), tip = q(".mr-tip");
  const P = { left: q(".mr-left"), right: q(".mr-right") };

  // ---------- three.js ----------
  // Without WebGL (disabled by the browser or a privacy setting, or no GPU) the 3D view shows a notice
  // and a stand-in renderer draws nothing, so settings, results and the report keep working.
  let renderer, noGL = false;
  try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" }); }
  catch (e) {
    noGL = true; console.warn("model-review: no WebGL, 3D view disabled:", e?.message || e);
    const el = document.createElement("div"); el.className = "mr-nogl"; el.setAttribute("role", "note");
    el.innerHTML = `<strong>3D view unavailable</strong><span>This browser did not allow WebGL for this page. Allow WebGL for this site (look for a permission icon in the address bar, or check that WebGL is not disabled in the browser settings), then reload. Settings, results and the report still work.</span>`;
    renderer = { domElement: el, setPixelRatio() {}, setSize() {}, render() {}, dispose() {}, setClearColor() {} };
  }
  const coarse = matchMedia("(pointer: coarse)").matches;
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, cfg.maxPixelRatio || (coarse ? 1.5 : 2)));
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = cfg.exposure ?? 0.95;
  renderer.localClippingEnabled = true;
  q(".mr-canvas").appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  if (!noGL) scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x50555a, 1.1));
  const sun = new THREE.DirectionalLight(0xffffff, 1.5); sun.position.set(-2, 3, 4); scene.add(sun);
  const camera = new THREE.PerspectiveCamera(cfg.fov || 30, 1, cfg.near || 0.1, cfg.far || 1e5);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.12;

  // ---------- render on demand ----------
  let raf = 0, last = performance.now(); const loops = new Set();
  const requestRender = () => { if (!raf) raf = requestAnimationFrame(frame); };
  function frame(now) {
    raf = 0; const dt = Math.min((now - last) / 1000, 0.1); last = now;
    loops.forEach(f => f(dt));
    const moved = controls.update();
    renderer.render(scene, camera);
    if (loops.size || moved) requestRender();
  }
  controls.addEventListener("change", requestRender);
  controls.addEventListener("start", () => { requestRender(); hideTip(); });
  /** Run fn(dt) every frame until the returned stop() is called. */
  const loop = (fn) => { loops.add(fn); last = performance.now(); requestRender(); return () => { loops.delete(fn); }; };

  let cover = 0;
  function resize() {
    const r = stage.getBoundingClientRect(), w = Math.max(r.width, 1), hh = Math.max(r.height, 1);
    renderer.setSize(w, hh, false); camera.aspect = w / hh; hideTip();
    // phones: keep the model centred in the part of the stage the sheet leaves free
    const c = NARROW.matches ? Math.min(cover, hh * 0.55) : 0;
    if (c > 1) { const vh = hh - c, fw = w * vh / hh; camera.setViewOffset(fw, vh, -(w - fw) / 2, 0, w, hh); } else camera.clearViewOffset();   // whole frame shrunk into the free part
    camera.updateProjectionMatrix(); cfg.onResize?.(w, hh); requestRender();
  }
  new ResizeObserver(resize).observe(stage);

  // ---------- views ----------
  const views = cfg.views || {}; let homeView = cfg.homeView || Object.keys(views)[0];
  function setView(name) {
    const v = views[name]; if (!v) return fit();
    const T = new THREE.Vector3(...(v.target || [0, 0, 0])), d = new THREE.Vector3(...v.dir).normalize();
    camera.position.copy(T).addScaledVector(d, v.dist * Math.max(1, (cfg.viewAspect || 0.75) / camera.aspect)); if (v.up) camera.up.set(...v.up);
    controls.target.copy(T); controls.update();
    root.querySelectorAll("[data-view]").forEach(b => b.setAttribute("aria-pressed", b.dataset.view === name));
    requestRender();
  }
  function fit(obj) {
    const box = new THREE.Box3().setFromObject(obj || cfg.fitObject?.() || scene); if (box.isEmpty()) return;
    const s = box.getBoundingSphere(new THREE.Sphere()), fov = camera.fov * Math.PI / 180;
    const dist = s.radius / Math.sin(Math.min(fov, fov * camera.aspect) / 2) * 1.05;
    const dir = camera.position.clone().sub(controls.target).normalize();
    controls.target.copy(s.center); camera.position.copy(s.center).addScaledVector(dir.lengthSq() ? dir : new THREE.Vector3(1, .6, 1).normalize(), dist);
    controls.update(); requestRender();
  }

  // ---------- theme ----------
  const themeBtn = q('[data-act="theme"]'), sysDark = matchMedia("(prefers-color-scheme: dark)");
  let theme = store.get("theme", "") || (sysDark.matches ? "dark" : "light");
  function setTheme(t, save) {
    theme = t; document.documentElement.dataset.theme = t; if (save) store.set("theme", t);
    themeBtn.innerHTML = icon(t === "dark" ? "sun" : "moon"); themeBtn.title = `Switch to ${t === "dark" ? "light" : "dark"} theme (T)`;
    cfg.onTheme?.(t, ctx); requestRender();
  }
  sysDark.addEventListener("change", e => { if (!store.get("theme", "")) setTheme(e.matches ? "dark" : "light"); });

  // ---------- panels (desktop columns) / sheets (phones) ----------
  const open = { left: false, right: false }, snap = { left: "half", right: "half" };
  const snapH = s => s === "full" ? Math.round(innerHeight * 0.9) : Math.round(innerHeight * 0.5);
  const exclusive = () => NARROW.matches || !WIDE.matches;       // only one panel at a time when space is short
  function layout(dragPx) {
    for (const side of ["left", "right"]) {
      root.dataset[side] = open[side] ? "open" : "closed";
      q(`[data-act="${side}"]`).setAttribute("aria-pressed", open[side]);
      P[side].style.height = NARROW.matches ? (open[side] ? (dragPx?.[side] ?? snapH(snap[side])) + "px" : "0px") : "";
    }
    let c = 0; if (NARROW.matches) for (const s of ["left", "right"]) if (open[s]) c = dragPx?.[s] ?? snapH(snap[s]);
    root.style.setProperty("--sheet-cover", Math.min(c, innerHeight * 0.55) + "px");
    if (dragPx == null || Math.abs(c - cover) > 2) { cover = c; resize(); }
  }
  function setPanel(side, on = !open[side], s) {
    open[side] = !!on; if (s) snap[side] = s;
    if (on && exclusive()) open[side === "left" ? "right" : "left"] = false;
    if (!NARROW.matches) { store.set("left", open.left ? 1 : 0); store.set("right", open.right ? 1 : 0); }
    layout(); requestRender();
  }
  const initPanels = () => {
    if (NARROW.matches) { open.left = open.right = false; }
    else if (WIDE.matches) { open.left = store.get("left", "1") === "1"; open.right = store.get("right", "1") === "1"; }
    else { open.left = false; open.right = false; }
    layout();
  };
  NARROW.addEventListener("change", initPanels); WIDE.addEventListener("change", initPanels);
  addEventListener("resize", () => NARROW.matches && layout());

  // sheet drag (phones): handle or panel header
  for (const side of ["left", "right"]) {
    let y0 = 0, h0 = 0, t0 = 0, drag = false, moved = false;
    const el = P[side];
    const down = (e) => { if (!NARROW.matches || e.button > 0 || e.target.closest("button,input,select,a")) return;
      drag = true; moved = false; y0 = e.clientY; t0 = performance.now(); h0 = el.offsetHeight; el.classList.add("dragging"); e.currentTarget.setPointerCapture(e.pointerId); };
    const move = (e) => { if (!drag) return; const d = y0 - e.clientY; if (Math.abs(d) > 4) moved = true; layout({ [side]: Math.max(0, Math.min(innerHeight * 0.9, h0 + d)) }); };
    const up = (e) => { if (!drag) return; drag = false; el.classList.remove("dragging");
      const d = y0 - e.clientY, v = d / Math.max(performance.now() - t0, 1), hNow = h0 + d;
      if (!moved) return setPanel(side, true, snap[side] === "half" ? "full" : "half");
      let best = [["closed", 0], ["half", snapH("half")], ["full", snapH("full")]].reduce((a, b) => Math.abs(b[1] - hNow) < Math.abs(a[1] - hNow) ? b : a)[0];
      if (v > 0.6) best = "full"; else if (v < -0.6) best = snap[side] === "full" && hNow > snapH("half") * 0.7 ? "half" : "closed";
      best === "closed" ? setPanel(side, false) : setPanel(side, true, best); };
    for (const t of [el.querySelector(".mr-handle"), el.querySelector(".mr-phead")]) {
      t.addEventListener("pointerdown", down); t.addEventListener("pointermove", move); t.addEventListener("pointerup", up); t.addEventListener("pointercancel", up); }
  }

  // ---------- tooltip (desktop preview) & pinned selection (results panel) ----------
  const fmtInfo = (info) => typeof info === "string" ? info : `${info.title ? `<h4>${info.title}</h4>` : ""}<dl class="mr-kv">${(info.rows || []).map(([k, v, u]) =>
    `<dt>${k}</dt><dd>${v}${u ? `<span class="u">${u}</span>` : ""}</dd>`).join("")}</dl>${info.note ? `<p class="mr-hint" style="margin-top:4px">${info.note}</p>` : ""}`;
  function hideTip() { tip.hidden = true; }
  function showTip(html, x, y) {
    tip.innerHTML = html + `<p class="mr-hint" style="margin:4px 0 0">Click to pin in ${rLabel}</p>`; tip.hidden = false;
    const r = stage.getBoundingClientRect(), tw = tip.offsetWidth, th = tip.offsetHeight;
    let lx = x - r.left + 16, ly = y - r.top + 16;
    if (lx + tw > r.width - 8) lx = x - r.left - tw - 16; if (ly + th > r.height - 56) ly = y - r.top - th - 16;
    tip.style.left = Math.max(8, lx) + "px"; tip.style.top = Math.max(8, ly) + "px";
  }
  let selected = null, hovered = null, selBox = null;
  const selEmpty = cfg.pick?.emptyText || "Click or tap a part to pin its data here.";
  function selectionBox() { if (!selBox) { selBox = h("div", { class: "mr-selection", "aria-live": "polite" }); drawSel(null); } return selBox; }
  function drawSel(info) { const b = selectionBox();
    b.classList.toggle("empty", !info);
    b.innerHTML = info ? fmtInfo(info) + `<button class="mr-ib mr-sel-x" title="Clear selection" aria-label="Clear selection">${icon("close")}</button>` : `<p class="mr-hint">${selEmpty}</p>`;
    b.querySelector(".mr-sel-x")?.addEventListener("click", () => select(null)); }
  function select(obj, info) {
    selected = obj; cfg.pick?.highlight?.(hovered || selected, selected);
    drawSel(obj && info ? info : null);
    if (obj && info) { if (!open.right) setPanel("right", true, "half"); if (NARROW.matches || !selBox.isConnected) {} selBox.scrollIntoView?.({ block: "nearest", behavior: "smooth" }); }
    requestRender();
  }
  if (cfg.pick) {
    const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(); let pend = null, downAt = null;
    const pickAt = (cx, cy) => { const r = renderer.domElement.getBoundingClientRect();
      ndc.set((cx - r.left) / r.width * 2 - 1, -(cy - r.top) / r.height * 2 + 1); ray.setFromCamera(ndc, camera);
      const hit = ray.intersectObjects(cfg.pick.targets().filter(o => o.visible), true)[0]; if (!hit) return null;
      const obj = cfg.pick.resolve ? cfg.pick.resolve(hit.object) : hit.object; return obj ? { obj, hit } : null; };
    renderer.domElement.addEventListener("pointermove", e => {
      if (e.pointerType !== "mouse" || e.buttons) { if (e.buttons) hideTip(); return; }
      if (pend) { pend = e; return; } pend = e;
      requestAnimationFrame(() => { const ev = pend; pend = null; const p = pickAt(ev.clientX, ev.clientY);
        const o = p?.obj || null; if (o !== hovered) { hovered = o; cfg.pick.highlight?.(hovered || selected, selected); requestRender(); }
        renderer.domElement.style.cursor = o ? "pointer" : "";
        if (o) showTip(fmtInfo(cfg.pick.describe(o, p.hit)), ev.clientX, ev.clientY); else hideTip(); }); });
    renderer.domElement.addEventListener("pointerleave", () => { hideTip(); if (hovered) { hovered = null; cfg.pick.highlight?.(selected, selected); requestRender(); } });
    renderer.domElement.addEventListener("pointerdown", e => { downAt = [e.clientX, e.clientY]; });
    renderer.domElement.addEventListener("pointerup", e => { if (!downAt || Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 6) return;
      const p = pickAt(e.clientX, e.clientY); if (p) { hideTip(); select(p.obj, cfg.pick.describe(p.obj, p.hit)); } else if (selected) select(null); });
  }
  /** Re-describe the pinned selection (call after the state changed). */
  const refreshSelection = () => { if (selected) drawSel(cfg.pick.describe(selected)); };

  // ---------- legend (lives in the results panel) ----------
  let legendBox = null;
  function legendEl() { return legendBox ||= h("div", { class: "mr-legend" }); }
  function setLegend(L) { const b = legendEl(); if (!L) { b.innerHTML = ""; b.hidden = true; return; } b.hidden = false;
    b.innerHTML = `<div class="mr-legend-title">${L.title}</div>
      ${L.ramp ? `<div class="mr-ramp" style="background:linear-gradient(90deg,${L.ramp.join(",")})"></div>` : ""}
      ${L.labels ? `<div class="mr-ramp-labels">${L.labels.map(t => `<span>${t}</span>`).join("")}</div>` : ""}
      ${L.items?.length ? `<div class="mr-legend-items">${L.items.map(([c, t, line]) => `<span><i class="mr-sw${line ? " line" : ""}" style="background:${c}"></i>${t}</span>`).join("")}</div>` : ""}`; }

  // ---------- lightbox ----------
  let lb = null;
  function lightbox(items, i = 0) {
    closeLightbox(); if (!Array.isArray(items)) items = [items]; items = items.map(x => typeof x === "string" ? { src: x } : x);
    lb = h("div", { class: "mr-modal mr-lightbox", role: "dialog", "aria-modal": "true", "aria-label": "Figure" });
    const draw = () => { const it = items[i]; lb.innerHTML = `<figure><img src="${it.src}" alt="${esc(it.caption || "")}"><figcaption>${it.caption || ""}</figcaption></figure>
      <button class="mr-ib mr-lb-btn mr-lb-close" aria-label="Close">${icon("close")}</button>
      ${items.length > 1 ? `<button class="mr-ib mr-lb-btn mr-lb-prev" aria-label="Previous">${icon("prev")}</button><button class="mr-ib mr-lb-btn mr-lb-next" aria-label="Next">${icon("next")}</button>` : ""}`;
      lb.querySelector(".mr-lb-close").onclick = closeLightbox;
      lb.querySelector(".mr-lb-prev")?.addEventListener("click", () => { i = (i + items.length - 1) % items.length; draw(); });
      lb.querySelector(".mr-lb-next")?.addEventListener("click", () => { i = (i + 1) % items.length; draw(); }); };
    lb.onclick = e => { if (e.target === lb || e.target.tagName === "FIGURE") closeLightbox(); };
    lb.step = d => { if (items.length > 1) { i = (i + items.length + d) % items.length; draw(); } };
    root.appendChild(lb); draw();
  }
  function closeLightbox() { if (lb) { lb.remove(); lb = null; return true; } return false; }

  // ---------- help ----------
  const shortcuts = [["Esc", "Close the topmost panel"], ["A", `Show / hide ${sLabel}`], ["D", `Show / hide ${rLabel}`], ["R", "Reset view"], ["F", "Fit model"],
    ...(cfg.section ? [["S", cfg.section.label || "Section view"]] : []), ["T", "Light / dark theme"],
    ...Object.keys(views).slice(0, 9).map((v, i) => [String(i + 1), "View: " + views[v].label]),
    ...(cfg.shortcuts || []).map(s => [s.key, s.label]), ["?", "This help"]];
  let help = null;
  function toggleHelp(on = !help) {
    if (help) { help.remove(); help = null; } if (!on) return;
    help = h("div", { class: "mr-modal", role: "dialog", "aria-modal": "true", "aria-label": "Keyboard shortcuts" });
    help.innerHTML = `<div class="mr-help-card"><h3>Keyboard and mouse <button class="mr-ib" aria-label="Close">${icon("close")}</button></h3>
      <dl>${shortcuts.map(([k, d]) => `<dt><kbd>${k}</kbd></dt><dd>${d}</dd>`).join("")}</dl>
      <p>Drag to orbit · right-drag or two fingers to pan · wheel or pinch to zoom${cfg.pick ? " · hover a part for a preview, click or tap to pin it" : ""}.</p></div>`;
    help.onclick = e => { if (e.target === help || e.target.closest("button")) toggleHelp(false); }; root.appendChild(help); help.querySelector("button").focus();
  }

  // ---------- UI helpers for panels ----------
  const opts = (options, value) => options.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(v)}"${String(v) === String(value) ? " selected" : ""}>${esc(t)}</option>`; }).join("");
  const ui = {
    h, esc, icon,
    group(title, { open = true, collapsible = true, id } = {}) {
      const key = "grp." + (id || title); const isOpen = collapsible ? store.get(key, open ? "1" : "0") === "1" : true;
      const d = h(collapsible ? "details" : "div", { class: "mr-group", open: collapsible && isOpen });
      d.innerHTML = collapsible ? `<summary>${title}</summary><div class="mr-body"></div>` : `<div class="mr-gh">${title}</div><div class="mr-body"></div>`;
      if (collapsible) d.addEventListener("toggle", () => store.set(key, d.open ? "1" : "0"));
      d.body = d.querySelector(".mr-body"); return d; },
    slider({ label, min, max, step = 1, value, format = (v) => v, unit = "", hint, onInput }) {
      const w = h("div", { class: "mr-row" }); const id = "mr-s-" + Math.random().toString(36).slice(2, 8);
      w.innerHTML = `<div class="mr-lab"><label for="${id}">${label}</label><output for="${id}"></output></div>
        <input id="${id}" class="mr-range" type="range" min="${min}" max="${max}" step="${step}" value="${value}">${hint ? `<p class="mr-hint">${hint}</p>` : ""}`;
      const inp = w.querySelector("input"), out = w.querySelector("output");
      const show = () => out.innerHTML = format(+inp.value) + (unit ? `<span class="u">${unit}</span>` : "");
      inp.addEventListener("input", () => { show(); onInput?.(+inp.value); }); show();
      w.input = inp; w.set = (v, fire) => { inp.value = v; show(); if (fire) onInput?.(+inp.value); }; return w; },
    select({ label, options, value, onChange, unit, title }) {
      const w = h("label", { class: "mr-field", title }); w.innerHTML = `<span class="mr-fl">${label}</span>`;
      const sel = h("select", { class: "mr-select" }, opts(options, value)); sel.onchange = () => onChange?.(sel.value);
      w.appendChild(sel); if (unit) w.appendChild(h("span", { class: "u" }, unit)); w.input = sel; return w; },
    segmented({ options, value, onChange, label }) { const w = h("div", { class: "mr-seg", role: "group", "aria-label": label || "" });
      const set = (v) => w.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === String(v)));
      options.forEach(o => { const [v, t, attrs] = Array.isArray(o) ? o : [o, o]; const b = h("button", { type: "button", "data-v": v, ...(attrs || {}) }, t); b.onclick = () => { set(v); onChange?.(v); }; w.appendChild(b); });
      set(value); w.set = set; return w; },
    switches(list) { const w = h("div", { class: "mr-switches" });
      list.forEach(s => { const l = h("label", { class: "mr-switch", title: s.title }); l.innerHTML = `<span>${s.label}</span><input type="checkbox" role="switch"${s.value ? " checked" : ""}>`;
        const inp = l.querySelector("input"); inp.onchange = () => s.onChange?.(inp.checked); s.el = inp; w.appendChild(l); }); return w; },
    button(label, onClick, { iconName, pressed, title } = {}) { const b = h("button", { class: "mr-btn", type: "button", title, "aria-pressed": pressed == null ? null : String(!!pressed) },
      (iconName ? icon(iconName) : "") + `<span>${label}</span>`); b.onclick = onClick;
      b.setLabel = (t, ic) => { b.innerHTML = (ic ? icon(ic) : iconName ? icon(iconName) : "") + `<span>${t}</span>`; }; return b; },
    chip(label, status, value) { return `<span class="mr-chip ${status || ""}">${label}${value != null ? ` <b>${value}</b>` : ""}</span>`; },
    kvTable(rows) { return `<table class="kv"><tbody>${rows.map(r => r.group ? `<tr class="grp"><td colspan="2">${r.group}</td></tr>` : `<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`).join("")}</tbody></table>`; },
    /** The pinned-selection card; place it in the results panel where it belongs. */
    selection: selectionBox,
    /** The colour legend; place it in the results panel. Fill with ctx.setLegend(). */
    legend: legendEl,
    reportLink(text = "Open the full report") { return cfg.reportUrl ? h("p", { class: "mr-reportlink" }, `<a href="${esc(cfg.reportUrl)}">${icon("report")}<span>${text}</span></a>`) : h("span"); },
  };

  // ---------- actions & keys ----------
  let sectionOn = !!cfg.section?.value;
  function toggleSection(on = !sectionOn) { sectionOn = on; q('[data-act="section"]')?.setAttribute("aria-pressed", on); cfg.section?.onToggle?.(on); requestRender(); }
  function toggleFull() { if (document.fullscreenElement) document.exitFullscreen(); else (document.documentElement.requestFullscreen?.() || Promise.resolve()).catch(() => {}); }
  document.addEventListener("fullscreenchange", () => { q('[data-act="full"]').innerHTML = icon(document.fullscreenElement ? "unfull" : "full"); });
  const acts = { help: () => toggleHelp(), theme: () => setTheme(theme === "dark" ? "light" : "dark", true),
    left: () => setPanel("left"), right: () => setPanel("right"), closeLeft: () => setPanel("left", false), closeRight: () => setPanel("right", false),
    reset: () => setView(homeView), fit: () => fit(), section: () => toggleSection(), full: toggleFull };
  root.addEventListener("click", e => { const b = e.target.closest("[data-act]"); if (b && acts[b.dataset.act]) acts[b.dataset.act](); });
  addEventListener("keydown", e => {
    if (e.key === "Escape") { if (closeLightbox() || (help && (toggleHelp(false), true))) return;
      if (NARROW.matches && (open.left || open.right)) { setPanel("left", false); setPanel("right", false); return; }
      if (open.right) return setPanel("right", false); if (open.left) return setPanel("left", false); if (selected) select(null); return; }
    if (lb) { if (e.key === "ArrowRight") lb.step(1); if (e.key === "ArrowLeft") lb.step(-1); return; }
    if (e.ctrlKey || e.metaKey || e.altKey || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName) && e.target.type !== "range" && e.target.type !== "checkbox") return;
    const custom = (cfg.shortcuts || []).find(s => s.key.toLowerCase() === e.key.toLowerCase() || (s.keys || []).includes(e.key));
    if (custom) { if (e.target.type === "range" && /Arrow/.test(e.key)) return; e.preventDefault(); custom.run(e); return; }
    if (e.target.type === "range") return;
    const k = e.key.toLowerCase(), vn = Object.keys(views);
    if (k === "?") toggleHelp(); else if (k === "a") acts.left(); else if (k === "d") acts.right(); else if (k === "r") acts.reset(); else if (k === "f") acts.fit();
    else if (k === "t") acts.theme(); else if (k === "s" && cfg.section) toggleSection(); else if (/^[1-9]$/.test(k) && vn[+k - 1]) setView(vn[+k - 1]);
  });

  // ---------- progress ----------
  const prog = q(".mr-progress");
  function progress(f, text) {
    if (f === null) { prog.hidden = true; return; } prog.hidden = false; prog.classList.remove("error");
    prog.classList.toggle("indeterminate", !(f >= 0)); prog.querySelector("i").style.width = f >= 0 ? Math.round(f * 100) + "%" : "";
    prog.querySelector("span").textContent = text || (f >= 0 ? `Loading model… ${Math.round(f * 100)} %` : "Loading…");
  }
  const fail = (msg) => { prog.hidden = false; prog.classList.add("error"); prog.classList.remove("indeterminate"); prog.querySelector("span").textContent = msg; };
  function loadGLTF(url) { progress(0); return new Promise((ok, no) => new GLTFLoader().load(url, g => ok(g),
    x => progress(x.total ? x.loaded / x.total : -1, x.total ? undefined : `Loading model… ${(x.loaded / 1e3).toFixed(0)} kB`), e => { fail("Could not load the model: " + (e.message || url)); no(e); })); }

  const ctx = { THREE, scene, camera, controls, renderer, noGL, root, stage, ui, requestRender, loop, setView, fit, setTheme: (t) => setTheme(t, true),
    get theme() { return theme; }, openPanel: (side, on = true) => setPanel(side, on), get panels() { return { ...open }; },
    settingsEl: P.left.querySelector(".mr-pbody"), resultsEl: P.right.querySelector(".mr-pbody"),
    setLegend, lightbox, select, refreshSelection, get selected() { return selected; }, progress, fail, loadGLTF, toggleSection,
    get section() { return sectionOn; }, setHomeView: (v) => { homeView = v; } };

  setTheme(theme);
  cfg.settings?.(ctx.settingsEl, ctx);
  cfg.results?.(ctx.resultsEl, ctx);
  if (cfg.pick && !selBox?.isConnected) ctx.resultsEl.prepend(selectionBox());
  if (!legendBox?.isConnected) ctx.resultsEl.appendChild(legendEl());
  if (cfg.reportUrl && !ctx.resultsEl.querySelector(".mr-reportlink")) ctx.resultsEl.appendChild(ui.reportLink());
  initPanels();
  resize();
  if (homeView) setView(homeView); else camera.position.set(3, 2, 4);
  return ctx;
}
