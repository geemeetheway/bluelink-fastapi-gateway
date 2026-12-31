import io
import json
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from conftest import ADMIN_HEADERS, API_HEADERS
from pydantic import SecretStr

from app.core.config import settings
from app.db.models.history import DailyDriving, Event, Operation, PushSubscription, Trip
from app.db.models.vehicle_status import VehicleStatus
from app.main import app
from app.services import admin, notifications, retention
from app.services.operations import RecordingProvider, automatic, utcnow
from app.services.sync import LoopState, loop_state
from app.services.telematics import get_provider
from app.services.telematics.base import CarUnreachable, Command, CommandState

ADMIN = {"headers": ADMIN_HEADERS}


@pytest.fixture
def car(client, provider, session_factory):
    """Voiture simulée, avec le registre des opérations."""
    recorder = RecordingProvider(provider, session_factory)
    app.dependency_overrides[get_provider] = lambda: recorder
    client.post("/bluelink/login")
    client.post("/bluelink/code/verify", json={"code": "123456"})
    car_id = client.post("/vehicles", json={"external_id": "demo", "vin": "VINSECRET1234"})
    return car_id.json()["id"]


def operations(session_factory, kind=None):
    with session_factory() as db:
        rows = db.query(Operation).order_by(Operation.id).all()
        return [row for row in rows if kind in (None, row.kind)]


def kinds(client, query=""):
    page = client.get(f"/admin/journal{query}", **ADMIN).json()
    return [entry["kind"] for entry in page["entries"]]


# --- Clés -------------------------------------------------------------
def test_keys_do_not_replace_each_other(client):
    assert client.get("/admin/health", headers=API_HEADERS).status_code == 401
    assert client.get("/vehicles", headers=ADMIN_HEADERS).status_code == 401
    assert client.get("/admin/health", **ADMIN).status_code == 200


@pytest.mark.parametrize(
    ("key", "everyday"), [(None, 200), ("courte", 200), ("cle-de-test-assez-longue", 503)]
)
def test_admin_is_closed_without_its_own_key(client, monkeypatch, key, everyday):
    monkeypatch.setattr(settings, "ADMIN_API_KEY", key and SecretStr(key))
    for headers in (API_HEADERS, ADMIN_HEADERS):
        assert client.get("/admin/health", headers=headers).status_code == 503
    assert client.get("/vehicles").status_code == everyday  # deux clés pareilles : fermé


# --- Registre ---------------------------------------------------------
def test_reads_and_commands_are_recorded(client, car, session_factory):
    client.post(f"/vehicles/{car}/status/refresh")
    client.post(f"/vehicles/{car}/status/refresh?wake_car=true")
    action = client.post(f"/vehicles/{car}/commands/lock").json()["action_id"]
    [command] = operations(session_factory, "command")
    assert (command.name, command.result, command.source) == ("lock", "pending", "manual")
    client.get(f"/vehicles/{car}/commands/{action}")
    [command] = operations(session_factory, "command")
    assert (command.result, command.vehicle_id) == ("success", car)
    assert [o.kind for o in operations(session_factory)] == [
        "login",
        "login",
        "read",
        "wake",
        "command",
    ]


def test_failures_say_why(client, car, provider, session_factory, monkeypatch):
    def fail(*_, **__):
        raise CarUnreachable("La voiture ne répond pas.")

    monkeypatch.setattr(provider, "fetch_status", fail)
    assert client.post(f"/vehicles/{car}/status/refresh").status_code == 504
    [read] = operations(session_factory, "read")
    assert (read.result, read.error) == ("failed", "La voiture ne répond pas.")

    monkeypatch.setattr(provider, "command_state", lambda *_: CommandState.FAILED)
    action = client.post(f"/vehicles/{car}/commands/lock").json()["action_id"]
    client.get(f"/vehicles/{car}/commands/{action}")
    assert operations(session_factory, "command")[0].result == "failed"


def test_automatic_reads_are_marked(provider, session_factory):
    recorder = RecordingProvider(provider, session_factory)
    provider._connected = True
    with automatic():
        recorder.fetch_status("demo")
    recorder.fetch_status("demo")
    assert [o.source for o in operations(session_factory)] == ["auto", "manual"]


def test_a_broken_log_never_blocks_the_car(provider):
    def broken():
        raise RuntimeError("base de données absente")

    recorder = RecordingProvider(provider, broken)
    provider._connected = True
    assert recorder.fetch_status("demo").battery_level == 72
    action = recorder.send_command("demo", Command.LOCK, {})
    assert recorder.command_state("demo", action) is CommandState.SUCCESS


# --- Santé ------------------------------------------------------------
def state(minutes_up=5, tick_age=0, sync=30):
    now = utcnow()
    return LoopState(
        started_at=now - timedelta(minutes=minutes_up),
        last_tick=now - timedelta(minutes=tick_age),
        last_sync=now - timedelta(minutes=5),
        sync_minutes=sync,
    )


def test_health(client, car, provider, session_factory):
    client.post(f"/vehicles/{car}/status/refresh")
    recorder = RecordingProvider(provider, session_factory)
    with session_factory() as db:

        def check(loop):
            report = admin.health(db, recorder, loop)
            return report.verdict, " ".join(report.problems)

        assert check(state()) == ("ok", "")
        assert check(state(tick_age=20))[0] == "down"
        assert check(state(sync=0))[0] == "warn"
        assert check(state(minutes_up=600))[0] == "ok"

        db.query(Operation).update({"at": utcnow() - timedelta(hours=3)})
        db.commit()
        verdict, problems = check(state(minutes_up=600))
        assert (verdict, "lectures automatiques échouent" in problems) == ("warn", True)
        assert check(state(minutes_up=5))[0] == "ok"  # vient de démarrer

        provider._connected = False
        verdict, problems = check(state())
        assert (verdict, "session Hyundai est fermée" in problems) == ("down", True)


def test_health_route_reads_the_background_task(client, car):
    report = client.get("/admin/health", **ADMIN).json()
    assert report["connected"] is True
    assert report["sync_minutes"] == loop_state.sync_minutes
    assert report["next_read_at"]


# --- Tableaux de bord -------------------------------------------------
def test_activity_by_local_day(client, session_factory):
    today = admin.history.local_today()
    late_evening = admin.history.local_midnight(today) - timedelta(minutes=5)
    with session_factory() as db:
        for at, kind, result in (
            (late_evening, "read", "success"),
            (late_evening, "read", "failed"),
            (utcnow(), "command", "success"),
            (utcnow(), "wake", "success"),
            (utcnow(), "login", "success"),
            (utcnow() - timedelta(days=60), "read", "success"),
        ):
            row = Operation(at=at, kind=kind, result=result, source="auto", duration_ms=1000)
            db.add(row)
        db.commit()
    data = client.get("/admin/activity?days=7", **ADMIN).json()
    assert len(data["days"]) == 7
    yesterday, now = data["days"][-2:]
    assert (yesterday["reads"], yesterday["reads_failed"]) == (2, 1)
    assert (now["reads"], now["commands"], now["wakes"]) == (0, 1, 1)
    assert data["average_wake_ms"] == 1000


def test_car_days_match_the_history_screen(client):
    client.post("/bluelink/login")
    client.post("/bluelink/code/verify", json={"code": "123456"})
    car = client.post("/bluelink/vehicles/import").json()[0]["id"]
    days = client.get(f"/admin/vehicles/{car}/days?days=91", **ADMIN).json()
    charges = client.get(f"/vehicles/{car}/history/charges?days=90").json()["sessions"]
    driven = client.get(f"/vehicles/{car}/history/consumption?days=90").json()
    assert sum(d["charged_kwh"] for d in days) == pytest.approx(
        sum(s["energy_kwh"] for s in charges)
    )
    assert sum(d["cost"] for d in days) == pytest.approx(sum(s["cost"] or 0 for s in charges))
    assert sum(d["distance_km"] for d in days) == pytest.approx(driven["distance_km"])
    assert any(d["battery_12v"] for d in days)


# --- Journal ----------------------------------------------------------
def test_journal_merges_and_filters(client, car, session_factory):
    client.post(f"/vehicles/{car}/status/refresh")
    with session_factory() as db:
        db.add(Event(vehicle_id=car, kind="alert", message="Portes"))
        old = datetime.now(UTC) - timedelta(days=10)
        db.add(Event(vehicle_id=car, kind="error", message="Vieille", at=old))
        db.commit()
    assert kinds(client) == ["alert", "read", "login", "login", "error"]
    assert kinds(client, "?kind=alert&kind=login") == ["alert", "login", "login"]
    assert kinds(client, "?failed=true") == ["error"]
    today = admin.history.local_today()
    assert "error" not in kinds(client, f"?since={today}")
    assert kinds(client, f"?until={today - timedelta(days=5)}") == ["error"]
    assert client.get("/admin/journal?kind=inconnu", **ADMIN).status_code == 422


def test_journal_pages(client, car, session_factory):
    with session_factory() as db:
        for minutes in range(5):
            at = datetime.now(UTC) - timedelta(minutes=minutes + 1)
            db.add(Event(vehicle_id=car, kind="action", message=str(minutes), at=at))
        db.commit()
    seen, before = [], ""
    for _ in range(4):
        page = client.get(f"/admin/journal?kind=action&limit=2{before}", **ADMIN).json()
        seen += [entry["message"] for entry in page["entries"]]
        if not page["next_before"]:
            break
        before = f"&before={page['next_before'].replace('+00:00', 'Z')}"
    assert seen == ["0", "1", "2", "3", "4"]


# --- Gestion ----------------------------------------------------------
def test_rename_hide_and_delete(client, car, session_factory):
    client.post(f"/vehicles/{car}/status/refresh")
    [row] = client.patch(
        f"/admin/vehicles/{car}", json={"nickname": " Bleue "}, **ADMIN
    ).json()
    assert (row["nickname"], row["vin_end"], row["readings"]) == ("Bleue", "1234", 1)
    client.patch(f"/admin/vehicles/{car}", json={"is_active": False}, **ADMIN)
    assert client.get("/vehicles").json() == []
    assert client.get("/admin/vehicles", **ADMIN).json()[0]["nickname"] == "Bleue"
    assert client.delete(f"/admin/vehicles/{car}", **ADMIN).status_code == 204
    with session_factory() as db:
        assert db.query(VehicleStatus).count() == 0


def test_devices(client, session_factory):
    body = {
        "endpoint": "https://fcm.googleapis.com/fcm/send/adresse-secrete",
        "keys": {"p256dh": "cle-secrete", "auth": "autre-secret"},
    }
    agent = "Mozilla/5.0 (Linux; Android 16) AppleWebKit Chrome/143.0 Mobile Safari/537.36"
    client.post("/push/subscriptions", json=body, headers={"User-Agent": agent})
    response = client.get("/admin/devices", **ADMIN)
    [device] = response.json()
    assert (device["label"], device["service"]) == ("Chrome sur Android", "fcm.googleapis.com")
    assert "secret" not in response.text
    assert client.delete(f"/admin/devices/{device['id']}", **ADMIN).status_code == 204
    assert client.delete(f"/admin/devices/{device['id']}", **ADMIN).status_code == 404
    with session_factory() as db:
        assert db.query(PushSubscription).count() == 0


def test_device_label():
    assert notifications.device_label("") == "Navigateur"
    assert notifications.device_label("Windows NT 10.0 Chrome/1 Edg/1") == "Edge sur Windows"


def test_retention(client, car, session_factory):
    old, recent = utcnow() - timedelta(days=100), utcnow() - timedelta(days=5)
    with session_factory() as db:
        for at in (old, recent):
            db.add(Operation(at=at, kind="read", result="success", source="auto"))
            db.add(
                Event(vehicle_id=car, kind="action", message="x", at=at.replace(tzinfo=UTC))
            )
            db.add(VehicleStatus(vehicle_id=car, timestamp=at))
            db.add(Trip(vehicle_id=car, left_after=at, arrived_at=at, distance_km=1))
            db.add(DailyDriving(vehicle_id=car, day=at.date(), distance_km=1, energy_kwh=1))
        db.commit()

    tables = (Operation, Event, VehicleStatus, Trip, DailyDriving)

    def left():
        with session_factory() as db:
            retention.purge(db)
            return [db.query(t).filter(t.id > 0).count() for t in tables]

    logins = 2
    assert left() == [1 + logins, 2, 2, 2, 2]  # au départ, seul le registre est limité
    body = {"operations_days": 90, "events_days": 30, "readings_days": 30}
    assert client.put("/admin/retention", json=body, **ADMIN).json() == body
    assert left() == [1 + logins, 1, 1, 1, 1]
    too_short = {**body, "readings_days": 1}
    assert client.put("/admin/retention", json=too_short, **ADMIN).status_code == 422


def test_retention_keeps_the_last_reading(client, car, session_factory):
    with session_factory() as db:
        db.add(VehicleStatus(vehicle_id=car, timestamp=utcnow() - timedelta(days=90)))
        db.commit()
    client.put("/admin/retention", json={"readings_days": 30}, **ADMIN)
    with session_factory() as db:
        retention.purge(db)
        assert db.query(VehicleStatus).count() == 1


def test_export(client, car):
    client.post(f"/vehicles/{car}/status/refresh")
    response = client.get("/admin/export", **ADMIN)
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert "push_subscriptions.json" not in archive.namelist()
    [reading] = json.loads(archive.read("vehicle_status.json"))
    assert reading["battery_level"] == 72
    assert "raw_payload" not in reading
