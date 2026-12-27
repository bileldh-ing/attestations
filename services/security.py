"""Primitives de sécurité : jetons opaques, empreintes, Argon2id, politique de mot de passe."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Référence OWASP (Password Storage Cheat Sheet) : Argon2id, m=19 MiB, t=2, p=1.
# À réévaluer sur le VPS cible : `python -m scripts.benchmark_argon2`.
ARGON2_MEMORY_KIB = 19 * 1024
ARGON2_TIME_COST = 2
ARGON2_PARALLELISM = 1

_HASHER = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_KIB,
    parallelism=ARGON2_PARALLELISM,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)
# Empreinte factice : la vérification d'un compte inexistant prend le même temps
# qu'un compte réel (limite l'énumération par mesure du temps de réponse).
_DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(24))

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256
_COMMON_PASSWORDS = {
    "password", "motdepasse", "azertyuiop", "qwertyuiop", "123456789012", "administrateur",
    "attestations", "password1234", "azerty123456", "000000000000", "111111111111",
}


def new_token(nbytes: int = 32) -> str:
    """Jeton opaque cryptographiquement aléatoire (≥ 32 octets d'entropie)."""
    return secrets.token_urlsafe(nbytes)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _HASHER.verify(password_hash or _DUMMY_HASH, password) and bool(password_hash)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def password_problems(password: str, *, email: str = "") -> list[str]:
    """Retourne la liste des règles non respectées (vide si le mot de passe est acceptable)."""
    problems = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"au moins {MIN_PASSWORD_LENGTH} caractères")
    if len(password) > MAX_PASSWORD_LENGTH:
        problems.append(f"au plus {MAX_PASSWORD_LENGTH} caractères")
    classes = sum(bool(re.search(p, password)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    if classes < 3:
        problems.append("au moins trois types de caractères (minuscules, majuscules, chiffres, symboles)")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or len(set(password)) < 5:
        problems.append("un mot de passe moins prévisible")
    local_part = re.sub(r"[^a-z0-9]", "", email.split("@", 1)[0].lower())
    if local_part and len(local_part) >= 4 and local_part in re.sub(r"[^a-z0-9]", "", lowered):
        problems.append("ne pas contenir l'adresse e-mail")
    return problems


def validate_password(password: str, *, email: str = "") -> None:
    problems = password_problems(password, email=email)
    if problems:
        raise ValueError("Le mot de passe doit respecter : " + "; ".join(problems) + ".")


_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}$")


def normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if not _EMAIL_RE.match(value):
        raise ValueError("Adresse e-mail invalide.")
    return value


def mask_token(token: str) -> str:
    """Pour les journaux : ne jamais écrire un jeton complet."""
    return (token[:4] + "…") if token else ""
