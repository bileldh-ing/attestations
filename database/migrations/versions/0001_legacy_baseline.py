"""Schéma historique (avant la mise à niveau production).

Crée les quatre tables d'origine uniquement si elles n'existent pas : une base
existante créée par l'ancien ``init_db()`` (sans table ``alembic_version``) est
ainsi reprise sans perte, et une base vide obtient le même point de départ.

Revision ID: 0001_legacy_baseline
Revises:
Create Date: 2026-12-27
"""
from alembic import op

revision = "0001_legacy_baseline"
down_revision = None
branch_labels = None
depends_on = None

LEGACY_DDL = [
    """CREATE TABLE IF NOT EXISTS templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'html',
        content TEXT NOT NULL,
        source_path TEXT,
        settings_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS generations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_name TEXT NOT NULL,
        source_name TEXT NOT NULL,
        people_count INTEGER NOT NULL,
        pdf_count INTEGER NOT NULL,
        zip_path TEXT,
        combined_pdf_path TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS issued_attestations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id INTEGER,
        template_name TEXT NOT NULL,
        issue_year INTEGER NOT NULL,
        sequence_number INTEGER NOT NULL,
        serial_number TEXT NOT NULL UNIQUE,
        verification_token TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL DEFAULT 'pending',
        issued_at TEXT,
        UNIQUE(issue_year, sequence_number)
    )""",
]


def upgrade() -> None:
    bind = op.get_bind()
    for ddl in LEGACY_DDL:
        if bind.dialect.name != "sqlite":
            ddl = ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        op.execute(ddl)


def downgrade() -> None:
    # Ne supprime jamais les données historiques.
    pass
