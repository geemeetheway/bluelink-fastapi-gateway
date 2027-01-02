from pydantic import BaseModel, Field


class HomeAssistantRead(BaseModel):
    configured: bool = Field(description="MQTT_HOST est rempli dans .env.")
    connected: bool
    problem: str | None = Field(description="Pourquoi la connexion ne fonctionne pas.")
