import streamlit as st

from components.theme import badge, empty_state
from services.attestation_service import generation_file, list_history
from services.permissions import PermissionDenied, can
from services.session import require_page

principal = require_page("history.view_own")
generations = list_history(principal)
st.caption("Toutes les générations de la plateforme." if can(principal, "history.view_all") else "Vos générations.")
if not generations:
    empty_state("Aucune génération enregistrée", "Les lots de PDF générés apparaîtront ici.")
    st.stop()

STATUS = {"completed": ("Terminé", "green"), "partial": ("Partiel", ""), "failed": ("Échec", "red"), "running": ("En cours", "grey")}
for row in generations:
    with st.container(border=True):
        c1, c2, c3 = st.columns([3, 2, 2])
        label, tone = STATUS.get(row["status"], (row["status"], "grey"))
        c1.html(f"<b>{row['template_name']}</b> {badge(label, tone)}")
        c1.caption(f"{row['created_at']} — {row['source_name']}")
        c2.metric("Personnes", row["people_count"])
        c3.metric("PDF", row["pdf_count"], delta=f"-{row['error_count']} échec(s)" if row["error_count"] else None,
                  delta_color="inverse")
        buttons = st.columns(3)
        for column, kind, label_text, mime, name in (
            (buttons[0], "zip", "Télécharger le ZIP", "application/zip", "attestations.zip"),
            (buttons[1], "combined", "PDF regroupé", "application/pdf", "attestations_regroupees.pdf"),
            (buttons[2], "errors", "Rapport d'erreurs", "text/csv", "rapport_erreurs.csv"),
        ):
            try:
                path = generation_file(principal, row["id"], kind)
            except (FileNotFoundError, PermissionDenied):
                continue
            column.download_button(label_text, data=path.read_bytes(), file_name=name, mime=mime,
                                   key=f"{kind}_{row['id']}", width="stretch")
