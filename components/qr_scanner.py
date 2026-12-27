"""Scanner QR en direct (caméra) — Streamlit Components v2 + @zxing/browser (bundle local).

* La caméra n'est demandée qu'après « Démarrer le scanner » ;
* choix caméra avant/arrière ; arrêt de toutes les pistes à l'arrêt, au
  démontage du composant ou dès qu'un QR est lu ;
* le texte décodé est renvoyé à Python, jamais ouvert dans le navigateur.
"""
from __future__ import annotations

import streamlit as st

_HTML = """
<div class="scanner">
  <div class="controls">
    <label class="sr" for="cam">Caméra</label>
    <select id="cam" data-role="camera" aria-label="Choix de la caméra" hidden></select>
    <button type="button" class="primary" data-role="start">Démarrer le scanner</button>
    <button type="button" class="secondary" data-role="stop" hidden>Arrêter</button>
  </div>
  <div class="stage" data-role="stage" hidden>
    <video data-role="video" playsinline muted aria-label="Aperçu de la caméra"></video>
    <div class="frame" aria-hidden="true"></div>
  </div>
  <p class="status" role="status" aria-live="polite" data-role="status">La caméra ne s'active qu'après votre clic. Aucune image n'est enregistrée.</p>
</div>
"""

_CSS = """
.scanner { font-family: inherit; color:#183b56; }
.controls { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; }
select { padding:.5rem; border:1px solid #c3d3e0; border-radius:.5rem; font:inherit; background:#fff; color:#183b56; }
button { padding:.55rem 1rem; border-radius:.5rem; font:inherit; font-weight:600; cursor:pointer; }
.primary { background:#1769aa; color:#fff; border:1px solid #1769aa; }
.primary:hover { background:#125688; }
.secondary { background:#fff; color:#183b56; border:1px solid #c3d3e0; }
button:focus-visible, select:focus-visible { outline:3px solid rgba(23,105,170,.35); outline-offset:2px; }
.stage { position:relative; margin-top:.75rem; max-width:520px; aspect-ratio:4/3; background:#0b1a26; border-radius:.75rem; overflow:hidden; }
video { width:100%; height:100%; object-fit:cover; }
.frame { position:absolute; inset:18%; border:3px solid rgba(255,255,255,.85); border-radius:.75rem; box-shadow:0 0 0 999px rgba(0,0,0,.25); }
.status { margin:.6rem 0 0; font-size:.9rem; color:#4a6378; }
.status.err { color:#9b1c1c; } .status.ok { color:#14532d; }
.sr { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
"""

_JS = """
const SCRIPT_URL = "/app/static/vendor/zxing-browser.min.js"
function loadLib() {
  if (window.ZXingBrowser) return Promise.resolve(window.ZXingBrowser)
  if (window.__zxingLoading) return window.__zxingLoading
  window.__zxingLoading = new Promise((resolve, reject) => {
    const s = document.createElement("script")
    s.src = SCRIPT_URL; s.async = true
    s.onload = () => resolve(window.ZXingBrowser)
    s.onerror = () => reject(new Error("load"))
    document.head.appendChild(s)
  })
  return window.__zxingLoading
}

export default function (component) {
  const { parentElement, setTriggerValue } = component
  const $ = (r) => parentElement.querySelector(`[data-role='${r}']`)
  const startBtn = $("start"), stopBtn = $("stop"), stage = $("stage"), video = $("video"), select = $("camera"), status = $("status")
  let controls = null, lastText = "", lastAt = 0, stopped = true

  const say = (msg, cls = "") => { status.textContent = msg; status.className = "status " + cls }
  const stopAll = () => {
    stopped = true
    try { controls && controls.stop() } catch (_) {}
    controls = null
    const stream = video.srcObject
    if (stream && stream.getTracks) stream.getTracks().forEach((t) => t.stop())
    video.srcObject = null
    stage.hidden = true; stopBtn.hidden = true; startBtn.hidden = false
  }

  const explain = (err) => {
    const name = err && err.name
    if (name === "NotAllowedError" || name === "SecurityError") return "Accès à la caméra refusé. Autorisez la caméra dans votre navigateur ou utilisez l'import d'image."
    if (name === "NotFoundError" || name === "OverconstrainedError") return "Aucune caméra détectée sur cet appareil. Utilisez l'import d'image."
    if (name === "NotReadableError" || name === "AbortError") return "La caméra est déjà utilisée par une autre application."
    return "Impossible de démarrer la caméra sur ce navigateur. Utilisez l'import d'image."
  }

  startBtn.onclick = async () => {
    if (!window.isSecureContext) { say("La caméra exige une connexion HTTPS (ou localhost). Utilisez l'import d'image.", "err"); return }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { say("Ce navigateur ne permet pas l'accès à la caméra. Utilisez l'import d'image.", "err"); return }
    let lib
    try { lib = await loadLib() } catch (_) { say("Le module de lecture QR n'a pas pu être chargé.", "err"); return }
    stopped = false
    startBtn.hidden = true; stopBtn.hidden = false; stage.hidden = false
    say("Placez le QR code de l'attestation dans le cadre…")
    try {
      const reader = new lib.BrowserQRCodeReader(undefined, { delayBetweenScanAttempts: 150 })
      const deviceId = select.value || undefined
      const constraints = deviceId ? { video: { deviceId: { exact: deviceId } } } : { video: { facingMode: { ideal: "environment" } } }
      controls = await reader.decodeFromConstraints(constraints, video, (result, error, ctl) => {
        if (stopped || !result) return
        const text = result.getText()
        const now = Date.now()
        if (text === lastText && now - lastAt < 3000) return  // anti-rebond
        lastText = text; lastAt = now
        ctl.stop(); stopAll()
        say("QR détecté. Vérification en cours…", "ok")
        setTriggerValue("decoded", text.slice(0, 2048))
      })
      if (stopped) { try { controls.stop() } catch (_) {} }
      // Liste des caméras (libellés disponibles après autorisation).
      try {
        const devices = await lib.BrowserCodeReader.listVideoInputDevices()
        if (devices.length > 1 && !select.options.length) {
          for (const d of devices) { const o = document.createElement("option"); o.value = d.deviceId; o.textContent = d.label || "Caméra"; select.appendChild(o) }
          select.hidden = false
        }
      } catch (_) {}
    } catch (err) { stopAll(); say(explain(err), "err") }
  }
  stopBtn.onclick = () => { stopAll(); say("Scanner arrêté.") }
  select.onchange = () => { if (!stopped) { stopAll(); startBtn.click() } }
  document.addEventListener("visibilitychange", () => { if (document.hidden && !stopped) { stopAll(); say("Scanner arrêté (page masquée).") } })
  return () => stopAll()
}
"""

_SCANNER = st.components.v2.component("attestation_qr_scanner", html=_HTML, css=_CSS, js=_JS)


def qr_scanner(*, key: str = "qr_scanner", on_decoded=None) -> str | None:
    result = _SCANNER(key=key, on_decoded_change=on_decoded or (lambda: None))
    return getattr(result, "decoded", None)
