# app/schemas/vehicle.py
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _as_utc(value: datetime) -> datetime:
    """La base stocke de l'UTC sans fuseau : on le précise dans la réponse."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]


class VehicleCreate(BaseModel):
    external_id: str | None = Field(None, description="Identifiant chez Hyundai.")
    vin: str | None = Field(
        None, description="Numéro de série du véhicule.", min_length=1, max_length=32
    )
    nickname: str | None = Field(None, description="Surnom, ex. « Ioniq 5 familiale ».")


class VehicleRead(VehicleCreate):
    id: int
    is_active: bool
    created_at: UtcDatetime

    model_config = ConfigDict(from_attributes=True)


class VehicleStatusRead(BaseModel):
    """Une valeur nulle signifie que Hyundai ne l'a pas fournie."""

    id: int
    vehicle_id: int
    timestamp: UtcDatetime
    battery_level: int | None = None
    battery_12v_level: int | None = None
    odometer_km: float | None = None
    doors_locked: bool | None = None
    climate_on: bool | None = None
    is_charging: bool | None = None
    is_plugged: bool | None = None
    total_range_km: float | None = None
    remaining_charge_minutes: int | None = None
    charge_limit_ac: int | None = None
    charge_limit_dc: int | None = None
    latitude: float | None = None
    longitude: float | None = None

    model_config = ConfigDict(from_attributes=True)


class WidgetRead(BaseModel):
    """Ni position, ni numéro de série : cette réponse sort d'une clé très limitée."""

    name: str
    battery_level: int | None
    range_km: float | None
    doors_locked: bool | None
    is_charging: bool | None
    read_at: UtcDatetime
