from __future__ import annotations

from sqlalchemy.orm import Session

from database.models import AppSetting


def get(session: Session, key: str, default: str = "") -> str:
    row = session.get(AppSetting, key)
    return row.value if row is not None else default


def set(session: Session, key: str, value: str) -> None:  # noqa: A001 - API historique
    row = session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    session.flush()


def all_settings(session: Session) -> dict[str, str]:
    return {row.key: row.value for row in session.query(AppSetting).all()}
