"""Sauvegarde (base + fichiers) et purge selon la rétention.

    python -m scripts.backup                 # sauvegarde complète + purge
    python -m scripts.backup --db-only
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.backup_service import create_backup, prune_backups  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db-only", action="store_true")
    parser.add_argument("--destination", type=Path)
    args = parser.parse_args()
    folder = create_backup(destination=args.destination, include_files=not args.db_only)
    removed = prune_backups(destination=args.destination)
    print(f"Sauvegarde créée : {folder}")
    if removed:
        print(f"{len(removed)} ancienne(s) sauvegarde(s) supprimée(s).")


if __name__ == "__main__":
    main()
