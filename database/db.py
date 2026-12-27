"""Façade d'accès aux données (compatibilité avec l'API historique).

Les fonctions historiques (``list_templates``, ``save_template``,
``issue_attestation``…) sont conservées mais reposent désormais sur SQLAlchemy et
les dépôts de ``database/repositories``. Les pages Streamlit passent par la couche
``services`` qui applique les contrôles de rôle ; cette façade n'en applique pas.
"""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy.orm import Session

import config as app_config
from database.engine import session_scope as _engine_session_scope
from database.migrate import sqlite_path

_configured = sqlite_path(app_config.DATABASE_URL)
DB_PATH: Path = _configured if _configured is not None else app_config.DEFAULT_SQLITE_PATH
_DEFAULT_DB_PATH = DB_PATH
_MIGRATED: set[str] = set()
_MIGRATE_LOCK = threading.Lock()


def database_url() -> str:
    """URL effective. ``DB_PATH`` peut être redéfini (tests, scripts)."""
    if Path(DB_PATH) != Path(_DEFAULT_DB_PATH):
        return f"sqlite:///{Path(DB_PATH).resolve()}"
    return app_config.DATABASE_URL


@contextmanager
def session_scope(*, immediate: bool = False) -> Iterator[Session]:
    with _engine_session_scope(database_url(), immediate=immediate) as session:
        yield session


def init_db(*, backup: bool = True) -> None:
    """Amène le schéma à la dernière révision Alembic (une fois par processus et par URL)."""
    from database.migrate import upgrade

    url = database_url()
    with _MIGRATE_LOCK:
        if url in _MIGRATED:
            return
        upgrade(url, backup=backup)
        _MIGRATED.add(url)


def ensure_schema_ready() -> None:
    """Appelé au démarrage de Streamlit : migre en développement, vérifie en production."""
    from database.migrate import is_up_to_date

    url = database_url()
    if url in _MIGRATED:
        return
    if app_config.AUTO_MIGRATE:
        init_db()
        return
    if not is_up_to_date(url):
        raise RuntimeError(
            "Le schéma de la base n'est pas à jour. Exécutez « python -m scripts.db_upgrade » "
            "(fait automatiquement par le conteneur au démarrage)."
        )
    _MIGRATED.add(url)


# ---------------------------------------------------------------- templates

def list_templates() -> list[dict[str, Any]]:
    from database.repositories import templates as repo

    with session_scope() as s:
        return [repo.to_dict(t) for t in repo.list_all(s)]


def get_template(template_id: int) -> dict[str, Any] | None:
    from database.repositories import templates as repo

    with session_scope() as s:
        template = repo.get(s, template_id)
        return repo.to_dict(template) if template else None


def get_template_settings(template_id: int) -> dict[str, Any]:
    template = get_template(template_id)
    if template is None:
        return {}
    try:
        return json.loads(template["settings_json"] or "{}")
    except json.JSONDecodeError:
        return {}


def save_template(
    name: str,
    kind: str,
    content: str,
    settings: dict[str, Any],
    source_path: str | None = None,
    template_id: int | None = None,
    **extra: Any,
) -> int:
    from database.repositories import templates as repo

    with session_scope() as s:
        return repo.save(s, name=name, kind=kind, content=content, settings=settings,
                         source_path=source_path, template_id=template_id, **extra)


def delete_template(template_id: int) -> None:
    from database.repositories import templates as repo

    with session_scope() as s:
        repo.delete(s, template_id)


# ----------------------------------------------------------------- settings

def get_app_setting(key: str, default: str = "") -> str:
    from database.repositories import settings as repo

    with session_scope() as s:
        return repo.get(s, key, default)


def set_app_setting(key: str, value: str) -> None:
    from database.repositories import settings as repo

    with session_scope() as s:
        repo.set(s, key, value)


# -------------------------------------------------------------- attestations

def issue_attestation(template_id: int | None, template_name: str, *, issuer_id: int | None = None,
                      generation_id: int | None = None) -> dict[str, Any]:
    """Réserve un numéro de série (statut ``pending``) et retourne le jeton brut une seule fois."""
    from database.repositories import attestations as repo

    with session_scope(immediate=True) as s:
        return repo.reserve(s, template_id, template_name, issuer_id=issuer_id, generation_id=generation_id)


def mark_attestation_issued(attestation_id: int, pdf_path: str | None = None) -> None:
    from database.repositories import attestations as repo

    with session_scope() as s:
        repo.mark_issued(s, attestation_id, pdf_path=pdf_path)


def mark_attestation_failed(attestation_id: int, reason: str) -> None:
    from database.repositories import attestations as repo

    with session_scope() as s:
        repo.mark_failed(s, attestation_id, reason)


def get_verification_record(verification_token: str) -> dict[str, Any] | None:
    """Compatibilité : uniquement les attestations au statut ``issued``."""
    from database.repositories import attestations as repo

    with session_scope() as s:
        record = repo.find_by_token(s, verification_token)
        if record is None or record.status != "issued":
            return None
        return {"serial_number": record.serial_number, "template_name": record.template_name,
                "issued_at": record.issued_at}


# --------------------------------------------------------------- generations

def record_generation(template_name: str, source_name: str, people_count: int, pdf_count: int,
                      zip_path: str | None, combined_pdf_path: str | None = None, **extra: Any) -> int:
    from database.repositories import generations as repo

    with session_scope() as s:
        return repo.record(s, template_name=template_name, source_name=source_name, people_count=people_count,
                           pdf_count=pdf_count, zip_path=zip_path, combined_pdf_path=combined_pdf_path, **extra)


def list_generations(owner_id: int | None = None) -> list[dict[str, Any]]:
    from database.repositories import generations as repo

    with session_scope() as s:
        return [repo.to_dict(g) for g in repo.list(s, owner_id=owner_id)]
