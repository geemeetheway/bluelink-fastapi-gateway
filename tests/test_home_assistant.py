import json
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from conftest import ADMIN_HEADERS
from pydantic import SecretStr

from app.core.config import settings
from app.db.models.history import Event, Operation
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.services import home_assistant as ha
from app.services import mqtt_bridge, vehicle_settings, wash
from app.services.mqtt_bridge import Bridge, Request
from app.services.operations import RecordingProvider, utcnow
from app.services.telematics.base import CarUnreachable, Command, CommandState, RateLimited

CONFIG = "homeassistant/device/bluelink_1/config"
STATE = "bluelink/1/state"
AVAILABLE = "bluelink/1/available"


class Broker:
    """Le client MQTT, sans réseau. Garde tout ce qui est publié, dans l'ordre."""

    def __init__(self, _version):
        self.up = False
        self.messages = []
        self.subscribed = []
        self.login = self.will = self.tls = None
        self.calls = []

    def is_connected(self):
        return self.up

    def publish(self, topic, payload, qos, retain):
        assert (qos, retain) == (1, True)
        self.messages.append((topic, payload))
        return SimpleNamespace(wait_for_publish=lambda timeout: None)

    def username_pw_set(self, username, password):
        self.login = (username, password)

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, payload, qos, retain)

    def tls_set(self):
        self.tls = True

    def subscribe(self, topics):
        self.subscribed = topics

    def connect_async(self, *address):
        self.calls.append(address)

    def reconnect_delay_set(self, *_): ...

    def loop_start(self): ...

    def loop_stop(self): ...

    def disconnect(self):
        self.up = False


@pytest.fixture
def house(client, provider, session_factory, monkeypatch):
    """Une voiture simulée, lue à l'instant, et Home Assistant connecté."""
    monkeypatch.setattr(settings, "MQTT_HOST", "192.168.1.10")
    monkeypatch.setattr(mqtt_bridge.mqtt, "Client", Broker)
    # La tâche est avancée à la main, avec `step`.
    monkeypatch.setattr(mqtt_bridge.Bridge, "_run", lambda self: None)
    provider.login()
    provider.verify_code("123456")
    client.post("/bluelink/vehicles/import")
    with session_factory() as db:
        for table in (VehicleStatus, Operation, Event):
            db.query(table).delete()
        db.commit()

    class House:
        car = provider
        sleeps = []

        def __init__(self):
            self.bridge = Bridge(session_factory, self.sleeps.append)
            self.recorder = RecordingProvider(provider, session_factory)
            self.bridge.start(self.recorder)
            self.broker = self.bridge._client
            self.connect()

        def connect(self, code="Success", failure=False):
            self.broker.up = not failure
            reason = SimpleNamespace(is_failure=failure, getName=lambda: code)
            self.broker.on_connect(self.broker, None, None, reason, None)

        def receive(self, topic, payload, retain=False):
            message = SimpleNamespace(topic=topic, payload=payload.encode(), retain=retain)
            self.broker.on_message(self.broker, None, message)

        def read(self, **changes):
            """Devient le seul relevé, même s'il est daté d'avant."""
            moment = changes.pop("timestamp", datetime.now(UTC))
            provider._car = replace(provider._car, timestamp=moment, **changes)
            with session_factory() as db:
                db.query(VehicleStatus).delete()
                db.commit()
                mqtt_bridge.vehicles.refresh_status(db, db.get(Vehicle, 1), self.recorder)

        def ask(self, name, payload):
            self.receive(f"bluelink/1/command/{name}", payload)
            self.bridge.step()
            return self.state()

        def sent(self, topic):
            return [payload for name, payload in self.broker.messages if name == topic]

        def states(self):
            return [json.loads(payload) for payload in self.sent(STATE)]

        def state(self):
            self.bridge.step()
            return self.states()[-1]

        def available(self):
            self.bridge.step()
            return self.sent(AVAILABLE)[-1] == "online"

        def configure(self, **changes):
            with session_factory() as db:
                config = vehicle_settings.get_config(db, 1)
                vehicle_settings.save_config(db, 1, config.model_copy(update=changes))

        def allow_unlock(self):
            config = client.get("/vehicles/1/settings").json()
            config["home_assistant"]["allow_unlock"] = True
            assert client.put("/vehicles/1/settings", json=config).status_code == 200

        def operations(self):
            with session_factory() as db:
                rows = db.query(Operation).filter_by(kind="command").order_by(Operation.id)
                return [(row.name, row.source, row.result) for row in rows]

        def events(self):
            with session_factory() as db:
                return [(e.kind, e.message) for e in db.query(Event).order_by(Event.id)]

        def record(self, name, at, result="success", duration_ms=5000):
            with session_factory() as db:
                db.add(
                    Operation(
                        vehicle_id=1,
                        at=at,
                        kind="command",
                        name=name,
                        source="manual",
                        result=result,
                        duration_ms=duration_ms,
                    )
                )
                db.commit()

    house = House()
    house.sleeps.clear()
    house.read()
    return house


# --- Ce que Home Assistant reçoit --------------------------------------
def test_the_car_describes_itself_in_one_message(house):
    house.bridge.step()
    [message] = house.sent(CONFIG)
    found = json.loads(message)
    assert found["device"]["name"] == "Ioniq 5 (simulée)"
    assert found["device"]["model"] == "IONIQ 5 2024"
    assert found["availability_mode"] == "all"
    assert [a["topic"] for a in found["availability"]] == ["bluelink/status", AVAILABLE]
    parts = found["components"]
    assert set(parts) == {
        *("batterie", "autonomie", "fin_de_recharge", "batterie_12v", "releve"),
        *("derniere_commande", "branchee", "portes", "vitres", "capot", "coffre"),
        *("serrure", "climatisation", "recharge", "temperature"),
    }
    assert len({part["unique_id"] for part in parts.values()}) == len(parts)
    assert parts["batterie"]["default_entity_id"] == "sensor.voiture_batterie"
    for part in parts.values():
        assert part["state_topic"] == STATE
        # Rien n'est affiché comme fait avant notre réponse.
        assert "command_topic" not in part or part["optimistic"] is False


def test_every_value_shown_exists(house):
    state = house.state()
    for entity in ha.ENTITIES.values():
        assert entity["value"] in state


def test_the_state_of_the_car(house):
    house.read(timestamp=datetime(2027, 1, 2, 12, 30, tzinfo=UTC), is_charging=True)
    state = house.state()
    assert state == {
        **{"battery": 72, "range": 318, "battery_12v": 91, "remaining": None},
        **{"plugged": "ON", "charge": "ON", "climate": "OFF", "lock": "LOCKED"},
        **{"doors": "OFF", "windows": "OFF", "hood": "OFF", "trunk": "OFF"},
        **{"temperature": 21, "read_at": "2027-01-02T12:30:00+00:00"},
        **{"result": "Aucune", "outcome": {"commande": None, "raison": None}},
    }


def test_position_and_serial_number_stay_here(house):
    house.ask("lock", "LOCK")
    everything = json.dumps(house.broker.messages)
    for secret in ("46.81", "71.2", "DEMO0000000000001", "demo-ioniq-5"):
        assert secret not in everything


def test_missing_values_are_unknown(house):
    house.read(
        battery_level=None,
        doors_locked=None,
        climate_on=None,
        is_charging=None,
        is_plugged=None,
        total_range_km=None,
        openings=None,
    )
    state = house.state()
    names = ("battery", "range", "lock", "climate", "charge", "plugged", "doors", "hood")
    assert [state[name] for name in names] == [None] * len(names)


def test_one_open_door_is_enough_but_closed_needs_them_all(house):
    known = dict(house.car._car.openings)
    house.read(openings={**known, "back_left_door": True, "trunk": True})
    state = house.state()
    assert (state["doors"], state["windows"], state["trunk"]) == ("ON", "OFF", "ON")
    del known["back_left_window"]
    house.read(openings=known)
    assert house.state()["windows"] is None


def test_only_changes_are_sent(house):
    house.bridge.step()
    before = len(house.broker.messages)
    house.bridge.step()
    assert len(house.broker.messages) == before
    house.read(battery_level=71)
    house.bridge.step()
    # Le relevé seulement
    assert [name for name, _ in house.broker.messages[before:]] == [STATE]


@pytest.mark.parametrize("how", ["connexion", "Home Assistant démarre"])
def test_everything_is_sent_again(house, how):
    house.bridge.step()
    before = len(house.broker.messages)
    if how == "connexion":
        house.connect()
    else:
        house.receive("homeassistant/status", "offline")
        house.bridge.step()
        assert len(house.broker.messages) == before
        house.receive("homeassistant/status", "online")
    house.bridge.step()
    names = [name for name, _ in house.broker.messages[before:]]
    # « En ligne » en dernier : les valeurs sont déjà là.
    assert names == [CONFIG, STATE, AVAILABLE, "bluelink/status"]


def test_a_hidden_or_deleted_car_disappears(house, client):
    house.bridge.step()
    url = "/admin/vehicles/1"
    client.patch(url, json={"is_active": False}, headers=ADMIN_HEADERS)
    house.bridge.step()
    assert (house.sent(CONFIG)[-1], house.sent(STATE)[-1]) == ("", "")
    client.patch(url, json={"is_active": True}, headers=ADMIN_HEADERS)
    house.bridge.step()
    assert house.sent(CONFIG)[-1] != ""
    assert client.delete(url, headers=ADMIN_HEADERS).is_success
    house.bridge.step()
    assert (house.sent(CONFIG)[-1], house.sent(AVAILABLE)[-1]) == ("", "")


# --- Indisponible plutôt que vieux ------------------------------------
def test_unavailable_when_hyundai_is_closed(house):
    assert house.available()
    house.car._connected = False
    assert not house.available()


def test_unavailable_after_hours_without_a_reading(house, monkeypatch, session_factory):
    def last_read(**ago):
        with session_factory() as db:
            db.query(Operation).filter_by(kind="read").update(
                {"at": utcnow() - timedelta(**ago)}
            )
            db.commit()

    monkeypatch.setattr(settings, "BLUELINK_SYNC_MINUTES", 30)
    last_read(minutes=115)
    assert house.available()
    last_read(minutes=125)
    assert not house.available()
    # Lue toutes les heures et demie : deux heures, c'est normal.
    monkeypatch.setattr(settings, "BLUELINK_SYNC_MINUTES", 90)
    assert house.available()
    # Sans lecture automatique, l'heure du relevé est le seul repère.
    last_read(days=3)
    monkeypatch.setattr(settings, "BLUELINK_SYNC_MINUTES", 0)
    assert house.available()


def test_a_failed_reading_does_not_count(house, session_factory):
    with session_factory() as db:
        db.query(Operation).filter_by(kind="read").update({"result": "failed"})
        db.commit()
    assert not house.available()


def test_a_car_never_read_is_unavailable(house, session_factory):
    with session_factory() as db:
        db.query(VehicleStatus).delete()
        db.commit()
    assert not house.available()
    assert house.sent(STATE) == []


# --- Commandes ---------------------------------------------------------
def slow_car(house, monkeypatch, *states):
    """La voiture répond ceci, puis garde le silence."""
    answers = iter(states)
    monkeypatch.setattr(
        house.car, "command_state", lambda *_: next(answers, CommandState.PENDING)
    )


def test_a_command_shows_as_done_once_confirmed(house, monkeypatch):
    house.read(doors_locked=False)
    house.bridge.step()
    real = house.car.command_state
    answers = iter([CommandState.PENDING, CommandState.PENDING])
    monkeypatch.setattr(
        house.car, "command_state", lambda *args: next(answers, None) or real(*args)
    )
    house.ask("lock", "LOCK")
    seen = [(state["lock"], state["result"]) for state in house.states()]
    assert seen == [
        ("UNLOCKED", "Aucune"),
        ("LOCKING", "En attente"),
        ("LOCKED", "Confirmée"),
    ]
    assert house.sleeps == [5, 5]
    assert house.operations() == [("lock", "home", "success")]
    assert house.events() == [
        ("action", "Home Assistant : verrouiller. Confirmé par la voiture.")
    ]


def test_climate_uses_the_settings_of_the_page(house, monkeypatch):
    house.receive("bluelink/1/command/temperature", "23.5")
    sent = {}
    real = house.car.send_command
    monkeypatch.setattr(
        house.car,
        "send_command",
        lambda car, command, options: (
            sent.update({command: options}) or real(car, command, options)
        ),
    )
    assert house.ask("climate", "ON")["climate"] == "ON"
    assert sent[Command.CLIMATE_START] == {
        "temperature": 23.5,
        "duration_minutes": 20,
        "defrost": True,
        "heated_wheel": True,
    }
    assert house.ask("climate", "OFF")["climate"] == "OFF"
    assert sent[Command.CLIMATE_STOP] == {}


def test_the_car_is_read_after_a_command_without_waking_it(house, monkeypatch):
    woken = []
    real = house.car.fetch_status

    def fetch(car, *, wake_car=False):
        woken.append(wake_car)
        return replace(real(car), battery_level=70)

    monkeypatch.setattr(house.car, "fetch_status", fetch)
    assert house.ask("lock", "LOCK")["battery"] == 70
    assert woken == [False]


def test_a_failed_reading_after_a_command_changes_nothing(house, monkeypatch):
    def fail(*_, **__):
        raise CarUnreachable("Hyundai ne répond pas.")

    monkeypatch.setattr(house.car, "fetch_status", fail)
    assert house.ask("lock", "UNLOCK")["result"] == "Refusée"
    assert house.ask("lock", "LOCK")["result"] == "Confirmée"


def test_charging(house):
    assert house.ask("charge", "ON")["charge"] == "ON"
    assert house.ask("charge", "OFF")["charge"] == "OFF"
    assert [name for name, *_ in house.operations()] == ["charge_start", "charge_stop"]


def test_a_refusal_by_the_car(house, monkeypatch):
    slow_car(house, monkeypatch, CommandState.FAILED)
    state = house.ask("climate", "ON")
    assert (state["climate"], state["result"]) == ("OFF", "Refusée")
    assert state["outcome"] == {
        "commande": "Démarrer la climatisation",
        "raison": "La voiture a refusé la commande.",
    }


def test_a_silent_car_leaves_the_state_unknown(house, monkeypatch, session_factory):
    slow_car(house, monkeypatch)
    state = house.ask("lock", "LOCK")
    assert len(house.sleeps) == mqtt_bridge.CONFIRM_ATTEMPTS - 1
    assert (state["lock"], state["result"]) == ("LOCKING", "Sans réponse")
    with session_factory() as db:
        operation = db.query(Operation).filter_by(kind="command").one()
        operation.at -= timedelta(minutes=3)
        latest = db.query(VehicleStatus).order_by(VehicleStatus.timestamp.desc()).first()
        latest.timestamp = operation.at - timedelta(minutes=1)
        db.commit()
    assert house.state()["lock"] is None
    # Le prochain relevé tranche.
    house.read()
    assert house.state()["lock"] == "LOCKED"


def test_hyundai_refuses_the_request(house, monkeypatch):
    def refuse(*_):
        raise RateLimited("Trop de demandes aujourd'hui.")

    monkeypatch.setattr(house.car, "send_command", refuse)
    state = house.ask("lock", "LOCK")
    assert (state["lock"], state["result"]) == ("LOCKED", "Refusée")
    assert state["outcome"]["raison"] == "Trop de demandes aujourd'hui."


def test_losing_hyundai_while_waiting_is_not_a_refusal(house, monkeypatch):
    def lose(*_):
        raise CarUnreachable("Hyundai ne répond pas.")

    monkeypatch.setattr(house.car, "command_state", lose)
    assert house.ask("lock", "LOCK")["result"] == "Sans réponse"


def test_an_unexpected_failure_does_not_stay_pending(house, monkeypatch):
    monkeypatch.setattr(house.car, "command_state", lambda *_: 1 / 0)
    state = house.ask("lock", "LOCK")
    assert (state["result"], state["outcome"]["raison"]) == ("Sans réponse", "Erreur interne.")
    assert "zero" not in json.dumps(house.broker.messages)


# --- Ce qui est refusé ici ---------------------------------------------
def test_unlocking_is_off_until_chosen(house):
    state = house.ask("lock", "UNLOCK")
    assert (state["lock"], state["result"]) == ("LOCKED", "Refusée")
    assert "désactivé" in state["outcome"]["raison"]
    assert house.operations() == []
    house.allow_unlock()
    assert house.ask("lock", "UNLOCK")["lock"] == "UNLOCKED"


def test_the_same_refusal_is_logged_once_an_hour(house, monkeypatch):
    for _ in range(3):
        house.ask("lock", "UNLOCK")
    assert [kind for kind, _ in house.events()] == ["error"]
    monkeypatch.setattr(mqtt_bridge, "SAME_REFUSAL", timedelta(0))
    house.ask("lock", "UNLOCK")
    assert len(house.events()) == 2


def test_a_command_kept_by_the_server_is_ignored(house):
    """Sinon elle reviendrait à chaque connexion, des jours plus tard."""
    house.allow_unlock()
    house.receive("bluelink/1/command/lock", "UNLOCK", retain=True)
    assert house.state()["lock"] == "LOCKED"
    assert house.operations() == []


@pytest.mark.parametrize(
    ("topic", "payload"),
    [
        ("bluelink/1/command/lock", "unlock"),
        ("bluelink/1/command/lock", ""),
        ("bluelink/1/command/climate", "LOCK"),
        ("bluelink/1/command/horn", "ON"),
        ("bluelink/2/command/lock", "LOCK"),
        ("bluelink/x/command/lock", "LOCK"),
        ("bluelink/-1/command/lock", "LOCK"),
        ("bluelink/1/command/lock", "\udcff".encode("utf-8", "ignore").decode() + "é"),
    ],
)
def test_anything_else_is_ignored(house, topic, payload):
    house.receive(topic, payload)
    assert house.state()["result"] == "Aucune"
    assert house.operations() == house.events() == []


def test_a_hidden_car_takes_no_command(house, client):
    client.patch("/admin/vehicles/1", json={"is_active": False}, headers=ADMIN_HEADERS)
    house.receive("bluelink/1/command/lock", "LOCK")
    house.bridge.step()
    assert house.operations() == []


def test_a_command_that_waited_too_long_is_dropped(house):
    old = time.monotonic() - mqtt_bridge.TOO_LATE_SECONDS - 1
    house.bridge._requests.append(Request(1, "lock", "LOCK", old))
    state = house.state()
    assert (state["result"], house.operations()) == ("Refusée", [])


def test_a_flood_is_cut_short(house):
    for _ in range(30):
        house.receive("bluelink/1/command/lock", "LOCK")
    assert len(house.bridge._requests) == mqtt_bridge.MAX_WAITING
    house.bridge.step()
    for _ in range(5):
        house.ask("lock", "LOCK")
    assert len(house.operations()) == mqtt_bridge.MAX_COMMANDS_PER_HOUR
    assert "12 commandes en une heure" in house.state()["outcome"]["raison"]


def test_only_its_own_recent_commands_count(house, session_factory):
    for _ in range(mqtt_bridge.MAX_COMMANDS_PER_HOUR):
        house.record("lock", utcnow())
    for _ in range(mqtt_bridge.MAX_COMMANDS_PER_HOUR):
        assert house.ask("lock", "LOCK")["result"] == "Confirmée"
    assert house.ask("lock", "LOCK")["result"] == "Refusée"
    with session_factory() as db:
        db.query(Operation).update({"at": utcnow() - timedelta(minutes=61)})
        db.commit()
    assert house.ask("lock", "LOCK")["result"] == "Confirmée"


def test_climate_respects_the_pauses(house, session_factory):
    with session_factory() as db:
        vehicle_settings.update_state(db, 1, low_12v=True)
    # Sans la surveillance, la pause n'existe pas.
    assert house.ask("climate", "ON")["result"] == "Confirmée"
    with session_factory() as db:
        watch = vehicle_settings.get_config(db, 1).watch_12v
    house.configure(watch_12v=watch.model_copy(update={"enabled": True}))
    assert "12 V" in house.ask("climate", "ON")["outcome"]["raison"]
    # Une pause n'empêche ni d'arrêter, ni de verrouiller.
    assert house.ask("climate", "OFF")["result"] == "Confirmée"
    with session_factory() as db:
        vehicle_settings.update_state(db, 1, low_12v=False)
        wash.check(db, 1, None)
    assert "lave-auto" in house.ask("climate", "ON")["outcome"]["raison"]
    assert house.ask("lock", "LOCK")["result"] == "Confirmée"


@pytest.mark.parametrize("payload", ["99", "16.5", "21.3", "nan", "chaud", ""])
def test_a_wrong_temperature_changes_nothing(house, client, payload):
    assert house.ask("temperature", payload)["temperature"] == 21
    assert client.get("/vehicles/1/settings").json()["preheat"]["temperature"] == 21


def test_the_temperature_is_the_one_of_the_page(house, client):
    assert house.ask("temperature", "18.5")["temperature"] == 18.5
    config = client.get("/vehicles/1/settings").json()
    assert config["preheat"]["temperature"] == 18.5
    assert config["preheat"]["duration_minutes"] == 20
    assert house.operations() == []


# --- Commandes faites ailleurs -----------------------------------------
def ago(**kwargs):
    return utcnow() - timedelta(**kwargs)


def test_a_command_from_the_page_counts_too(house):
    house.read(timestamp=datetime.now(UTC) - timedelta(hours=1), doors_locked=False)
    assert house.state()["lock"] == "UNLOCKED"
    house.record("lock", ago(minutes=10))
    assert house.state()["lock"] == "LOCKED"
    house.record("unlock", ago(minutes=5), result="failed")
    assert house.state()["lock"] == "LOCKED"
    house.record("unlock", ago(seconds=20), result="pending")
    assert house.state()["lock"] == "UNLOCKING"


def test_a_newer_reading_wins_over_a_command(house):
    house.record("unlock", ago(minutes=10))
    house.read(timestamp=datetime.now(UTC) - timedelta(minutes=5))
    assert house.state()["lock"] == "LOCKED"


def test_a_reading_made_before_the_confirmation_does_not_win(house):
    """La voiture a transmis l'ancien état pendant qu'elle exécutait la commande."""
    house.record("unlock", ago(minutes=10), duration_ms=30_000)
    house.read(timestamp=datetime.now(UTC) - timedelta(minutes=9, seconds=45))
    assert house.state()["lock"] == "UNLOCKED"


def test_climate_stops_by_itself(house):
    house.read(timestamp=datetime.now(UTC) - timedelta(hours=2))
    house.record("climate_start", ago(minutes=25))
    assert house.state()["climate"] == "ON"
    house.record("climate_start", ago(minutes=31))
    with house.bridge._sessions() as db:
        db.query(Operation).filter(Operation.at > ago(minutes=30)).delete()
        db.commit()
    assert house.state()["climate"] == "OFF"


@pytest.mark.parametrize("result", ["pending", "unknown"])
def test_an_old_command_without_an_answer_is_unknown(house, result):
    house.read(timestamp=datetime.now(UTC) - timedelta(hours=1))
    house.record("charge_start", ago(minutes=5), result=result)
    state = house.state()
    assert (state["charge"], state["lock"]) == (None, "LOCKED")


# --- Connexion ----------------------------------------------------------
def test_connection_settings(house, monkeypatch, session_factory):
    assert house.broker.calls == [("192.168.1.10", 1883, 30)]
    assert house.broker.login is None
    assert house.broker.tls is None
    # Le serveur MQTT l'annonce lui-même si cet ordinateur disparaît.
    assert house.broker.will == ("bluelink/status", "offline", 1, True)
    assert house.broker.subscribed == [
        ("bluelink/+/command/+", 1),
        ("homeassistant/status", 1),
    ]
    monkeypatch.setattr(settings, "MQTT_USERNAME", "bluelink")
    monkeypatch.setattr(settings, "MQTT_PASSWORD", SecretStr("secret"))
    monkeypatch.setattr(settings, "MQTT_TLS", True)
    bridge = Bridge(session_factory)
    bridge.start(house.car)
    assert (bridge._client.login, bridge._client.tls) == (("bluelink", "secret"), True)


def test_a_normal_stop_is_announced(house):
    house.bridge.step()
    house.bridge.stop()
    assert house.broker.messages[-1] == ("bluelink/status", "offline")
    assert not house.bridge.connected
    house.bridge.step()
    house.bridge.stop()


def test_nothing_starts_without_an_address(session_factory, provider, monkeypatch, client):
    monkeypatch.setattr(settings, "MQTT_HOST", None)
    bridge = Bridge(session_factory)
    bridge.start(provider)
    bridge.stop()
    assert (bridge.configured, bridge.connected, bridge._client) == (False, False, None)
    found = client.get("/home-assistant").json()
    assert found == {"configured": False, "connected": False, "problem": None}


def test_problems_are_explained(house, client, monkeypatch):
    for module in ("app.api.v1.routes_home_assistant", "app.services.admin"):
        monkeypatch.setattr(f"{module}.bridge", house.bridge)

    def problem():
        return client.get("/home-assistant").json()["problem"]

    def health():
        return client.get("/admin/health", headers=ADMIN_HEADERS).json()["problems"]

    assert problem() is None
    assert not any("Home Assistant" in line for line in health())

    house.broker.up = False
    house.broker.on_disconnect(house.broker, None, None, None, None)
    assert problem() == "La connexion au serveur MQTT est coupée."
    house.broker.on_connect_fail(house.broker, None)
    assert problem() == "Le serveur MQTT ne répond pas."
    assert "Home Assistant : Le serveur MQTT ne répond pas." in health()
    house.connect("Not authorized", failure=True)
    assert "mot de passe" in problem()
    # Le refus reste expliqué quand le serveur raccroche ensuite.
    house.broker.on_disconnect(house.broker, None, None, None, None)
    assert "mot de passe" in problem()
    house.connect("Server unavailable", failure=True)
    assert problem() == "Le serveur MQTT refuse la connexion."
    house.connect()
    assert problem() is None


def test_nothing_is_sent_while_disconnected(house):
    house.broker.up = False
    house.bridge.step()
    assert house.broker.messages == []


def test_a_failure_does_not_stop_the_link(session_factory, monkeypatch):
    bridge = Bridge(session_factory)
    steps = []

    def step():
        steps.append(1)
        bridge._wake.set()
        if len(steps) == 3:
            bridge._stopping.set()
        raise RuntimeError("base de données absente")

    monkeypatch.setattr(bridge, "step", step)
    bridge._run()
    assert len(steps) == 3


def test_commands_need_the_key(client):
    assert client.get("/home-assistant", headers={"X-API-Key": "mauvaise"}).status_code == 401


def test_the_journal_names_home_assistant(house, client):
    house.ask("lock", "LOCK")
    page = client.get("/admin/journal", headers=ADMIN_HEADERS).json()
    [command] = [entry for entry in page["entries"] if entry["kind"] == "command"]
    assert (command["source"], command["name"]) == ("home", "lock")
