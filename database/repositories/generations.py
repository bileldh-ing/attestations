from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import Generation

COLUMNS = ("id", "template_name", "source_name", "people_count", "pdf_count", "zip_path",
           "combined_pdf_path", "created_at", "owner_id", "template_id", "status", "error_count",
           "error_report_path")


def to_dict(generation: Generation) -> dict[str, Any]:
    return {column: getattr(generation, column) for column in COLUMNS}


def record(session: Session, **values: Any) -> int:
    generation = Generation(**values)
    session.add(generation)
    session.flush()
    return int(generation.id)


def get(session: Session, generation_id: int) -> Generation | None:
    return session.get(Generation, generation_id)


def update(session: Session, generation_id: int, **values: Any) -> None:
    generation = session.get(Generation, generation_id)
    if generation is None:
        raise ValueError("Génération introuvable.")
    for key, value in values.items():
        setattr(generation, key, value)
    session.flush()


def list(session: Session, owner_id: int | None = None) -> list[Generation]:  # noqa: A001
    query = select(Generation).order_by(Generation.created_at.desc(), Generation.id.desc())
    if owner_id is not None:
        query = query.where(Generation.owner_id == owner_id)
    return [*session.scalars(query)]
