"""Gestion des utilisateurs par l'administrateur (création, invitations, rôles, activation)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select

import config as app_config
from database import db
from database.models import ROLE_ADMIN, ROLES, AuthSession, User, UserInvitation, utcnow
from services import audit_service
from services.auth_service import revoke_user_sessions
from services.permissions import PermissionDenied, Principal, require
from services.security import new_token, normalize_email, token_hash


def _audit(s, actor: Principal, action: str, user_id: Any, **metadata: Any) -> None:
    audit_service.record(s, actor_id=actor.id, actor_email=actor.email, action=action,
                         target_type="user", target_id=user_id, metadata=metadata)


def list_users(actor: Principal) -> list[dict[str, Any]]:
    require(actor, "users.manage")
    with db.session_scope() as s:
        active_sessions = dict(s.execute(
            select(AuthSession.user_id, func.count()).where(
                AuthSession.revoked_at.is_(None), AuthSession.expires_at > utcnow()).group_by(AuthSession.user_id)).all())
        users = s.scalars(select(User).order_by(User.created_at)).all()
        return [{
            "id": u.id, "email": u.email, "display_name": u.display_name, "role": u.role,
            "is_active": u.is_active, "must_change_password": u.must_change_password,
            "has_password": bool(u.password_hash), "created_at": u.created_at, "last_login_at": u.last_login_at,
            "locked_until": u.locked_until, "active_sessions": active_sessions.get(u.id, 0),
        } for u in users]


def list_invitations(actor: Principal) -> list[dict[str, Any]]:
    require(actor, "users.manage")
    with db.session_scope() as s:
        rows = s.scalars(select(UserInvitation).order_by(UserInvitation.id.desc()).limit(100)).all()
        now = utcnow()
        result = []
        for inv in rows:
            state = ("Utilisée" if inv.used_at else "Révoquée" if inv.revoked_at
                     else "Expirée" if inv.expires_at <= now else "En attente")
            result.append({"id": inv.id, "email": inv.email, "role": inv.role, "purpose": inv.purpose,
                           "created_at": inv.created_at, "expires_at": inv.expires_at, "state": state})
        return result


def _issue_link(s, actor: Principal, *, email: str, display_name: str, role: str, purpose: str,
                user_id: int | None) -> str:
    # Une seule invitation active par adresse et par usage.
    for previous in s.scalars(select(UserInvitation).where(
            UserInvitation.email == email, UserInvitation.purpose == purpose,
            UserInvitation.used_at.is_(None), UserInvitation.revoked_at.is_(None))):
        previous.revoked_at = utcnow()
    raw = new_token(32)
    s.add(UserInvitation(email=email, display_name=display_name, role=role, purpose=purpose,
                         token_hash=token_hash(raw), user_id=user_id, created_by=actor.id, created_at=utcnow(),
                         expires_at=utcnow() + timedelta(hours=app_config.INVITATION_TTL_HOURS)))
    s.flush()
    return raw


def create_invitation(actor: Principal, *, email: str, display_name: str = "", role: str = "operator") -> str:
    """Crée une invitation à usage unique. Retourne le jeton brut (affiché une seule fois)."""
    require(actor, "users.manage")
    if role not in ROLES:
        raise ValueError("Rôle invalide.")
    if role == ROLE_ADMIN and not actor.is_admin:
        raise PermissionDenied("Seul un administrateur peut créer un administrateur.")
    normalized = normalize_email(email)
    with db.session_scope() as s:
        existing = s.scalars(select(User).where(User.email == normalized)).first()
        if existing is not None and existing.password_hash:
            raise ValueError("Un compte actif existe déjà pour cette adresse.")
        raw = _issue_link(s, actor, email=normalized, display_name=display_name.strip()[:200], role=role,
                          purpose="invite", user_id=existing.id if existing else None)
        _audit(s, actor, "user.invited", existing.id if existing else normalized, role=role)
        return raw


def revoke_invitation(actor: Principal, invitation_id: int) -> None:
    require(actor, "users.manage")
    with db.session_scope() as s:
        invitation = s.get(UserInvitation, invitation_id)
        if invitation is None or invitation.used_at:
            raise ValueError("Invitation introuvable ou déjà utilisée.")
        invitation.revoked_at = utcnow()
        audit_service.record(s, actor_id=actor.id, actor_email=actor.email, action="user.invitation_revoked",
                             target_type="invitation", target_id=invitation_id)


def resend_invitation(actor: Principal, invitation_id: int) -> str:
    require(actor, "users.manage")
    with db.session_scope() as s:
        invitation = s.get(UserInvitation, invitation_id)
        if invitation is None or invitation.used_at:
            raise ValueError("Invitation introuvable ou déjà utilisée.")
        raw = _issue_link(s, actor, email=invitation.email, display_name=invitation.display_name,
                          role=invitation.role, purpose=invitation.purpose, user_id=invitation.user_id)
        audit_service.record(s, actor_id=actor.id, actor_email=actor.email, action="user.invitation_resent",
                             target_type="invitation", target_id=invitation_id)
        return raw


def _active_admin_count(s) -> int:
    return int(s.scalar(select(func.count()).select_from(User).where(
        User.role == ROLE_ADMIN, User.is_active.is_(True))) or 0)


def _get_user(s, user_id: int) -> User:
    user = s.get(User, user_id)
    if user is None:
        raise ValueError("Utilisateur introuvable.")
    return user


def set_active(actor: Principal, user_id: int, active: bool) -> None:
    require(actor, "users.manage")
    with db.session_scope(immediate=True) as s:
        user = _get_user(s, user_id)
        if not active and user.role == ROLE_ADMIN and user.is_active and _active_admin_count(s) <= 1:
            raise ValueError("Impossible de désactiver le dernier administrateur actif.")
        user.is_active = active
        if not active:
            revoke_user_sessions(s, user.id)
        _audit(s, actor, "user.activated" if active else "user.deactivated", user.id)


def change_role(actor: Principal, user_id: int, role: str) -> None:
    require(actor, "users.manage")
    if role not in ROLES:
        raise ValueError("Rôle invalide.")
    with db.session_scope(immediate=True) as s:
        user = _get_user(s, user_id)
        if user.role == role:
            return
        if user.role == ROLE_ADMIN and user.is_active and _active_admin_count(s) <= 1:
            raise ValueError("Impossible de rétrograder le dernier administrateur actif.")
        previous = user.role
        user.role = role
        revoke_user_sessions(s, user.id)
        _audit(s, actor, "user.role_changed", user.id, previous=previous, role=role)


def force_password_reset(actor: Principal, user_id: int) -> str:
    """Invalide le mot de passe et les sessions, retourne un lien de réinitialisation à usage unique."""
    require(actor, "users.manage")
    with db.session_scope() as s:
        user = _get_user(s, user_id)
        if not user.is_active:
            raise ValueError("Réactivez le compte avant de réinitialiser son mot de passe.")
        user.password_hash = None  # l'ancien mot de passe ne fonctionne plus
        user.must_change_password = True
        revoke_user_sessions(s, user.id)
        raw = _issue_link(s, actor, email=user.email, display_name=user.display_name, role=user.role,
                          purpose="reset", user_id=user.id)
        _audit(s, actor, "user.password_reset_forced", user.id)
        return raw


def revoke_sessions(actor: Principal, user_id: int) -> int:
    require(actor, "users.manage")
    with db.session_scope() as s:
        _get_user(s, user_id)
        count = revoke_user_sessions(s, user_id, except_session_id=actor.session_id if actor.id == user_id else None)
        _audit(s, actor, "user.sessions_revoked", user_id, count=count)
        return count


def update_display_name(actor: Principal, user_id: int, display_name: str) -> None:
    require(actor, "users.manage")
    with db.session_scope() as s:
        user = _get_user(s, user_id)
        user.display_name = display_name.strip()[:200]
        _audit(s, actor, "user.renamed", user_id)
