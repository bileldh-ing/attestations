"""Journal d'audit : qui a fait quoi, sur quoi, quand. Jamais de secret."""
from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import AuditLog

logger = logging.getLogger("attestations.audit")
_FORBIDDEN_KEYS = {"password", "token", "session", "secret", "hash", "cookie"}


def _clean(metadata: dict[str, Any] | None) -> dict[str, Any]:
    cleaned = {}
    for key, value in (metadata or {}).items():
        if any(word in key.lower() for word in _FORBIDDEN_KEYS):
            continue
        cleaned[key] = value if isinstance(value, (int, float, bool)) or value is None else str(value)[:300]
    return cleaned


def record(session: Session, *, actor_id: int | None, actor_email: str, action: str,
           target_type: str = "", target_id: Any = "", metadata: dict[str, Any] | None = None) -> None:
    entry = AuditLog(actor_id=actor_id, actor_email=actor_email or "", action=action, target_type=target_type,
                     target_id=str(target_id or ""), metadata_json=json.dumps(_clean(metadata), ensure_ascii=False))
    session.add(entry)
    session.flush()
    logger.info("audit action=%s target=%s:%s actor=%s", action, target_type, target_id, actor_id)


def list_entries(session: Session, *, limit: int = 300, action: str = "") -> list[AuditLog]:
    query = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if action:
        query = query.where(AuditLog.action == action)
    return list(session.scalars(query))
