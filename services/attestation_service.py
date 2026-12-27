"""Préparation, aperçu et émission des attestations (pipeline Chromium unique).

Cycle de vie d'une attestation : ``pending`` (numéro réservé) → ``issued`` (PDF
validé et écrit atomiquement) ou ``failed`` (aucun PDF, jamais vérifiable).
Une ligne en échec n'interrompt pas le lot ; un rapport d'erreurs sans données
personnelles est produit.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

import config as app_config
from database import db
from database.repositories import attestations as attestation_repo
from database.repositories import generations as generation_repo
from services import audit_service
from services.assets import resolve_asset_path, validate_asset_paths
from services.html_template_service import RenderAssets, build_document, page_dimensions, template_source
from services.permissions import PermissionDenied, Principal, can, require
from services.render_service import ChromiumRenderer, RenderError, validate_pdf, write_atomic
from services.template_service import render_template, resolve_row_values
from services.verification_service import active_base_url, build_verification_url, create_qr_png

logger = logging.getLogger("attestations.issue")
_FILENAME_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1F]')


@dataclass
class TemplateContext:
    template: dict[str, Any]
    settings: dict[str, Any]
    markup: str
    css: str
    page: dict[str, Any]
    assets: RenderAssets
    missing_rule: str
    asset_key: str | None


def load_context(template_id: int) -> TemplateContext:
    from services.template_service import HIDE_MISSING_PARAGRAPHS_RULE

    template = db.get_template(template_id)
    if template is None:
        raise ValueError("Le modèle sélectionné n'existe plus.")
    settings = json.loads(template["settings_json"] or "{}")
    markup, css, page = template_source(template)
    logo = resolve_asset_path(db.get_app_setting("global_logo_path"))
    authorized = bool(settings.get("authorized_assets"))
    signature = resolve_asset_path(settings.get("signature_path") if authorized else None)
    stamp = resolve_asset_path(settings.get("stamp_path") if authorized else None)
    validate_asset_paths(logo=logo, signature=signature, stamp=stamp)
    from services.template_studio_service import asset_key_for

    key = asset_key_for(template_id)
    has_assets = (app_config.DATA_DIR / "template_assets" / key / "files").is_dir()
    return TemplateContext(
        template=template, settings=settings, markup=markup, css=css, page=page,
        assets=RenderAssets(logo=logo, signature=signature, stamp=stamp, quality_code=settings.get("quality_code", "")),
        missing_rule=settings.get("missing_rule", HIDE_MISSING_PARAGRAPHS_RULE), asset_key=key if has_assets else None,
    )


def row_document(ctx: TemplateContext, row: pd.Series | dict, mappings: dict, fixed_values: dict, *,
                 serial: str, qr_png: bytes | None = None, placeholders: bool = False) -> tuple[str, dict[str, str]]:
    values = resolve_row_values(row, mappings, fixed_values, ctx.missing_rule)
    values["NUMERO_ATTESTATION"] = serial
    assets = RenderAssets(logo=ctx.assets.logo, signature=ctx.assets.signature, stamp=ctx.assets.stamp,
                          qr_png=qr_png, quality_code=ctx.assets.quality_code)
    row_dict = dict(row) if not isinstance(row, dict) else row
    document = build_document(ctx.markup, ctx.css, ctx.page, values=values, row=row_dict, assets=assets,
                              missing_rule=ctx.missing_rule, placeholders=placeholders, title=ctx.template["name"])
    return document, values


def preview(actor: Principal, template_id: int, row, mappings: dict, fixed_values: dict, *,
            width_px: int = 1100) -> tuple[bytes, bytes, dict[str, str]]:
    """Aperçu PNG + PDF d'une personne (même document que l'émission, sans QR réel)."""
    require(actor, "template.use")
    ctx = load_context(template_id)
    sample_qr = create_qr_png("https://exemple.invalid/verify?token=APERCU-APERCU-APERCU")
    document, values = row_document(ctx, row, mappings, fixed_values, serial="APERÇU", qr_png=sample_qr)
    with ChromiumRenderer() as renderer:
        png = renderer.png(document, asset_key=ctx.asset_key, width_px=width_px, page_mm=page_dimensions(ctx.page))
        pdf = renderer.pdf(document, asset_key=ctx.asset_key, title=f"Aperçu — {ctx.template['name']}")
    return png, pdf, values


def safe_filename(pattern: str, values: dict[str, str], serial: str, index: int) -> str:
    name = render_template(pattern, values, escape_values=False)
    name = _FILENAME_FORBIDDEN.sub("_", name).strip(" .")[:120] or f"Attestation_{index}"
    return f"{name}_{serial}"


@dataclass
class BatchResult:
    generation_id: int
    directory: Path
    pdf_paths: list[Path] = field(default_factory=list)
    zip_path: Path | None = None
    combined_path: Path | None = None
    error_report: Path | None = None
    failures: list[dict[str, Any]] = field(default_factory=list)


def generate_batch(actor: Principal, template_id: int, df: pd.DataFrame, indices: list[int], *,
                   mappings: dict, fixed_values: dict, filename_pattern: str, combined: bool, source_name: str,
                   progress: Callable[[float, str], None] | None = None) -> BatchResult:
    require(actor, "attestation.generate")
    ctx = load_context(template_id)
    base_url = active_base_url()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    directory = app_config.GENERATED_DIR / f"generation_{stamp}_u{actor.id}"
    directory.mkdir(parents=True, exist_ok=False)
    generation_id = db.record_generation(ctx.template["name"], source_name or "Inconnu", len(indices), 0, None, None,
                                         owner_id=actor.id, template_id=template_id, status="running")
    result = BatchResult(generation_id=generation_id, directory=directory)
    used_names: set[str] = set()
    try:
        with ChromiumRenderer() as renderer:
            for position, index in enumerate(indices, 1):
                row = df.iloc[index]
                attestation = db.issue_attestation(template_id, ctx.template["name"], issuer_id=actor.id,
                                                   generation_id=generation_id)
                serial = attestation["serial_number"]
                try:
                    qr_url = build_verification_url(base_url, attestation["verification_token"]) if base_url else None
                    document, values = row_document(ctx, row, mappings, fixed_values, serial=serial,
                                                    qr_png=create_qr_png(qr_url) if qr_url else None)
                    pdf = renderer.pdf(document, asset_key=ctx.asset_key, title=f"{ctx.template['name']} — {serial}")
                    validate_pdf(pdf)
                    filename = safe_filename(filename_pattern, values, serial, position)
                    while filename in used_names:
                        filename += "_bis"
                    used_names.add(filename)
                    path = write_atomic(pdf, directory / f"{filename}.pdf")
                    db.mark_attestation_issued(attestation["id"], pdf_path=str(path))
                    result.pdf_paths.append(path)
                except Exception as error:  # une ligne en échec n'arrête pas le lot
                    reason = type(error).__name__ if not isinstance(error, (RenderError, ValueError, FileNotFoundError)) else str(error)
                    db.mark_attestation_failed(attestation["id"], reason[:300])
                    result.failures.append({"ligne": index + 2, "numero": serial, "erreur": reason[:300]})
                    logger.warning("generation row failed generation=%s serial=%s error=%s", generation_id, serial,
                                   type(error).__name__)
                if progress:
                    progress(position / len(indices), f"{position}/{len(indices)} — {serial}")
    except RenderError as error:
        db_update_generation(generation_id, status="failed", pdf_count=len(result.pdf_paths), error_count=len(indices))
        raise
    if result.pdf_paths:
        result.zip_path = directory / "attestations.zip"
        with zipfile.ZipFile(result.zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in result.pdf_paths:
                archive.write(path, arcname=path.name)
        if combined:
            from services.pdf_service import combine_pdf_files

            result.combined_path = directory / "attestations_regroupees.pdf"
            combine_pdf_files(result.pdf_paths, result.combined_path)
    if result.failures:
        result.error_report = directory / "rapport_erreurs.csv"
        with result.error_report.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=["ligne", "numero", "erreur"], delimiter=";")
            writer.writeheader()
            writer.writerows(result.failures)
    status = "completed" if not result.failures else ("partial" if result.pdf_paths else "failed")
    db_update_generation(generation_id, status=status, pdf_count=len(result.pdf_paths), error_count=len(result.failures),
                         zip_path=str(result.zip_path) if result.zip_path else None,
                         combined_pdf_path=str(result.combined_path) if result.combined_path else None,
                         error_report_path=str(result.error_report) if result.error_report else None)
    with db.session_scope() as s:
        audit_service.record(s, actor_id=actor.id, actor_email=actor.email, action="attestation.batch_generated",
                             target_type="generation", target_id=generation_id,
                             metadata={"issued": len(result.pdf_paths), "failed": len(result.failures),
                                       "template_id": template_id, "qr": bool(base_url)})
    return result


def db_update_generation(generation_id: int, **values: Any) -> None:
    with db.session_scope() as s:
        generation_repo.update(s, generation_id, **values)


# ---------------------------------------------------------------- downloads

def list_history(actor: Principal) -> list[dict[str, Any]]:
    require(actor, "history.view_own")
    owner = None if can(actor, "history.view_all") else actor.id
    return db.list_generations(owner_id=owner)


def generation_file(actor: Principal, generation_id: int, kind: str) -> Path:
    """Chemin d'un fichier de génération après contrôle de propriété et de confinement."""
    require(actor, "history.view_own")
    with db.session_scope() as s:
        generation = generation_repo.get(s, generation_id)
        if generation is None:
            raise FileNotFoundError("Génération introuvable.")
        if generation.owner_id != actor.id and not can(actor, "history.view_all"):
            raise PermissionDenied("Ce fichier appartient à un autre utilisateur.")
        raw = {"zip": generation.zip_path, "combined": generation.combined_pdf_path,
               "errors": generation.error_report_path}.get(kind)
    if not raw:
        raise FileNotFoundError("Fichier indisponible.")
    path = Path(raw)
    if not path.is_absolute():
        path = (app_config.BASE_DIR / path)
    path = path.resolve()
    root = app_config.GENERATED_DIR.resolve()
    legacy_root = (app_config.BASE_DIR / "generated").resolve()
    if not any(r in path.parents for r in (root, legacy_root)) or not path.is_file():
        raise FileNotFoundError("Fichier introuvable ou hors du dossier autorisé.")
    return path


# ------------------------------------------------------------ registry/revoke

def list_attestations(actor: Principal, *, query: str = "", status: str = "") -> list[dict[str, Any]]:
    require(actor, "history.view_own")
    issuer = None if can(actor, "attestation.list_all") else actor.id
    with db.session_scope() as s:
        return [{"id": a.id, "serial_number": a.serial_number, "template_name": a.template_name, "status": a.status,
                 "issued_at": a.issued_at, "created_at": a.created_at, "revoked_at": a.revoked_at,
                 "revocation_reason": a.revocation_reason, "issuer_id": a.issuer_id, "failure_reason": a.failure_reason}
                for a in attestation_repo.search(s, query=query, status=status, issuer_id=issuer)]


def revoke_attestation(actor: Principal, attestation_id: int, reason: str) -> None:
    require(actor, "attestation.revoke")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ValueError("Indiquez un motif de révocation (5 caractères minimum).")
    with db.session_scope() as s:
        record = attestation_repo.revoke(s, attestation_id, reason=reason, actor_id=actor.id)
        audit_service.record(s, actor_id=actor.id, actor_email=actor.email, action="attestation.revoked",
                             target_type="attestation", target_id=record.serial_number, metadata={"reason": reason})


def cleanup_failed_generations(max_age_days: int = 7) -> int:
    """Supprime les dossiers de génération sans PDF valide (aucun PDF officiel n'est supprimé)."""
    import time

    removed = 0
    for directory in app_config.GENERATED_DIR.glob("generation_*"):
        if directory.is_dir() and not any(directory.glob("*.pdf")) and time.time() - directory.stat().st_mtime > max_age_days * 86400:
            shutil.rmtree(directory, ignore_errors=True)
            removed += 1
    return removed
