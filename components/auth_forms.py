"""Formulaires d'authentification (Streamlit Components v2).

Les identifiants ne transitent jamais par Streamlit : le composant les envoie
directement à l'API ``/auth`` (même origine), qui répond par un ``Set-Cookie``
HttpOnly. La page est ensuite rechargée pour que Streamlit lise le cookie.
"""
from __future__ import annotations

import streamlit as st

_HTML = """
<form class="auth-card" novalidate>
  <div class="brand"><span class="logo" aria-hidden="true">✓</span><span data-role="title"></span></div>
  <p class="subtitle" data-role="subtitle"></p>
  <div class="fields" data-role="fields"></div>
  <div class="error" role="alert" aria-live="assertive" data-role="error" hidden></div>
  <div class="ok" role="status" aria-live="polite" data-role="ok" hidden></div>
  <button type="submit" class="primary" data-role="submit"></button>
  <p class="hint" data-role="hint"></p>
</form>
"""

_CSS = """
:host { display:block; }
.auth-card { box-sizing:border-box; max-width:420px; width:100%; margin:1.25rem auto; padding:2rem 2rem 1.5rem;
  background:#fff; border:1px solid #d6e2ec; border-radius:.75rem; color:#183b56;
  box-shadow:0 10px 30px rgba(24,59,86,.08); font-family:"Source Sans 3","Source Sans Pro",system-ui,sans-serif; }
@media (max-width: 520px) {
  .auth-card { margin:.25rem auto; padding:1.3rem 1.05rem 1.1rem; border-radius:.65rem; }
  .brand { font-size:1.2rem; }
}
.brand { display:flex; align-items:center; gap:.6rem; font-size:1.35rem; font-weight:700; letter-spacing:-.01em; }
.logo { display:inline-grid; place-items:center; width:2.1rem; height:2.1rem; border-radius:.5rem;
  background:#1769aa; color:#fff; font-size:1.1rem; }
.subtitle { margin:.4rem 0 1.4rem; color:#4a6378; font-size:.95rem; line-height:1.45; }
.fields { display:grid; gap:1rem; }
label { display:grid; gap:.35rem; font-size:.9rem; font-weight:600; }
.input-wrap { position:relative; display:block; }
input { box-sizing:border-box; width:100%; padding:.65rem .75rem; border:1px solid #c3d3e0; border-radius:.5rem;
  font:inherit; font-weight:400; color:#183b56; background:#f7fafc; transition:border-color .15s, box-shadow .15s; }
input[type="password"], input[data-revealed="true"] { padding-right:3.15rem; }
input:focus { outline:none; border-color:#1769aa; box-shadow:0 0 0 3px rgba(23,105,170,.18); background:#fff; }
.password-toggle { position:absolute; top:50%; right:.45rem; display:grid; place-items:center; width:2rem; height:2rem;
  padding:0; transform:translateY(-50%); border:0; border-radius:.4rem; background:transparent; color:#58748b; cursor:pointer; }
.password-toggle:hover { background:#e8f1f7; color:#1769aa; }
.password-toggle:focus-visible { outline:3px solid rgba(23,105,170,.35); outline-offset:1px; }
.password-toggle svg { display:block; width:1.2rem; height:1.2rem; fill:none; stroke:currentColor; stroke-width:1.8;
  stroke-linecap:round; stroke-linejoin:round; }
.primary { width:100%; margin-top:1.3rem; padding:.72rem 1rem; border:0; border-radius:.5rem; background:#1769aa;
  color:#fff; font:inherit; font-weight:700; cursor:pointer; transition:background .15s, transform .05s; }
.primary:hover { background:#125688; } .primary:active { transform:translateY(1px); }
.primary:focus-visible { outline:3px solid rgba(23,105,170,.35); outline-offset:2px; }
.primary[disabled] { opacity:.6; cursor:progress; }
.error { margin-top:1rem; padding:.65rem .8rem; border-radius:.5rem; background:#fdecec; color:#9b1c1c; font-size:.9rem; }
.ok { margin-top:1rem; padding:.65rem .8rem; border-radius:.5rem; background:#e8f5ee; color:#14532d; font-size:.9rem; }
.hint { margin:.9rem 0 0; color:#6b8193; font-size:.8rem; text-align:center; }
.rules { margin:-.4rem 0 0; color:#6b8193; font-size:.8rem; line-height:1.4; }
"""

_JS = """
export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const form = parentElement.querySelector("form")
  const $ = (role) => parentElement.querySelector(`[data-role='${role}']`)
  const cfg = data || {}
  $("title").textContent = cfg.title || "Connexion"
  $("subtitle").textContent = cfg.subtitle || ""
  $("submit").textContent = cfg.submit || "Se connecter"
  $("hint").textContent = cfg.hint || ""
  const fields = $("fields")
  if (!fields.dataset.ready) {
    fields.innerHTML = ""
    for (const f of (cfg.fields || [])) {
      const label = document.createElement("label")
      label.textContent = f.label
      const input = document.createElement("input")
      input.name = f.name; input.type = f.type || "text"; input.required = f.required !== false
      if (f.autocomplete) input.autocomplete = f.autocomplete
      if (f.value) input.value = f.value
      if (f.readonly) input.readOnly = true
      if (f.maxlength) input.maxLength = f.maxlength
      if (input.type === "password") {
        const wrap = document.createElement("span")
        wrap.className = "input-wrap"
        input.dataset.revealed = "false"
        const toggle = document.createElement("button")
        toggle.type = "button"
        toggle.className = "password-toggle"
        toggle.setAttribute("aria-label", "Afficher le mot de passe")
        toggle.setAttribute("aria-pressed", "false")
        const eye = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>'
        const eyeOff = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m3 3 18 18M10.6 5.2A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.1 3.8M6.2 6.2C3.5 8 2 12 2 12s3.6 7 10 7a10 10 0 0 0 4-.8"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>'
        toggle.innerHTML = eye
        toggle.addEventListener("click", () => {
          const revealed = input.type === "password"
          input.type = revealed ? "text" : "password"
          input.dataset.revealed = String(revealed)
          toggle.setAttribute("aria-pressed", String(revealed))
          toggle.setAttribute("aria-label", revealed ? "Masquer le mot de passe" : "Afficher le mot de passe")
          toggle.innerHTML = revealed ? eyeOff : eye
          input.focus()
        })
        wrap.append(input, toggle)
        label.appendChild(wrap)
      } else {
        label.appendChild(input)
      }
      fields.appendChild(label)
      if (f.help) { const p = document.createElement("p"); p.className = "rules"; p.textContent = f.help; fields.appendChild(p) }
    }
    fields.dataset.ready = "1"
  }
  const showError = (msg) => { const e = $("error"); e.textContent = msg; e.hidden = !msg }
  const base = window.location.origin + (cfg.authPath || "/auth")

  async function csrf() {
    const r = await fetch(base + "/csrf", { credentials: "same-origin", cache: "no-store" })
    if (!r.ok) throw new Error("csrf")
    return (await r.json()).csrf
  }

  form.onsubmit = async (event) => {
    event.preventDefault(); showError("")
    const payload = Object.fromEntries(new FormData(form).entries())
    if (cfg.confirmField && payload[cfg.confirmField] !== payload[cfg.passwordField]) {
      showError("Les deux mots de passe ne correspondent pas."); return
    }
    if (cfg.confirmField) delete payload[cfg.confirmField]
    Object.assign(payload, cfg.extra || {})
    const button = $("submit"); button.disabled = true
    try {
      const token = await csrf()
      const r = await fetch(base + cfg.endpoint, {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
        body: JSON.stringify(payload),
      })
      let body = {}; try { body = await r.json() } catch (_) {}
      if (!r.ok || !body.ok) { showError(body.error || "Le service d'authentification est indisponible."); return }
      form.reset()
      const ok = $("ok"); ok.textContent = cfg.success || "Connexion réussie…"; ok.hidden = false
      setTriggerValue("done", true)
      const target = cfg.redirect || window.location.pathname
      setTimeout(() => window.location.assign(target), 350)
    } catch (err) {
      showError("Le service d'authentification est injoignable. Vérifiez la configuration du proxy /auth.")
    } finally { button.disabled = false }
  }
}
"""

_AUTH_FORM = st.components.v2.component("attestation_auth_form", html=_HTML, css=_CSS, js=_JS)

_LOGOUT_HTML = '<button type="button" class="logout"><span aria-hidden="true">⎋</span> Se déconnecter</button>'
_LOGOUT_CSS = """
.logout { width:100%; padding:.5rem .75rem; border:1px solid #c3d3e0; border-radius:.5rem; background:#fff;
  color:#183b56; font:inherit; font-weight:600; cursor:pointer; }
.logout:hover { border-color:#1769aa; color:#1769aa; }
.logout:focus-visible { outline:3px solid rgba(23,105,170,.3); }
"""
_LOGOUT_JS = """
export default function (component) {
  const { parentElement, data } = component
  const button = parentElement.querySelector("button")
  const base = window.location.origin + ((data && data.authPath) || "/auth")
  button.onclick = async () => {
    button.disabled = true
    try {
      const r = await fetch(base + "/csrf", { credentials: "same-origin", cache: "no-store" })
      const { csrf } = await r.json()
      await fetch(base + "/logout", { method: "POST", credentials: "same-origin",
        headers: { "X-CSRF-Token": csrf } })
    } finally { window.location.assign(((data && data.redirect) || "/")) }
  }
}
"""
_LOGOUT = st.components.v2.component("attestation_logout", html=_LOGOUT_HTML, css=_LOGOUT_CSS, js=_LOGOUT_JS)

PASSWORD_HELP = "12 caractères minimum, avec au moins trois types : minuscules, majuscules, chiffres, symboles."


def login_form(*, key: str = "login_form") -> None:
    _AUTH_FORM(key=key, data={
        "title": "Attestations",
        "subtitle": "Connectez-vous pour importer, préparer et émettre des attestations.",
        "submit": "Se connecter",
        "endpoint": "/login",
        "success": "Connexion réussie. Chargement…",
        "hint": "Accès réservé au personnel autorisé. La vérification publique reste accessible sans compte.",
        "fields": [
            {"name": "email", "label": "Adresse e-mail", "type": "email", "autocomplete": "username", "maxlength": 320},
            {"name": "password", "label": "Mot de passe", "type": "password", "autocomplete": "current-password", "maxlength": 256},
        ],
        "redirect": "/",
    }, on_done_change=lambda: None)


def accept_invitation_form(token: str, *, email: str, display_name: str, purpose: str,
                           key: str = "accept_form") -> None:
    is_reset = purpose == "reset"
    fields = [{"name": "email_display", "label": "Adresse e-mail", "type": "email", "value": email,
               "readonly": True, "required": False}]
    if not is_reset:
        fields.append({"name": "display_name", "label": "Nom affiché", "value": display_name, "maxlength": 200,
                       "autocomplete": "name"})
    fields += [
        {"name": "password", "label": "Nouveau mot de passe", "type": "password", "autocomplete": "new-password",
         "maxlength": 256, "help": PASSWORD_HELP},
        {"name": "password_confirm", "label": "Confirmer le mot de passe", "type": "password",
         "autocomplete": "new-password", "maxlength": 256},
    ]
    _AUTH_FORM(key=key, data={
        "title": "Réinitialiser le mot de passe" if is_reset else "Activer votre compte",
        "subtitle": "Choisissez un mot de passe personnel. Ce lien ne fonctionne qu'une seule fois.",
        "submit": "Enregistrer et se connecter",
        "endpoint": "/accept-invite",
        "fields": fields,
        "passwordField": "password", "confirmField": "password_confirm",
        "extra": {"token": token},
        "success": "Mot de passe enregistré. Connexion…",
        "redirect": "/",
    }, on_done_change=lambda: None)


def change_password_form(*, key: str = "change_password_form") -> None:
    _AUTH_FORM(key=key, data={
        "title": "Changer le mot de passe",
        "subtitle": "Pour continuer, définissez un nouveau mot de passe personnel.",
        "submit": "Mettre à jour",
        "endpoint": "/change-password",
        "fields": [
            {"name": "current_password", "label": "Mot de passe actuel", "type": "password", "autocomplete": "current-password"},
            {"name": "new_password", "label": "Nouveau mot de passe", "type": "password", "autocomplete": "new-password", "help": PASSWORD_HELP},
            {"name": "new_password_confirm", "label": "Confirmer", "type": "password", "autocomplete": "new-password"},
        ],
        "passwordField": "new_password", "confirmField": "new_password_confirm",
        "success": "Mot de passe mis à jour.",
        "redirect": "/",
    }, on_done_change=lambda: None)


def logout_button(*, key: str = "logout_button") -> None:
    _LOGOUT(key=key, data={"redirect": "/"}, height="content")
