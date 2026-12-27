import streamlit as st

from components.auth_forms import accept_invitation_form
from services.auth_service import INVALID_LINK_ERROR, find_valid_invitation

token = st.query_params.get("token", "").strip()
invitation = find_valid_invitation(token) if token else None
if invitation is None:
    st.title("Activation du compte", anchor=False)
    st.error(INVALID_LINK_ERROR + " Demandez un nouveau lien à votre administrateur.", icon=":material/link_off:")
    st.stop()

accept_invitation_form(
    token,
    email=invitation["email"],
    display_name=invitation["display_name"],
    purpose=invitation["purpose"],
)
