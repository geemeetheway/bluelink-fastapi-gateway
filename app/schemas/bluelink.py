# app/schemas/bluelink.py
from pydantic import BaseModel, Field

from app.services.telematics.base import CodeMethod, Command, CommandState


class ConnectionRead(BaseModel):
    mode: str = Field(description="« mock » (voiture simulée) ou « python » (vraie voiture).")
    connected: bool
    code_required: bool
    code_methods: list[CodeMethod]


class SendCodeRequest(BaseModel):
    method: CodeMethod


class VerifyCodeRequest(BaseModel):
    code: str = Field(pattern=r"^\d{4,8}$")


class ClimateStartRequest(BaseModel):
    temperature: float = Field(21, ge=17, le=27, multiple_of=0.5, description="En °C.")
    duration_minutes: int = Field(10, ge=1, le=30)
    defrost: bool = False
    heated_wheel: bool = Field(
        False, description="Volant, rétroviseurs et lunette arrière chauffants."
    )


class ChargeLimitsRequest(BaseModel):
    ac: int = Field(ge=50, le=100, multiple_of=10, description="Recharge lente, en %.")
    dc: int = Field(ge=50, le=100, multiple_of=10, description="Recharge rapide, en %.")


class CommandRead(BaseModel):
    action_id: str
    command: Command | None = None
    state: CommandState
