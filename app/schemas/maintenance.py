# app/schemas/maintenance.py
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Season = Literal["winter", "summer", "all_year"]
Kilometres = Annotated[int, Field(ge=0, le=2_000_000)]


def _text(length: int):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=length)
    ]


class ItemWrite(BaseModel):
    """Par distance, par durée, ou au premier des deux atteint."""

    name: _text(80)
    every_km: int | None = Field(None, ge=100, le=500_000)
    every_months: int | None = Field(None, ge=1, le=240)
    since_on: date = Field(description="Fait la dernière fois, ou mise en service.")
    since_km: Kilometres
    note: _text(500) | None = None

    @model_validator(mode="after")
    def _check(self) -> "ItemWrite":
        if self.every_km is None and self.every_months is None:
            raise ValueError("Un entretien demande une distance, une durée, ou les deux.")
        return self


class ItemRead(ItemWrite):
    """`soon` : l'échéance approche; `late` : elle est atteinte."""

    id: int
    last_on: date = Field(description="Dernière fois selon le carnet, ou point de départ.")
    last_km: int
    due_on: date | None
    due_km: int | None
    remaining_km: int | None = Field(description="Nul si l'odomètre est inconnu.")
    state: Literal["ok", "soon", "late"]
    used: float = Field(description="Part de l'intervalle écoulée, de 0 à 1.")


class TireSetWrite(BaseModel):
    name: _text(40)
    season: Season
    start_km: Kilometres = Field(0, description="Distance déjà faite par ces pneus.")
    retired: bool = False


class TireSetRead(TireSetWrite):
    id: int
    km: int = Field(description="Distance totale, selon les poses et l'odomètre.")
    mounted: bool
    mounted_on: date | None = Field(description="Dernière pose.")


class EntryWrite(BaseModel):
    """
    Lié à un entretien, à la pose d'un jeu de pneus, ou à rien : il faut alors un titre.
    """

    item_id: int | None = None
    tire_set_id: int | None = None
    title: _text(120) | None = None
    done_on: date
    odometer_km: Kilometres
    cost: float | None = Field(None, ge=0, le=100_000)
    note: _text(500) | None = None

    @model_validator(mode="after")
    def _check(self) -> "EntryWrite":
        if self.item_id is not None and self.tire_set_id is not None:
            raise ValueError("Une ligne concerne un entretien ou des pneus, pas les deux.")
        if self.item_id is None and self.tire_set_id is None and self.title is None:
            raise ValueError("Ce travail demande un titre.")
        return self


class EntryRead(BaseModel):
    id: int
    item_id: int | None
    tire_set_id: int | None
    title: str
    done_on: date
    odometer_km: int
    cost: float | None
    note: str | None
    receipt: str | None = Field(None, description="Type du document joint. Nul : aucun.")

    model_config = ConfigDict(from_attributes=True)


class TireChange(BaseModel):
    """`late` : l'obligation des pneus d'hiver commence dans la semaine, ou a commencé."""

    to: Literal["winter", "summer"]
    state: Literal["soon", "late"]


class Suggestion(BaseModel):
    name: str
    every_km: int
    every_months: int
    note: str | None = None


class MaintenanceOverview(BaseModel):
    odometer_km: int | None
    items: list[ItemRead] = Field(description="Le plus pressant d'abord.")
    tires: list[TireSetRead]
    tire_change: TireChange | None
    log: list[EntryRead] = Field(description="Du plus récent au plus ancien.")
    suggestions: list[Suggestion] = Field(
        description="Intervalles du manuel de ce modèle, à confirmer. Vide s'il est inconnu."
    )
