from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.models import (
    STATUS_FAILED,
    STATUS_ISSUED,
    STATUS_PENDING,
    STATUS_REVOKED,
    IssuedAttestation,
    sql_timestamp,
)
from services.security import new_token, token_hash


def reserve(session: Session, template_id: int | None, template_name: str, *, issuer_id: int | None = None,
            generation_id: int | None = None, year: int | None = None) -> dict[str, Any]:
    """Réserve le numéro suivant de l'année dans une transaction d'écriture.

    Sous SQLite la transaction est ouverte en ``BEGIN IMMEDIATE`` (sérialisation
    des écrivains) ; la contrainte unique (année, séquence) garantit l'unicité
    sur tous les moteurs, avec nouvelle tentative en cas de collision.
    """
    issue_year = year or datetime.now().year
    for _attempt in range(5):
        sequence = session.scalar(
            select(func.coalesce(func.max(IssuedAttestation.sequence_number), 0) + 1)
            .where(IssuedAttestation.issue_year == issue_year)
        )
        raw_token = new_token(32)
        record = IssuedAttestation(
            template_id=template_id, template_name=template_name, issue_year=issue_year,
            sequence_number=int(sequence), serial_number=f"ATT-{issue_year}-{int(sequence):06d}",
            token_hash=token_hash(raw_token), status=STATUS_PENDING, issuer_id=issuer_id,
            generation_id=generation_id, created_at=sql_timestamp(),
        )
        try:
            with session.begin_nested():
                session.add(record)
                session.flush()
        except IntegrityError:
            continue
        return {
            "id": record.id, "template_id": template_id, "template_name": template_name,
            "issue_year": issue_year, "sequence_number": record.sequence_number,
            "serial_number": record.serial_number, "verification_token": raw_token,
            "status": record.status, "issued_at": None,
        }
    raise RuntimeError("Impossible d'attribuer un numéro de série unique.")


def mark_issued(session: Session, attestation_id: int, *, pdf_path: str | None = None) -> None:
    record = session.get(IssuedAttestation, attestation_id)
    if record is None:
        raise ValueError(f"Attestation introuvable : {attestation_id}")
    if record.status not in {STATUS_PENDING, STATUS_ISSUED}:
        raise ValueError(f"Transition interdite depuis le statut {record.status}.")
    record.status = STATUS_ISSUED
    record.issued_at = sql_timestamp()
    if pdf_path:
        record.pdf_path = pdf_path
    session.flush()


def mark_failed(session: Session, attestation_id: int, reason: str) -> None:
    record = session.get(IssuedAttestation, attestation_id)
    if record is None:
        raise ValueError(f"Attestation introuvable : {attestation_id}")
    if record.status != STATUS_PENDING:
        raise ValueError(f"Transition interdite depuis le statut {record.status}.")
    record.status = STATUS_FAILED
    record.failure_reason = (reason or "")[:500]
    session.flush()


def revoke(session: Session, attestation_id: int, *, reason: str, actor_id: int | None) -> IssuedAttestation:
    record = session.get(IssuedAttestation, attestation_id)
    if record is None:
        raise ValueError("Attestation introuvable.")
    if record.status != STATUS_ISSUED:
        raise ValueError("Seule une attestation émise peut être révoquée.")
    record.status = STATUS_REVOKED
    record.revoked_at = sql_timestamp()
    record.revoked_by = actor_id
    record.revocation_reason = reason[:500]
    session.flush()
    return record


def find_by_token(session: Session, raw_token: str) -> IssuedAttestation | None:
    if not raw_token or len(raw_token) > 200:
        return None
    return session.scalars(select(IssuedAttestation).where(IssuedAttestation.token_hash == token_hash(raw_token))).first()


def get(session: Session, attestation_id: int) -> IssuedAttestation | None:
    return session.get(IssuedAttestation, attestation_id)


def search(session: Session, *, query: str = "", status: str = "", issuer_id: int | None = None,
           limit: int = 200) -> list[IssuedAttestation]:
    stmt = select(IssuedAttestation).order_by(IssuedAttestation.id.desc()).limit(limit)
    if query:
        stmt = stmt.where(IssuedAttestation.serial_number.ilike(f"%{query.strip()}%"))
    if status:
        stmt = stmt.where(IssuedAttestation.status == status)
    if issuer_id is not None:
        stmt = stmt.where(IssuedAttestation.issuer_id == issuer_id)
    return list(session.scalars(stmt))


def counts_by_status(session: Session) -> dict[str, int]:
    rows = session.execute(select(IssuedAttestation.status, func.count()).group_by(IssuedAttestation.status))
    return {status: count for status, count in rows}
