"""Bibliothèque de modèles versionnée (dossier ``templates/``).

Les modèles de la bibliothèque sont en lecture seule : « Utiliser ce modèle »
crée une copie en base, modifiable dans le Template Studio, sans jamais
écraser les fichiers du dépôt.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import config as app_config

SAMPLE_VALUES = {
    "CIVILITE": "Madame", "PRENOM": "Ines", "NOM": "BEN SALEM", "CIN": "12345678",
    "SPECIALITE": "Génie logiciel", "SPECIALITE_AR": "هندسة البرمجيات", "CLASSE": "Licence 3",
    "ANNEE_UNIVERSITAIRE": "2025-2026", "DATE_GENERATION": "27/12/2026", "LIEU": "Sousse",
    "SIGNATAIRE": "Pr. Karim Haddad", "ETABLISSEMENT": "Institut Supérieur des Sciences Appliquées",
    "ETABLISSEMENT_AR": "المعهد العالي للعلوم التطبيقية", "FORMATION": "Data Science appliquée",
    "DUREE": "120 heures", "MENTION": "Très bien", "EVENEMENT": "Journées de l'innovation 2026",
    "ENTREPRISE": "Société Tunisienne d'Ingénierie", "DATE_DEBUT": "02/02/2026", "DATE_FIN": "30/06/2026",
    "FONCTION": "Enseignant", "NUMERO_ATTESTATION": "ATT-2026-000123", "NUM_INSCRIPTION": "ISSA20260001",
    "DATE_NAISSANCE": "15/05/2003",
}


@dataclass(frozen=True)
class LibraryTemplate:
    slug: str
    name: str
    description: str
    category: str
    tags: tuple[str, ...]
    page: dict[str, Any]
    placeholders: tuple[str, ...]
    license: str
    original: bool
    directory: Path

    @property
    def html(self) -> str:
        return (self.directory / "template.html").read_text(encoding="utf-8")

    @property
    def css(self) -> str:
        return (self.directory / "styles.css").read_text(encoding="utf-8")

    @property
    def thumbnail(self) -> Path:
        return self.directory / "thumbnail.png"

    @property
    def orientation(self) -> str:
        return self.page.get("orientation", "portrait")


def _library_dir() -> Path:
    return app_config.TEMPLATE_LIBRARY_DIR


@lru_cache(maxsize=1)
def _load_cached(root: str, mtime: float) -> tuple[LibraryTemplate, ...]:
    base = Path(root)
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    items = []
    for entry in manifest.get("templates", []):
        directory = (base / entry["path"]).resolve()
        if base.resolve() not in directory.parents:
            continue
        meta = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        items.append(LibraryTemplate(
            slug=meta["id"], name=meta["name"], description=meta.get("description", ""),
            category=meta.get("category", ""), tags=tuple(meta.get("tags", [])), page=meta.get("page", {}),
            placeholders=tuple(meta.get("placeholders", [])), license=meta.get("license", ""),
            original=bool(meta.get("original")), directory=directory,
        ))
    return tuple(items)


def list_library() -> list[LibraryTemplate]:
    root = _library_dir()
    manifest = root / "manifest.json"
    if not manifest.exists():
        return []
    return list(_load_cached(str(root), manifest.stat().st_mtime))


def get_library_template(slug: str) -> LibraryTemplate | None:
    return next((t for t in list_library() if t.slug == slug), None)


def categories() -> list[str]:
    return sorted({t.category for t in list_library()})
