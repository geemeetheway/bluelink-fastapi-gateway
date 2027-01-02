from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.public_charge import Text40
from app.schemas.vehicle import UtcDatetime

_Index = Field(None, ge=0, le=500, description="Numéro de la colonne, à partir de 0.")


class ImportChoice(BaseModel):
    """Sans `start` ni `cost`, les colonnes sont reconnues automatiquement."""

    start: int | None = _Index
    time: int | None = _Index
    cost: int | None = _Index
    energy: int | None = _Index
    place: int | None = _Index
    day_first: bool | None = Field(
        None, description="Pour une date comme 05/12/2026 : le jour est-il avant le mois ?"
    )
    utc: bool = Field(False, description="Les heures du fichier sont en temps universel.")
    network: Text40 = "Circuit électrique"
    save: bool = Field(False, description="Faux : montrer seulement.")


class ImportLine(BaseModel):
    line: int = Field(description="Numéro de la ligne dans le fichier.")
    state: Literal["new", "known", "home", "conflict", "skipped"] = Field(
        description=(
            "`new` : à ajouter. `known` : déjà inscrite. `home` : faite à la maison, déjà "
            "comptée. `conflict` : un autre montant est inscrit à la main pour cette "
            "recharge. `skipped` : pas une recharge lisible. Seules les `new` sont ajoutées."
        )
    )
    reason: str | None = None
    at: UtcDatetime | None = None
    has_time: bool = False
    cost: float | None = None
    energy_kwh: float | None = None
    place: str | None = None
    detected: bool = Field(False, description="Correspond à une recharge vue par la voiture.")
    by_hand: float | None = Field(None, description="Montant déjà inscrit à la main.")


class ImportReport(BaseModel):
    header: list[str]
    example: list[str] = Field(description="Première transaction, pour choisir les colonnes.")
    start: int | None
    time: int | None
    cost: int | None
    energy: int | None
    place: int | None
    utc: bool
    day_first: bool | None
    unsure_date: str | None = Field(
        description="Une date du fichier qui se lit de deux façons : il faut `day_first`."
    )
    lines: list[ImportLine]
    batch: int | None = Field(description="Numéro de cette importation, pour l'annuler.")
