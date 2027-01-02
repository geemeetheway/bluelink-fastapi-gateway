# app/services/home_assistant.py
"""
Ce que Home Assistant voit de la voiture : ses entités, et leur valeur en ce moment.

Ni position, ni numéro de série. Une commande ne change une valeur qu'une fois
confirmée par la voiture; sans réponse, la valeur devient inconnue jusqu'au prochain
relevé. La connexion elle-même est dans `mqtt_bridge.py`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models.history import Operation
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.services import vehicle_settings
from app.services.telematics.base import Command, TelematicsProvider

ONLINE, OFFLINE = "online", "offline"
# Dit par nous à chaque connexion, et par le serveur MQTT si nous disparaissons
SERVER_TOPIC = "bluelink/status"
PROJECT_URL = "https://github.com/geemeetheway/bluelink-fastapi-gateway"

# Passé ce délai, une commande sans réponse n'est plus en attente.
PENDING_FOR = timedelta(minutes=2)
# La climatisation à distance s'arrête d'elle-même.
CLIMATE_LASTS = timedelta(minutes=30)
# Sans lecture réussie depuis ce délai, les valeurs ne valent plus rien.
STALE = timedelta(hours=2)

LABELS = {
    Command.LOCK: "Verrouiller",
    Command.UNLOCK: "Déverrouiller",
    Command.CLIMATE_START: "Démarrer la climatisation",
    Command.CLIMATE_STOP: "Arrêter la climatisation",
    Command.CHARGE_START: "Démarrer la recharge",
    Command.CHARGE_STOP: "Arrêter la recharge",
}
# Commande à envoyer, selon le sujet et le contenu du message reçu
COMMANDS = {
    ("lock", "LOCK"): Command.LOCK,
    ("lock", "UNLOCK"): Command.UNLOCK,
    ("climate", "ON"): Command.CLIMATE_START,
    ("climate", "OFF"): Command.CLIMATE_STOP,
    ("charge", "ON"): Command.CHARGE_START,
    ("charge", "OFF"): Command.CHARGE_STOP,
}


@dataclass(frozen=True)
class Outcome:
    """Ce qu'est devenue la dernière commande reçue de Home Assistant."""

    result: str = "Aucune"
    command: str | None = None
    reason: str | None = None


PENDING, CONFIRMED, REFUSED, SILENT = (
    "En attente",
    "Confirmée",
    "Refusée",
    "Sans réponse",
)


def topic(vehicle_id: int, name: str) -> str:
    return f"bluelink/{vehicle_id}/{name}"


def config_topic(vehicle_id: int) -> str:
    return f"homeassistant/device/bluelink_{vehicle_id}/config"


# ----------------------------------------------------------------------
# Entités, selon la découverte automatique de Home Assistant
# ----------------------------------------------------------------------
def _sensor(name: str, value: str, **fields: Any) -> dict[str, Any]:
    return {"platform": "sensor", "name": name, "value": value, **fields}


def _binary(name: str, value: str, device_class: str, **fields: Any) -> dict[str, Any]:
    return {
        "platform": "binary_sensor",
        "name": name,
        "value": value,
        "device_class": device_class,
        **fields,
    }


def _commanded(platform: str, name: str, value: str, **fields: Any) -> dict[str, Any]:
    # `optimistic` : attendre notre réponse avant d'afficher un changement
    return {
        "platform": platform,
        "name": name,
        "value": value,
        "command": value,
        "optimistic": False,
        **fields,
    }


ENTITIES: dict[str, dict[str, Any]] = {
    "batterie": _sensor(
        "Batterie",
        "battery",
        device_class="battery",
        unit_of_measurement="%",
        state_class="measurement",
    ),
    "autonomie": _sensor(
        "Autonomie",
        "range",
        device_class="distance",
        unit_of_measurement="km",
        state_class="measurement",
        suggested_display_precision=0,
        icon="mdi:map-marker-distance",
    ),
    "fin_de_recharge": _sensor(
        "Temps de recharge restant",
        "remaining",
        device_class="duration",
        unit_of_measurement="min",
        icon="mdi:battery-clock",
    ),
    "batterie_12v": _sensor(
        "Batterie 12 V",
        "battery_12v",
        unit_of_measurement="%",
        state_class="measurement",
        icon="mdi:car-battery",
        entity_category="diagnostic",
    ),
    "releve": _sensor(
        "Heure du relevé", "read_at", device_class="timestamp", entity_category="diagnostic"
    ),
    "derniere_commande": _sensor(
        "Dernière commande",
        "result",
        device_class="enum",
        options=["Aucune", PENDING, CONFIRMED, REFUSED, SILENT],
        icon="mdi:car-wireless",
        entity_category="diagnostic",
        json_attributes_template="{{ value_json.outcome | tojson }}",
    ),
    "branchee": _binary("Prise", "plugged", "plug"),
    "portes": _binary("Portes", "doors", "door"),
    "vitres": _binary("Vitres", "windows", "window"),
    "capot": _binary("Capot", "hood", "opening", icon="mdi:car"),
    "coffre": _binary("Coffre", "trunk", "opening", icon="mdi:car-back"),
    "serrure": _commanded("lock", "Serrure", "lock"),
    "climatisation": _commanded("switch", "Climatisation", "climate", icon="mdi:fan"),
    "recharge": _commanded("switch", "Recharge", "charge", icon="mdi:ev-station"),
    "temperature": _commanded(
        "number",
        "Température",
        "temperature",
        device_class="temperature",
        unit_of_measurement="°C",
        min=17,
        max=27,
        step=0.5,
    ),
}


def discovery(vehicle: Vehicle) -> dict[str, Any]:
    """Un seul message décrit la voiture : Home Assistant crée tout le reste."""
    state = topic(vehicle.id, "state")
    components = {}
    for key, entity in ENTITIES.items():
        fields = dict(entity)
        value = fields.pop("value")
        if command := fields.pop("command", None):
            fields["command_topic"] = topic(vehicle.id, f"command/{command}")
        if "json_attributes_template" in fields:
            fields["json_attributes_topic"] = state
        components[key] = {
            **fields,
            "state_topic": state,
            "value_template": f"{{{{ value_json.{value} }}}}",
            "unique_id": f"bluelink_{vehicle.id}_{key}",
            # Les mêmes noms pour tous : les exemples du README fonctionnent tels quels.
            "default_entity_id": f"{fields['platform']}.voiture_{key}",
        }
    return {
        "device": {
            "identifiers": [f"bluelink_{vehicle.id}"],
            "name": vehicle.nickname or "Ma voiture",
            "manufacturer": "Hyundai",
            "model": " ".join(str(v) for v in (vehicle.model, vehicle.model_year) if v)
            or "Bluelink",
        },
        "origin": {"name": "bluelink-fastapi-gateway", "support_url": PROJECT_URL},
        "availability": [
            {"topic": SERVER_TOPIC},
            {"topic": topic(vehicle.id, "available")},
        ],
        "availability_mode": "all",
        "qos": 1,
        "components": components,
    }


# ----------------------------------------------------------------------
# Valeurs
# ----------------------------------------------------------------------
def state(
    db: Session, vehicle: Vehicle, latest: VehicleStatus, outcome: Outcome, now: datetime
) -> dict[str, Any]:
    """`now` en UTC, sans fuseau. Une valeur nulle s'affiche « inconnu »."""
    sent = _sent_since(db, vehicle.id, latest.timestamp)
    locked, locking = _after(
        sent, latest, latest.doors_locked, Command.LOCK, Command.UNLOCK, now
    )
    climate, _ = _after(
        sent, latest, latest.climate_on, Command.CLIMATE_START, Command.CLIMATE_STOP, now
    )
    charging, _ = _after(
        sent, latest, latest.is_charging, Command.CHARGE_START, Command.CHARGE_STOP, now
    )
    if locking is not None:
        lock = "LOCKING" if locking else "UNLOCKING"
    else:
        lock = None if locked is None else "LOCKED" if locked else "UNLOCKED"
    openings = latest.openings or {}
    return {
        "battery": latest.battery_level,
        "range": None if latest.total_range_km is None else round(latest.total_range_km),
        "remaining": latest.remaining_charge_minutes,
        "battery_12v": latest.battery_12v_level,
        "read_at": latest.timestamp.replace(tzinfo=UTC).isoformat(),
        "plugged": _on_off(latest.is_plugged),
        "doors": _on_off(_any_open(openings, "door")),
        "windows": _on_off(_any_open(openings, "window")),
        "hood": _on_off(openings.get("hood")),
        "trunk": _on_off(openings.get("trunk")),
        "lock": lock,
        "climate": _on_off(climate),
        "charge": _on_off(charging),
        "temperature": vehicle_settings.get_config(db, vehicle.id).preheat.temperature,
        "result": outcome.result,
        "outcome": {"commande": outcome.command, "raison": outcome.reason},
    }


def _sent_since(db: Session, vehicle_id: int, reading: datetime) -> list[Operation]:
    """Celles qui ont pu changer quelque chose depuis ce relevé, d'où qu'elles viennent."""
    query = select(Operation).where(
        Operation.vehicle_id == vehicle_id,
        Operation.name.in_([command.value for command in LABELS]),
        Operation.result != "failed",
        Operation.at >= reading - PENDING_FOR,
    )
    return list(db.scalars(query.order_by(Operation.at)))


def _after(
    sent: Iterable[Operation],
    latest: VehicleStatus,
    value: bool | None,
    on: Command,
    off: Command,
    now: datetime,
) -> tuple[bool | None, bool | None]:
    """La valeur du relevé, corrigée par les commandes; et celle qui est en attente."""
    waiting = None
    for operation in sent:
        if operation.name not in (on.value, off.value):
            continue
        wanted = operation.name == on.value
        if operation.result == "success":
            confirmed_at = operation.at + timedelta(milliseconds=operation.duration_ms or 0)
            if confirmed_at <= latest.timestamp:
                continue
            over = on is Command.CLIMATE_START and now - confirmed_at > CLIMATE_LASTS
            value, waiting = wanted and not over, None
        elif operation.result == "pending" and now - operation.at < PENDING_FOR:
            waiting = wanted
        elif operation.at > latest.timestamp:
            value, waiting = None, None
    return value, waiting


def _any_open(openings: dict[str, bool], kind: str) -> bool | None:
    """Une seule ouverte suffit. Fermées seulement si on les connaît toutes."""
    sides = ("front_left", "front_right", "back_left", "back_right")
    values = [openings.get(f"{side}_{kind}") for side in sides]
    return True if any(values) else None if None in values else False


def _on_off(value: bool | None) -> str | None:
    return None if value is None else "ON" if value else "OFF"


def is_available(
    db: Session, vehicle: Vehicle, provider: TelematicsProvider, now: datetime
) -> bool:
    """Faux plutôt que de montrer de vieilles valeurs comme si elles étaient du moment."""
    if not provider.connection().connected:
        return False
    every = timedelta(minutes=settings.BLUELINK_SYNC_MINUTES)
    if not every:
        return True
    read_at = db.scalar(
        select(func.max(Operation.at)).where(
            Operation.vehicle_id == vehicle.id,
            Operation.kind.in_(("read", "wake")),
            Operation.result == "success",
        )
    )
    return read_at is not None and now - read_at <= max(STALE, 3 * every)
