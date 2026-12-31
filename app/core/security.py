# app/core/security.py
import secrets

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader
from pydantic import SecretStr

from app.core.config import settings

MIN_API_KEY_LENGTH = 16

_api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Clé définie par API_KEY dans le fichier .env (ADMIN_API_KEY pour /admin)",
)


def _usable(key: SecretStr | None) -> str | None:
    value = key.get_secret_value() if key else ""
    return value if len(value) >= MIN_API_KEY_LENGTH else None


def _matches(provided: str | None, expected: str) -> bool:
    return bool(provided) and secrets.compare_digest(provided.encode(), expected.encode())


def _not_configured(name: str) -> HTTPException:
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        f"{name} doit être définie dans .env (au moins {MIN_API_KEY_LENGTH} caractères).",
    )


def _refused() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé d'API absente ou invalide.")


def require_api_key(provided: str | None = Security(_api_key_header)) -> None:
    """
    Exige la clé d'API. Ces routes peuvent déverrouiller une voiture : sans clé
    configurée, on refuse tout plutôt que de laisser l'accès ouvert.
    """
    expected = _usable(settings.API_KEY)
    if expected is None:
        raise _not_configured("API_KEY")
    if not _matches(provided, expected):
        raise _refused()


def require_admin_key(provided: str | None = Security(_api_key_header)) -> None:
    """La clé de tous les jours, gardée dans un téléphone, ne donne pas accès ici."""
    expected = _usable(settings.ADMIN_API_KEY)
    if expected is None:
        raise _not_configured("ADMIN_API_KEY")
    if expected == _usable(settings.API_KEY):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "ADMIN_API_KEY et API_KEY doivent être différentes.",
        )
    if not _matches(provided, expected):
        raise _refused()
