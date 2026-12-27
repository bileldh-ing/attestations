import json

import pandas as pd
import streamlit as st

from database import db
from services import audit_service
from services.session import require_page

principal = require_page("audit.view")
action = st.text_input("Filtrer par action (ex. user.invited, attestation.revoked)", key="audit_filter")
with db.session_scope() as session:
    entries = audit_service.list_entries(session, action=action.strip())
    rows = [{"Date (UTC)": e.created_at.strftime("%d/%m/%Y %H:%M:%S"), "Acteur": e.actor_email or "—", "Action": e.action,
             "Cible": f"{e.target_type}:{e.target_id}" if e.target_type else "",
             "Détails": ", ".join(f"{k}={v}" for k, v in json.loads(e.metadata_json or "{}").items())} for e in entries]
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", alt="Journal d'audit")
st.caption("Le journal ne contient jamais de mot de passe, de jeton de session, d'invitation ou de QR.")
