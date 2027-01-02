# app/core/config.py
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _bluelink_env(name: str) -> AliasChoices:
    """Accepte MYBLUELINK_X (nom d'origine du .env) ou BLUELINK_X."""
    return AliasChoices(f"MYBLUELINK_{name}", f"BLUELINK_{name}")


class Settings(BaseSettings):
    """
    Paramètres de l'application, lus dans les variables d'environnement ou .env.

    Tout a une valeur par défaut : l'application démarre en mode simulé même
    sans identifiants Bluelink.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
        populate_by_name=True,
    )

    API_V1_STR: str = "/api/v1"

    # Sans clé valide, toutes les routes protégées répondent 503.
    API_KEY: SecretStr | None = None

    # Clé de l'administration, différente de API_KEY. Elle ne commande pas la voiture.
    ADMIN_API_KEY: SecretStr | None = None

    # Clé des raccourcis vocaux : lire, verrouiller et climatiser. Jamais déverrouiller.
    ASSIST_API_KEY: SecretStr | None = None

    # Clé du widget : lecture seulement.
    READ_API_KEY: SecretStr | None = None

    # Page React compilée, servie à la racine si ce dossier existe.
    WEB_DIR: Path = Path("frontend-react/dist")

    DATABASE_URL: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/bluelink"

    # "mock" : voiture simulée. "python" : vraie voiture.
    BLUELINK_IMPL: Literal["mock", "python"] = "mock"

    BLUELINK_USERNAME: str | None = Field(None, validation_alias=_bluelink_env("USERNAME"))
    BLUELINK_PASSWORD: SecretStr | None = Field(
        None, validation_alias=_bluelink_env("PASSWORD")
    )
    BLUELINK_PIN: SecretStr | None = Field(None, validation_alias=_bluelink_env("PIN"))
    BLUELINK_VIN: str | None = Field(None, validation_alias=_bluelink_env("VIN"))

    # Session Hyundai, conservée pour éviter un code de vérification à chaque démarrage.
    BLUELINK_TOKEN_FILE: Path = Path("data/bluelink_session.json")

    # Clé qui identifie ce serveur auprès des services d'alertes.
    PUSH_KEY_FILE: Path = Path("data/push_key.pem")
    # Contact exigé par la norme : « mailto:... » ou l'adresse d'un site, sans chemin.
    PUSH_CONTACT: str = "https://jimmylavoie.com"

    # Adresse iCal privée d'un agenda, pour préchauffer avant un rendez-vous. Un secret :
    # elle donne tout le contenu de l'agenda.
    CALENDAR_URL: SecretStr | None = None

    # Planificateur de voyage. Clé gratuite de developer.nlr.gov, pour la liste des bornes.
    STATIONS_API_KEY: SecretStr | None = None
    # Carte téléchargée une fois, à la demande : environ 1 Go pour le Québec.
    ROUTING_MAP_URL: str = (
        "https://download.geofabrik.de/north-america/canada/quebec-latest.osm.pbf"
    )
    ROUTING_DIR: Path = Path("data/routing")
    # Recherche d'une destination par son nom. « off » : seulement sur la carte.
    GEOCODER_URL: str = "https://nominatim.openstreetmap.org/search"

    # Home Assistant, par son serveur MQTT. Sans MQTT_HOST, rien n'est envoyé.
    MQTT_HOST: str | None = None
    MQTT_PORT: int = 1883
    MQTT_USERNAME: str | None = None
    MQTT_PASSWORD: SecretStr | None = None
    MQTT_TLS: bool = False

    # Pour l'heure des automatisations et le découpage par jour.
    TIMEZONE: str = "America/Toronto"

    # 0 = pas de lecture automatique.
    BLUELINK_SYNC_MINUTES: int = 30

    @field_validator("GEOCODER_URL")
    @classmethod
    def _geocoder_off(cls, value: str) -> str:
        return "" if value.strip().lower() == "off" else value

    @field_validator("BLUELINK_SYNC_MINUTES")
    @classmethod
    def _check_sync_minutes(cls, value: int) -> int:
        if value != 0 and value < 5:
            raise ValueError("BLUELINK_SYNC_MINUTES doit être 0 ou au moins 5")
        return value


settings = Settings()
