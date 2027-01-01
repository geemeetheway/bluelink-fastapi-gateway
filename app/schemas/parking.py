# app/schemas/parking.py
from datetime import time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.schemas.vehicle import UtcDatetime

Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]


class ParkingCreate(BaseModel):
    """Position du téléphone, si elle est disponible."""

    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    accuracy_m: float | None = Field(None, ge=0)

    @model_validator(mode="after")
    def _check(self) -> "ParkingCreate":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("La position demande une latitude et une longitude.")
        return self


class ParkingNote(BaseModel):
    note: Note


class ParkingReminder(BaseModel):
    """La fin, par une durée ou par une heure. L'heure est locale : la prochaine à venir."""

    minutes: int | None = Field(None, ge=10, le=24 * 60)
    until: time | None = None
    lead_minutes: int = Field(15, ge=5, le=60, description="Alerte avant la fin.")

    @model_validator(mode="after")
    def _check(self) -> "ParkingReminder":
        if (self.minutes is None) == (self.until is None):
            raise ValueError("Choisir une durée ou une heure.")
        return self


class ParkingExtend(BaseModel):
    minutes: int = Field(ge=5, le=12 * 60)


class ParkingRead(BaseModel):
    parked_at: UtcDatetime
    note: str | None
    latitude: float | None
    longitude: float | None
    accuracy_m: int | None
    position_source: Literal["phone", "car"] | None
    position_at: UtcDatetime | None
    ends_at: UtcDatetime | None
    alert_at: UtcDatetime | None
    alerted: bool
    devices: int = Field(description="Appareils qui reçoivent les alertes.")


class AlertAction(BaseModel):
    action: Literal["extend", "cancel"]


class AlertAnswer(BaseModel):
    """Texte à afficher à la place de l'alerte."""

    title: str
    body: str
