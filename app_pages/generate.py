import streamlit as st

from components.theme import empty_state
from services.attestation_service import generate_batch
from services.data_service import get_data_for_template
from services.permissions import PermissionDenied
from services.render_service import RenderError
from services.session import require_page
from services.template_studio_service import get_template
from services.verification_service import get_config

principal = require_page("attestation.generate")

template_id = st.session_state.get("selected_template_id")
template = get_template(principal, template_id) if template_id else None
if template is None:
    empty_state("Aucun modèle sélectionné", "Choisissez un modèle dans le Template Studio avant de générer.")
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
st.markdown(f"Modèle : **{template['name']}** · {len(df)} personne(s) disponibles")

indices = st.multiselect(
    "Personnes sélectionnées",
    options=list(range(len(df))),
    format_func=lambda i: " / ".join(str(v) for v in df.iloc[i].values[:3]),
    default=list(range(min(len(df), 100))),
)
c1, c2 = st.columns([3, 1])
filename_pattern = c1.text_input("Convention de nommage", value="Attestation_{{NOM}}_{{PRENOM}}")
combined = c2.toggle("PDF unique en plus", help="Crée aussi un PDF regroupant toutes les attestations.")

cfg = get_config()
if cfg.active:
    st.success(f"QR codes actifs : chaque attestation pointera vers {cfg.base_url}/verify.", icon=":material/qr_code_2:")
else:
    st.info("Les QR codes sont désactivés : les PDF seront générés sans QR. Un administrateur peut les activer dans "
            "Paramètres → Vérification des attestations, une fois l'URL publique HTTPS testée.", icon=":material/info:")

if st.button("Générer les attestations", icon=":material/play_arrow:", type="primary", disabled=not indices):
    bar = st.progress(0.0, text="Préparation du moteur de rendu…")
    try:
        result = generate_batch(principal, template_id, df, indices, mappings=mappings, fixed_values=fixed_values,
                                filename_pattern=filename_pattern, combined=combined,
                                source_name=st.session_state.get("data_source_name", "Inconnu"),
                                progress=lambda value, text: bar.progress(value, text=text))
    except (RenderError, FileNotFoundError, ValueError, PermissionDenied) as error:
        st.error(str(error))
        st.stop()
    bar.empty()
    if result.pdf_paths:
        st.success(f"{len(result.pdf_paths)} attestation(s) émise(s).", icon=":material/task_alt:")
    if result.failures:
        st.warning(f"{len(result.failures)} ligne(s) en échec : aucun numéro n'a été validé pour ces lignes. "
                   "Téléchargez le rapport d'erreurs.")
        st.download_button("Télécharger le rapport d'erreurs (CSV)", data=result.error_report.read_bytes(),
                           file_name="rapport_erreurs.csv", mime="text/csv")
    if result.zip_path:
        st.download_button("Télécharger toutes les attestations (ZIP)", data=result.zip_path.read_bytes(),
                           file_name="attestations.zip", mime="application/zip", width="stretch", type="primary")
    if result.combined_path:
        st.download_button("Télécharger le PDF regroupé", data=result.combined_path.read_bytes(),
                           file_name="attestations_regroupees.pdf", mime="application/pdf", width="stretch")
    if result.pdf_paths:
        with st.expander("Télécharger les attestations individuelles"):
            for path in result.pdf_paths:
                st.download_button(path.name, data=path.read_bytes(), file_name=path.name, mime="application/pdf",
                                   key=f"pdf_{path.name}_{result.generation_id}")
