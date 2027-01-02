# app/schemas/public_charge.py
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from app.schemas.vehicle import UtcDatetime


def _text(length: int):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=length)
    ]


Text40 = _text(40)


class PublicChargeWrite(BaseModel):
    at: AwareDatetime = Field(description="Pendant la recharge, ou à sa fin.")
    cost: float = Field(ge=0, le=1000, description="En dollars, taxes comprises.")
    energy_kwh: float | None = Field(None, gt=0, le=500, description="Facturée.")
    network: Text40 | None = None
    note: _text(200) | None = None


class PublicChargeRead(BaseModel):
    id: int
    at: UtcDatetime
    cost: float
    energy_kwh: float | None
    network: str | None
    note: str | None
    receipt: str | None = Field(description="Type du reçu, ex. « image/jpeg ».")
