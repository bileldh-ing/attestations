"""Tâches de maintenance planifiables (cron quotidien) :
purge des événements de vérification (90 j), sessions expirées, tentatives de
connexion anciennes, imports temporaires (staging) et dossiers de génération
sans PDF. Aucun PDF officiel émis n'est supprimé.
"""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete  # noqa: E402

from database import db  # noqa: E402
from database.models import AuthSession, LoginAttempt, utcnow  # noqa: E402
from services.attestation_service import cleanup_failed_generations  # noqa: E402
from services.template_studio_service import cleanup_staging  # noqa: E402
from services.verification_service import purge_verification_events  # noqa: E402


def main() -> None:
    events = purge_verification_events()
    with db.session_scope() as s:
        sessions = s.execute(delete(AuthSession).where(AuthSession.expires_at < utcnow() - timedelta(days=30))).rowcount
        attempts = s.execute(delete(LoginAttempt).where(LoginAttempt.created_at < utcnow() - timedelta(days=30))).rowcount
    staging = cleanup_staging()
    folders = cleanup_failed_generations()
    print(f"événements={events} sessions={sessions} tentatives={attempts} staging={staging} dossiers_vides={folders}")


if __name__ == "__main__":
    main()
