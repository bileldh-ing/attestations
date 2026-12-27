from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import Template, TemplateVersion, UserTemplatePreference, sql_timestamp, utcnow

COLUMNS = (
    "id", "name", "kind", "content", "source_path", "settings_json", "created_at", "updated_at",
    "html", "css", "page_json", "category", "description", "library_slug", "thumbnail_path",
    "owner_id", "visibility", "status", "version", "source_json", "draft_json",
)


def to_dict(template: Template) -> dict[str, Any]:
    return {column: getattr(template, column) for column in COLUMNS}


def list_all(session: Session) -> list[Template]:
    return list(session.scalars(select(Template).order_by(Template.updated_at.desc(), Template.id.desc())))


def get(session: Session, template_id: int) -> Template | None:
    return session.get(Template, int(template_id)) if template_id else None


def get_by_library_slug(session: Session, slug: str) -> Template | None:
    return session.scalars(select(Template).where(Template.library_slug == slug)).first()


def _snapshot(session: Session, template: Template, *, note: str, created_by: int | None) -> None:
    session.add(TemplateVersion(
        template_id=template.id, version=template.version, name=template.name, content=template.content,
        html=template.html, css=template.css, page_json=template.page_json or "{}",
        settings_json=template.settings_json or "{}", note=note[:300], created_by=created_by,
    ))


def save(session: Session, *, name: str, kind: str, content: str, settings: dict[str, Any],
         source_path: str | None = None, template_id: int | None = None, html: str | None = None,
         css: str | None = None, page: dict | None = None, category: str | None = None,
         description: str | None = None, library_slug: str | None = None, thumbnail_path: str | None = None,
         owner_id: int | None = None, visibility: str | None = None, source: dict | None = None,
         actor_id: int | None = None, version_note: str = "", new_version: bool | None = None) -> int:
    """Crée ou met à jour un modèle.

    ``new_version`` : lorsque le contenu visuel change (HTML/CSS/contenu), une
    nouvelle version est historisée (restauration possible).
    """
    settings_json = json.dumps(settings, ensure_ascii=False)
    template = get(session, template_id) if template_id else None
    if template is None:
        template = Template(name=name, kind=kind, content=content, source_path=source_path,
                            settings_json=settings_json, version=1, owner_id=owner_id)
        session.add(template)
        created = True
    else:
        created = False
        content_changed = (template.content != content or (html is not None and template.html != html)
                           or (css is not None and template.css != css))
        if new_version or (new_version is None and content_changed):
            template.version = (template.version or 1) + 1
        template.name, template.kind, template.content = name, kind, content
        template.source_path = source_path
        template.settings_json = settings_json
        template.updated_at = sql_timestamp()
    for attr, value in (("html", html), ("css", css), ("category", category), ("description", description),
                        ("library_slug", library_slug), ("thumbnail_path", thumbnail_path),
                        ("visibility", visibility)):
        if value is not None:
            setattr(template, attr, value)
    if page is not None:
        template.page_json = json.dumps(page, ensure_ascii=False)
    if source is not None:
        template.source_json = json.dumps(source, ensure_ascii=False)
    session.flush()
    existing_version = session.scalars(select(TemplateVersion).where(
        TemplateVersion.template_id == template.id, TemplateVersion.version == template.version)).first()
    if existing_version is None:
        _snapshot(session, template, note=version_note or ("Création" if created else "Enregistrement"),
                  created_by=actor_id)
    else:
        # Même version (réglages seuls) : on garde l'instantané aligné.
        existing_version.name = template.name
        existing_version.settings_json = template.settings_json
    session.flush()
    return int(template.id)


def delete(session: Session, template_id: int) -> None:
    template = get(session, template_id)
    if template is not None:
        session.delete(template)
        session.flush()


def list_versions(session: Session, template_id: int) -> list[TemplateVersion]:
    return list(session.scalars(select(TemplateVersion).where(TemplateVersion.template_id == template_id)
                                .order_by(TemplateVersion.version.desc())))


def restore_version(session: Session, template_id: int, version: int, *, actor_id: int | None) -> int:
    template = get(session, template_id)
    snapshot = session.scalars(select(TemplateVersion).where(
        TemplateVersion.template_id == template_id, TemplateVersion.version == version)).first()
    if template is None or snapshot is None:
        raise ValueError("Version introuvable.")
    template.version = (template.version or 1) + 1
    template.name, template.content = snapshot.name, snapshot.content
    template.html, template.css, template.page_json = snapshot.html, snapshot.css, snapshot.page_json
    template.updated_at = sql_timestamp()
    session.flush()
    _snapshot(session, template, note=f"Restauration de la version {version}", created_by=actor_id)
    session.flush()
    return template.version


def set_draft(session: Session, template_id: int, draft: dict | None) -> None:
    template = get(session, template_id)
    if template is not None:
        template.draft_json = json.dumps(draft, ensure_ascii=False) if draft else None
        session.flush()


def get_preferences(session: Session, user_id: int) -> dict[int, UserTemplatePreference]:
    rows = session.scalars(select(UserTemplatePreference).where(UserTemplatePreference.user_id == user_id))
    return {row.template_id: row for row in rows}


def _pref(session: Session, user_id: int, template_id: int) -> UserTemplatePreference:
    pref = session.get(UserTemplatePreference, (user_id, template_id))
    if pref is None:
        pref = UserTemplatePreference(user_id=user_id, template_id=template_id, favorite=False)
        session.add(pref)
    return pref


def toggle_favorite(session: Session, user_id: int, template_id: int) -> bool:
    pref = _pref(session, user_id, template_id)
    pref.favorite = not pref.favorite
    session.flush()
    return pref.favorite


def touch_used(session: Session, user_id: int, template_id: int) -> None:
    _pref(session, user_id, template_id).last_used_at = utcnow()
    session.flush()
