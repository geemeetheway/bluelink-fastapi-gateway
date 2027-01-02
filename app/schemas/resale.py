# app/schemas/resale.py
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Section = Literal["kilometres", "battery", "charging", "maintenance", "recalls"]
ALL_SECTIONS: tuple[Section, ...] = (
    "kilometres",
    "battery",
    "charging",
    "maintenance",
    "recalls",
)


class ResaleChoice(BaseModel):
    """Ce que le dossier contient. Le plus délicat n'y est que sur demande."""

    section: list[Section] = Field(
        list(ALL_SECTIONS), description="À répéter pour chaque partie voulue."
    )
    vin: bool = Field(False, description="Ajouter le numéro de série.")
    receipts: bool = Field(
        False,
        description="Joindre les documents du carnet, tels quels : ils peuvent montrer un "
        "nom ou une adresse. Sans effet sans la partie « maintenance ».",
    )

    model_config = ConfigDict(extra="forbid")
