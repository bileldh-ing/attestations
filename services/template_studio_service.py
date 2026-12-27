"""Template Studio : opérations sur les modèles avec contrôle des rôles.

* Administrateur : créer, modifier, dupliquer, supprimer, importer, restaurer.
* Opérateur : consulter, prévisualiser, utiliser, configurer les associations.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import config as app_config
from database import db
from database.repositories import templates as repo
from services import audit_service
from services.html_template_service import (
    ALLOWED_ASSET_SUFFIXES,
    strip_special_image_sources,
    ParsedTemplate,
    parse_html_document,
    sanitize_css,
    sanitize_html,
    template_source,
)
from services.library_service import get_library_template
from services.permissions import Principal, require
from services.render_service import asset_dir_for, template_assets_root

MAX_INLINE_IMAGE_BYTES = 3 * 1024 * 1024


def asset_key_for(template_id: int) -> str:
    return f"tpl{int(template_id)}"


def _audit(s, actor: Principal, action: str, template_id: Any, **meta: Any) -> None:
    audit_service.record(s, actor_id=actor.id, actor_email=actor.email, action=action,
                         target_type="template", target_id=template_id, metadata=meta)


# ------------------------------------------------------------------ listing

def list_templates(actor: Principal, *, search: str = "", category: str = "", favorites_only: bool = False
                   ) -> list[dict[str, Any]]:
    require(actor, "template.use")
    with db.session_scope() as s:
        prefs = repo.get_preferences(s, actor.id)
        rows = []
        for template in repo.list_all(s):
            data = repo.to_dict(template)
            pref = prefs.get(template.id)
            data["favorite"] = bool(pref and pref.favorite)
            data["last_used_at"] = pref.last_used_at if pref else None
            rows.append(data)
    needle = search.strip().casefold()
    if needle:
        rows = [r for r in rows if needle in (r["name"] + " " + (r["description"] or "") + " " + (r["category"] or "")).casefold()]
    if category:
        rows = [r for r in rows if (r["category"] or "") == category]
    if favorites_only:
        rows = [r for r in rows if r["favorite"]]
    return rows


def get_template(actor: Principal, template_id: int) -> dict[str, Any] | None:
    require(actor, "template.use")
    return db.get_template(template_id)


def toggle_favorite(actor: Principal, template_id: int) -> bool:
    require(actor, "template.use")
    with db.session_scope() as s:
        return repo.toggle_favorite(s, actor.id, template_id)


def mark_used(actor: Principal, template_id: int) -> None:
    require(actor, "template.use")
    with db.session_scope() as s:
        repo.touch_used(s, actor.id, template_id)


# --------------------------------------------------------------- mutations

def _validate_inline_images(markup: str) -> None:
    for match in re.finditer(r"data:image/[a-z+]+;base64,([A-Za-z0-9+/=]+)", markup):
        if len(match.group(1)) * 3 / 4 > MAX_INLINE_IMAGE_BYTES:
            raise ValueError("Une image intégrée dépasse 3 Mo. Réduisez sa taille avant de l'insérer.")


def save_studio_template(actor: Principal, *, template_id: int | None, name: str, html: str, css: str,
                         page: dict[str, Any], category: str = "", description: str = "",
                         settings: dict[str, Any] | None = None, note: str = "",
                         staging_key: str | None = None, source: dict | None = None) -> int:
    require(actor, "template.manage")
    if not name.strip():
        raise ValueError("Le nom du modèle est requis.")
    _validate_inline_images(html)
    # Les emplacements spéciaux (logo, QR…) ne conservent pas l'image d'aperçu de l'éditeur.
    html = strip_special_image_sources(html)
    safe_html = sanitize_html(html)
    safe_css = sanitize_css(css)
    if not re.sub(r"<[^>]+>", "", safe_html).strip() and "<img" not in safe_html:
        raise ValueError("Le modèle ne contient aucun contenu utilisable.")
    existing = db.get_template(template_id) if template_id else None
    current_settings = json.loads(existing["settings_json"] or "{}") if existing else {}
    if settings:
        current_settings.update(settings)
    with db.session_scope() as s:
        new_id = repo.save(
            s, name=name.strip(), kind="studio", content=existing["content"] if existing else "",
            settings=current_settings, source_path=existing["source_path"] if existing else None,
            template_id=template_id, html=safe_html, css=safe_css, page=page, category=category,
            description=description, owner_id=actor.id if not existing else None, visibility="global",
            source=source, actor_id=actor.id, version_note=note,
        )
        repo.set_draft(s, new_id, None)
        _audit(s, actor, "template.created" if not existing else "template.updated", new_id, name=name.strip())
    if staging_key:
        _promote_staging(staging_key, new_id)
    return new_id


def save_template_settings(actor: Principal, template_id: int, updates: dict[str, Any]) -> None:
    """Associations, valeurs fixes et règles (opérateur autorisé) ; signature/cachet : admin."""
    sensitive = {"authorized_assets", "signature_path", "stamp_path", "quality_code"}
    require(actor, "template.manage" if sensitive & set(updates) else "template.configure")
    template = db.get_template(template_id)
    if template is None:
        raise ValueError("Modèle introuvable.")
    settings = json.loads(template["settings_json"] or "{}")
    settings.update(updates)
    with db.session_scope() as s:
        repo.save(s, name=template["name"], kind=template["kind"], content=template["content"], settings=settings,
                  source_path=template["source_path"], template_id=template_id, new_version=False, actor_id=actor.id)
        _audit(s, actor, "template.settings_updated", template_id, keys=",".join(sorted(updates)))


def autosave_draft(actor: Principal, template_id: int, draft: dict[str, Any]) -> None:
    require(actor, "template.manage")
    with db.session_scope() as s:
        repo.set_draft(s, template_id, draft)


def use_library_template(actor: Principal, slug: str) -> int:
    require(actor, "template.manage")
    item = get_library_template(slug)
    if item is None:
        raise ValueError("Modèle de bibliothèque introuvable.")
    with db.session_scope() as s:
        new_id = repo.save(
            s, name=item.name, kind="studio", content="", settings={}, html=sanitize_html(item.html),
            css=sanitize_css(item.css), page=item.page, category=item.category, description=item.description,
            library_slug=item.slug, owner_id=actor.id, visibility="global", actor_id=actor.id,
            source={"origin": "library", "slug": item.slug, "license": item.license, "original": item.original},
            version_note=f"Créé depuis la bibliothèque ({item.slug})",
        )
        _audit(s, actor, "template.created_from_library", new_id, slug=slug)
    return new_id


def duplicate_template(actor: Principal, template_id: int) -> int:
    require(actor, "template.manage")
    template = db.get_template(template_id)
    if template is None:
        raise ValueError("Modèle introuvable.")
    markup, css, page = template_source(template)
    settings = json.loads(template["settings_json"] or "{}")
    settings.pop("signature_path", None)
    settings.pop("stamp_path", None)
    settings["authorized_assets"] = False
    with db.session_scope() as s:
        new_id = repo.save(s, name=f"{template['name']} (copie)", kind="studio", content=template["content"],
                           settings=settings, html=markup, css=css, page=page, category=template["category"],
                           description=template["description"], owner_id=actor.id, actor_id=actor.id,
                           source=json.loads(template["source_json"] or "{}"), version_note=f"Copie du modèle {template_id}")
        _audit(s, actor, "template.duplicated", new_id, source_id=template_id)
    src_dir = template_assets_root() / asset_key_for(template_id) / "files"
    if src_dir.is_dir():
        shutil.copytree(src_dir, asset_dir_for(asset_key_for(new_id)), dirs_exist_ok=True)
    return new_id


def delete_template(actor: Principal, template_id: int) -> None:
    require(actor, "template.manage")
    from services.assets import delete_template_assets

    with db.session_scope() as s:
        repo.delete(s, template_id)
        _audit(s, actor, "template.deleted", template_id)
    delete_template_assets(template_id)
    shutil.rmtree(template_assets_root() / asset_key_for(template_id), ignore_errors=True)


def list_versions(actor: Principal, template_id: int) -> list[dict[str, Any]]:
    require(actor, "template.use")
    with db.session_scope() as s:
        return [{"version": v.version, "name": v.name, "note": v.note, "created_at": v.created_at,
                 "created_by": v.created_by} for v in repo.list_versions(s, template_id)]


def restore_version(actor: Principal, template_id: int, version: int) -> int:
    require(actor, "template.manage")
    with db.session_scope() as s:
        new_version = repo.restore_version(s, template_id, version, actor_id=actor.id)
        _audit(s, actor, "template.version_restored", template_id, version=version)
        return new_version


# ------------------------------------------------------------- import/export

class ImportError_(ValueError):
    pass


def _safe_zip_members(archive: zipfile.ZipFile) -> dict[str, bytes]:
    infos = archive.infolist()
    if len(infos) > app_config.TEMPLATE_ZIP_MAX_FILES:
        raise ImportError_("L'archive contient trop de fichiers.")
    total = 0
    files: dict[str, bytes] = {}
    for info in infos:
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or name.startswith("/") or ":" in path.parts[0]:
            raise ImportError_(f"Chemin refusé dans l'archive : {name[:80]}")
        mode = (info.external_attr >> 16) & 0o177777
        if stat.S_ISLNK(mode):
            raise ImportError_(f"Lien symbolique refusé : {name[:80]}")
        if any(part.startswith("__MACOSX") or part.startswith(".") for part in path.parts):
            continue
        suffix = path.suffix.lower()
        if suffix not in ALLOWED_ASSET_SUFFIXES | {".html", ".htm"}:
            continue  # types non pris en charge ignorés (signalés par l'analyse si référencés)
        total += info.file_size
        if total > app_config.TEMPLATE_ZIP_MAX_UNCOMPRESSED or info.file_size > 15 * 1024 * 1024:
            raise ImportError_("L'archive décompressée dépasse la taille autorisée.")
        if info.compress_size and info.file_size / info.compress_size > 200:
            raise ImportError_("Taux de compression suspect (bombe de décompression).")
        with archive.open(info) as handle:
            data = handle.read(info.file_size + 1)
        if len(data) > info.file_size:
            raise ImportError_("Taille de fichier incohérente dans l'archive.")
        files[str(path)] = data
    return files


def _strip_common_root(files: dict[str, bytes]) -> dict[str, bytes]:
    roots = {name.split("/", 1)[0] for name in files}
    if len(roots) == 1 and all("/" in name for name in files):
        root = next(iter(roots)) + "/"
        return {name[len(root):]: data for name, data in files.items()}
    return files


def import_template_file(data: bytes, filename: str) -> tuple[ParsedTemplate, str]:
    """Analyse un fichier .html/.htm/.zip. Retourne (modèle analysé, clé de staging des ressources)."""
    if len(data) > app_config.TEMPLATE_UPLOAD_MAX_BYTES:
        raise ImportError_("Le fichier dépasse la taille maximale autorisée.")
    suffix = Path(filename).suffix.lower()
    if suffix in {".html", ".htm"}:
        source = data.decode("utf-8", errors="replace")
        parsed = parse_html_document(source)
    elif suffix == ".zip":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                files = _strip_common_root(_safe_zip_members(archive))
        except zipfile.BadZipFile as error:
            raise ImportError_("Archive ZIP invalide.") from error
        html_files = sorted(n for n in files if n.lower().endswith((".html", ".htm")))
        if not html_files:
            raise ImportError_("Aucun fichier HTML dans l'archive.")
        main = next((n for n in html_files if PurePosixPath(n).name.lower() in {"index.html", "template.html"}), html_files[0])
        base_dir = str(PurePosixPath(main).parent)
        relative = {}
        for name, content in files.items():
            rel = name if base_dir in {"", "."} else (name[len(base_dir) + 1:] if name.startswith(base_dir + "/") else None)
            if rel:
                relative[rel] = content
        parsed = parse_html_document(files[main].decode("utf-8", errors="replace"), available_files=relative)
    else:
        raise ImportError_("Formats acceptés : .html, .htm ou .zip.")
    staging_key = "stg" + uuid.uuid4().hex[:16]
    if parsed.assets:
        target = asset_dir_for(staging_key)
        for rel, content in parsed.assets.items():
            destination = (target / rel).resolve()
            if target.resolve() not in destination.parents:
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
    return parsed, staging_key


def add_staging_asset(staging_key: str, relative_path: str, content: bytes) -> None:
    """Import manuel d'une ressource manquante signalée par l'analyse."""
    rel = PurePosixPath(relative_path.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts or rel.suffix.lower() not in ALLOWED_ASSET_SUFFIXES - {".css"}:
        raise ImportError_("Chemin ou type de ressource refusé.")
    if len(content) > 10 * 1024 * 1024:
        raise ImportError_("Ressource trop volumineuse.")
    target = asset_dir_for(staging_key) / str(rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


def _promote_staging(staging_key: str, template_id: int) -> None:
    source = template_assets_root() / staging_key
    if not staging_key.startswith("stg") or not source.is_dir():
        return
    target = template_assets_root() / asset_key_for(template_id)
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source / "files", target / "files", dirs_exist_ok=True)
    shutil.rmtree(source, ignore_errors=True)


def cleanup_staging(max_age_hours: int = 24) -> int:
    import time

    removed = 0
    root = template_assets_root()
    if not root.is_dir():
        return 0
    for directory in root.glob("stg*"):
        if directory.is_dir() and time.time() - directory.stat().st_mtime > max_age_hours * 3600:
            shutil.rmtree(directory, ignore_errors=True)
            removed += 1
    return removed


def export_template_package(actor: Principal, template_id: int) -> bytes:
    require(actor, "template.use")
    template = db.get_template(template_id)
    if template is None:
        raise ValueError("Modèle introuvable.")
    markup, css, page = template_source(template)
    metadata = {
        "name": template["name"], "category": template["category"], "description": template["description"],
        "page": page, "version": template["version"], "source": json.loads(template["source_json"] or "{}"),
        "exported_from": "Publipostage d'attestations",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("index.html", "<!DOCTYPE html>\n<html lang=\"fr\"><head><meta charset=\"utf-8\">"
                         f"<title>{template['name']}</title><link rel=\"stylesheet\" href=\"styles.css\"></head>"
                         f"<body>\n{markup}\n</body></html>\n")
        archive.writestr("styles.css", css + "\n")
        archive.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
        files_dir = template_assets_root() / asset_key_for(template_id) / "files"
        if files_dir.is_dir():
            for path in files_dir.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    archive.write(path, arcname=str(path.relative_to(files_dir)))
    return buffer.getvalue()


# --------------------------------------------------------------- thumbnails

def template_thumbnail(template: dict[str, Any], *, width_px: int = 640) -> Path | None:
    """Vignette d'un modèle en base (rendu Chromium mis en cache par version)."""
    from services.html_template_service import RenderAssets, build_document, page_dimensions
    from services.library_service import SAMPLE_VALUES
    from services.render_service import RenderError, render_png

    cache = template_assets_root() / "_thumbs"
    target = cache / f"{int(template['id'])}-v{int(template['version'] or 1)}-{width_px}.png"
    if target.exists():
        return target
    markup, css, page = template_source(template)
    key = asset_key_for(template["id"])
    has_assets = (template_assets_root() / key / "files").is_dir()
    document = build_document(markup, css, page, values=SAMPLE_VALUES, row=SAMPLE_VALUES,
                              assets=RenderAssets(), placeholders=True, title=template["name"])
    try:
        png = render_png(document, asset_key=key if has_assets else None, width_px=width_px,
                         page_mm=page_dimensions(page))
    except RenderError:
        return None
    cache.mkdir(parents=True, exist_ok=True)
    for old in cache.glob(f"{int(template['id'])}-v*-{width_px}.png"):
        old.unlink(missing_ok=True)
    target.write_bytes(png)
    return target
