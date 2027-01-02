from pydantic import BaseModel, Field


class SayRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200, examples=["Verrouille l'auto"])
    vehicle_id: int | None = Field(None, description="Vide : le premier véhicule lié.")


class Spoken(BaseModel):
    """`message` est une phrase à afficher ou à lire à voix haute."""

    ok: bool
    intent: str | None = None
    needs_confirmation: bool = False
    message: str
    share: str | None = Field(None, description="Message prêt à envoyer à quelqu'un.")
