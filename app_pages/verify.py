"""Vérification publique — aucune connexion requise, aucune donnée personnelle affichée."""
import html

import streamlit as st

from components.qr_scanner import qr_scanner
from services.verification_service import (
    QRContentError,
    VerificationResult,
    allowed_verification_bases,
    extract_token_from_qr,
    verify_from_image,
    verify_token,
)


def show_result(result: VerificationResult) -> None:
    fields = "".join(f"<dt>{html.escape(k)}</dt><dd>{html.escape(str(v))}</dd>" for k, v in result.public_fields().items())
    if result.outcome == "verified":
        st.html(f'<div class="att-verify ok" role="status"><h3>✓ Attestation authentique</h3>'
                f'<p>Cette attestation a bien été émise par la plateforme et n\'a pas été révoquée.</p><dl>{fields}</dl></div>')
    elif result.outcome == "revoked":
        st.html(f'<div class="att-verify bad" role="alert"><h3>✕ Attestation révoquée</h3>'
                f'<p>Ce document a été émis puis révoqué par l\'établissement. Il ne doit plus être accepté.</p><dl>{fields}</dl></div>')
    elif result.outcome in {"failed", "pending"}:
        st.html('<div class="att-verify bad" role="alert"><h3>✕ Attestation non valide</h3>'
                '<p>Ce numéro n\'a jamais été émis de façon valide (génération interrompue ou annulée).</p></div>')
    else:
        st.html('<div class="att-verify bad" role="alert"><h3>✕ Attestation non reconnue</h3>'
                '<p>Aucune attestation ne correspond à ce code. Vérifiez que vous avez scanné le QR du document original.</p></div>')
    st.caption("Aucune donnée personnelle du titulaire n'est affichée sur cette page.")


def neutral(message: str) -> None:
    st.html(f'<div class="att-verify neutral" role="status"><h3>Lecture impossible</h3><p>{html.escape(message)}</p></div>')


token = st.query_params.get("token", "").strip()
if token:
    show_result(verify_token(token, channel="url"))
    if st.button("Vérifier une autre attestation", icon=":material/restart_alt:"):
        st.query_params.clear()
        st.rerun()
    st.stop()

st.markdown("Contrôlez l'authenticité d'une attestation en scannant son QR code ou en important une photo du document.")

camera_tab, upload_tab = st.tabs([":material/photo_camera: Scanner avec la caméra", ":material/image: Importer une photo"])

with camera_tab:
    st.caption("Nécessite HTTPS et l'autorisation d'accès à la caméra. Le QR est d'abord décodé, puis vérifié ici même : aucun lien n'est ouvert automatiquement.")
    decoded = qr_scanner(key="verify_scanner")
    if decoded:
        try:
            show_result(verify_token(extract_token_from_qr(decoded, allowed_bases=allowed_verification_bases()), channel="camera"))
        except QRContentError as error:
            neutral(str(error))

with upload_tab:
    upload = st.file_uploader("Photo ou scan de l'attestation", type=["png", "jpg", "jpeg", "webp", "pdf"],
                              help="8 Mo maximum. L'image est analysée en mémoire et n'est pas conservée.")
    if upload is not None:
        with st.spinner("Lecture du QR code…"):
            state, result, message = verify_from_image(upload.getvalue(), upload.name)
        if state == "ok" and result is not None:
            show_result(result)
        else:
            neutral(message)
