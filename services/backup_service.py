"""Sauvegarde et restauration (base SQLite + fichiers persistants).

* La base est copiée avec l'API ``backup`` de SQLite : cohérente même pendant
  que l'application écrit (mode WAL).
* Les PDF générés et les ressources (logo, signatures, cachets, modèles
  personnalisés) sont archivés séparément.
* La rétention est configurable (``BACKUP_RETENTION_DAYS``).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tarfile
import time
from datetime import datetime
from pathlib import Path

import config as app_config


def sqlite_online_backup(source: Path, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
            check = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise RuntimeError(f"Sauvegarde corrompue : {check}")
        finally:
            dst.close()
    finally:
        src.close()
    tmp.replace(target)
    return target


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _archive_dir(source: Path, archive_path: Path, *, exclude: set[Path] | None = None) -> Path | None:
    if not source.exists():
        return None
    exclude = {p.resolve() for p in (exclude or set())}

    def _filter(info: tarfile.TarInfo):
        candidate = (source.parent / info.name).resolve()
        if any(candidate == ex or ex in candidate.parents for ex in exclude):
            return None
        if info.issym() or info.islnk():
            return None
        return info

    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(source, arcname=source.name, filter=_filter)
    return archive_path


def create_backup(*, database_url: str | None = None, destination: Path | None = None,
                  include_files: bool = True) -> Path:
    """Crée ``backup-YYYYmmdd-HHMMSS/`` avec la base, les fichiers et un manifeste."""
    from database.migrate import sqlite_path

    database_url = database_url or app_config.DATABASE_URL
    destination = destination or app_config.BACKUP_DIR
    folder = destination / f"backup-{datetime.now():%Y%m%d-%H%M%S}"
    folder.mkdir(parents=True, exist_ok=False)
    manifest: dict = {"created_at": datetime.now().isoformat(timespec="seconds"), "files": {}}

    db_path = sqlite_path(database_url)
    if db_path is not None and db_path.exists():
        db_backup = sqlite_online_backup(db_path, folder / "attestations.db")
        manifest["files"]["attestations.db"] = _sha256_file(db_backup)
    elif db_path is None:
        manifest["database"] = "Base non SQLite : utilisez pg_dump / les sauvegardes managées OVHcloud."

    if include_files:
        generated = _archive_dir(app_config.GENERATED_DIR, folder / "generated.tar.gz")
        if generated:
            manifest["files"]["generated.tar.gz"] = _sha256_file(generated)
        assets = _archive_dir(
            app_config.DATA_DIR, folder / "data-files.tar.gz",
            exclude={app_config.BACKUP_DIR, *(app_config.DATA_DIR.glob("attestations.db*"))},
        )
        if assets:
            manifest["files"]["data-files.tar.gz"] = _sha256_file(assets)

    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return folder


def prune_backups(*, destination: Path | None = None, retention_days: int | None = None) -> list[Path]:
    import shutil

    destination = destination or app_config.BACKUP_DIR
    retention_days = app_config.BACKUP_RETENTION_DAYS if retention_days is None else retention_days
    cutoff = time.time() - retention_days * 86400
    removed = []
    for folder in destination.glob("backup-*"):
        if folder.is_dir() and folder.stat().st_mtime < cutoff:
            shutil.rmtree(folder)
            removed.append(folder)
    return removed


def _safe_extract(archive: Path, target_parent: Path) -> None:
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(target_parent, filter="data")


def restore_backup(folder: Path, *, database_url: str | None = None, restore_files: bool = True,
                   force: bool = False) -> None:
    """Restaure une sauvegarde. Refuse d'écraser une base existante sans ``force``."""
    from database.migrate import sqlite_path

    database_url = database_url or app_config.DATABASE_URL
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest.get("files", {}).items():
        if _sha256_file(folder / name) != digest:
            raise RuntimeError(f"Empreinte invalide pour {name} : sauvegarde altérée.")

    db_path = sqlite_path(database_url)
    if db_path is not None and (folder / "attestations.db").exists():
        if db_path.exists() and not force:
            raise FileExistsError(f"{db_path} existe déjà. Relancez avec --force après l'avoir sauvegardée.")
        for suffix in ("-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        sqlite_online_backup(folder / "attestations.db", db_path)

    if restore_files:
        if (folder / "generated.tar.gz").exists():
            _safe_extract(folder / "generated.tar.gz", app_config.GENERATED_DIR.parent)
        if (folder / "data-files.tar.gz").exists():
            _safe_extract(folder / "data-files.tar.gz", app_config.DATA_DIR.parent)
