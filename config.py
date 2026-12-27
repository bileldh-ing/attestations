"""Configuration centralisée de l'application.

Toutes les valeurs sensibles ou dépendantes de l'environnement proviennent des
variables d'environnement (voir ``.env.example``). Aucun secret n'est codé ici.
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


APP_ENV = _env("APP_ENV", "development").lower()
IS_PRODUCTION = APP_ENV == "production"

DATA_DIR = Path(_env("DATA_DIR", str(BASE_DIR / "data"))).resolve()
GENERATED_DIR = Path(_env("GENERATED_DIR", str(BASE_DIR / "generated"))).resolve()
BACKUP_DIR = Path(_env("BACKUP_DIR", str(DATA_DIR / "backups"))).resolve()
TEMPLATE_LIBRARY_DIR = Path(_env("TEMPLATE_LIBRARY_DIR", str(BASE_DIR / "templates"))).resolve()
DEFAULT_SQLITE_PATH = DATA_DIR / "attestations.db"
DATABASE_URL = _env("DATABASE_URL", f"sqlite:///{DEFAULT_SQLITE_PATH}")

# URL publique canonique (ex. https://attestations.mon-domaine.tn). Peut aussi être
# configurée par un administrateur depuis Paramètres ; la variable d'environnement
# sert de valeur initiale et de liste d'origines autorisées pour l'API d'auth.
PUBLIC_BASE_URL = _env("PUBLIC_BASE_URL", _env("APP_BASE_URL", ""))

SESSION_COOKIE_NAME = _env("SESSION_COOKIE_NAME", "att_session")
CSRF_COOKIE_NAME = _env("CSRF_COOKIE_NAME", "att_csrf")
SESSION_TTL_HOURS = _env_int("SESSION_TTL_HOURS", 8)
COOKIE_SECURE = _env_bool("COOKIE_SECURE", IS_PRODUCTION)
INVITATION_TTL_HOURS = _env_int("INVITATION_TTL_HOURS", 24)

# Politique anti-bruteforce
LOGIN_MAX_FAILURES_PER_ACCOUNT = _env_int("LOGIN_MAX_FAILURES_PER_ACCOUNT", 5)
LOGIN_MAX_FAILURES_PER_IP = _env_int("LOGIN_MAX_FAILURES_PER_IP", 20)
LOGIN_WINDOW_MINUTES = _env_int("LOGIN_WINDOW_MINUTES", 15)
LOGIN_LOCKOUT_MINUTES = _env_int("LOGIN_LOCKOUT_MINUTES", 15)

# Origines supplémentaires autorisées pour les requêtes POST d'authentification
EXTRA_ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in _env("AUTH_ALLOWED_ORIGINS", "").split(",") if o.strip()]

# Rendu PDF Chromium
PDF_RENDER_TIMEOUT_MS = _env_int("PDF_RENDER_TIMEOUT_MS", 30000)
PDF_MAX_CONCURRENCY = _env_int("PDF_MAX_CONCURRENCY", 2)
CHROMIUM_NO_SANDBOX = _env_bool("CHROMIUM_NO_SANDBOX", False)

# Import de modèles
TEMPLATE_UPLOAD_MAX_BYTES = _env_int("TEMPLATE_UPLOAD_MAX_BYTES", 10 * 1024 * 1024)
TEMPLATE_ZIP_MAX_UNCOMPRESSED = _env_int("TEMPLATE_ZIP_MAX_UNCOMPRESSED", 40 * 1024 * 1024)
TEMPLATE_ZIP_MAX_FILES = _env_int("TEMPLATE_ZIP_MAX_FILES", 200)

# Vérification par image
VERIFY_IMAGE_MAX_BYTES = _env_int("VERIFY_IMAGE_MAX_BYTES", 8 * 1024 * 1024)
VERIFY_IMAGE_MAX_PIXELS = _env_int("VERIFY_IMAGE_MAX_PIXELS", 40_000_000)

# Migrations automatiques au démarrage de Streamlit (développement uniquement).
AUTO_MIGRATE = _env_bool("AUTO_MIGRATE", not IS_PRODUCTION)

BACKUP_RETENTION_DAYS = _env_int("BACKUP_RETENTION_DAYS", 14)


def ensure_directories() -> None:
    for directory in (DATA_DIR, GENERATED_DIR, BACKUP_DIR, DATA_DIR / "assets", DATA_DIR / "template_assets"):
        directory.mkdir(parents=True, exist_ok=True)
