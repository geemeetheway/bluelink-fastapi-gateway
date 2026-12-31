# app/core/security.py
import secrets

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.core.config import settings

MIN_API_KEY_LENGTH = 16

_api_key_header = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Clé définie par API_KEY dans le fichier .env",
)


def require_api_key(provided: str | None = Security(_api_key_header)) -> None:
    """
    Exige la clé d'API. Ces routes peuvent déverrouiller une voiture : sans clé
    configurée, on refuse tout plutôt que de laisser l'accès ouvert.
    """
    expected = settings.API_KEY.get_secret_value() if settings.API_KEY else ""
    if len(expected) < MIN_API_KEY_LENGTH:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"API_KEY doit être définie dans .env (au moins {MIN_API_KEY_LENGTH} caractères).",
        )
    if not provided or not secrets.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé d'API absente ou invalide.")
