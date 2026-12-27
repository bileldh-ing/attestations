import streamlit as st

from components.theme import empty_state, hero
from database import db
from database.repositories import attestations as attestation_repo
from services.attestation_service import list_history
from services.permissions import can
from services.session import require_page
from services.template_studio_service import list_templates
from services.verification_service import get_config

principal = require_page("history.view_own")
first_name = principal.display_name.split(" ")[0] if principal.display_name else ""
hero(f"Bonjour {first_name}".strip(), "Importez vos données, choisissez un modèle, prévisualisez puis émettez des attestations vérifiables.",
     badge=principal.role_label)

templates = list_templates(principal)
generations = list_history(principal)
total_generated = sum(row["pdf_count"] for row in generations)
data_df = st.session_state.get("data_df")
data_sheets = st.session_state.get("data_sheets", {})
people_loaded = sum(len(df) for df in data_sheets.values()) if data_sheets else (len(data_df) if data_df is not None else 0)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Modèles disponibles", len(templates), border=True)
c2.metric("Générations", len(generations), border=True)
c3.metric("PDF émis", total_generated, border=True)
c4.metric("Personnes chargées", people_loaded, border=True)

if can(principal, "attestation.list_all"):
    with db.session_scope() as session:
        counts = attestation_repo.counts_by_status(session)
    cfg = get_config()
    a1, a2, a3 = st.columns(3)
    a1.metric("Attestations valides", counts.get("issued", 0), border=True)
    a2.metric("Révoquées", counts.get("revoked", 0), border=True)
    a3.metric("QR de vérification", "Actifs" if cfg.active else "Désactivés", border=True)

st.subheader("Démarrage rapide", anchor=False)
steps = st.columns(3)
with steps[0].container(border=True):
    st.markdown("**1. Importer les personnes**")
    st.caption("Fichier XLSX, XLS, CSV ou lien Google Drive partagé.")
    if st.button("Importer un fichier", icon=":material/upload_file:", width="stretch"):
        st.switch_page("app_pages/import_data.py")
with steps[1].container(border=True):
    st.markdown("**2. Choisir et ajuster un modèle**")
    st.caption("24 modèles professionnels, éditeur visuel, import HTML.")
    if st.button("Ouvrir le Template Studio", icon=":material/library_books:", width="stretch"):
        st.switch_page("app_pages/templates.py")
with steps[2].container(border=True):
    st.markdown("**3. Prévisualiser et générer**")
    st.caption("Aperçu identique au PDF, émission par lot, ZIP et PDF unique.")
    if st.button("Générer les PDF", icon=":material/picture_as_pdf:", width="stretch"):
        st.switch_page("app_pages/generate.py")

st.subheader("Activité récente", anchor=False)
if generations:
    st.dataframe([{"Date": r["created_at"], "Modèle": r["template_name"], "Source": r["source_name"],
                   "Personnes": r["people_count"], "PDF": r["pdf_count"], "Échecs": r["error_count"]} for r in generations[:8]],
                 hide_index=True, alt="Activité récente des générations")
else:
    empty_state("Aucune génération pour l'instant", "Vos lots de PDF apparaîtront ici.")
