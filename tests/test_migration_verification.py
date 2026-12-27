import io
import sqlite3

import pytest
import qrcode
from PIL import Image, ImageEnhance

from database import db
from services import verification_service as vs
from services.security import token_hash

LEGACY_SCHEMA = """
CREATE TABLE templates (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'html',
  content TEXT NOT NULL, source_path TEXT, settings_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE generations (id INTEGER PRIMARY KEY AUTOINCREMENT, template_name TEXT NOT NULL, source_name TEXT NOT NULL,
  people_count INTEGER NOT NULL, pdf_count INTEGER NOT NULL, zip_path TEXT, combined_pdf_path TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE issued_attestations (id INTEGER PRIMARY KEY AUTOINCREMENT, template_id INTEGER, template_name TEXT NOT NULL,
  issue_year INTEGER NOT NULL, sequence_number INTEGER NOT NULL, serial_number TEXT NOT NULL UNIQUE,
  verification_token TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT 'pending', issued_at TEXT,
  UNIQUE(issue_year, sequence_number));
"""
LEGACY_TOKEN = "Lg7mX2pQ9vR4sT1uW8yZ3aB6cD0eF5gH2iJ9kL4mN7o"


@pytest.fixture()
def legacy_db(tmp_path, monkeypatch):
    import config as app_config

    path = tmp_path / "data" / "attestations.db"
    path.parent.mkdir()
    conn = sqlite3.connect(path)
    conn.executescript(LEGACY_SCHEMA)
    conn.execute("INSERT INTO templates (name, kind, content) VALUES ('Ancien modèle', 'html', '<p>{{NOM}}</p>')")
    conn.execute("INSERT INTO generations (template_name, source_name, people_count, pdf_count) VALUES ('Ancien modèle','x.xlsx',3,3)")
    conn.execute("INSERT INTO app_settings VALUES ('verification_base_url', 'https://attestations.exemple.tn')")
    conn.execute("INSERT INTO issued_attestations (template_id, template_name, issue_year, sequence_number, serial_number,"
                 " verification_token, status, issued_at) VALUES (1,'Ancien modèle',2026,7,'ATT-2026-000007',?, 'issued',"
                 " '2026-05-01 10:00:00')", (LEGACY_TOKEN,))
    conn.commit()
    conn.close()
    monkeypatch.setattr(app_config, "DATA_DIR", path.parent)
    monkeypatch.setattr(app_config, "BACKUP_DIR", path.parent / "backups")
    monkeypatch.setattr(db, "DB_PATH", path)
    return path


def test_legacy_migration_preserves_data_and_printed_qr(legacy_db):
    from database.migrate import upgrade

    backup = upgrade(db.database_url())
    assert backup is not None and backup.exists()  # sauvegarde préalable
    conn = sqlite3.connect(legacy_db)
    columns = [r[1] for r in conn.execute("PRAGMA table_info(issued_attestations)")]
    assert "verification_token" not in columns and "token_hash" in columns
    assert conn.execute("SELECT token_hash FROM issued_attestations").fetchone()[0] == token_hash(LEGACY_TOKEN)
    assert conn.execute("SELECT count(*) FROM templates").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM generations").fetchone()[0] == 1
    conn.close()
    result = vs.verify_token(LEGACY_TOKEN)  # QR déjà imprimé toujours valide
    assert result.outcome == "verified" and result.serial_number == "ATT-2026-000007"
    assert "https://attestations.exemple.tn" in vs.allowed_verification_bases()


def test_migration_is_idempotent(legacy_db):
    from database.migrate import current_revision, head_revision, upgrade

    upgrade(db.database_url(), backup=False)
    upgrade(db.database_url(), backup=False)
    assert current_revision(db.database_url()) == head_revision(db.database_url())


def test_serials_unique_and_token_returned_once(fresh_db):
    first = db.issue_attestation(None, "Modèle")
    second = db.issue_attestation(None, "Modèle")
    assert first["serial_number"] != second["serial_number"]
    assert first["verification_token"] != second["verification_token"]
    with db.session_scope() as s:
        from database.models import IssuedAttestation

        stored = [r.token_hash for r in s.query(IssuedAttestation).all()]
    assert first["verification_token"] not in stored


def test_status_outcomes_never_expose_pii(admin):
    from services.attestation_service import revoke_attestation

    pending = db.issue_attestation(None, "Modèle")
    assert vs.verify_token(pending["verification_token"]).outcome == "pending"
    issued = db.issue_attestation(None, "Modèle")
    db.mark_attestation_issued(issued["id"])
    result = vs.verify_token(issued["verification_token"])
    assert result.outcome == "verified"
    assert set(result.public_fields()) <= {"Numéro", "Type d'attestation", "Émise le"}
    with pytest.raises(ValueError):
        revoke_attestation(admin, issued["id"], "x")  # motif trop court
    revoke_attestation(admin, issued["id"], "Erreur de saisie")
    revoked = vs.verify_token(issued["verification_token"])
    assert revoked.outcome == "revoked" and revoked.revocation_reason == "Erreur de saisie"
    assert vs.verify_token("not-a-token").outcome == "invalid"
    assert vs.verify_token("A" * 43).outcome == "invalid"


def test_extract_token_rejects_foreign_urls():
    bases = ["https://attestations.exemple.tn"]
    token = "Abc123_-" * 5 + "xyz"
    assert vs.extract_token_from_qr(f"https://attestations.exemple.tn/verify?token={token}", allowed_bases=bases) == token
    for bad in [f"https://evil.example/verify?token={token}",
                f"https://attestations.exemple.tn.evil.example/verify?token={token}",
                f"https://attestations.exemple.tn/other?token={token}",
                f"http://attestations.exemple.tn/verify?token={token}",
                "javascript:alert(1)", "texte libre"]:
        with pytest.raises(vs.QRContentError):
            vs.extract_token_from_qr(bad, allowed_bases=bases)


def _qr_png(text: str, *, rotate: int = 0, contrast: float = 1.0, scale: float = 1.0, fmt="PNG") -> bytes:
    img = qrcode.make(text).convert("RGB")
    canvas = Image.new("RGB", (img.width + 200, img.height + 200), (210, 205, 190))
    canvas.paste(img, (100, 100))
    if rotate:
        canvas = canvas.rotate(rotate, expand=True, fillcolor=(210, 205, 190))
    if contrast != 1.0:
        canvas = ImageEnhance.Contrast(canvas).enhance(contrast)
    if scale != 1.0:
        canvas = canvas.resize((int(canvas.width * scale), int(canvas.height * scale)))
    buffer = io.BytesIO()
    canvas.save(buffer, fmt)
    return buffer.getvalue()


def test_image_verification_pipeline(fresh_db):
    db.set_app_setting("verification_base_url", "https://attestations.exemple.tn")
    record = db.issue_attestation(None, "Modèle")
    db.mark_attestation_issued(record["id"])
    url = f"https://attestations.exemple.tn/verify?token={record['verification_token']}"
    for variant in [_qr_png(url), _qr_png(url, rotate=23, contrast=0.5, fmt="JPEG"), _qr_png(url, scale=0.6)]:
        status, result, _ = vs.verify_from_image(variant, "photo.jpg")
        assert status == "ok" and result.outcome == "verified"
    status, result, message = vs.verify_from_image(_qr_png("https://evil.example/verify?token=abc"), "x.png")
    assert status == "unsupported" and result is None
    blank = io.BytesIO()
    Image.new("RGB", (400, 400), "white").save(blank, "PNG")
    assert vs.verify_from_image(blank.getvalue(), "blank.png")[0] == "no_qr"
    assert vs.verify_from_image(b"not an image", "x.png")[0] == "error"


def test_qr_enable_requires_successful_test(admin, monkeypatch):
    vs.save_base_url(admin, "https://attestations.exemple.tn")
    with pytest.raises(ValueError):
        vs.set_qr_enabled(admin, True)
    vs.mark_tested(admin, "https://attestations.exemple.tn")
    vs.set_qr_enabled(admin, True)
    assert vs.get_config().active
