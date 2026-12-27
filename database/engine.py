"""Moteur SQLAlchemy partagé et gestion des sessions par opération.

* Un moteur est mis en cache par URL (sûr entre les sessions Streamlit).
* Une session SQLAlchemy est ouverte puis fermée pour chaque opération
  (``session_scope``) : aucune session globale ne fuit entre utilisateurs.
* Pour SQLite : ``foreign_keys=ON``, ``busy_timeout`` et mode WAL.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

_ENGINES: dict[str, Engine] = {}
_LOCK = threading.Lock()


def _configure_sqlite(engine: Engine, url: str) -> None:
    in_memory = ":memory:" in url or url.rstrip("/") in {"sqlite:", "sqlite://"}

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):  # pragma: no cover - exercised via tests
        # Laisse SQLAlchemy piloter les transactions (BEGIN explicite ci-dessous).
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        if not in_memory:
            # WAL est persistant au niveau du fichier ; le relancer est sans effet.
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn):  # pragma: no cover
        # BEGIN IMMEDIATE (option ``sqlite_immediate``) : verrou d'écriture pris dès
        # le début de la transaction, pour les opérations lecture→écriture comme
        # l'attribution des numéros de série. Les lectures restent en BEGIN simple.
        if conn.get_execution_options().get("sqlite_immediate"):
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            conn.exec_driver_sql("BEGIN")


def get_engine(url: str) -> Engine:
    with _LOCK:
        engine = _ENGINES.get(url)
        if engine is not None:
            return engine
        if url.startswith("sqlite"):
            path = url.split("sqlite:///", 1)[-1]
            if path and path != ":memory:":
                from pathlib import Path

                Path(path).parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine(
                url,
                connect_args={"check_same_thread": False, "timeout": 30},
                pool_pre_ping=True,
                future=True,
            )
            _configure_sqlite(engine, url)
        else:
            engine = create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5, future=True)
        _ENGINES[url] = engine
        return engine


def dispose_engine(url: str) -> None:
    with _LOCK:
        engine = _ENGINES.pop(url, None)
    if engine is not None:
        engine.dispose()


@contextmanager
def session_scope(url: str, *, immediate: bool = False) -> Iterator[Session]:
    """Ouvre une session transactionnelle : commit en sortie, rollback sur erreur.

    ``immediate=True`` réserve le verrou d'écriture SQLite dès le début de la
    transaction (sans effet sur PostgreSQL, qui utilise des contraintes uniques et
    des verrous de ligne).
    """
    factory = sessionmaker(bind=get_engine(url), expire_on_commit=False, future=True)
    session = factory()
    try:
        if immediate and url.startswith("sqlite"):
            session.connection(execution_options={"sqlite_immediate": True})
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
