# app/core/security.py
"""
Clés d'accès. Chacune ouvre le moins possible :

- API_KEY : la page de tous les jours, déverrouillage compris;
- ASSIST_API_KEY : raccourcis du téléphone, sans déverrouillage;
- READ_API_KEY : widget, lecture seulement;
- ADMIN_API_KEY : administration, sans commande de la voiture.
"""

import secrets
from collections.abc import Callable

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.core.config import settings

MIN_API_KEY_LENGTH = 16
KEY_NAMES = ("API_KEY", "ASSIST_API_KEY", "READ_API_KEY", "ADMIN_API_KEY")

_api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Clé définie par API_KEY dans le fichier .env (ADMIN_API_KEY pour /admin)",
)


def _usable_key(name: str) -> str | None:
    key = getattr(settings, name)
    value = key.get_secret_value() if key else ""
    return value if len(value) >= MIN_API_KEY_LENGTH else None


def _unavailable(message: str) -> HTTPException:
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, message)


def require_key(main: str, *others: str) -> Callable[..., None]:
    """
    Accepte la clé `main`, ou une des `others` si elle est configurée. Sans clé
    `main` configurée, on refuse tout plutôt que de laisser l'accès ouvert.
    """

    def check(provided: str | None = Security(_api_key_header)) -> None:
        if _usable_key(main) is None:
            raise _unavailable(
                f"{main} doit être définie dans .env "
                f"(au moins {MIN_API_KEY_LENGTH} caractères)."
            )
        configured = {name: key for name in KEY_NAMES if (key := _usable_key(name))}
        if len(set(configured.values())) < len(configured):
            # Deux clés pareilles : la plus limitée ouvrirait tout.
            raise _unavailable("Les clés de .env doivent toutes être différentes.")
        accepted = [configured[name] for name in (main, *others) if name in configured]
        if not provided or not any(
            secrets.compare_digest(provided.encode(), key.encode()) for key in accepted
        ):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé d'API absente ou invalide.")

    return check


require_api_key = require_key("API_KEY")
require_admin_key = require_key("ADMIN_API_KEY")
