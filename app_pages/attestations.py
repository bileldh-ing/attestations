import pandas as pd
import streamlit as st

from components.theme import empty_state
from services.attestation_service import list_attestations, revoke_attestation
from services.permissions import PermissionDenied, can
from services.session import require_page

principal = require_page("history.view_own")
STATUS_LABELS = {"issued": "Émise", "revoked": "Révoquée", "failed": "Échec", "pending": "En attente", "void": "Annulée"}

c1, c2 = st.columns([3, 1])
query = c1.text_input("Rechercher un numéro de série", icon=":material/search:", placeholder="ATT-2026-…")
status = c2.selectbox("Statut", ["", *STATUS_LABELS], format_func=lambda s: STATUS_LABELS.get(s, "Tous"))
rows = list_attestations(principal, query=query, status=status)
if not rows:
    empty_state("Aucune attestation", "Les attestations émises apparaîtront ici.")
    st.stop()

table = pd.DataFrame([{
    "Numéro": r["serial_number"], "Modèle": r["template_name"], "Statut": STATUS_LABELS.get(r["status"], r["status"]),
    "Émise le": r["issued_at"] or "", "Révoquée le": r["revoked_at"] or "", "Motif": r["revocation_reason"] or r["failure_reason"] or "",
} for r in rows])
st.dataframe(table, hide_index=True, width="stretch", alt="Registre des attestations (aucune donnée personnelle)")
st.caption("Le registre ne contient aucune donnée personnelle des titulaires.")

if can(principal, "attestation.revoke"):
    st.subheader("Révoquer une attestation", anchor=False)
    issued = {r["serial_number"]: r["id"] for r in rows if r["status"] == "issued"}
    if not issued:
        st.caption("Aucune attestation émise dans la sélection.")
    else:
        with st.form("revoke_form"):
            serial = st.selectbox("Attestation", list(issued))
            reason = st.text_area("Motif (visible lors de la vérification publique)", max_chars=300,
                                  placeholder="Ex. : erreur matérielle, document remplacé par ATT-2026-000145")
            confirm = st.checkbox("Je confirme la révocation : le QR de ce document affichera « révoquée ».")
            if st.form_submit_button("Révoquer", type="primary", icon=":material/block:"):
                if not confirm:
                    st.error("Cochez la confirmation pour révoquer.")
                else:
                    try:
                        revoke_attestation(principal, issued[serial], reason)
                        st.success(f"{serial} est révoquée. L'action est enregistrée dans le journal d'audit.")
                    except (ValueError, PermissionDenied) as error:
                        st.error(str(error))
