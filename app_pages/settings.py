import streamlit as st

from components.theme import badge
from database.db import get_app_setting, set_app_setting
from services.assets import GLOBAL_LOGO_PATH, resolve_asset_path, save_image
from services.permissions import PermissionDenied
from services.session import require_page
from services.verification_service import (
    build_verification_url,
    create_qr_png,
    get_config,
    mark_tested,
    normalize_verification_base_url,
    save_base_url,
    set_qr_enabled,
    test_public_url,
)

principal = require_page("settings.manage")

# ---------------------------------------------------------------- logo
st.subheader("Logo global", anchor=False)
logo_path = resolve_asset_path(get_app_setting("global_logo_path"))
if logo_path and logo_path.is_file():
    st.image(str(logo_path), width=220, alt="Logo global des attestations")
    st.download_button("Télécharger le logo actuel", data=logo_path.read_bytes(), file_name="logo.png", mime="image/png")
elif logo_path:
    st.warning("Le logo enregistré est introuvable. Téléversez-en un nouveau ou effacez son chemin.")
    if st.button("Effacer le chemin du logo"):
        set_app_setting("global_logo_path", "")
        st.rerun()
logo_upload = st.file_uploader("Téléverser un logo (PNG ou JPG, 5 Mo maximum)", type=["png", "jpg", "jpeg"], key="global_logo_upload")
if st.button("Enregistrer le logo", icon=":material/upload:", disabled=logo_upload is None):
    try:
        save_image(logo_upload.getvalue(), GLOBAL_LOGO_PATH)
    except (OSError, ValueError) as error:
        st.error(f"Impossible d'enregistrer le logo : {error}")
    else:
        set_app_setting("global_logo_path", str(GLOBAL_LOGO_PATH))
        st.success("Logo global enregistré.")
        st.rerun()
if logo_path and logo_path.is_file() and st.button("Supprimer le logo", type="secondary"):
    logo_path.unlink()
    set_app_setting("global_logo_path", "")
    st.success("Logo supprimé.")
    st.rerun()

st.divider()

# -------------------------------------------------------- verification
st.subheader("Vérification des attestations", anchor=False)
cfg = get_config()
state = (badge("QR actifs", "green") if cfg.active else badge("URL enregistrée — QR désactivés", "") if cfg.base_url
         else badge("Non configurée", "grey"))
st.html(f"<div>État : {state}</div>")
st.caption(
    "Une URL publique nécessite un nom de domaine (ou sous-domaine), un enregistrement DNS pointant vers le VPS OVHcloud "
    "et HTTPS (Caddy l'obtient automatiquement). L'application ne crée ni domaine ni DNS : elle utilise l'URL que vous "
    "configurez ici, puis génère l'URL unique de chaque attestation."
)

url = st.text_input("URL publique canonique", value=cfg.base_url, placeholder="https://attestations.votre-domaine.tn",
                    key="verification_base_url_input")
preview_url = None
try:
    normalized = normalize_verification_base_url(url) if url.strip() else ""
    if normalized:
        preview_url = f"{normalized}/verify?token=…"
        st.markdown(f"Chemin de vérification : `{preview_url}`")
except ValueError as error:
    st.error(str(error))
    normalized = None

if cfg.used_urls and normalized and normalized not in cfg.used_urls:
    st.warning("Des QR codes ont déjà été imprimés avec : " + ", ".join(cfg.used_urls) + ". Ils contiennent leur domaine "
               "d'origine : conservez une redirection de l'ancien domaine vers le nouveau avant de changer d'URL.",
               icon=":material/warning:")

b1, b2, b3, b4 = st.columns(4)
if b1.button("Tester l'URL", icon=":material/network_check:", disabled=not normalized):
    with st.spinner("Test de /_stcore/health et /auth/health…"):
        ok, message = test_public_url(normalized)
    (st.success if ok else st.error)(message)
    if ok and normalized == cfg.base_url:
        mark_tested(principal, normalized)
        st.rerun()
    elif ok:
        st.info("Test réussi. Enregistrez l'URL puis relancez le test pour pouvoir activer les QR codes.")
if b2.button("Enregistrer", icon=":material/save:", disabled=normalized is None):
    try:
        save_base_url(principal, normalized or "")
        st.success("URL enregistrée. Testez-la puis activez les QR codes." if normalized else "URL effacée : QR désactivés.")
        st.rerun()
    except (ValueError, PermissionDenied) as error:
        st.error(str(error))
if cfg.active:
    if b3.button("Désactiver les QR codes", icon=":material/qr_code_2:"):
        set_qr_enabled(principal, False)
        st.rerun()
else:
    if b3.button("Activer les QR codes", icon=":material/qr_code_2:", type="primary", disabled=not cfg.base_url):
        try:
            set_qr_enabled(principal, True)
            st.success("QR codes activés pour les prochaines attestations.")
            st.rerun()
        except (ValueError, PermissionDenied) as error:
            st.error(str(error))
if cfg.tested_at:
    st.caption(f"Dernier test réussi : {cfg.tested_at}")

if cfg.base_url:
    with st.expander("QR d'essai à scanner avant la mise en production", icon=":material/qr_code_scanner:"):
        sample_url = build_verification_url(cfg.base_url, "TEST-QR-NON-EMIS-0000")
        st.image(create_qr_png(sample_url), width=180)
        st.caption(f"Contenu : {sample_url} — doit ouvrir la page publique et afficher « Attestation non reconnue ».")
