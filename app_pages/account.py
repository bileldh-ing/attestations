import streamlit as st

from components.auth_forms import change_password_form
from services.session import current_principal

principal = current_principal()
if principal is None:
    st.warning("Votre session a expiré. Reconnectez-vous.")
    st.stop()

if principal.must_change_password:
    st.warning("Un changement de mot de passe est requis avant d'accéder à l'application.", icon=":material/lock_reset:")

with st.container(border=True):
    c1, c2, c3 = st.columns(3)
    c1.markdown(f"**Nom**  \n{principal.display_name}")
    c2.markdown(f"**E-mail**  \n{principal.email}")
    c3.markdown(f"**Rôle**  \n{principal.role_label}")

change_password_form()
st.caption("Changer de mot de passe ferme toutes vos autres sessions.")
