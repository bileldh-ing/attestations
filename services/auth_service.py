"""Authentification locale : identifiants e-mail/mot de passe et sessions serveur.

* Mots de passe : Argon2id (``services.security``).
* Session : jeton opaque aléatoire de 32 octets dans un cookie HttpOnly ; seule son
  empreinte SHA-256 est stockée. Expiration (8 h par défaut) et révocation serveur.
* Anti-bruteforce : fenêtres glissantes par adresse e-mail et par IP, messages
  d'échec génériques (pas d'énumération des comptes).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, select, update

import config as app_config
from database import db
from database.models import (
    ROLE_ADMIN,
    ROLES,
    AuthSession,
    LoginAttempt,
    User,
    UserInvitation,
    utcnow,
)
from services import audit_service
from services.permissions import Principal
from services.security import (
    hash_password,
    needs_rehash,
    new_token,
    normalize_email,
    token_hash,
    validate_password,
    verify_password,
)

logger = logging.getLogger("attestations.auth")

GENERIC_LOGIN_ERROR = "Identifiants invalides ou compte indisponible."
RATE_LIMIT_ERROR = "Trop de tentatives. Réessayez dans quelques minutes."
INVALID_LINK_ERROR = "Ce lien est invalide, expiré ou déjà utilisé."


class AuthError(Exception):
    def __init__(self, message: str = GENERIC_LOGIN_ERROR, *, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code


def _principal(user: User, session_id: int | None = None) -> Principal:
    return Principal(id=user.id, email=user.email, display_name=user.display_name or user.email,
                     role=user.role, must_change_password=bool(user.must_change_password), session_id=session_id)


def _new_session(s, user: User, user_agent: str = "") -> tuple[str, AuthSession]:
    raw = new_token(32)
    record = AuthSession(user_id=user.id, token_hash=token_hash(raw), created_at=utcnow(),
                         expires_at=utcnow() + timedelta(hours=app_config.SESSION_TTL_HOURS),
                         user_agent=(user_agent or "")[:200])
    s.add(record)
    s.flush()
    return raw, record


def _recent_failures(s, *, email: str | None = None, ip: str | None = None) -> int:
    since = utcnow() - timedelta(minutes=app_config.LOGIN_WINDOW_MINUTES)
    query = select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.success.is_(False), LoginAttempt.created_at >= since)
    if email is not None:
        query = query.where(LoginAttempt.email == email)
    if ip is not None:
        query = query.where(LoginAttempt.ip == ip)
    return int(s.scalar(query) or 0)


def login(email: str, password: str, *, ip: str = "", user_agent: str = "") -> tuple[str, Principal]:
    """Vérifie les identifiants et ouvre une session. Retourne (jeton brut, principal)."""
    try:
        normalized = normalize_email(email)
    except ValueError:
        normalized = (email or "").strip().lower()[:320]
    ip = (ip or "")[:64]
    with db.session_scope() as s:
        if ip and _recent_failures(s, ip=ip) >= app_config.LOGIN_MAX_FAILURES_PER_IP:
            raise AuthError(RATE_LIMIT_ERROR, status_code=429)
        account_locked = _recent_failures(s, email=normalized) >= app_config.LOGIN_MAX_FAILURES_PER_ACCOUNT
        user = s.scalars(select(User).where(User.email == normalized)).first()
        # Toujours vérifier un hachage (réel ou factice) : temps de réponse homogène.
        password_ok = verify_password(user.password_hash if user else None, password or "")
        now = utcnow()
        allowed = (user is not None and password_ok and user.is_active and not account_locked
                   and (user.locked_until is None or user.locked_until <= now))
        s.add(LoginAttempt(email=normalized, ip=ip, success=allowed, created_at=now))
        if not allowed:
            if user is not None:
                user.failed_login_count = (user.failed_login_count or 0) + (0 if password_ok else 1)
                if user.failed_login_count >= app_config.LOGIN_MAX_FAILURES_PER_ACCOUNT:
                    user.locked_until = now + timedelta(minutes=app_config.LOGIN_LOCKOUT_MINUTES)
                    user.failed_login_count = 0
            s.flush()
            logger.info("login refused ip_present=%s", bool(ip))
            # Le commit enregistre la tentative avant de lever l'erreur.
            s.commit()
            raise AuthError(GENERIC_LOGIN_ERROR, status_code=429 if account_locked else 401)
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        raw, record = _new_session(s, user, user_agent)
        audit_service.record(s, actor_id=user.id, actor_email=user.email, action="auth.login",
                             target_type="user", target_id=user.id)
        return raw, _principal(user, record.id)


def validate_session(raw_token: str | None) -> Principal | None:
    """Revalide le cookie à chaque exécution protégée (rôle relu depuis la base)."""
    if not raw_token or len(raw_token) > 200:
        return None
    with db.session_scope() as s:
        record = s.scalars(select(AuthSession).where(AuthSession.token_hash == token_hash(raw_token))).first()
        now = utcnow()
        if record is None or record.revoked_at is not None or record.expires_at <= now:
            return None
        user = s.get(User, record.user_id)
        if user is None or not user.is_active or not user.password_hash:
            return None
        if record.last_seen_at is None or (now - record.last_seen_at).total_seconds() > 60:
            record.last_seen_at = now
        return _principal(user, record.id)


def logout(raw_token: str | None) -> None:
    if not raw_token:
        return
    with db.session_scope() as s:
        record = s.scalars(select(AuthSession).where(AuthSession.token_hash == token_hash(raw_token))).first()
        if record is not None and record.revoked_at is None:
            record.revoked_at = utcnow()
            user = s.get(User, record.user_id)
            audit_service.record(s, actor_id=record.user_id, actor_email=user.email if user else "",
                                 action="auth.logout", target_type="session", target_id=record.id)


def revoke_user_sessions(s, user_id: int, *, except_session_id: int | None = None) -> int:
    query = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if except_session_id is not None:
        query = query.where(AuthSession.id != except_session_id)
    result = s.execute(query.values(revoked_at=utcnow()))
    return int(result.rowcount or 0)


def change_password(principal: Principal, current_password: str, new_password: str, *,
                    user_agent: str = "") -> str:
    """Change le mot de passe, révoque toutes les sessions et en ouvre une nouvelle."""
    with db.session_scope() as s:
        user = s.get(User, principal.id)
        if user is None or not user.is_active or not verify_password(user.password_hash, current_password or ""):
            raise AuthError("Mot de passe actuel incorrect.", status_code=400)
        if verify_password(user.password_hash, new_password or ""):
            raise AuthError("Le nouveau mot de passe doit être différent de l'actuel.", status_code=400)
        try:
            validate_password(new_password, email=user.email)
        except ValueError as error:
            raise AuthError(str(error), status_code=400) from error
        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        user.password_changed_at = utcnow()
        revoke_user_sessions(s, user.id)
        raw, _record = _new_session(s, user, user_agent)
        audit_service.record(s, actor_id=user.id, actor_email=user.email, action="auth.password_changed",
                             target_type="user", target_id=user.id)
        return raw


# ----------------------------------------------------------- invitations

def find_valid_invitation(raw_token: str) -> dict | None:
    if not raw_token or len(raw_token) > 200:
        return None
    with db.session_scope() as s:
        invitation = s.scalars(select(UserInvitation).where(UserInvitation.token_hash == token_hash(raw_token))).first()
        if (invitation is None or invitation.used_at or invitation.revoked_at
                or invitation.expires_at <= utcnow()):
            return None
        return {"email": invitation.email, "display_name": invitation.display_name,
                "purpose": invitation.purpose, "role": invitation.role}


def accept_invitation(raw_token: str, password: str, *, display_name: str = "",
                      user_agent: str = "") -> tuple[str, Principal]:
    """Consomme un lien d'invitation (ou de réinitialisation) à usage unique."""
    with db.session_scope(immediate=True) as s:
        invitation = s.scalars(select(UserInvitation).where(
            UserInvitation.token_hash == token_hash(raw_token or ""))).first()
        now = utcnow()
        if (invitation is None or invitation.used_at or invitation.revoked_at or invitation.expires_at <= now):
            raise AuthError(INVALID_LINK_ERROR, status_code=400)
        try:
            validate_password(password, email=invitation.email)
        except ValueError as error:
            raise AuthError(str(error), status_code=400) from error
        user = s.get(User, invitation.user_id) if invitation.user_id else None
        if user is None:
            user = s.scalars(select(User).where(User.email == invitation.email)).first()
        if user is None:
            if invitation.purpose != "invite":
                raise AuthError(INVALID_LINK_ERROR, status_code=400)
            user = User(email=invitation.email, display_name=(display_name or invitation.display_name or "").strip()[:200],
                        role=invitation.role if invitation.role in ROLES else "operator",
                        is_active=True, created_by=invitation.created_by, created_at=now, updated_at=now)
            s.add(user)
            s.flush()
        elif not user.is_active and invitation.purpose == "reset":
            raise AuthError(INVALID_LINK_ERROR, status_code=400)
        if display_name.strip():
            user.display_name = display_name.strip()[:200]
        user.password_hash = hash_password(password)
        user.must_change_password = False
        user.password_changed_at = now
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        invitation.used_at = now
        invitation.user_id = user.id
        revoke_user_sessions(s, user.id)
        raw, record = _new_session(s, user, user_agent)
        audit_service.record(s, actor_id=user.id, actor_email=user.email,
                             action="auth.invitation_accepted" if invitation.purpose == "invite" else "auth.password_reset_completed",
                             target_type="invitation", target_id=invitation.id)
        return raw, _principal(user, record.id)


# ------------------------------------------------------------- bootstrap

def admin_exists() -> bool:
    with db.session_scope() as s:
        return bool(s.scalar(select(func.count()).select_from(User).where(
            User.role == ROLE_ADMIN, User.is_active.is_(True))))


def bootstrap_admin(email: str, password: str, *, display_name: str = "Administrateur",
                    recovery: bool = False) -> int:
    """Crée le premier administrateur. Refuse s'il en existe déjà un (sauf récupération explicite)."""
    normalized = normalize_email(email)
    validate_password(password, email=normalized)
    with db.session_scope(immediate=True) as s:
        existing_admin = s.scalar(select(func.count()).select_from(User).where(User.role == ROLE_ADMIN))
        user = s.scalars(select(User).where(User.email == normalized)).first()
        now = utcnow()
        if existing_admin and not recovery:
            raise RuntimeError("Un administrateur existe déjà. Utilisez --recover pour la procédure de récupération.")
        if recovery:
            if user is None or user.role != ROLE_ADMIN:
                raise RuntimeError("La récupération ne s'applique qu'à un compte administrateur existant.")
            user.password_hash = hash_password(password)
            user.is_active = True
            user.must_change_password = True
            user.locked_until = None
            user.password_changed_at = now
            revoke_user_sessions(s, user.id)
            action = "auth.admin_recovered"
        else:
            if user is None:
                user = User(email=normalized, display_name=display_name, role=ROLE_ADMIN, created_at=now, updated_at=now)
                s.add(user)
            user.role = ROLE_ADMIN
            user.is_active = True
            user.password_hash = hash_password(password)
            user.password_changed_at = now
            action = "auth.admin_bootstrapped"
        s.flush()
        audit_service.record(s, actor_id=None, actor_email="cli", action=action, target_type="user", target_id=user.id)
        return int(user.id)
