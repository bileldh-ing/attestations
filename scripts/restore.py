"""Restauration d'une sauvegarde (vérifie les empreintes SHA-256).

    python -m scripts.restore data/backups/backup-20261227-020000 [--force] [--db-only]
Arrêtez l'application avant la restauration (docker compose stop streamlit-app auth-api).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.backup_service import restore_backup  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--force", action="store_true", help="Écrase la base existante")
    parser.add_argument("--db-only", action="store_true")
    args = parser.parse_args()
    restore_backup(args.folder, force=args.force, restore_files=not args.db_only)
    print("Restauration terminée. Lancez « python -m scripts.db_upgrade » puis redémarrez l'application.")


if __name__ == "__main__":
    main()
