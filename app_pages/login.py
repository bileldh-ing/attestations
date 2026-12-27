import streamlit as st

from components.auth_forms import login_form

login_form()
left, center, right = st.columns([1, 2, 1])
with center:
    st.page_link("app_pages/verify.py", label="Vérifier une attestation sans compte", icon=":material/verified:")
