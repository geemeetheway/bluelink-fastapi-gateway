# app/services/mqtt_bridge.py
"""
Lien avec Home Assistant, par son serveur MQTT. C'est nous qui appelons : Home Assistant
n'a besoin d'aucun accès à cette application.

Une seule tâche publie et commande. Elle compare ce que Home Assistant doit savoir à ce
qui a déjà été envoyé, et n'envoie que la différence.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import paho.mqtt.client as mqtt
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models.history import Event, Operation
from app.db.models.vehicle import Vehicle
from app.db.session import SessionLocal
from app.schemas.history import Preheat
from app.services import home_assistant as ha
from app.services import vehicle_settings, vehicles, wash
from app.services.operations import sent_by, utcnow
from app.services.telematics.base import (
    Command,
    CommandState,
    TelematicsError,
    TelematicsProvider,
)

logger = logging.getLogger(__name__)

# Entre deux regards à la base de données. Une commande n'attend pas.
TICK_SECONDS = 10
KEEPALIVE_SECONDS = 30
CONFIRM_ATTEMPTS = 18
# Une automatisation mal réglée ne doit pas vider la batterie 12 V.
MAX_COMMANDS_PER_HOUR = 12
MAX_WAITING = 10
# Trop vieille, une commande surprendrait plus qu'elle n'aiderait.
TOO_LATE_SECONDS = 120
# Un même refus n'est inscrit au journal qu'une fois par heure.
SAME_REFUSAL = timedelta(hours=1)

BIRTH_TOPIC = "homeassistant/status"
COMMAND_TOPICS = "bluelink/+/command/+"


@dataclass(frozen=True)
class Request:
    vehicle_id: int
    name: str
    payload: str
    received_at: float


class Bridge:
    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._sessions = session_factory
        self._sleep = sleep
        self._provider: TelematicsProvider | None = None
        self._client: mqtt.Client | None = None
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._requests: deque[Request] = deque()
        # Sujet → dernier contenu envoyé pendant cette connexion
        self._sent: dict[str, str] = {}
        self._outcomes: dict[int, ha.Outcome] = {}
        self._refused_at: dict[tuple[int, str], datetime] = {}
        self.problem: str | None = None

    @property
    def configured(self) -> bool:
        return settings.MQTT_HOST is not None

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.is_connected()

    # ------------------------------------------------------------------
    # Connexion
    # ------------------------------------------------------------------
    def start(self, provider: TelematicsProvider) -> None:
        if not self.configured:
            return
        self._provider = provider
        self._stopping.clear()
        # Session neuve à chaque connexion : une commande envoyée pendant notre absence
        # est perdue, plutôt qu'exécutée des heures plus tard.
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if settings.MQTT_USERNAME:
            password = settings.MQTT_PASSWORD
            client.username_pw_set(
                settings.MQTT_USERNAME, password.get_secret_value() if password else None
            )
        if settings.MQTT_TLS:
            client.tls_set()
        client.will_set(ha.SERVER_TOPIC, ha.OFFLINE, qos=1, retain=True)
        client.reconnect_delay_set(1, 60)
        client.on_connect = self._on_connect
        client.on_connect_fail = self._on_connect_fail
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        self.problem = "Connexion en cours."
        self._client = client
        client.connect_async(settings.MQTT_HOST, settings.MQTT_PORT, KEEPALIVE_SECONDS)
        client.loop_start()
        self._thread = threading.Thread(target=self._run, name="home-assistant", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Arrêt voulu : Home Assistant le sait tout de suite."""
        if self._client is None:
            return
        self._stopping.set()
        self._wake.set()
        if self.connected:
            sent = self._client.publish(ha.SERVER_TOPIC, ha.OFFLINE, qos=1, retain=True)
            sent.wait_for_publish(timeout=2)
        self._client.disconnect()
        self._client.loop_stop()
        self._client = None

    def _on_connect(self, client, _userdata, _flags, reason, _properties) -> None:
        if reason.is_failure:
            refused = reason.getName() in ("Not authorized", "Bad user name or password")
            self.problem = (
                "Le serveur MQTT refuse l'utilisateur ou le mot de passe de .env."
                if refused
                else "Le serveur MQTT refuse la connexion."
            )
            return
        self.problem = None
        client.subscribe([(COMMAND_TOPICS, 1), (BIRTH_TOPIC, 1)])
        self._send_all_again()

    def _on_connect_fail(self, _client, _userdata) -> None:
        self.problem = "Le serveur MQTT ne répond pas."

    def _on_disconnect(self, _client, _userdata, _flags, _reason, _properties) -> None:
        # Un refus est déjà expliqué.
        self.problem = self.problem or "La connexion au serveur MQTT est coupée."

    def _send_all_again(self) -> None:
        self._sent = {}
        self._wake.set()

    def _on_message(self, _client, _userdata, message: mqtt.MQTTMessage) -> None:
        payload = message.payload.decode(errors="replace").strip()
        if message.topic == BIRTH_TOPIC:
            if payload == ha.ONLINE:
                self._send_all_again()
            return
        if message.retain:
            # Gardée par le serveur, elle reviendrait à chaque connexion.
            logger.warning("Home Assistant : commande conservée, ignorée")
            return
        _, vehicle_id, _, name = message.topic.split("/")
        if not vehicle_id.isdecimal() or len(self._requests) >= MAX_WAITING:
            return
        self._requests.append(Request(int(vehicle_id), name, payload, time.monotonic()))
        self._wake.set()

    # ------------------------------------------------------------------
    # Tâche
    # ------------------------------------------------------------------
    def _run(self) -> None:
        while not self._stopping.is_set():
            self._wake.clear()
            try:
                self.step()
            except Exception:
                # Une panne passagère (base de données, par ex.) ne coupe pas le lien.
                logger.exception("Échec de la mise à jour de Home Assistant")
            self._wake.wait(TICK_SECONDS)

    def step(self) -> None:
        while self._requests and not self._stopping.is_set():
            self._handle(self._requests.popleft())
        self._publish()

    def _publish(self) -> None:
        client = self._client
        if client is None or not client.is_connected():
            return
        sent = self._sent
        wanted = self._wanted()
        for name, payload in wanted.items():
            if sent.get(name) != payload:
                client.publish(name, payload, qos=1, retain=True)
                sent[name] = payload
        # Une voiture retirée d'ici disparaît aussi de Home Assistant.
        for name in set(sent) - set(wanted):
            client.publish(name, "", qos=1, retain=True)
            del sent[name]

    def _wanted(self) -> dict[str, str]:
        """Tout ce que Home Assistant doit savoir en ce moment, par sujet."""
        now = utcnow()
        wanted = {}
        with self._sessions() as db:
            for vehicle in db.scalars(select(Vehicle).order_by(Vehicle.id)):
                if not (vehicle.is_active and vehicle.external_id):
                    wanted[ha.config_topic(vehicle.id)] = ""
                    continue
                latest = vehicles.get_latest_status(db, vehicle.id)
                available = latest is not None and ha.is_available(
                    db, vehicle, self._provider, now
                )
                wanted[ha.config_topic(vehicle.id)] = _json(ha.discovery(vehicle))
                if latest is not None:
                    outcome = self._outcomes.get(vehicle.id, ha.Outcome())
                    values = ha.state(db, vehicle, latest, outcome, now)
                    wanted[ha.topic(vehicle.id, "state")] = _json(values)
                wanted[ha.topic(vehicle.id, "available")] = (
                    ha.ONLINE if available else ha.OFFLINE
                )
        wanted[ha.SERVER_TOPIC] = ha.ONLINE
        return wanted

    # ------------------------------------------------------------------
    # Commandes
    # ------------------------------------------------------------------
    def _handle(self, request: Request) -> None:
        with sent_by("home"), self._sessions() as db:
            vehicle = vehicles.get_vehicle(db, request.vehicle_id)
            if vehicle is None or not (vehicle.is_active and vehicle.external_id):
                return
            if request.name == "temperature":
                self._set_temperature(db, vehicle, request.payload)
                return
            command = ha.COMMANDS.get((request.name, request.payload))
            if command is None:
                logger.warning("Home Assistant : commande inconnue, ignorée")
                return
            if reason := self._refusal(db, vehicle, command, request):
                self._tell(db, vehicle, command, ha.REFUSED, reason)
                return
            try:
                self._execute(db, vehicle, command)
            except Exception:
                logger.exception("Commande de Home Assistant")
                self._tell(db, vehicle, command, ha.SILENT, "Erreur interne.")

    def _refusal(
        self, db: Session, vehicle: Vehicle, command: Command, request: Request
    ) -> str | None:
        """Pourquoi ne pas envoyer cette commande. Nul : on l'envoie."""
        config = vehicle_settings.get_config(db, vehicle.id)
        now = utcnow()
        if time.monotonic() - request.received_at > TOO_LATE_SECONDS:
            return "Elle a trop attendu après une autre commande."
        if command is Command.UNLOCK and not config.home_assistant.allow_unlock:
            return "Le déverrouillage est désactivé dans Automatisations."
        if command is Command.CLIMATE_START:
            # Une automatisation, peut-être : les mêmes pauses que les nôtres s'appliquent.
            if config.watch_12v.enabled and vehicle_settings.is_paused_12v(db, vehicle.id):
                return "La batterie 12 V est trop basse."
            if wash.is_running(db, vehicle.id, now):
                return "Le mode lave-auto est en cours."
        recent = db.scalar(
            select(func.count()).where(
                Operation.vehicle_id == vehicle.id,
                Operation.kind == "command",
                Operation.source == "home",
                Operation.at > now - timedelta(hours=1),
            )
        )
        if recent >= MAX_COMMANDS_PER_HOUR:
            return (
                f"Déjà {MAX_COMMANDS_PER_HOUR} commandes en une heure. "
                "Vérifie tes automatisations."
            )
        return None

    def _execute(self, db: Session, vehicle: Vehicle, command: Command) -> None:
        options = {}
        if command is Command.CLIMATE_START:
            options = vehicle_settings.get_config(db, vehicle.id).preheat.climate()
        external_id = vehicles.external_id_of(vehicle)
        self._outcomes[vehicle.id] = ha.Outcome(ha.PENDING, ha.LABELS[command])
        try:
            action_id = self._provider.send_command(external_id, command, options)
        except TelematicsError as exc:
            self._tell(db, vehicle, command, ha.REFUSED, str(exc))
            return
        self._publish()
        try:
            state = vehicles.wait_for_command(
                self._provider, external_id, action_id, CONFIRM_ATTEMPTS, self._sleep
            )
        except TelematicsError as exc:
            self._tell(db, vehicle, command, ha.SILENT, str(exc))
            return
        if state is CommandState.SUCCESS:
            self._tell(db, vehicle, command, ha.CONFIRMED)
        elif state is CommandState.FAILED:
            self._tell(db, vehicle, command, ha.REFUSED, "La voiture a refusé la commande.")
        else:
            self._tell(db, vehicle, command, ha.SILENT, "La voiture n'a pas confirmé.")
        try:
            # Ce que Hyundai sait maintenant, sans réveiller la voiture
            vehicles.refresh_status(db, vehicle, self._provider)
        except TelematicsError as exc:
            logger.warning("Relecture après une commande : %s", exc)

    def _tell(
        self,
        db: Session,
        vehicle: Vehicle,
        command: Command,
        result: str,
        reason: str | None = None,
    ) -> None:
        """Le résultat, pour Home Assistant et pour le journal."""
        label = ha.LABELS[command]
        self._outcomes[vehicle.id] = ha.Outcome(result, label, reason)
        now = datetime.now(UTC)
        if reason:
            key = (vehicle.id, f"{label} {reason}")
            last = self._refused_at.get(key)
            if last and now - last < SAME_REFUSAL:
                return
            self._refused_at[key] = now
        ending = {
            ha.CONFIRMED: "Confirmé par la voiture.",
            ha.REFUSED: f"Refusé. {reason}",
            ha.SILENT: f"Sans réponse. {reason}",
        }[result]
        message = f"Home Assistant : {label.lower()}. {ending}"
        kind = "action" if result == ha.CONFIRMED else "error"
        db.add(Event(vehicle_id=vehicle.id, at=now, kind=kind, message=message))
        db.commit()

    def _set_temperature(self, db: Session, vehicle: Vehicle, payload: str) -> None:
        """La même que dans la page, pour le prochain démarrage."""
        config = vehicle_settings.get_config(db, vehicle.id)
        try:
            preheat = Preheat.model_validate(
                {**config.preheat.model_dump(), "temperature": payload}
            )
        except ValidationError:
            logger.warning("Home Assistant : température ignorée")
            return
        changed = config.model_copy(update={"preheat": preheat})
        vehicle_settings.save_config(db, vehicle.id, changed)


def _json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False)


bridge = Bridge()
