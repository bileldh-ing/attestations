import pandas as pd
import streamlit as st

from database.models import ROLE_LABELS
from services import user_service
from services.permissions import PermissionDenied
from services.session import require_page
from services.url_service import invitation_url

principal = require_page("users.manage")


def show_link(token: str, title: str) -> None:
    st.session_state.admin_last_link = (title, invitation_url(token))


def act(fn, *args, success: str = ""):
    try:
        result = fn(principal, *args)
    except (ValueError, PermissionDenied) as error:
        st.error(str(error))
        return None
    if success:
        st.toast(success, icon=":material/check:")
    return result


link = st.session_state.pop("admin_last_link", None)
if link:
    with st.container(border=True):
        st.markdown(f"**{link[0]}** — lien à usage unique, valable 24 h. Il ne sera plus affiché :")
        st.code(link[1], language=None, wrap_lines=True)
        st.caption("Transmettez-le à la personne par un canal de confiance. Seule son empreinte est conservée.")

with st.expander("Inviter un utilisateur", icon=":material/person_add:", expanded=not link):
    with st.form("invite_form", clear_on_submit=True):
        c1, c2, c3 = st.columns([3, 3, 2])
        email = c1.text_input("Adresse e-mail")
        name = c2.text_input("Nom affiché")
        role = c3.selectbox("Rôle", list(ROLE_LABELS), index=list(ROLE_LABELS).index("operator"), format_func=ROLE_LABELS.get)
        if st.form_submit_button("Créer l'invitation", type="primary", icon=":material/send:"):
            token = None
            try:
                token = user_service.create_invitation(principal, email=email, display_name=name, role=role)
            except (ValueError, PermissionDenied) as error:
                st.error(str(error))
            if token:
                show_link(token, f"Invitation pour {email.strip().lower()}")
                st.rerun()

users = user_service.list_users(principal)
st.subheader(f"Utilisateurs ({len(users)})", anchor=False)
st.dataframe(pd.DataFrame([{
    "Nom": u["display_name"], "E-mail": u["email"], "Rôle": ROLE_LABELS.get(u["role"], u["role"]),
    "Statut": "Actif" if u["is_active"] else "Désactivé",
    "Mot de passe": "Défini" if u["has_password"] else "En attente",
    "Créé le": u["created_at"].strftime("%d/%m/%Y") if u["created_at"] else "",
    "Dernière connexion": u["last_login_at"].strftime("%d/%m/%Y %H:%M") if u["last_login_at"] else "—",
    "Sessions": u["active_sessions"],
} for u in users]), hide_index=True, width="stretch", alt="Liste des utilisateurs")

st.subheader("Gérer un compte", anchor=False)
by_label = {f"{u['display_name'] or u['email']} — {u['email']}": u for u in users}
choice = st.selectbox("Utilisateur", list(by_label))
user = by_label[choice]
is_self = user["id"] == principal.id
c1, c2, c3, c4 = st.columns(4)
new_role = c1.selectbox("Rôle", list(ROLE_LABELS), index=list(ROLE_LABELS).index(user["role"]), format_func=ROLE_LABELS.get,
                        key=f"role_{user['id']}")
if c1.button("Appliquer le rôle", key=f"apply_role_{user['id']}", disabled=new_role == user["role"]):
    act(user_service.change_role, user["id"], new_role, success="Rôle modifié, sessions révoquées.")
    st.rerun()
if user["is_active"]:
    if c2.button("Désactiver", key=f"deact_{user['id']}", icon=":material/person_off:", disabled=is_self):
        act(user_service.set_active, user["id"], False, success="Compte désactivé.")
        st.rerun()
else:
    if c2.button("Réactiver", key=f"act_{user['id']}", icon=":material/person_check:"):
        act(user_service.set_active, user["id"], True, success="Compte réactivé.")
        st.rerun()
if c3.button("Forcer la réinitialisation", key=f"reset_{user['id']}", icon=":material/lock_reset:", disabled=is_self):
    token = act(user_service.force_password_reset, user["id"])
    if token:
        show_link(token, f"Lien de réinitialisation pour {user['email']}")
        st.rerun()
if c4.button("Révoquer les sessions", key=f"revoke_{user['id']}", icon=":material/logout:"):
    count = act(user_service.revoke_sessions, user["id"])
    if count is not None:
        st.success(f"{count} session(s) révoquée(s).")
if is_self:
    st.caption("Vous ne pouvez pas désactiver ni réinitialiser votre propre compte depuis cette page (utilisez « Mon compte »).")

st.subheader("Invitations récentes", anchor=False)
invitations = user_service.list_invitations(principal)
if invitations:
    st.dataframe(pd.DataFrame([{
        "E-mail": i["email"], "Type": "Invitation" if i["purpose"] == "invite" else "Réinitialisation",
        "Rôle": ROLE_LABELS.get(i["role"], i["role"]), "État": i["state"],
        "Expire le": i["expires_at"].strftime("%d/%m/%Y %H:%M"),
    } for i in invitations]), hide_index=True, width="stretch")
    pending = {f"{i['email']} ({i['state']}, #{i['id']})": i for i in invitations if i["state"] in {"En attente", "Expirée"}}
    if pending:
        p1, p2, p3 = st.columns([3, 1, 1])
        sel = p1.selectbox("Invitation", list(pending), label_visibility="collapsed")
        if p2.button("Renvoyer", icon=":material/refresh:"):
            token = act(user_service.resend_invitation, pending[sel]["id"])
            if token:
                show_link(token, f"Nouveau lien pour {pending[sel]['email']}")
                st.rerun()
        if p3.button("Révoquer", icon=":material/cancel:"):
            act(user_service.revoke_invitation, pending[sel]["id"], success="Invitation révoquée.")
            st.rerun()
else:
    st.caption("Aucune invitation.")
