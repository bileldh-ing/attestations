"""Création unique du premier administrateur (mot de passe saisi de façon masquée).

    python -m scripts.bootstrap_admin --email sami.achour@gmail.com
    python -m scripts.bootstrap_admin --email sami.achour@gmail.com --recover   # récupération

Le mot de passe n'est jamais affiché, journalisé ni stocké ailleurs que sous forme
d'empreinte Argon2id. Refuse de s'exécuter si un administrateur existe déjà
(sauf procédure de récupération explicite, qui impose un changement de mot de passe).
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import db  # noqa: E402
from services.auth_service import bootstrap_admin  # noqa: E402
from services.security import password_problems  # noqa: E402


def read_password(email: str) -> str:
    # Mode non interactif (CI) : variable d'environnement lue puis effacée, jamais affichée.
    env_value = os.environ.pop("BOOTSTRAP_ADMIN_PASSWORD", None)
    if env_value:
        return env_value
    if not sys.stdin.isatty():
        sys.exit("Saisie masquée impossible : lancez la commande dans un terminal interactif (docker compose exec -it …).")
    for _attempt in range(3):
        first = getpass.getpass("Nouveau mot de passe administrateur : ")
        problems = password_problems(first, email=email)
        if problems:
            print("Mot de passe refusé — il doit respecter : " + "; ".join(problems))
            continue
        if getpass.getpass("Confirmez le mot de passe : ") != first:
            print("Les deux saisies ne correspondent pas.")
            continue
        return first
    sys.exit("Échec après trois tentatives.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", default="Administrateur")
    parser.add_argument("--recover", action="store_true", help="Réinitialise le mot de passe d'un administrateur existant")
    args = parser.parse_args()
    db.init_db()
    password = read_password(args.email.strip().lower())
    try:
        user_id = bootstrap_admin(args.email, password, display_name=args.name, recovery=args.recover)
    except (RuntimeError, ValueError) as error:
        sys.exit(f"Erreur : {error}")
    finally:
        password = ""  # noqa: F841
    if args.recover:
        print(f"Compte administrateur #{user_id} récupéré. Toutes ses sessions ont été révoquées ; "
              "un changement de mot de passe sera exigé à la prochaine connexion.")
    else:
        print(f"Administrateur #{user_id} créé. Connectez-vous avec l'adresse {args.email.strip().lower()}.")


if __name__ == "__main__":
    main()
