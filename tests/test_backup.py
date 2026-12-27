import sqlite3

import pytest

from database import db
from services import backup_service


def test_backup_restore_roundtrip(admin, tmp_path):
    record = db.issue_attestation(None, "Modèle")
    db.mark_attestation_issued(record["id"])
    destination = tmp_path / "backups"
    folder = backup_service.create_backup(database_url=db.database_url(), destination=destination)
    assert (folder / "manifest.json").exists() and (folder / "attestations.db").exists()
    conn = sqlite3.connect(folder / "attestations.db")
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()

    with pytest.raises(FileExistsError):  # jamais d'écrasement silencieux
        backup_service.restore_backup(folder, database_url=db.database_url(), restore_files=False)
    db.issue_attestation(None, "Après sauvegarde")
    backup_service.restore_backup(folder, database_url=db.database_url(), restore_files=False, force=True)
    from services.verification_service import verify_token

    assert verify_token(record["verification_token"]).outcome == "verified"


def test_restore_detects_tampering(admin, tmp_path):
    folder = backup_service.create_backup(database_url=db.database_url(), destination=tmp_path / "b",
                                          include_files=False)
    with open(folder / "attestations.db", "ab") as handle:
        handle.write(b"tamper")
    with pytest.raises(RuntimeError):
        backup_service.restore_backup(folder, database_url=db.database_url(), force=True)
