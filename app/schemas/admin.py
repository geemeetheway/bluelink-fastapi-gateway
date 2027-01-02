from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.vehicle import UtcDatetime

EntryKind = Literal["read", "wake", "command", "login", "action", "alert", "error"]
Result = Literal["success", "failed", "pending", "unknown"]
KeptDays = Annotated[int | None, Field(ge=7, le=3650, description="Nul : sans limite.")]


class JournalEntry(BaseModel):
    """Ce qui a été demandé à Hyundai, ou ce que l'application a fait toute seule."""

    id: str
    at: UtcDatetime
    kind: EntryKind
    vehicle_id: int | None
    # Nom de la commande ou de l'étape de connexion
    name: str | None = None
    message: str | None = None
    source: Literal["manual", "auto", "home"] | None = None
    result: Result | None = None
    duration_ms: int | None = None


class Health(BaseModel):
    """`problems` dit en clair ce qui ne va pas, du plus grave au moins grave."""

    verdict: Literal["ok", "warn", "down"]
    problems: list[str]
    mode: Literal["mock", "python"]
    connected: bool
    last_success_at: UtcDatetime | None = Field(description="Dernière lecture réussie.")
    car_reported_at: UtcDatetime | None = Field(description="Dernier relevé de la voiture.")
    next_read_at: UtcDatetime | None
    sync_minutes: int
    started_at: UtcDatetime
    errors_24h: int
    recent_errors: list[JournalEntry]


class ActivityDay(BaseModel):
    day: date
    reads: int = 0
    reads_failed: int = 0
    wakes: int = 0
    wakes_failed: int = 0
    commands: int = 0
    commands_failed: int = 0


class Activity(BaseModel):
    days: list[ActivityDay]
    average_wake_ms: int | None = Field(description="Durée moyenne d'un réveil réussi.")
    average_command_ms: int | None


class CarDay(BaseModel):
    day: date
    battery_12v: int | None = Field(None, description="Niveau le plus bas du jour, en %.")
    charged_kwh: float = 0
    cost: float = 0
    distance_km: float = 0
    per_100_km: float | None = None


class AdminVehicle(BaseModel):
    id: int
    nickname: str | None
    vin_end: str | None = Field(description="Quatre derniers caractères du numéro de série.")
    linked: bool = Field(description="Lié au compte Hyundai.")
    is_active: bool
    readings: int
    first_reading_at: UtcDatetime | None


class VehicleUpdate(BaseModel):
    nickname: str | None = Field(None, max_length=60)
    is_active: bool | None = None


class Device(BaseModel):
    id: int
    label: str
    service: str
    created_at: UtcDatetime | None
    last_sent_at: UtcDatetime | None


class Retention(BaseModel):
    """
    Durées de conservation, en jours. Sans limite au départ pour les relevés :
    l'historique et les rapports sont calculés à partir d'eux.
    """

    operations_days: KeptDays = 90
    events_days: KeptDays = 365
    readings_days: KeptDays = None

    model_config = ConfigDict(extra="ignore")


class JournalPage(BaseModel):
    entries: list[JournalEntry]
    # À repasser dans `before` pour la suite
    next_before: datetime | None
