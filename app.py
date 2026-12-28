import html
import logging

import streamlit as st

import config as app_config
from components.theme import apply_theme
from database.db import ensure_schema_ready
from services.permissions import can
from services.session import current_principal, isolate_session_data

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

st.set_page_config(
    page_title="Attestations universitaires",
    page_icon=":material/description:",
    layout="wide",
)

app_config.ensure_directories()
try:
    ensure_schema_ready()
except RuntimeError as error:
    st.error(str(error))
    st.stop()

apply_theme()
principal = current_principal()
isolate_session_data(principal)

verify_page = st.Page("app_pages/verify.py", title="Vérifier une attestation", icon=":material/verified:", url_path="verify")
invitation_page = st.Page("app_pages/invitation.py", title="Activation du compte", icon=":material/key:", url_path="invitation",
                          visibility="hidden")

skip_title_pages = {invitation_page}
if principal is None:
    login_page = st.Page("app_pages/login.py", title="Connexion", icon=":material/login:", url_path="login", default=True)
    skip_title_pages.add(login_page)
    pages = {
        "": [
            login_page,
            verify_page,
            invitation_page,
        ]
    }
elif principal.must_change_password:
    pages = {"": [
        st.Page("app_pages/account.py", title="Mon compte", icon=":material/person:", url_path="account", default=True),
        verify_page,
    ]}
else:
    pages = {
        "": [
            st.Page("app_pages/dashboard.py", title="Tableau de bord", icon=":material/dashboard:", url_path="dashboard", default=True),
            st.Page("app_pages/import_data.py", title="Importation Excel", icon=":material/upload_file:", url_path="import"),
        ],
        "Publipostage": [
            st.Page("app_pages/templates.py", title="Template Studio", icon=":material/library_books:", url_path="templates"),
            st.Page("app_pages/preview.py", title="Prévisualisation", icon=":material/preview:", url_path="preview"),
            st.Page("app_pages/generate.py", title="Génération PDF", icon=":material/picture_as_pdf:", url_path="generate"),
        ],
        "Vérification": [verify_page],
        "Suivi": [
            st.Page("app_pages/history.py", title="Historique", icon=":material/history:", url_path="history"),
            st.Page("app_pages/attestations.py", title="Registre des attestations", icon=":material/fact_check:", url_path="registry"),
        ],
    }
    if can(principal, "settings.manage") or can(principal, "users.manage"):
        admin_pages = []
        if can(principal, "settings.manage"):
            admin_pages.append(st.Page("app_pages/settings.py", title="Paramètres", icon=":material/settings:", url_path="settings"))
        if can(principal, "users.manage"):
            admin_pages.append(st.Page("app_pages/admin_users.py", title="Utilisateurs", icon=":material/group:", url_path="users"))
        if can(principal, "audit.view"):
            admin_pages.append(st.Page("app_pages/admin_audit.py", title="Journal d'audit", icon=":material/policy:", url_path="audit"))
        pages["Administration"] = admin_pages
    pages["Compte"] = [st.Page("app_pages/account.py", title="Mon compte", icon=":material/person:", url_path="account")]

page = st.navigation(pages, position="sidebar")

with st.sidebar:
    if principal is not None:
        from components.auth_forms import logout_button

        st.html(
            f'<div class="att-user"><b>{html.escape(principal.display_name)}</b>'
            f'<span>{html.escape(principal.email)} · {html.escape(principal.role_label)}</span></div>'
        )
        logout_button()

if page not in skip_title_pages:
    st.title(page.title, anchor=False)
page.run()
