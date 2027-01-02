"""État du lien avec Home Assistant. Les commandes, elles, arrivent par MQTT."""

from fastapi import APIRouter

from app.schemas.home_assistant import HomeAssistantRead
from app.services.mqtt_bridge import bridge

router = APIRouter()


@router.get(
    "/home-assistant",
    response_model=HomeAssistantRead,
    summary="État du lien avec Home Assistant",
)
def read():
    return HomeAssistantRead(
        configured=bridge.configured,
        connected=bridge.connected,
        problem=bridge.problem if bridge.configured else None,
    )
