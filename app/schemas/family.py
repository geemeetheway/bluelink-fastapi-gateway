# app/schemas/family.py
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.vehicle import UtcDatetime

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class FamilyAccessCreate(BaseModel):
    name: Name
    show_position: bool = False


class FamilyAccessUpdate(BaseModel):
    name: Name | None = None
    show_position: bool | None = None


class FamilyAccessRead(BaseModel):
    id: int
    name: str
    show_position: bool
    created_at: UtcDatetime
    last_used_at: UtcDatetime | None = Field(description="À une minute près.")

    model_config = ConfigDict(from_attributes=True)


class FamilyAccessCreated(FamilyAccessRead):
    key: str = Field(description="Affichée cette seule fois : elle n'est pas conservée.")


class FamilyCar(BaseModel):
    """Ni numéro de série, ni identifiant, ni odomètre : seulement l'utile."""

    name: str
    battery_level: int | None
    range_km: float | None
    charge_limit: int | None
    is_charging: bool | None
    is_plugged: bool | None
    remaining_charge_minutes: int | None
    doors_locked: bool | None
    read_at: UtcDatetime
    latitude: float | None = Field(description="Nul si la position n'est pas partagée.")
    longitude: float | None


class FamilyView(BaseModel):
    person: str
    cars: list[FamilyCar]
