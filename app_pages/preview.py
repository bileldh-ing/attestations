import pandas as pd
import streamlit as st

from components.theme import empty_state
from services.attestation_service import preview
from services.data_service import get_data_for_template
from services.permissions import PermissionDenied
from services.render_service import RenderError
from services.session import require_page
from services.template_studio_service import get_template

principal = require_page("template.use")

template_id = st.session_state.get("selected_template_id")
template = get_template(principal, template_id) if template_id else None
if template is None:
    empty_state("Aucun modèle sélectionné", "Choisissez d'abord un modèle dans le Template Studio.")
    if st.button("Ouvrir le Template Studio", icon=":material/library_books:"):
        st.switch_page("app_pages/templates.py")
    st.stop()

try:
    df = get_data_for_template(st.session_state.get("data_sheets", {}), template["name"], st.session_state.get("data_df"))
except ValueError as error:
    st.error(str(error))
    st.stop()
if df is None:
    st.error(f"Aucune feuille Excel ne correspond au modèle « {template['name']} ».")
    st.stop()

mappings = st.session_state.get("field_mappings", {})
fixed_values = st.session_state.get("fixed_values", {})
labels = [f"{index + 1} — " + " / ".join(str(v) for v in row.values[:3]) for index, (_i, row) in enumerate(df.iterrows())]
selected_label = st.selectbox("Personne à prévisualiser", labels)
row = df.iloc[labels.index(selected_label)]

try:
    with st.spinner("Rendu Chromium…"):
        png, pdf, values = preview(principal, template_id, row, mappings, fixed_values)
except (RenderError, FileNotFoundError, ValueError, PermissionDenied) as error:
    st.error(str(error))
    st.stop()

left, right = st.columns([3, 2])
with left:
    st.subheader("Rendu", anchor=False)
    st.image(png, caption="Aperçu Chromium — identique au PDF émis", width="stretch")
with right:
    st.subheader("PDF", anchor=False)
    st.pdf(pdf, height=640)
    st.caption("Le numéro « APERÇU » et le QR d'exemple sont remplacés par les vrais à l'émission.")

st.subheader("Données utilisées", anchor=False)
st.dataframe(pd.DataFrame({"Champ": list(values.keys()), "Valeur": list(values.values())}), hide_index=True,
             alt="Champs utilisés pour la personne sélectionnée")
