"""Exécution contrôlée des migrations Alembic (jamais à chaque rerun Streamlit)."""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, pool

import config as app_config

ALEMBIC_INI = app_config.BASE_DIR / "alembic.ini"


def alembic_config(url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(app_config.BASE_DIR / "database" / "migrations"))
    cfg.attributes["url"] = url
    return cfg


def head_revision(url: str) -> str:
    return ScriptDirectory.from_config(alembic_config(url)).get_current_head()


def current_revision(url: str) -> str | None:
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()


def is_up_to_date(url: str) -> bool:
    return current_revision(url) == head_revision(url)


def sqlite_path(url: str) -> Path | None:
    if url.startswith("sqlite:///") and ":memory:" not in url:
        return Path(url.split("sqlite:///", 1)[1])
    return None


def backup_sqlite_before_migration(url: str) -> Path | None:
    """Sauvegarde cohérente (API backup de SQLite) avant toute migration."""
    path = sqlite_path(url)
    if path is None or not path.exists() or path.stat().st_size == 0:
        return None
    from services.backup_service import sqlite_online_backup

    app_config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = app_config.BACKUP_DIR / f"pre-migration-{datetime.now():%Y%m%d-%H%M%S}-{path.name}"
    sqlite_online_backup(path, target)
    return target


def upgrade(url: str, *, backup: bool = True) -> Path | None:
    backup_path = None
    if backup and not is_up_to_date(url):
        backup_path = backup_sqlite_before_migration(url)
    path = sqlite_path(url)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_config(url), "head")
    return backup_path


def import_legacy_database(legacy_path: Path, target_url: str) -> Path:
    """Copie une ancienne base ``attestations.db`` vers l'emplacement persistant."""
    target = sqlite_path(target_url)
    if target is None:
        raise ValueError("L'import d'une base historique ne s'applique qu'à SQLite.")
    if target.exists() and target.stat().st_size > 0:
        raise FileExistsError(f"La base cible existe déjà : {target}. Aucune donnée n'a été écrasée.")
    target.parent.mkdir(parents=True, exist_ok=True)
    from services.backup_service import sqlite_online_backup

    sqlite_online_backup(legacy_path, target)
    return target
