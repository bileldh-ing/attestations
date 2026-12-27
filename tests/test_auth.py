import pytest
from fastapi.testclient import TestClient

import config as app_config
from database import db
from database.models import AuthSession, User
from services import auth_service, user_service
from services.auth_service import AuthError
from services.permissions import PermissionDenied, Principal, can, require
from services.security import hash_password, password_problems, token_hash, verify_password


def test_argon2id_hash_and_verify():
    digest = hash_password("Correct-Horse-2026!")
    assert digest.startswith("$argon2id$")
    assert verify_password(digest, "Correct-Horse-2026!")
    assert not verify_password(digest, "wrong")
    assert not verify_password(None, "anything")


def test_password_policy():
    assert password_problems("court")
    assert password_problems("toutenminusculesuniquement")
    assert password_problems("Sami-Achour-2026!", email="sami.achour@gmail.com")
    assert not password_problems("Bureau!Saisie-2026")


def test_bootstrap_only_once(admin):
    with pytest.raises(RuntimeError):
        auth_service.bootstrap_admin("other@example.org", "Autre-Solide-2026!")


def test_login_success_and_session_hashing(admin):
    raw, principal = auth_service.login("ADMIN@example.org ", "Chef!Plateforme-2026")
    assert principal.role == "admin"
    with db.session_scope() as s:
        stored = s.query(AuthSession).one()
        assert stored.token_hash == token_hash(raw) and stored.token_hash != raw
    assert auth_service.validate_session(raw).id == admin.id
    auth_service.logout(raw)
    assert auth_service.validate_session(raw) is None


def test_generic_errors_and_lockout(admin):
    messages = set()
    for _ in range(app_config.LOGIN_MAX_FAILURES_PER_ACCOUNT):
        with pytest.raises(AuthError) as err:
            auth_service.login("admin@example.org", "mauvais")
        messages.add(str(err.value))
    with pytest.raises(AuthError) as unknown:
        auth_service.login("inconnu@example.org", "mauvais")
    messages.add(str(unknown.value))
    assert len(messages) == 1  # aucune énumération de comptes
    with pytest.raises(AuthError):  # verrouillé même avec le bon mot de passe
        auth_service.login("admin@example.org", "Chef!Plateforme-2026")


def test_ip_rate_limit(admin, monkeypatch):
    monkeypatch.setattr(app_config, "LOGIN_MAX_FAILURES_PER_IP", 3)
    for i in range(3):
        with pytest.raises(AuthError):
            auth_service.login(f"x{i}@example.org", "bad", ip="10.0.0.9")
    with pytest.raises(AuthError) as err:
        auth_service.login("admin@example.org", "Chef!Plateforme-2026", ip="10.0.0.9")
    assert err.value.status_code == 429


def test_expired_session_rejected(admin):
    from datetime import timedelta

    raw, _ = auth_service.login("admin@example.org", "Chef!Plateforme-2026")
    with db.session_scope() as s:
        session = s.query(AuthSession).one()
        session.expires_at = session.created_at - timedelta(seconds=1)
    assert auth_service.validate_session(raw) is None


def test_deactivation_revokes_access(admin, operator):
    raw, _ = auth_service.login("op@example.org", "Bureau!Saisie-2026")
    user_service.set_active(admin, operator.id, False)
    assert auth_service.validate_session(raw) is None
    with pytest.raises(AuthError):
        auth_service.login("op@example.org", "Bureau!Saisie-2026")


def test_invitation_single_use(admin):
    token = user_service.create_invitation(admin, email="new@example.org", role="operator")
    auth_service.accept_invitation(token, "Bureau!Saisie-2026")
    with pytest.raises(AuthError):
        auth_service.accept_invitation(token, "Bureau!Saisie-2026")


def test_last_admin_cannot_be_removed(admin):
    with pytest.raises((ValueError, PermissionDenied)):
        user_service.set_active(admin, admin.id, False)
    with pytest.raises((ValueError, PermissionDenied)):
        user_service.change_role(admin, admin.id, "operator")


def test_change_password_revokes_other_sessions(admin):
    raw1, p1 = auth_service.login("admin@example.org", "Chef!Plateforme-2026")
    raw2, p2 = auth_service.login("admin@example.org", "Chef!Plateforme-2026")
    new_raw = auth_service.change_password(p2, "Chef!Plateforme-2026", "Nouveau-Solide-2026?")
    assert auth_service.validate_session(raw1) is None
    assert auth_service.validate_session(raw2) is None
    assert auth_service.validate_session(new_raw) is not None


def test_permission_matrix(admin, operator):
    assert can(admin, "users.manage") and can(admin, "attestation.revoke")
    for permission in ["users.manage", "settings.manage", "attestation.revoke", "audit.view", "template.manage"]:
        assert not can(operator, permission)
    assert can(operator, "attestation.generate")
    with pytest.raises(PermissionDenied):
        user_service.create_invitation(operator, email="z@example.org")
    with pytest.raises(PermissionDenied):
        require(None, "attestation.generate")
    must_change = Principal(id=admin.id, email=admin.email, display_name="", role="admin", must_change_password=True)
    with pytest.raises(PermissionDenied):
        require(must_change, "users.manage")


def test_no_plaintext_secrets_in_database(admin):
    with db.session_scope() as s:
        user = s.query(User).one()
        assert "Chef!Plateforme-2026" not in (user.password_hash or "")


# ---------------------------------------------------------------- API HTTP
@pytest.fixture()
def client(admin):
    from auth_api.main import create_app

    return TestClient(create_app(), base_url="http://testserver")


def _csrf(client):
    return client.get("/auth/csrf").json()["csrf"]


def test_api_login_sets_httponly_cookie(client):
    token = _csrf(client)
    response = client.post("/auth/login", json={"email": "admin@example.org", "password": "Chef!Plateforme-2026"},
                           headers={"x-csrf-token": token, "origin": "http://testserver"})
    assert response.status_code == 200, response.text
    cookie = response.headers["set-cookie"]
    assert "att_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/auth/me").json()["email"] == "admin@example.org"
    out = client.post("/auth/logout", headers={"x-csrf-token": token, "origin": "http://testserver"})
    assert out.status_code == 200


def test_api_rejects_missing_csrf_and_foreign_origin(client):
    token = _csrf(client)
    body = {"email": "admin@example.org", "password": "Chef!Plateforme-2026"}
    assert client.post("/auth/login", json=body, headers={"origin": "http://testserver"}).status_code == 403
    assert client.post("/auth/login", json=body,
                       headers={"x-csrf-token": token, "origin": "https://evil.example"}).status_code == 403
    assert client.post("/auth/login", json=body, headers={"x-csrf-token": token}).status_code == 403


def test_api_generic_error(client):
    token = _csrf(client)
    response = client.post("/auth/login", json={"email": "admin@example.org", "password": "nope"},
                           headers={"x-csrf-token": token, "origin": "http://testserver"})
    assert response.status_code == 401
    assert "invalides" in response.json()["error"]
