"""Migration contrôlée du schéma (sauvegarde automatique préalable).

    python -m scripts.db_upgrade                         # amène la base à la dernière révision
    python -m scripts.db_upgrade --import-legacy ./attestations.db   # reprend une ancienne base
    python -m scripts.db_upgrade --status
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config as app_config  # noqa: E402
from database.migrate import current_revision, head_revision, import_legacy_database, upgrade  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--import-legacy", type=Path, help="Ancienne base attestations.db à reprendre (copie, sans écrasement)")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    url = app_config.DATABASE_URL
    app_config.ensure_directories()
    if args.status:
        print(f"Base : {url.split('@')[-1]}\nRévision actuelle : {current_revision(url)}\nDernière révision : {head_revision(url)}")
        return
    if args.import_legacy:
        if not args.import_legacy.is_file():
            sys.exit(f"Fichier introuvable : {args.import_legacy}")
        target = import_legacy_database(args.import_legacy, url)
        print(f"Ancienne base copiée vers {target}")
    backup = upgrade(url)
    if backup:
        print(f"Sauvegarde préalable : {backup}")
    print(f"Schéma à jour (révision {current_revision(url)}).")


if __name__ == "__main__":
    main()
