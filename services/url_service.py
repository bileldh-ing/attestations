"""URL publique de l'application (liens d'invitation, vérification)."""
from __future__ import annotations

from urllib.parse import urlsplit

import config as app_config


def public_base_url() -> str:
    from services.verification_service import get_config

    cfg = get_config()
    if cfg.base_url:
        return cfg.base_url.rstrip("/")
    if app_config.PUBLIC_BASE_URL:
        return app_config.PUBLIC_BASE_URL.rstrip("/")
    try:
        import streamlit as st

        parts = urlsplit(st.context.url)
        return f"{parts.scheme}://{parts.netloc}"
    except Exception:
        return "http://localhost:8501"


def invitation_url(token: str) -> str:
    return f"{public_base_url()}/invitation?token={token}"
