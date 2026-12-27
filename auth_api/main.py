"""Service d'authentification FastAPI (même origine que Streamlit, derrière Caddy).

Routes (préfixe ``/auth``) :

* ``GET  /auth/health``         — santé du service ;
* ``GET  /auth/csrf``           — émet le jeton CSRF (cookie + corps) ;
* ``POST /auth/login``          — e-mail + mot de passe → cookie de session HttpOnly ;
* ``POST /auth/logout``         — révoque la session serveur et efface le cookie ;
* ``POST /auth/accept-invite``  — définit le mot de passe depuis un lien à usage unique ;
* ``POST /auth/change-password``— changement de mot de passe (session requise) ;
* ``GET  /auth/me``             — identité de la session courante.

Protection CSRF : double soumission (cookie ``att_csrf`` + en-tête ``X-CSRF-Token``)
et contrôle strict de l'en-tête ``Origin`` sur toutes les requêtes modifiantes.
"""
from __future__ import annotations

import ipaddress
import logging
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import config as app_config
from database import db
from services import auth_service
from services.auth_service import AuthError
from services.security import constant_time_equals, new_token

logger = logging.getLogger("attestations.auth_api")

router = APIRouter()
CSRF_HEADER = "x-csrf-token"


class LoginBody(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)


class AcceptInviteBody(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=256)
    display_name: str = Field(default="", max_length=200)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


def _json(payload: dict, status_code: int = 200) -> JSONResponse:
    response = JSONResponse(payload, status_code=status_code)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else ""
    try:
        trusted_peer = ipaddress.ip_address(peer).is_private or ipaddress.ip_address(peer).is_loopback
    except ValueError:
        trusted_peer = False
    if trusted_peer:  # derrière Caddy (réseau Docker interne)
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
    return peer[:64]


def _allowed_origins() -> set[str]:
    origins = set(app_config.EXTRA_ALLOWED_ORIGINS)
    for candidate in (app_config.PUBLIC_BASE_URL, _setting("verification_base_url")):
        if candidate:
            parts = urlsplit(candidate)
            origins.add(f"{parts.scheme}://{parts.netloc}")
    return origins


def _setting(key: str) -> str:
    try:
        return db.get_app_setting(key)
    except Exception:  # pragma: no cover - base indisponible
        return ""


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin") or ""
    if not origin:
        referer = request.headers.get("referer") or ""
        if referer:
            parts = urlsplit(referer)
            origin = f"{parts.scheme}://{parts.netloc}"
    if not origin:
        raise AuthError("Origine de la requête manquante.", status_code=403)
    origin = origin.rstrip("/")
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    origin_parts = urlsplit(origin)
    same_host = bool(host) and origin_parts.netloc == host
    if app_config.IS_PRODUCTION and origin_parts.scheme != "https":
        raise AuthError("Origine non autorisée.", status_code=403)
    if not (same_host or origin in _allowed_origins()):
        raise AuthError("Origine non autorisée.", status_code=403)


def _check_csrf(request: Request) -> None:
    _check_origin(request)
    cookie = request.cookies.get(app_config.CSRF_COOKIE_NAME, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not constant_time_equals(cookie, header):
        raise AuthError("Jeton CSRF invalide. Rechargez la page.", status_code=403)


def _set_session_cookie(response: JSONResponse, raw: str) -> None:
    response.set_cookie(
        app_config.SESSION_COOKIE_NAME, raw, max_age=app_config.SESSION_TTL_HOURS * 3600,
        httponly=True, secure=app_config.COOKIE_SECURE, samesite="lax", path="/",
    )


def _clear_session_cookie(response: JSONResponse) -> None:
    response.delete_cookie(app_config.SESSION_COOKIE_NAME, path="/", secure=app_config.COOKIE_SECURE,
                           httponly=True, samesite="lax")


def _error(error: AuthError) -> JSONResponse:
    return _json({"ok": False, "error": str(error)}, status_code=error.status_code)


@router.get("/health")
def health() -> JSONResponse:
    return _json({"status": "ok", "service": "auth"})


@router.get("/csrf")
def csrf(request: Request) -> JSONResponse:
    token = request.cookies.get(app_config.CSRF_COOKIE_NAME) or new_token(24)
    response = _json({"csrf": token})
    # Lisible par le script de la page (double soumission) ; SameSite=Strict.
    response.set_cookie(app_config.CSRF_COOKIE_NAME, token, max_age=12 * 3600, httponly=False,
                        secure=app_config.COOKIE_SECURE, samesite="strict", path="/")
    return response


@router.post("/login")
def login(body: LoginBody, request: Request) -> JSONResponse:
    try:
        _check_csrf(request)
        raw, principal = auth_service.login(body.email, body.password, ip=_client_ip(request),
                                            user_agent=request.headers.get("user-agent", ""))
    except AuthError as error:
        return _error(error)
    response = _json({"ok": True, "must_change_password": principal.must_change_password})
    _set_session_cookie(response, raw)
    return response


@router.post("/logout")
def logout(request: Request) -> JSONResponse:
    try:
        _check_csrf(request)
    except AuthError as error:
        return _error(error)
    auth_service.logout(request.cookies.get(app_config.SESSION_COOKIE_NAME))
    response = _json({"ok": True})
    _clear_session_cookie(response)
    return response


@router.post("/accept-invite")
def accept_invite(body: AcceptInviteBody, request: Request) -> JSONResponse:
    try:
        _check_csrf(request)
        raw, _principal = auth_service.accept_invitation(
            body.token, body.password, display_name=body.display_name,
            user_agent=request.headers.get("user-agent", ""))
    except AuthError as error:
        return _error(error)
    response = _json({"ok": True})
    _set_session_cookie(response, raw)
    return response


@router.post("/change-password")
def change_password(body: ChangePasswordBody, request: Request) -> JSONResponse:
    try:
        _check_csrf(request)
        principal = auth_service.validate_session(request.cookies.get(app_config.SESSION_COOKIE_NAME))
        if principal is None:
            raise AuthError("Session expirée. Reconnectez-vous.", status_code=401)
        raw = auth_service.change_password(principal, body.current_password, body.new_password,
                                           user_agent=request.headers.get("user-agent", ""))
    except AuthError as error:
        return _error(error)
    response = _json({"ok": True})
    _set_session_cookie(response, raw)
    return response


@router.get("/me")
def me(request: Request) -> JSONResponse:
    principal = auth_service.validate_session(request.cookies.get(app_config.SESSION_COOKIE_NAME))
    if principal is None:
        return _json({"authenticated": False}, status_code=401)
    return _json({"authenticated": True, "email": principal.email, "role": principal.role,
                  "display_name": principal.display_name})


def create_subapp() -> FastAPI:
    """Application sans préfixe, montée sous ``/auth`` (mode développement mono-processus)."""
    sub = FastAPI(title="Attestations — authentification", docs_url=None, redoc_url=None, openapi_url=None)
    sub.include_router(router)
    return sub


def create_app() -> FastAPI:
    """Application autonome (conteneur ``auth-api``) : routes servies sous ``/auth``."""
    app = FastAPI(title="Attestations — authentification", docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router, prefix="/auth")
    return app


app = create_app()
