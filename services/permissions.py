"""Contrôle d'accès côté service : chaque opération privilégiée vérifie le rôle.

Masquer un lien de navigation n'est pas une sécurité : les fonctions de service
exigent un ``Principal`` valide, revalidé depuis la base à chaque exécution.
"""
from __future__ import annotations

from dataclasses import dataclass

from database.models import ROLE_ADMIN, ROLE_LABELS, ROLE_OPERATOR


class PermissionDenied(PermissionError):
    def __init__(self, message: str = "Action non autorisée pour votre rôle.") -> None:
        super().__init__(message)


@dataclass(frozen=True)
class Principal:
    id: int
    email: str
    display_name: str
    role: str
    must_change_password: bool = False
    session_id: int | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)


# Matrice des permissions (source unique, testée).
PERMISSIONS: dict[str, set[str]] = {
    "data.import": {ROLE_ADMIN, ROLE_OPERATOR},
    "template.use": {ROLE_ADMIN, ROLE_OPERATOR},
    "template.manage": {ROLE_ADMIN},
    "template.configure": {ROLE_ADMIN, ROLE_OPERATOR},
    "attestation.generate": {ROLE_ADMIN, ROLE_OPERATOR},
    "attestation.revoke": {ROLE_ADMIN},
    "attestation.list_all": {ROLE_ADMIN},
    "history.view_own": {ROLE_ADMIN, ROLE_OPERATOR},
    "history.view_all": {ROLE_ADMIN},
    "settings.manage": {ROLE_ADMIN},
    "users.manage": {ROLE_ADMIN},
    "audit.view": {ROLE_ADMIN},
}


def can(principal: Principal | None, permission: str) -> bool:
    return principal is not None and principal.role in PERMISSIONS.get(permission, set())


def require(principal: Principal | None, permission: str) -> Principal:
    if principal is None:
        raise PermissionDenied("Authentification requise.")
    if principal.must_change_password:
        raise PermissionDenied("Vous devez d'abord changer votre mot de passe.")
    if not can(principal, permission):
        raise PermissionDenied()
    return principal
