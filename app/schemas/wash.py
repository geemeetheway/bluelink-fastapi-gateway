# app/schemas/wash.py
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.vehicle import UtcDatetime


class WashPart(BaseModel):
    name: Literal["doors", "locks", "windows", "hood", "trunk", "sunroof"]
    state: Literal["closed", "open", "unknown"] = Field(
        description="Pour `locks`, `open` veut dire déverrouillées."
    )
    open: list[Literal["front_left", "front_right", "back_left", "back_right"]] = Field(
        [], description="Portes ou vitres ouvertes."
    )


class WashRead(BaseModel):
    """
    `verdict` : `closed`, tout est fermé; `open`, il reste quelque chose d'ouvert;
    `partial`, rien d'ouvert, mais la voiture ne dit pas tout; `stale`, aucun relevé
    depuis la vérification demandée, ou relevé trop vieux.
    """

    started_at: UtcDatetime
    ends_at: UtcDatetime = Field(description="Passé : lavage fini, il reste à remettre.")
    verdict: Literal["closed", "open", "partial", "stale"]
    read_at: UtcDatetime | None = Field(description="Heure du dernier relevé de la voiture.")
    valid_until: UtcDatetime | None = Field(
        description="Ensuite, le verdict ne vaut plus rien. Nul s'il est déjà trop vieux."
    )
    parts: list[WashPart] = Field(description="Vide si le relevé est trop vieux.")
