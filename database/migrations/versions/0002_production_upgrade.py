"""Mise à niveau production : utilisateurs, sessions, audit, Template Studio,
jetons de vérification hachés et révocation.

* Les tables historiques sont reconstruites (copie complète, identifiants
  conservés) pour ajouter clés étrangères, contraintes nommées et colonnes.
* Les jetons de vérification en clair sont remplacés par leur empreinte SHA-256 :
  les QR déjà imprimés restent valides car la vérification hache le jeton reçu.
* La colonne ``verification_token`` (jeton en clair) est supprimée.

Revision ID: 0002_production_upgrade
Revises: 0001_legacy_baseline
Create Date: 2026-12-27
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0002_production_upgrade"
down_revision = "0001_legacy_baseline"
branch_labels = None
depends_on = None


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _rebuild(table: str, new_columns: list, copy_columns: list[str], *, extra_args=(), transform=None) -> None:
    """Recrée ``table`` avec ``new_columns`` en copiant ``copy_columns`` (portable SQLite/PostgreSQL)."""
    bind = op.get_bind()
    tmp = f"{table}__new"
    op.create_table(tmp, *new_columns, *extra_args, sqlite_autoincrement=True)
    rows = bind.execute(sa.text(f"SELECT * FROM {table}")).mappings().all()
    if rows:
        target = sa.table(tmp, *[sa.column(c.name) for c in new_columns if isinstance(c, sa.Column)])
        payload = []
        for row in rows:
            record = {name: row[name] for name in copy_columns if name in row}
            if transform:
                record = transform(dict(row), record)
            payload.append(record)
        bind.execute(target.insert(), payload)
    op.drop_table(table)
    op.rename_table(tmp, table)
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), COALESCE((SELECT MAX(id) FROM {table}), 1))"
        ))


def upgrade() -> None:
    bind = op.get_bind()

    # ------------------------------------------------------------------ users
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False, server_default=""),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("role", sa.String(20), nullable=False, server_default="operator"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("must_change_password", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("failed_login_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.Column("last_login_at", sa.DateTime),
        sa.Column("password_changed_at", sa.DateTime),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("role IN ('admin', 'operator')", name="ck_users_role"),
    )

    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("revoked_at", sa.DateTime),
        sa.Column("last_seen_at", sa.DateTime),
        sa.Column("user_agent", sa.String(200), nullable=False, server_default=""),
        sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token_hash"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])

    op.create_table(
        "user_invitations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False, server_default=""),
        sa.Column("role", sa.String(20), nullable=False, server_default="operator"),
        sa.Column("purpose", sa.String(20), nullable=False, server_default="invite"),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("used_at", sa.DateTime),
        sa.Column("revoked_at", sa.DateTime),
        sa.UniqueConstraint("token_hash", name="uq_user_invitations_token_hash"),
    )
    op.create_index("ix_user_invitations_email", "user_invitations", ["email"])

    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, server_default=""),
        sa.Column("ip", sa.String(64), nullable=False, server_default=""),
        sa.Column("success", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_login_attempts_email_created", "login_attempts", ["email", "created_at"])
    op.create_index("ix_login_attempts_ip_created", "login_attempts", ["ip", "created_at"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("actor_email", sa.String(320), nullable=False, server_default=""),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("target_type", sa.String(50), nullable=False, server_default=""),
        sa.Column("target_id", sa.String(80), nullable=False, server_default=""),
        sa.Column("metadata_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    # -------------------------------------------------------------- templates
    legacy_template_cols = ["id", "name", "kind", "content", "source_path", "settings_json", "created_at", "updated_at"]
    _rebuild(
        "templates",
        [
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("name", sa.Text, nullable=False),
            sa.Column("kind", sa.Text, nullable=False, server_default=sa.text("'html'")),
            sa.Column("content", sa.Text, nullable=False),
            sa.Column("source_path", sa.Text),
            sa.Column("settings_json", sa.Text, nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.Text, nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("updated_at", sa.Text, nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("html", sa.Text),
            sa.Column("css", sa.Text),
            sa.Column("page_json", sa.Text, nullable=False, server_default=sa.text("'{}'")),
            sa.Column("category", sa.String(80), nullable=False, server_default=sa.text("''")),
            sa.Column("description", sa.Text, nullable=False, server_default=sa.text("''")),
            sa.Column("library_slug", sa.String(120)),
            sa.Column("thumbnail_path", sa.Text),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", name="fk_templates_owner", ondelete="SET NULL")),
            sa.Column("visibility", sa.String(20), nullable=False, server_default=sa.text("'global'")),
            sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'approved'")),
            sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("1")),
            sa.Column("source_json", sa.Text, nullable=False, server_default=sa.text("'{}'")),
            sa.Column("draft_json", sa.Text),
        ],
        legacy_template_cols,
        transform=lambda row, rec: {**rec, "category": "Historique",
                                    "page_json": json.dumps({"size": "A4", "orientation": "portrait"}),
                                    "source_json": json.dumps({"origin": "legacy", "license": "proprietary-owner"})},
    )
    op.create_index("ix_templates_owner_id", "templates", ["owner_id"])
    op.create_index("ix_templates_library_slug", "templates", ["library_slug"])
    op.create_index("ix_templates_updated_at", "templates", ["updated_at"])

    op.create_table(
        "template_versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("template_id", sa.Integer, sa.ForeignKey("templates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False, server_default=""),
        sa.Column("html", sa.Text),
        sa.Column("css", sa.Text),
        sa.Column("page_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("settings_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("note", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("template_id", "version", name="uq_template_versions_template_version"),
    )
    op.create_index("ix_template_versions_template_id", "template_versions", ["template_id"])
    # Version 1 de chaque modèle existant = son contenu actuel (point de restauration).
    existing = bind.execute(sa.text("SELECT id, name, content, settings_json FROM templates")).mappings().all()
    if existing:
        versions = sa.table("template_versions", sa.column("template_id"), sa.column("version"), sa.column("name"),
                            sa.column("content"), sa.column("page_json"), sa.column("settings_json"),
                            sa.column("note"), sa.column("created_at"))
        bind.execute(versions.insert(), [
            {"template_id": r["id"], "version": 1, "name": r["name"], "content": r["content"],
             "page_json": json.dumps({"size": "A4", "orientation": "portrait"}),
             "settings_json": r["settings_json"] or "{}", "note": "Migration initiale", "created_at": _now()}
            for r in existing
        ])

    op.create_table(
        "user_template_preferences",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("template_id", sa.Integer, sa.ForeignKey("templates.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("favorite", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("last_used_at", sa.DateTime),
    )

    # ------------------------------------------------------------ generations
    _rebuild(
        "generations",
        [
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("template_name", sa.Text, nullable=False),
            sa.Column("source_name", sa.Text, nullable=False),
            sa.Column("people_count", sa.Integer, nullable=False),
            sa.Column("pdf_count", sa.Integer, nullable=False),
            sa.Column("zip_path", sa.Text),
            sa.Column("combined_pdf_path", sa.Text),
            sa.Column("created_at", sa.Text, nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", name="fk_generations_owner", ondelete="SET NULL")),
            sa.Column("template_id", sa.Integer),
            sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'completed'")),
            sa.Column("error_count", sa.Integer, nullable=False, server_default=sa.text("0")),
            sa.Column("error_report_path", sa.Text),
        ],
        ["id", "template_name", "source_name", "people_count", "pdf_count", "zip_path", "combined_pdf_path", "created_at"],
    )
    op.create_index("ix_generations_owner_id", "generations", ["owner_id"])
    op.create_index("ix_generations_created_at", "generations", ["created_at"])

    # ---------------------------------------------------- issued_attestations
    def _hash_token(row: dict, record: dict) -> dict:
        record["token_hash"] = _sha256(row["verification_token"])
        record["created_at"] = row.get("issued_at")
        return record

    _rebuild(
        "issued_attestations",
        [
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("template_id", sa.Integer),
            sa.Column("template_name", sa.Text, nullable=False),
            sa.Column("issue_year", sa.Integer, nullable=False),
            sa.Column("sequence_number", sa.Integer, nullable=False),
            sa.Column("serial_number", sa.Text, nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False),
            sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'pending'")),
            sa.Column("issued_at", sa.Text),
            sa.Column("created_at", sa.Text),
            sa.Column("issuer_id", sa.Integer, sa.ForeignKey("users.id", name="fk_issued_issuer", ondelete="SET NULL")),
            sa.Column("generation_id", sa.Integer, sa.ForeignKey("generations.id", name="fk_issued_generation", ondelete="SET NULL")),
            sa.Column("pdf_path", sa.Text),
            sa.Column("failure_reason", sa.Text),
            sa.Column("revoked_at", sa.Text),
            sa.Column("revoked_by", sa.Integer, sa.ForeignKey("users.id", name="fk_issued_revoked_by", ondelete="SET NULL")),
            sa.Column("revocation_reason", sa.Text),
        ],
        ["id", "template_id", "template_name", "issue_year", "sequence_number", "serial_number", "status", "issued_at"],
        extra_args=(
            sa.UniqueConstraint("serial_number", name="uq_issued_serial_number"),
            sa.UniqueConstraint("token_hash", name="uq_issued_token_hash"),
            sa.UniqueConstraint("issue_year", "sequence_number", name="uq_issued_year_sequence"),
        ),
        transform=_hash_token,
    )
    op.create_index("ix_issued_attestations_status", "issued_attestations", ["status"])
    op.create_index("ix_issued_attestations_created_at", "issued_attestations", ["created_at"])
    op.create_index("ix_issued_attestations_issuer_id", "issued_attestations", ["issuer_id"])
    op.create_index("ix_issued_attestations_generation_id", "issued_attestations", ["generation_id"])

    op.create_table(
        "verification_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("channel", sa.String(20), nullable=False, server_default="url"),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("attestation_id", sa.Integer, sa.ForeignKey("issued_attestations.id", ondelete="SET NULL")),
    )
    op.create_index("ix_verification_events_created_at", "verification_events", ["created_at"])

    # ----------------------------------------------------------- app_settings
    # Comportement préservé : une URL déjà configurée continue de produire des QR.
    row = bind.execute(sa.text("SELECT value FROM app_settings WHERE key='verification_base_url'")).first()
    if row and (row[0] or "").strip():
        bind.execute(sa.text(
            "INSERT INTO app_settings (key, value) VALUES ('verification_qr_enabled', '1')"
        ))
        bind.execute(sa.text(
            "INSERT INTO app_settings (key, value) VALUES ('verification_used_base_urls', :v)"
        ), {"v": json.dumps([row[0].strip()])})


def downgrade() -> None:
    """Retour au schéma historique.

    Les jetons en clair ne peuvent pas être reconstitués à partir de leur
    empreinte : la colonne ``verification_token`` est recréée avec la valeur
    ``sha256:<empreinte>`` et les anciens QR ne seront plus vérifiables par le
    code historique. Restaurez plutôt la sauvegarde prise avant migration.
    """
    bind = op.get_bind()
    op.drop_table("verification_events")
    op.drop_table("user_template_preferences")
    op.drop_table("template_versions")

    rows = bind.execute(sa.text("SELECT * FROM issued_attestations")).mappings().all()
    op.drop_table("issued_attestations")
    op.create_table(
        "issued_attestations",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("template_id", sa.Integer),
        sa.Column("template_name", sa.Text, nullable=False),
        sa.Column("issue_year", sa.Integer, nullable=False),
        sa.Column("sequence_number", sa.Integer, nullable=False),
        sa.Column("serial_number", sa.Text, nullable=False, unique=True),
        sa.Column("verification_token", sa.Text, nullable=False, unique=True),
        sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'pending'")),
        sa.Column("issued_at", sa.Text),
        sa.UniqueConstraint("issue_year", "sequence_number"),
        sqlite_autoincrement=True,
    )
    if rows:
        t = sa.table("issued_attestations", *[sa.column(c) for c in (
            "id", "template_id", "template_name", "issue_year", "sequence_number", "serial_number",
            "verification_token", "status", "issued_at")])
        bind.execute(t.insert(), [{
            "id": r["id"], "template_id": r["template_id"], "template_name": r["template_name"],
            "issue_year": r["issue_year"], "sequence_number": r["sequence_number"],
            "serial_number": r["serial_number"], "verification_token": f"sha256:{r['token_hash']}",
            "status": "issued" if r["status"] == "issued" else ("pending" if r["status"] == "pending" else r["status"]),
            "issued_at": r["issued_at"]} for r in rows])

    for table, cols in (
        ("generations", ["id", "template_name", "source_name", "people_count", "pdf_count", "zip_path", "combined_pdf_path", "created_at"]),
        ("templates", ["id", "name", "kind", "content", "source_path", "settings_json", "created_at", "updated_at"]),
    ):
        data = bind.execute(sa.text(f"SELECT {', '.join(cols)} FROM {table}")).mappings().all()
        op.drop_table(table)
        ddl = {
            "templates": """CREATE TABLE templates (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'html', content TEXT NOT NULL, source_path TEXT,
                settings_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
            "generations": """CREATE TABLE generations (id INTEGER PRIMARY KEY AUTOINCREMENT, template_name TEXT NOT NULL,
                source_name TEXT NOT NULL, people_count INTEGER NOT NULL, pdf_count INTEGER NOT NULL, zip_path TEXT,
                combined_pdf_path TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        }[table]
        op.execute(ddl)
        if data:
            bind.execute(sa.table(table, *[sa.column(c) for c in cols]).insert(), [dict(r) for r in data])

    for table in ("audit_logs", "login_attempts", "user_invitations", "auth_sessions", "users"):
        op.drop_table(table)
    bind.execute(sa.text("DELETE FROM app_settings WHERE key IN ('verification_qr_enabled', 'verification_used_base_urls')"))
