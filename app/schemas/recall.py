# app/schemas/recall.py
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.vehicle import UtcDatetime

Answer = Literal["clear", "to_repair", "repaired"]


class RecallAnswer(BaseModel):
    """Ce que l'outil de Hyundai dit pour cette voiture. Nul : pas encore vérifié."""

    answer: Answer | None
    repaired_on: date | None = None

    @model_validator(mode="after")
    def _check(self) -> "RecallAnswer":
        if (self.answer == "repaired") != (self.repaired_on is not None):
            raise ValueError("Une réparation faite demande sa date, et elle seule.")
        return self


class RecallRead(RecallAnswer):
    number: str = Field(description="Avec tiret, comme « 2024-701 ».")
    model: str = Field(description="Nom du modèle selon Transports Canada.")
    model_year: int
    day: date | None
    system: str | None
    issue: str | None = Field(description="Nul si les détails n'ont pas encore été reçus.")
    note: str | None
    risk: str | None
    remedy: str | None
    url: str
    replaces: list[str]
    replaced_by: str | None


class RecallOverview(BaseModel):
    """
    `vin_check` : ce qu'il reste à demander à l'outil de Hyundai. `open` : un rappel
    est sans réponse; `never` : jamais vérifié; `due` : plus de six mois; `ok`.
    """

    model: str | None
    model_year: int | None
    checked_at: UtcDatetime | None = Field(
        description="Dernière vérification réussie pour ce modèle. Nul : aucune."
    )
    failed: bool = Field(description="La dernière tentative a échoué.")
    other_models: list[str] = Field(
        description="Si rien ne correspond : noms trouvés pour cette marque et cette année."
    )
    vin_check: Literal["open", "never", "due", "ok"]
    vin_checked_at: UtcDatetime | None
    recalls: list[RecallRead]
