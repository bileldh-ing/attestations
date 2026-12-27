"""Identité de l'utilisateur dans Streamlit (revalidée à chaque exécution)."""
from __future__ import annotations

import streamlit as st

import config as app_config
from services import auth_service
from services.permissions import PermissionDenied, Principal, can

SESSION_DATA_KEYS = ("data_df", "data_sheets", "data_source_name", "field_mappings", "fixed_values")


def current_principal() -> Principal | None:
    try:
        token = st.context.cookies.get(app_config.SESSION_COOKIE_NAME)
    except Exception:  # hors contexte Streamlit (tests)
        token = None
    return auth_service.validate_session(token)


def isolate_session_data(principal: Principal | None) -> None:
    """Les données importées restent liées à l'utilisateur qui les a chargées."""
    owner = st.session_state.get("data_owner_id")
    current = principal.id if principal else None
    if owner != current:
        for key in SESSION_DATA_KEYS:
            st.session_state.pop(key, None)
        st.session_state["data_owner_id"] = current
    st.session_state.setdefault("data_df", None)
    st.session_state.setdefault("data_sheets", {})
    st.session_state.setdefault("data_source_name", "")
    st.session_state.setdefault("field_mappings", {})
    st.session_state.setdefault("fixed_values", {})
    st.session_state.setdefault("selected_template_id", None)
    st.session_state.setdefault("missing_rule", "Conserver vide")


def require_page(permission: str) -> Principal:
    """À appeler en tête de chaque page protégée : arrête le rendu si l'accès est refusé."""
    principal = current_principal()
    if principal is None:
        st.warning("Votre session a expiré. Reconnectez-vous.", icon=":material/lock:")
        st.stop()
    if principal.must_change_password or not can(principal, permission):
        st.error("Accès refusé : cette page n'est pas disponible pour votre rôle.", icon=":material/block:")
        st.stop()
    return principal


def handle_permission_error(error: PermissionDenied) -> None:
    st.error(str(error), icon=":material/block:")
    st.stop()
