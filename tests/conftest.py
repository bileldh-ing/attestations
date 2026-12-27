"""Isolation des tests : répertoires de données temporaires, base SQLite fraîche par test."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_ROOT = Path(tempfile.mkdtemp(prefix="attestations-tests-"))
os.environ.setdefault("DATA_DIR", str(_ROOT / "data"))
os.environ.setdefault("GENERATED_DIR", str(_ROOT / "generated"))
os.environ.setdefault("APP_ENV", "test")
os.environ.pop("PUBLIC_BASE_URL", None)


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    import config as app_config
    from database import db

    data = tmp_path / "data"
    generated = tmp_path / "generated"
    data.mkdir()
    generated.mkdir()
    monkeypatch.setattr(app_config, "DATA_DIR", data)
    monkeypatch.setattr(app_config, "GENERATED_DIR", generated)
    monkeypatch.setattr(app_config, "BACKUP_DIR", data / "backups")
    monkeypatch.setattr(db, "DB_PATH", data / "attestations.db")
    db.init_db(backup=False)
    return db


@pytest.fixture()
def admin(fresh_db):
    from services import auth_service
    from services.permissions import Principal

    user_id = auth_service.bootstrap_admin("admin@example.org", "Chef!Plateforme-2026", display_name="Admin")
    return Principal(id=user_id, email="admin@example.org", display_name="Admin", role="admin")


@pytest.fixture()
def operator(admin):
    from services import auth_service, user_service

    token = user_service.create_invitation(admin, email="op@example.org", display_name="Op", role="operator")
    _raw, principal = auth_service.accept_invitation(token, "Bureau!Saisie-2026")
    return principal
