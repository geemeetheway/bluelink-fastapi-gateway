# app/services/telematics/base.py
"""Contrat commun aux fournisseurs télématiques (voiture simulée ou Hyundai)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime, time
from enum import StrEnum
from typing import Any


class TelematicsError(Exception):
    """Échec chez le fournisseur. `http_status` est le code renvoyé par notre API."""

    http_status = 502


class NotConfigured(TelematicsError):
    http_status = 503


class LoginRequired(TelematicsError):
    """La session Hyundai est absente ou expirée : il faut se reconnecter."""

    http_status = 409


class InvalidRequest(TelematicsError):
    http_status = 422


class RateLimited(TelematicsError):
    http_status = 429


class CarUnreachable(TelematicsError):
    http_status = 504


class CodeMethod(StrEnum):
    EMAIL = "email"
    SMS = "sms"


class Command(StrEnum):
    LOCK = "lock"
    UNLOCK = "unlock"
    CLIMATE_START = "climate_start"
    CLIMATE_STOP = "climate_stop"
    CHARGE_START = "charge_start"
    CHARGE_STOP = "charge_stop"
    CHARGE_LIMITS = "charge_limits"
    # Plage de recharge gardée par la voiture : enabled, start, end
    CHARGE_SCHEDULE = "charge_schedule"


class CommandState(StrEnum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Connection:
    connected: bool
    # Un code de vérification est attendu; `code_methods` liste les envois possibles.
    code_required: bool = False
    code_methods: tuple[CodeMethod, ...] = ()


@dataclass(frozen=True)
class RemoteVehicle:
    external_id: str
    vin: str | None
    nickname: str | None
    model: str | None = None
    year: int | None = None


@dataclass(frozen=True)
class DailyStats:
    """Énergie et distance d'une journée."""

    day: date
    distance_km: float
    energy_kwh: float
    drivetrain_kwh: float | None = None
    climate_kwh: float | None = None
    accessories_kwh: float | None = None
    battery_care_kwh: float | None = None
    regen_kwh: float | None = None


# Ce qui peut rester ouvert, du nom que lui donnent nos relevés
OPENINGS = (
    "front_left_door",
    "front_right_door",
    "back_left_door",
    "back_right_door",
    "front_left_window",
    "front_right_window",
    "back_left_window",
    "back_right_window",
    "hood",
    "trunk",
    "sunroof",
)


@dataclass(frozen=True)
class Snapshot:
    """État de la voiture à un moment donné. `None` = valeur non fournie."""

    # Moment où la voiture a transmis cet état, en UTC.
    timestamp: datetime | None
    battery_level: int | None = None
    battery_12v_level: int | None = None
    odometer_km: float | None = None
    doors_locked: bool | None = None
    climate_on: bool | None = None
    # Vrai si ouvert, pour chaque nom de OPENINGS que la voiture transmet
    openings: dict[str, bool] | None = None
    is_charging: bool | None = None
    is_plugged: bool | None = None
    total_range_km: float | None = None
    remaining_charge_minutes: int | None = None
    charge_limit_ac: int | None = None
    charge_limit_dc: int | None = None
    # Horaire de recharge enregistré dans la voiture, à l'heure locale
    charge_schedule_on: bool | None = None
    charge_schedule_start: time | None = None
    charge_schedule_end: time | None = None
    latitude: float | None = None
    longitude: float | None = None
    daily: tuple[DailyStats, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict)


class TelematicsProvider(ABC):
    name: str

    @abstractmethod
    def connection(self) -> Connection:
        """État de la session, sans appel réseau."""

    @abstractmethod
    def login(self) -> Connection: ...

    @abstractmethod
    def send_code(self, method: CodeMethod) -> None: ...

    @abstractmethod
    def verify_code(self, code: str) -> Connection: ...

    @abstractmethod
    def list_vehicles(self) -> list[RemoteVehicle]: ...

    @abstractmethod
    def fetch_status(self, external_id: str, *, wake_car: bool = False) -> Snapshot:
        """
        Lit l'état. Par défaut, le dernier connu des serveurs; `wake_car`
        interroge la voiture elle-même, ce qui sollicite sa batterie 12 V.
        """

    @abstractmethod
    def send_command(self, external_id: str, command: Command, options: dict[str, Any]) -> str:
        """Envoie la commande et retourne son identifiant de suivi."""

    @abstractmethod
    def command_state(self, external_id: str, action_id: str) -> CommandState: ...
