"""Éditeur visuel d'attestations : GrapesJS (BSD-3-Clause) dans un composant Streamlit v2.

Bloc de blocs dédiés aux attestations (pas de formulaires, cartes, vidéos ni
scripts), sélecteur de champs dynamiques, formats A4 portrait/paysage ou
personnalisé, positionnement libre avec magnétisme sur grille, calques,
verrouillage, annuler/rétablir, zoom, règles en millimètres, mode source,
aperçu avec données d'exemple dans un iframe isolé, brouillon automatique.

Les bundles sont servis localement depuis ``/app/static/vendor/grapesjs``.
"""
from __future__ import annotations

from typing import Any

import streamlit as st

_HTML = """
<div class="attx">
  <div class="attx-top">
    <div class="attx-group">
      <button type="button" data-cmd="undo" title="Annuler (Ctrl+Z)">↶</button>
      <button type="button" data-cmd="redo" title="Rétablir (Ctrl+Maj+Z)">↷</button>
    </div>
    <div class="attx-group">
      <label class="attx-l">Format
        <select data-role="size"><option value="A4">A4</option><option value="A5">A5</option><option value="Letter">Letter</option><option value="custom">Personnalisé</option></select>
      </label>
      <select data-role="orientation" aria-label="Orientation"><option value="portrait">Portrait</option><option value="landscape">Paysage</option></select>
      <span data-role="custom" hidden><input type="number" data-role="w" min="50" max="1000" step="1" aria-label="Largeur (mm)"> × <input type="number" data-role="h" min="50" max="1000" step="1" aria-label="Hauteur (mm)"> mm</span>
    </div>
    <div class="attx-group">
      <button type="button" data-cmd="zoom-out" title="Zoom arrière">−</button><span data-role="zoom">100 %</span><button type="button" data-cmd="zoom-in" title="Zoom avant">+</button>
      <button type="button" data-cmd="grid" class="toggle" title="Grille et magnétisme 5 mm">▦ Grille</button>
      <button type="button" data-cmd="rulers" class="toggle on" title="Règles">📏</button>
    </div>
    <div class="attx-group">
      <button type="button" data-cmd="lock" title="Verrouiller / déverrouiller l'élément sélectionné">🔒</button>
      <button type="button" data-cmd="duplicate" title="Dupliquer (Ctrl+D)">⧉</button>
      <button type="button" data-cmd="delete" title="Supprimer (Suppr)">🗑</button>
    </div>
    <div class="attx-group right">
      <button type="button" data-cmd="sample" title="Aperçu avec des données d'exemple">👁 Aperçu</button>
      <button type="button" data-cmd="source" title="Code source HTML/CSS">&lt;/&gt; Source</button>
      <span class="attx-dirty" data-role="dirty" hidden>● Modifications non enregistrées</span>
      <button type="button" data-cmd="save-as" class="secondary">Enregistrer sous…</button>
      <button type="button" data-cmd="save" class="primary">Enregistrer</button>
    </div>
  </div>
  <div class="attx-body">
    <aside class="attx-left">
      <div class="attx-tabs"><button type="button" data-tab="blocks" class="on">Blocs</button><button type="button" data-tab="fields">Champs</button><button type="button" data-tab="layers">Calques</button></div>
      <div class="attx-pane" data-pane="blocks"></div>
      <div class="attx-pane" data-pane="fields" hidden><p class="attx-help">Cliquez pour insérer dans le texte sélectionné, ou glissez dans la page.</p><input type="search" data-role="field-search" placeholder="Filtrer les champs…"><div data-role="fields"></div></div>
      <div class="attx-pane" data-pane="layers" hidden></div>
    </aside>
    <main class="attx-center">
      <div class="attx-ruler-x" data-role="ruler-x"></div><div class="attx-ruler-y" data-role="ruler-y"></div>
      <div class="attx-canvas" data-role="canvas"></div>
    </main>
    <aside class="attx-right"><div class="attx-traits"></div><div class="attx-styles"></div></aside>
  </div>
  <dialog class="attx-dialog" data-role="source-dialog">
    <h3>Code source</h3>
    <p class="attx-help">Les scripts, gestionnaires d'événements, iframes, formulaires et ressources distantes sont retirés à l'enregistrement.</p>
    <label>HTML<textarea data-role="src-html" spellcheck="false"></textarea></label>
    <label>CSS<textarea data-role="src-css" spellcheck="false"></textarea></label>
    <p class="attx-warn" data-role="src-warn" hidden></p>
    <div class="attx-actions"><button type="button" data-cmd="src-cancel" class="secondary">Annuler</button><button type="button" data-cmd="src-apply" class="primary">Appliquer</button></div>
  </dialog>
  <dialog class="attx-dialog wide" data-role="sample-dialog">
    <h3>Aperçu avec données d'exemple</h3>
    <iframe sandbox="" data-role="sample-frame" title="Aperçu isolé"></iframe>
    <div class="attx-actions"><button type="button" data-cmd="sample-close" class="primary">Fermer</button></div>
  </dialog>
  <dialog class="attx-dialog" data-role="saveas-dialog">
    <h3>Enregistrer comme nouveau modèle</h3>
    <label>Nom du nouveau modèle<input type="text" data-role="saveas-name" maxlength="150"></label>
    <div class="attx-actions"><button type="button" data-cmd="saveas-cancel" class="secondary">Annuler</button><button type="button" data-cmd="saveas-ok" class="primary">Créer</button></div>
  </dialog>
</div>
"""

_CSS = """
.attx { --p:#1769aa; --n:#183b56; --b:#d6e2ec; --bg:#f7fafc; --bg2:#edf3f8; font-family:"Source Sans 3",system-ui,sans-serif; color:var(--n);
  border:1px solid var(--b); border-radius:.6rem; overflow:hidden; background:#fff; height:780px; display:flex; flex-direction:column; }
.attx button { font:inherit; font-size:.85rem; color:var(--n); background:#fff; border:1px solid var(--b); border-radius:.4rem; padding:.3rem .55rem; cursor:pointer; line-height:1.2; }
.attx button:hover { border-color:var(--p); color:var(--p); } .attx button:focus-visible, .attx select:focus-visible, .attx input:focus-visible { outline:2px solid var(--p); outline-offset:1px; }
.attx button.primary { background:var(--p); color:#fff; border-color:var(--p); font-weight:700; } .attx button.primary:hover { background:#125688; color:#fff; }
.attx button.toggle.on { background:var(--bg2); border-color:var(--p); color:var(--p); }
.attx select, .attx input { font:inherit; font-size:.85rem; border:1px solid var(--b); border-radius:.4rem; padding:.25rem .35rem; color:var(--n); background:#fff; }
.attx input[type=number] { width:4.2rem; }
.attx-top { display:flex; flex-wrap:wrap; gap:.4rem .9rem; align-items:center; padding:.5rem .7rem; background:var(--bg2); border-bottom:1px solid var(--b); }
.attx-group { display:flex; gap:.3rem; align-items:center; } .attx-group.right { margin-left:auto; } .attx-l { display:flex; gap:.3rem; align-items:center; font-size:.8rem; }
.attx-dirty { color:#b45309; font-size:.8rem; font-weight:600; }
.attx-body { flex:1; display:grid; grid-template-columns:230px 1fr 270px; min-height:0; }
.attx-left, .attx-right { overflow:auto; background:#fff; } .attx-left { border-right:1px solid var(--b); } .attx-right { border-left:1px solid var(--b); }
.attx-tabs { display:flex; position:sticky; top:0; background:#fff; z-index:2; border-bottom:1px solid var(--b); }
.attx-tabs button { flex:1; border:0; border-radius:0; border-bottom:2px solid transparent; padding:.55rem 0; }
.attx-tabs button.on { border-bottom-color:var(--p); color:var(--p); font-weight:700; }
.attx-pane { padding:.5rem; } .attx-help { font-size:.78rem; color:#58718a; margin:.2rem 0 .5rem; }
.attx-pane input[type=search] { width:100%; box-sizing:border-box; margin-bottom:.4rem; }
.attx-field { display:block; width:100%; text-align:left; margin:0 0 .3rem; font-family:"DejaVu Sans Mono",monospace; font-size:.78rem !important; }
.attx-center { position:relative; background:#dfe7ee; min-width:0; overflow:hidden; }
.attx-canvas { position:absolute; inset:18px 0 0 18px; }
.attx-ruler-x { position:absolute; left:18px; right:0; top:0; height:18px; background:#fff; border-bottom:1px solid var(--b); overflow:hidden; z-index:3; font-size:9px; color:#58718a; }
.attx-ruler-y { position:absolute; left:0; top:18px; bottom:0; width:18px; background:#fff; border-right:1px solid var(--b); overflow:hidden; z-index:3; font-size:9px; color:#58718a; }
.attx-ruler-x i, .attx-ruler-y i { position:absolute; background:#9fb3c6; font-style:normal; }
.attx-ruler-x i { bottom:0; width:1px; } .attx-ruler-y i { right:0; height:1px; }
.attx-ruler-x b, .attx-ruler-y b { position:absolute; font-weight:400; } .attx-ruler-y b { transform:rotate(-90deg); transform-origin:left top; }
.attx .gjs-cv-canvas { width:100%; height:100%; top:0; background:transparent; }
.attx .gjs-one-bg { background:#fff; } .attx .gjs-two-color { color:var(--n); } .attx .gjs-three-bg { background:var(--p); color:#fff; } .attx .gjs-four-color, .attx .gjs-four-color-h:hover { color:var(--p); }
.attx .gjs-block { width:44%; min-height:62px; padding:.4rem .2rem; margin:3%; border-radius:.45rem; border:1px solid var(--b); box-shadow:none; color:var(--n); font-size:.75rem; }
.attx .gjs-block:hover { border-color:var(--p); color:var(--p); } .attx .gjs-block svg { width:26px; height:26px; }
.attx .gjs-blocks-c { justify-content:flex-start; } .attx .gjs-category-title, .attx .gjs-layer-title, .attx .gjs-sm-sector-title { background:var(--bg); color:var(--n); font-weight:600; border-bottom:1px solid var(--b); }
.attx .gjs-sm-sector, .attx .gjs-trt-traits { font-size:.8rem; } .attx .gjs-field { background:var(--bg); border:1px solid var(--b); color:var(--n); }
.attx-dialog { border:1px solid var(--b); border-radius:.7rem; padding:1rem 1.2rem; width:min(760px,92vw); color:var(--n); box-shadow:0 20px 50px rgba(24,59,86,.25); }
.attx-dialog.wide { width:min(1100px,95vw); }
.attx-dialog::backdrop { background:rgba(24,59,86,.35); }
.attx-dialog h3 { margin:0 0 .4rem; } .attx-dialog label { display:grid; gap:.25rem; font-weight:600; font-size:.85rem; margin:.5rem 0; }
.attx-dialog textarea { min-height:180px; font-family:"DejaVu Sans Mono",monospace; font-size:.78rem; border:1px solid var(--b); border-radius:.4rem; padding:.5rem; }
.attx-dialog iframe { width:100%; height:70vh; border:1px solid var(--b); border-radius:.4rem; background:#dfe7ee; }
.attx-actions { display:flex; justify-content:flex-end; gap:.5rem; margin-top:.6rem; } .attx-warn { color:#9b1c1c; font-size:.82rem; }
@media (max-width: 960px) {
  .attx { height:auto; min-height:700px; }
  .attx-top { gap:.35rem .5rem; }
  .attx-group { flex-wrap:wrap; }
  .attx-group.right { margin-left:0; width:100%; justify-content:flex-start; }
  .attx-body { grid-template-columns:1fr; grid-template-rows:auto minmax(360px, 52vh) auto; }
  .attx-left, .attx-right { max-height:220px; border-right:0; border-left:0; }
  .attx-left { border-bottom:1px solid var(--b); }
  .attx-right { border-top:1px solid var(--b); }
}
"""

_JS = r"""
const GJS = "/app/static/vendor/grapesjs/grapes.min.js", GJS_CSS = "/app/static/vendor/grapesjs/grapes.min.css", FONTS = "/app/static/fonts/fonts.editor.css"
const MM = 96 / 25.4, SIZES = { A4: [210, 297], A5: [148, 210], Letter: [215.9, 279.4] }
const ICON = (p) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">${p}</svg>`
const SPECIAL = { logo: "Logo", signature: "Signature", stamp: "Cachet", qr: "QR" }
const ph = (k) => "data:image/svg+xml;base64," + btoa(`<svg xmlns="http://www.w3.org/2000/svg" width="240" height="120"><rect x="1" y="1" width="238" height="118" rx="10" fill="#edf3f8" stroke="#1769aa" stroke-dasharray="6 4"/><text x="120" y="68" font-family="sans-serif" font-size="22" fill="#1769aa" text-anchor="middle">${SPECIAL[k]}</text></svg>`)

function loadOnce(id, make) { if (document.getElementById(id)) return Promise.resolve(); return new Promise((res, rej) => { const el = make(); el.id = id; el.onload = res; el.onerror = rej; document.head.appendChild(el) }) }
const loadGrapes = () => Promise.all([
  loadOnce("attx-gjs-css", () => Object.assign(document.createElement("link"), { rel: "stylesheet", href: GJS_CSS })),
  window.grapesjs ? Promise.resolve() : loadOnce("attx-gjs-js", () => Object.assign(document.createElement("script"), { src: GJS })),
])

function cleanSource(html) {
  return html.replace(/<script[\s\S]*?<\/script\s*>/gi, "").replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, "")
    .replace(/javascript:/gi, "").replace(/<(iframe|object|embed|form)[\s\S]*?(<\/\1>|\/?>)/gi, "")
}
function withPlaceholders(html) { return html.replace(/<img([^>]*?)data-att="(logo|signature|stamp|qr)"([^>]*)>/g, (m, a, k, b) => `<img${(a + b).replace(/\ssrc="[^"]*"/, "")} data-att="${k}" src="${ph(k)}">`) }
function stripPlaceholders(html) { return html.replace(/<img([^>]*?)data-att="(logo|signature|stamp|qr)"([^>]*)>/g, (m, a, k, b) => `<img${(a + b).replace(/\ssrc="[^"]*"/, "")} data-att="${k}">`) }
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]))

export default function (component) {
  const { data, parentElement, setStateValue, setTriggerValue } = component
  const root = parentElement.querySelector(".attx")
  const $ = (r) => root.querySelector(`[data-role='${r}']`)
  const cfg = data || {}
  if (root.__state && root.__state.key === cfg.key) { root.__state.updateFields(cfg.variables || []); return }
  if (root.__state && root.__state.editor) { try { root.__state.editor.destroy() } catch (_) {} }
  const state = root.__state = { key: cfg.key, editor: null, dirty: false, page: Object.assign({ size: "A4", orientation: "portrait" }, cfg.page || {}), zoom: 100, grid: false, rulers: true }

  const setDirty = (d) => { state.dirty = d; $("dirty").hidden = !d }
  window.addEventListener("beforeunload", (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = "" } })

  function pageMM() {
    let [w, h] = state.page.size === "custom" ? [Number(state.page.width_mm) || 210, Number(state.page.height_mm) || 297] : (SIZES[state.page.size] || SIZES.A4)
    if (state.page.orientation === "landscape" && w < h) [w, h] = [h, w]
    return [w, h]
  }
  function applyPage() {
    const ed = state.editor; if (!ed) return
    const [w, h] = pageMM()
    const doc = ed.Canvas.getDocument(); if (!doc) return
    let st = doc.getElementById("attx-page"); if (!st) { st = doc.createElement("style"); st.id = "attx-page"; doc.head.appendChild(st) }
    st.textContent = `html{background:#dfe7ee} body{position:relative;width:${w}mm;height:${h}mm;margin:24px auto;background:#fff;overflow:hidden;box-shadow:0 6px 24px rgba(24,59,86,.18);-webkit-print-color-adjust:exact;print-color-adjust:exact}
      body *{box-sizing:border-box} [data-fit]{overflow:hidden}
      ${state.grid ? "body{background-image:linear-gradient(rgba(23,105,170,.12) 1px,transparent 1px),linear-gradient(90deg,rgba(23,105,170,.12) 1px,transparent 1px);background-size:5mm 5mm}" : ""}`
    const dev = ed.Devices.get("page")
    if (dev) { dev.set({ width: Math.ceil(w * MM + 48) + "px", height: Math.ceil(h * MM + 48) + "px" }); ed.setDevice("page") }
    ed.Canvas.setZoom(state.zoom)
    setTimeout(drawRulers, 60)
  }
  function drawRulers() {
    const rx = $("ruler-x"), ry = $("ruler-y"); rx.innerHTML = ""; ry.innerHTML = ""
    rx.style.display = ry.style.display = state.rulers ? "" : "none"
    if (!state.rulers || !state.editor) return
    const body = state.editor.Canvas.getBody(); const frame = state.editor.Canvas.getFrameEl(); if (!body || !frame) return
    const fr = frame.getBoundingClientRect(), br = body.getBoundingClientRect(), z = state.zoom / 100
    const cx = rx.getBoundingClientRect(), cy = ry.getBoundingClientRect()
    const ox = fr.left + br.left * z - cx.left, oy = fr.top + br.top * z - cy.top
    const [w, h] = pageMM()
    for (let mm = 0; mm <= w; mm += 5) { const x = ox + mm * MM * z; const i = document.createElement("i"); i.style.left = x + "px"; i.style.height = mm % 10 ? "5px" : "9px"; rx.appendChild(i); if (mm % 50 === 0) { const b = document.createElement("b"); b.style.left = (x + 2) + "px"; b.textContent = mm; rx.appendChild(b) } }
    for (let mm = 0; mm <= h; mm += 5) { const y = oy + mm * MM * z; const i = document.createElement("i"); i.style.top = y + "px"; i.style.width = mm % 10 ? "5px" : "9px"; ry.appendChild(i); if (mm % 50 === 0) { const b = document.createElement("b"); b.style.top = (y + 14) + "px"; b.style.left = "2px"; b.textContent = mm; ry.appendChild(b) } }
  }

  // ---- Toolbar state
  const sizeSel = $("size"), oriSel = $("orientation"), wIn = $("w"), hIn = $("h")
  sizeSel.value = state.page.size; oriSel.value = state.page.orientation; wIn.value = state.page.width_mm || 210; hIn.value = state.page.height_mm || 297
  $("custom").hidden = state.page.size !== "custom"
  const pageChanged = () => { state.page = { size: sizeSel.value, orientation: oriSel.value }; if (sizeSel.value === "custom") { state.page.width_mm = Number(wIn.value); state.page.height_mm = Number(hIn.value) } $("custom").hidden = sizeSel.value !== "custom"; applyPage(); setDirty(true); queueDraft() }
  sizeSel.onchange = oriSel.onchange = wIn.onchange = hIn.onchange = pageChanged

  root.querySelectorAll(".attx-tabs button").forEach((b) => b.onclick = () => {
    root.querySelectorAll(".attx-tabs button").forEach((x) => x.classList.toggle("on", x === b))
    root.querySelectorAll(".attx-pane").forEach((p) => p.hidden = p.dataset.pane !== b.dataset.tab)
  })

  state.updateFields = (vars) => {
    const box = $("fields"); const q = ($("field-search").value || "").toLowerCase(); box.innerHTML = ""
    for (const v of vars) {
      if (q && !v.toLowerCase().includes(q)) continue
      const b = document.createElement("button"); b.type = "button"; b.className = "attx-field"; b.textContent = `{{${v}}}`; b.draggable = true
      b.onclick = () => insertField(v)
      b.ondragstart = (e) => { e.dataTransfer.setData("text/html", `<span class="att-field">{{${v}}}</span>`); e.dataTransfer.setData("text/plain", `{{${v}}}`) }
      box.appendChild(b)
    }
  }
  $("field-search").oninput = () => state.updateFields(cfg.variables || [])

  function insertField(v) {
    const ed = state.editor; if (!ed) return
    const rte = ed.getEditing && ed.getEditing()
    if (rte && ed.RichTextEditor) { try { ed.RichTextEditor.insertHTML(`{{${v}}}`); setDirty(true); return } catch (_) {} }
    const sel = ed.getSelected()
    const target = sel && sel.get("type") !== "wrapper" && sel.get("droppable") !== false ? sel : ed.getWrapper()
    target.append(`<span class="att-field">{{${v}}}</span>`)
    setDirty(true)
  }

  let draftTimer = null
  function payload() {
    const ed = state.editor
    return { html: stripPlaceholders(ed.getHtml({ cleanId: true }).replace(/^<body[^>]*>|<\/body>$/g, "")), css: ed.getCss({ avoidProtected: true, keepUnusedStyles: false }) || "", page: state.page }
  }
  function queueDraft() { clearTimeout(draftTimer); draftTimer = setTimeout(() => { if (state.editor && state.dirty && cfg.autosave) setStateValue("draft", payload()) }, 4000) }

  const run = (cmd) => {
    const ed = state.editor; if (!ed) return
    const sel = ed.getSelected()
    switch (cmd) {
      case "undo": ed.UndoManager.undo(); break
      case "redo": ed.UndoManager.redo(); break
      case "zoom-in": state.userZoom = true; state.zoom = Math.min(200, state.zoom + 10); $("zoom").textContent = state.zoom + " %"; applyPage(); break
      case "zoom-out": state.userZoom = true; state.zoom = Math.max(30, state.zoom - 10); $("zoom").textContent = state.zoom + " %"; applyPage(); break
      case "grid": state.grid = !state.grid; root.querySelector("[data-cmd=grid]").classList.toggle("on", state.grid); applyPage(); break
      case "rulers": state.rulers = !state.rulers; root.querySelector("[data-cmd=rulers]").classList.toggle("on", state.rulers); drawRulers(); break
      case "lock": if (sel) { const isLocked = sel.get("draggable") === false; sel.set({ draggable: isLocked, removable: isLocked, copyable: isLocked, resizable: isLocked }); if (isLocked) sel.removeAttributes("data-lock"); else sel.addAttributes({ "data-lock": "1" }) } break
      case "duplicate": if (sel && sel.get("copyable") !== false) { const c = sel.clone(); sel.parent().append(c, { at: sel.index() + 1 }); ed.select(c) } break
      case "delete": if (sel && sel.get("removable") !== false) sel.remove(); break
      case "save": setDirty(false); setTriggerValue("save", payload()); break
      case "save-as": $("saveas-name").value = (cfg.templateName || "Modèle") + " (copie)"; $("saveas-dialog").showModal(); break
      case "saveas-cancel": $("saveas-dialog").close(); break
      case "saveas-ok": { const name = $("saveas-name").value.trim(); if (!name) return; $("saveas-dialog").close(); setDirty(false); setTriggerValue("save_as", Object.assign(payload(), { name })); break }
      case "source": { const p = payload(); $("src-html").value = p.html; $("src-css").value = p.css; $("src-warn").hidden = true; $("source-dialog").showModal(); break }
      case "src-cancel": $("source-dialog").close(); break
      case "src-apply": {
        const raw = $("src-html").value, cleaned = cleanSource(raw)
        if (cleaned !== raw) { $("src-warn").textContent = "Du contenu dangereux (script, événement, iframe, formulaire) a été retiré."; $("src-warn").hidden = false }
        ed.setComponents(withPlaceholders(cleaned)); ed.setStyle($("src-css").value.replace(/@import[^;]+;/gi, "")); setDirty(true); queueDraft()
        if (cleaned === raw) $("source-dialog").close(); break
      }
      case "sample": {
        const p = payload(); const s = cfg.sample || {}
        let html = p.html.replace(/\{\{\s*([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9_]*)\s*\}\}/g, (m, k) => k in s ? esc(s[k]) : m)
        html = withPlaceholders(html)
        const [w, h] = pageMM()
        const fonts = document.getElementById("attx-fonts-inline")
        $("sample-frame").srcdoc = `<!DOCTYPE html><html><head><meta charset="utf-8"><base href="${location.origin}/"><link rel="stylesheet" href="${FONTS}"><style>html{background:#dfe7ee}body{margin:20px auto;width:${w}mm;height:${h}mm;position:relative;overflow:hidden;background:#fff;box-shadow:0 6px 24px rgba(0,0,0,.2);-webkit-print-color-adjust:exact}*{box-sizing:border-box}${p.css}</style></head><body>${html}</body></html>`
        $("sample-dialog").showModal(); break
      }
      case "sample-close": $("sample-dialog").close(); break
    }
  }
  root.querySelectorAll("[data-cmd]").forEach((b) => b.onclick = () => run(b.dataset.cmd))

  // ---- Init GrapesJS
  loadGrapes().then(() => {
    const blocks = [
      { id: "heading", label: "Titre", category: "Texte", media: ICON('<path d="M5 5v14M19 5v14M5 12h14"/>'), content: '<h1 style="position:absolute;left:20mm;top:40mm;width:170mm;margin:0;font-family:Lora,serif;font-size:26pt;color:#183b56;text-align:center">ATTESTATION</h1>' },
      { id: "paragraph", label: "Paragraphe", category: "Texte", media: ICON('<path d="M4 7h16M4 12h16M4 17h10"/>'), content: '<p style="position:absolute;left:20mm;top:80mm;width:170mm;margin:0;font-size:12pt;line-height:1.6;text-align:justify">Nous attestons que {{CIVILITE}} {{PRENOM}} {{NOM}}, titulaire de la CIN {{CIN}}, …</p>' },
      { id: "richtext", label: "Texte riche", category: "Texte", media: ICON('<path d="M6 4h8a4 4 0 010 8H6zM6 12h9a4 4 0 010 8H6z"/>'), content: '<div style="position:absolute;left:20mm;top:110mm;width:170mm;font-size:12pt;line-height:1.6"><p style="margin:0 0 3mm"><b>Texte en gras</b>, <i>italique</i> et <u>souligné</u>.</p><ul style="margin:0"><li>Élément de liste</li></ul></div>' },
      { id: "name", label: "Nom du titulaire", category: "Champs", media: ICON('<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/>'), content: '<div data-fit style="position:absolute;left:20mm;top:60mm;width:170mm;height:14mm;text-align:center;font-family:Playfair Display,serif;font-size:26pt;font-weight:700;color:#1769aa">{{CIVILITE}} {{PRENOM}} {{NOM}}</div>' },
      { id: "date", label: "Date", category: "Champs", media: ICON('<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>'), content: '<p style="position:absolute;right:20mm;top:200mm;margin:0;font-style:italic">Fait à {{LIEU}}, le {{DATE_GENERATION}}</p>' },
      { id: "serial", label: "N° de série", category: "Champs", media: ICON('<path d="M4 9h16M4 15h16M10 3L8 21M16 3l-2 18"/>'), content: '<span data-att="serial" style="position:absolute;right:15mm;top:12mm;font-size:8pt;color:#58718a">N° {{NUMERO_ATTESTATION}}</span>' },
      { id: "logo", label: "Logo", category: "Images officielles", media: ICON('<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M8 15l3-3 2 2 3-4 3 5"/>'), content: `<img data-att="logo" src="${ph("logo")}" alt="Logo" style="position:absolute;left:15mm;top:12mm;width:40mm;height:18mm;object-fit:contain">` },
      { id: "signature", label: "Signature", category: "Images officielles", media: ICON('<path d="M3 17c3 0 4-8 6-8s1 8 4 8 3-5 5-5 3 3 3 3"/><path d="M3 21h18"/>'), content: `<img data-att="signature" src="${ph("signature")}" alt="Signature" style="position:absolute;right:30mm;bottom:25mm;width:45mm;height:22mm;object-fit:contain">` },
      { id: "stamp", label: "Cachet", category: "Images officielles", media: ICON('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/>'), content: `<img data-att="stamp" src="${ph("stamp")}" alt="Cachet" style="position:absolute;right:15mm;bottom:20mm;width:28mm;height:28mm;object-fit:contain">` },
      { id: "qr", label: "QR de vérification", category: "Images officielles", media: ICON('<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><path d="M14 14h3v3h-3zM18 18h3v3h-3z"/>'), content: `<img data-att="qr" src="${ph("qr")}" alt="QR de vérification" style="position:absolute;left:15mm;bottom:15mm;width:24mm;height:24mm">` },
      { id: "image", label: "Image", category: "Décor", media: ICON('<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 17l-6-6-8 8"/>'), content: { type: "image", style: { position: "absolute", left: "20mm", top: "20mm", width: "40mm", height: "30mm", "object-fit": "contain" }, activate: true } },
      { id: "line", label: "Ligne", category: "Décor", media: ICON('<path d="M3 12h18"/>'), content: '<div style="position:absolute;left:60mm;top:55mm;width:90mm;height:0.6mm;background:#1769aa"></div>' },
      { id: "divider", label: "Séparateur orné", category: "Décor", media: ICON('<path d="M3 12h7M14 12h7"/><path d="M12 9l3 3-3 3-3-3z"/>'), content: '<div style="position:absolute;left:75mm;top:52mm;width:60mm;text-align:center;color:#1769aa;letter-spacing:.5em">◆ ◆ ◆</div>' },
      { id: "border", label: "Bordure", category: "Décor", media: ICON('<rect x="3" y="3" width="18" height="18"/><rect x="6" y="6" width="12" height="12"/>'), content: '<div style="position:absolute;left:10mm;top:10mm;right:10mm;bottom:10mm;border:1.2mm double #183b56;pointer-events:none"></div>' },
      { id: "shape", label: "Forme", category: "Décor", media: ICON('<path d="M12 3l9 16H3z"/>'), content: '<div style="position:absolute;right:0;top:0;width:60mm;height:60mm;background:#1769aa;opacity:.9;border-radius:0 0 0 100%"></div>' },
      { id: "box", label: "Encadré", category: "Mise en page", media: ICON('<rect x="3" y="6" width="18" height="12" rx="2"/>'), content: '<div style="position:absolute;left:20mm;top:130mm;width:170mm;padding:5mm 6mm;background:#edf3f8;border-left:1.2mm solid #1769aa"><p style="margin:0">Encadré d\'information : {{FORMATION}}</p></div>' },
      { id: "columns", label: "Deux colonnes", category: "Mise en page", media: ICON('<rect x="3" y="4" width="8" height="16"/><rect x="13" y="4" width="8" height="16"/>'), content: '<div style="position:absolute;left:20mm;top:150mm;width:170mm;display:grid;grid-template-columns:1fr 1fr;gap:10mm"><p style="margin:0">Colonne gauche</p><p style="margin:0" dir="rtl" lang="ar">العمود الأيمن</p></div>' },
    ]
    const editor = window.grapesjs.init({
      container: $("canvas"), height: "100%", width: "auto", fromElement: false, storageManager: false,
      components: withPlaceholders(cfg.html || ""), style: cfg.css || "",
      dragMode: "absolute", avoidInlineStyle: false, forceClass: false, showOffsets: true, noticeOnUnload: false,
      allowScripts: false, undoManager: { trackSelection: false },
      parser: { optionsHtml: { allowScripts: false, allowUnsafeAttr: false, allowUnsafeAttrValue: false } },
      canvas: { styles: [FONTS], scripts: [] },
      assetManager: { upload: false, embedAsBase64: true, uploadFile: null, assets: [] },
      deviceManager: { default: "page", devices: [{ id: "page", name: "Page", width: "842px", height: "1171px" }] },
      panels: { defaults: [] },
      blockManager: { appendTo: root.querySelector("[data-pane=blocks]"), blocks },
      layerManager: { appendTo: root.querySelector("[data-pane=layers]") },
      traitManager: { appendTo: root.querySelector(".attx-traits") },
      selectorManager: { componentFirst: true, appendTo: root.querySelector(".attx-styles") },
      styleManager: { appendTo: root.querySelector(".attx-styles"), sectors: [
        { name: "Typographie", open: true, properties: ["font-family", "font-size", "font-weight", "line-height", "letter-spacing", "color", "text-align", "text-transform", "font-style", "text-decoration"] },
        { name: "Position et dimensions", open: false, properties: ["position", "top", "right", "bottom", "left", "width", "height", "z-index", "margin", "padding"] },
        { name: "Fond et bordures", open: false, properties: ["background-color", "background", "border", "border-radius", "box-shadow", "opacity"] },
        { name: "Image", open: false, properties: [{ property: "object-fit", type: "select", default: "fill", options: [{ id: "contain" }, { id: "cover" }, { id: "fill" }, { id: "none" }] }, { property: "object-position", type: "text", default: "center" }, "transform"] },
      ] },
    })
    state.editor = editor
    const fontList = ["Playfair Display", "Cormorant Garamond", "Inter", "Montserrat", "Great Vibes", "Amiri", "Noto Naskh Arabic", "Cinzel", "EB Garamond", "Lora", "Source Sans 3", "Oswald"]
    const ff = editor.StyleManager.getProperty("typography", "font-family")
    if (ff) ff.set("options", fontList.map((f) => ({ id: `'${f}', serif`, label: f })))
    // Retire les types web inutiles (formulaires, cartes, vidéos, scripts)
    for (const t of ["form", "input", "select", "textarea", "checkbox", "radio", "map", "video", "iframe", "script"]) { try { editor.DomComponents.removeType(t) } catch (_) {} }
    editor.on("load", () => {
      const [pw] = pageMM(); const avail = root.querySelector(".attx-center").clientWidth - 40
      state.zoom = Math.max(30, Math.min(100, Math.floor(avail / (pw * MM) * 10) * 10)); $("zoom").textContent = state.zoom + " %"
      editor.getWrapper().find("[data-lock]").forEach((c) => c.set({ draggable: false, removable: false, copyable: false, resizable: false }))
      applyPage(); setDirty(false); editor.UndoManager.clear()
    })
    editor.on("canvas:frame:load", applyPage)
    editor.on("update", () => { setDirty(true); queueDraft() })
    editor.on("component:drag:end", (ev) => {
      if (!state.grid || !ev || !ev.target) return
      const cmp = ev.target, st = cmp.getStyle(), step = 5 * MM
      const snap = (v) => (typeof v === "string" && v.endsWith("px")) ? Math.round(parseFloat(v) / step) * step + "px" : v
      cmp.addStyle({ left: snap(st.left), top: snap(st.top) })
    })
    editor.on("canvas:zoom", drawRulers)
    editor.Keymaps.add("attx:duplicate", "⌘+d, ctrl+d", () => run("duplicate"), { prevent: true })
    editor.Keymaps.add("attx:save", "⌘+s, ctrl+s", () => run("save"), { prevent: true })
    state.updateFields(cfg.variables || [])
    state.userZoom = false
    const fit = () => {
      const avail = root.querySelector(".attx-center").clientWidth - 40
      if (avail <= 100 || state.userZoom) return
      const [pw] = pageMM()
      const z = Math.max(30, Math.min(100, Math.floor(avail / (pw * MM + 48) * 20) * 5))
      if (z !== state.zoom) { state.zoom = z; $("zoom").textContent = z + " %"; applyPage() }
    }
    new ResizeObserver(() => { fit(); drawRulers() }).observe(root.querySelector(".attx-center"))
  }).catch(() => { $("canvas").innerHTML = '<p style="padding:1rem;color:#9b1c1c">L\'éditeur visuel n\'a pas pu être chargé (fichiers /app/static/vendor/grapesjs manquants).</p>' })

  return () => { clearTimeout(draftTimer); if (state.editor && root.__state === state) { /* conservé entre reruns */ } }
}
"""

_EDITOR = st.components.v2.component("attestation_grapes_editor", html=_HTML, css=_CSS, js=_JS, isolate_styles=False)


def grapes_editor(*, key: str, editor_key: str, html: str, css: str, page: dict[str, Any], variables: list[str],
                  sample: dict[str, str], template_name: str, autosave: bool = True, on_save=None, on_save_as=None,
                  on_draft=None):
    return _EDITOR(
        key=key,
        data={"key": editor_key, "html": html, "css": css, "page": page, "variables": variables, "sample": sample,
              "templateName": template_name, "autosave": autosave},
        height=790,
        on_save_change=on_save or (lambda: None),
        on_save_as_change=on_save_as or (lambda: None),
        on_draft_change=on_draft or (lambda: None),
    )
