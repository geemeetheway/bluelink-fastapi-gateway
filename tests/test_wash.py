import io
import json
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from conftest import ADMIN_HEADERS

from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.db.models.wash import CarWash
from app.services import wash
from app.services.telematics.base import OPENINGS, Command, TelematicsError
from tests.test_automations import MONDAY_7AM, PREHEAT, UNLOCKED, world  # noqa: F401
from tests.test_storm import SEVEN_AM, minutes, night, starts  # noqa: F401

CLOSED = dict.fromkeys(OPENINGS, False)
NOON = datetime(2026, 12, 28, 17, 0)


@pytest.fixture
def clock(monkeypatch):
    now = {"is": NOON}
    monkeypatch.setattr(wash, "utcnow", lambda: now["is"])
    return now


@pytest.fixture
def car(client, provider, clock, session_factory):
    """Le relevé de la voiture porte l'heure où on la réveille."""
    provider.login()
    provider.verify_code("123456")
    client.post("/bluelink/vehicles/import")
    with session_factory() as db:
        # L'historique simulé est daté d'aujourd'hui, pas de l'heure du test.
        db.query(VehicleStatus).delete()
        db.commit()

    class Car:
        reading = dict(CLOSED)
        locked = True

        def read(self, at=None):
            values = {"openings": self.reading, "doors_locked": self.locked}
            moment = (at or clock["is"]).replace(tzinfo=UTC)
            provider._car = type(provider._car)(timestamp=moment, **values)
            assert client.post("/vehicles/1/status/refresh").status_code == 200

        def check(self, **values):
            self.reading = {**CLOSED, **values}
            assert client.put("/vehicles/1/wash").status_code == 200
            self.read()
            return self.state()

        def state(self):
            return client.get("/vehicles/1/wash").json()

    return Car()


def part(state, name):
    return next(part for part in state["parts"] if part["name"] == name)


# --- Verdict ----------------------------------------------------------
def test_everything_closed(car):
    assert car.state() is None
    state = car.check()
    assert state["verdict"] == "closed"
    assert state["read_at"] == "2026-12-28T17:00:00Z"
    assert state["valid_until"] == "2026-12-28T17:05:00Z"
    assert state["ends_at"] == "2026-12-28T17:30:00Z"
    names = ["doors", "locks", "windows", "hood", "trunk", "sunroof"]
    assert [part["name"] for part in state["parts"]] == names


@pytest.mark.parametrize("name", OPENINGS)
def test_each_opening_is_seen(car, name):
    state = car.check(**{name: True})
    assert state["verdict"] == "open"
    [found] = [part for part in state["parts"] if part["state"] == "open"]
    side, _, kind = name.rpartition("_")
    assert found["name"] == (f"{kind}s" if side else name)
    assert found["open"] == ([side] if side else [])


def test_unlocked_doors_are_told(car):
    car.locked = False
    state = car.check()
    assert (state["verdict"], part(state, "locks")["state"]) == ("open", "open")


@pytest.mark.parametrize("name", [name for name in OPENINGS if name != "sunroof"])
def test_what_the_car_does_not_say_is_never_closed(car, name):
    car.check()
    car.reading.pop(name)
    car.read(NOON + timedelta(seconds=1))
    assert car.state()["verdict"] == "partial"


def test_what_is_open_comes_before_what_is_unknown(car):
    state = car.check(front_left_window=True, back_left_window=None)
    assert part(state, "windows") == {
        "name": "windows",
        "state": "open",
        "open": ["front_left"],
    }


def test_a_car_that_says_nothing(car):
    car.reading, car.locked = None, None
    car.check()
    car.reading = None
    car.read(NOON + timedelta(seconds=1))
    state = car.state()
    assert state["verdict"] == "partial"
    assert {part["state"] for part in state["parts"]} == {"unknown"}


def test_no_sunroof_is_not_something_to_check(car):
    car.check()
    car.reading.pop("sunroof")
    car.read(NOON + timedelta(seconds=1))
    state = car.state()
    assert state["verdict"] == "closed"
    assert len(state["parts"]) == 5


# --- Jamais « fermé » avec un vieux relevé ----------------------------
def test_a_reading_gets_too_old(car, clock):
    car.check()
    clock["is"] = NOON + timedelta(minutes=4, seconds=59)
    assert car.state()["verdict"] == "closed"
    clock["is"] = NOON + timedelta(minutes=5)
    state = car.state()
    assert (state["verdict"], state["valid_until"], state["parts"]) == ("stale", None, [])
    assert state["read_at"] == "2026-12-28T17:00:00Z"


def test_a_reading_from_before_the_question_proves_nothing(car, client, clock):
    """La voiture n'a pas répondu : il ne reste que le relevé d'avant."""
    car.check()
    clock["is"] = NOON + timedelta(minutes=2)
    assert client.put("/vehicles/1/wash").json()["verdict"] == "stale"
    assert car.state()["verdict"] == "stale"
    car.read()
    assert car.state()["verdict"] == "closed"


@pytest.mark.parametrize("seconds", [0, 20])
def test_even_a_reading_made_just_before(car, client, clock, seconds):
    """On vient d'ouvrir une vitre, et la voiture ne répond pas."""
    car.check()
    clock["is"] = NOON + timedelta(seconds=seconds)
    assert client.put("/vehicles/1/wash").json()["verdict"] == "stale"
    car.read(NOON)
    assert car.state()["verdict"] == "stale"


def test_a_reading_found_late_but_made_before(car, client):
    """Hyundai avait un relevé que l'application n'avait pas encore lu."""
    client.put("/vehicles/1/wash")
    car.read(NOON - timedelta(minutes=2))
    assert car.state()["verdict"] == "stale"


def test_the_clock_of_the_car_may_differ_a_little(car, client):
    client.put("/vehicles/1/wash")
    car.read(NOON - timedelta(seconds=50))
    assert car.state()["verdict"] == "closed"
    car.read(NOON + timedelta(seconds=50))
    assert car.state()["verdict"] == "closed"
    car.read(NOON + timedelta(minutes=10))
    assert car.state()["verdict"] == "stale"


def test_without_any_reading(client, session_factory, clock):
    with session_factory() as db:
        db.add(Vehicle(external_id="car"))
        db.commit()
    state = client.put("/vehicles/1/wash").json()
    assert (state["verdict"], state["read_at"]) == ("stale", None)


# --- Début et fin -----------------------------------------------------
def test_checking_again_extends_the_pause(car, client, clock):
    car.check()
    clock["is"] = NOON + timedelta(minutes=20)
    state = client.put("/vehicles/1/wash").json()
    assert state["started_at"] == "2026-12-28T17:00:00Z"
    assert state["ends_at"] == "2026-12-28T17:50:00Z"
    # Un autre lavage, une fois celui-là fini
    clock["is"] = NOON + timedelta(minutes=50)
    assert client.put("/vehicles/1/wash").json()["started_at"] == "2026-12-28T17:50:00Z"


def test_finishing(car, client, clock):
    car.check()
    clock["is"] = NOON + timedelta(minutes=8)
    assert client.post("/vehicles/1/wash/finish").json()["ends_at"] == "2026-12-28T17:08:00Z"
    # Un deuxième appui ne change rien.
    clock["is"] = NOON + timedelta(minutes=9)
    assert client.post("/vehicles/1/wash/finish").json()["ends_at"] == "2026-12-28T17:08:00Z"
    assert client.delete("/vehicles/1/wash").status_code == 204
    assert car.state() is None
    assert client.post("/vehicles/1/wash/finish").status_code == 404


def test_an_old_wash_disappears(car, clock):
    car.check()
    clock["is"] = NOON + timedelta(minutes=30) + wash.TOO_LATE
    assert car.state() is None


def test_a_car_without_hyundai_is_refused(client):
    client.post("/vehicles", json={"nickname": "Autre"})
    assert client.put("/vehicles/1/wash").status_code == 422


def test_export_and_deletion(car, client, session_factory):
    car.check()
    archive = zipfile.ZipFile(
        io.BytesIO(client.get("/admin/export", headers=ADMIN_HEADERS).content)
    )
    [row] = json.loads(archive.read("car_washes.json"))
    assert row["vehicle_id"] == 1
    with session_factory() as db:
        db.delete(db.get(Vehicle, 1))
        db.commit()
        assert db.query(CarWash).count() == 0


# --- Automatisations --------------------------------------------------
@pytest.fixture
def washing(world, session_factory, clock):  # noqa: F811
    def start(at):
        clock["is"] = at.astimezone(UTC).replace(tzinfo=None)
        with session_factory() as db:
            wash.check(db, 1, None)

    def finish(at):
        clock["is"] = at.astimezone(UTC).replace(tzinfo=None)
        with session_factory() as db:
            wash.finish(db, wash.get(db, 1))

    world.wash, world.finish = start, finish
    return world


def test_no_preheating_in_the_wash(washing):
    washing.configure(**PREHEAT)
    washing.reading()
    washing.wash(MONDAY_7AM - timedelta(minutes=27))
    for minute in range(12):
        washing.tick(MONDAY_7AM + timedelta(minutes=minute))
    assert washing.car.sent == []
    assert washing.journal()[0] == (
        "action",
        "Préchauffage sauté : mode lave-auto en cours.",
    )
    # Le lendemain, tout est revenu à la normale.
    washing.tick(MONDAY_7AM + timedelta(days=1))
    assert [command for command, _ in washing.car.sent] == [Command.CLIMATE_START]


def test_the_storm_mode_waits_too(night, session_factory, clock):  # noqa: F811
    """Lavage de 6 h 20 à 6 h 50 : pas de départ devancé, mais l'heure habituelle tient."""
    clock["is"] = (SEVEN_AM - timedelta(minutes=40)).astimezone(UTC).replace(tzinfo=None)
    with session_factory() as db:
        wash.check(db, 1, None)
    minutes(night, SEVEN_AM - timedelta(minutes=45), 44)
    assert starts(night) == []
    minutes(night, SEVEN_AM - timedelta(minutes=1), 5)
    assert starts(night) == [20]


def test_no_second_session_in_the_wash(night, session_factory, clock):  # noqa: F811
    minutes(night, SEVEN_AM - timedelta(minutes=45), 40)
    clock["is"] = (SEVEN_AM - timedelta(minutes=5)).astimezone(UTC).replace(tzinfo=None)
    with session_factory() as db:
        wash.check(db, 1, None)
    minutes(night, SEVEN_AM - timedelta(minutes=5), 60)
    assert starts(night) == [30]


def test_doors_are_checked_after_the_wash_only(washing):
    washing.configure(**UNLOCKED)
    washing.car.doors_locked = False
    washing.reading(MONDAY_7AM - timedelta(minutes=20), doors_locked=False)
    washing.wash(MONDAY_7AM)
    washing.tick(MONDAY_7AM + timedelta(minutes=29))
    assert (washing.car.wakes, washing.alerts) == (0, [])
    washing.tick(MONDAY_7AM + timedelta(minutes=30))
    assert washing.car.wakes == 1
    assert any("déverrouillées" in alert for alert in washing.alerts)


def test_finishing_resumes_at_once(washing):
    washing.configure(**UNLOCKED)
    washing.car.doors_locked = False
    washing.reading(MONDAY_7AM - timedelta(minutes=20), doors_locked=False)
    washing.wash(MONDAY_7AM)
    washing.finish(MONDAY_7AM + timedelta(minutes=5))
    washing.tick(MONDAY_7AM + timedelta(minutes=5))
    assert washing.car.wakes == 1


def test_the_reminder_when_nobody_says_it_is_over(washing):
    # Sans session Hyundai : ce rappel n'en a pas besoin.
    washing.car.connected = False
    washing.wash(MONDAY_7AM)
    washing.tick(MONDAY_7AM + timedelta(minutes=29))
    assert washing.alerts == []
    for minute in range(30, 40):
        washing.tick(MONDAY_7AM + timedelta(minutes=minute))
    [alert] = washing.alerts
    assert "rétroviseurs" in alert


def test_no_reminder_once_finished_or_much_later(washing):
    washing.wash(MONDAY_7AM)
    washing.finish(MONDAY_7AM + timedelta(minutes=5))
    washing.tick(MONDAY_7AM + timedelta(minutes=40))
    washing.wash(MONDAY_7AM + timedelta(hours=1))
    washing.tick(MONDAY_7AM + timedelta(hours=5))
    assert washing.alerts == []


def test_a_new_check_brings_a_new_reminder(washing):
    washing.wash(MONDAY_7AM)
    washing.tick(MONDAY_7AM + timedelta(minutes=30))
    washing.wash(MONDAY_7AM + timedelta(minutes=35))
    washing.tick(MONDAY_7AM + timedelta(minutes=40))
    assert len(washing.alerts) == 1
    washing.tick(MONDAY_7AM + timedelta(minutes=65))
    assert len(washing.alerts) == 2


def test_the_wash_never_wakes_the_car_by_itself(washing):
    washing.car.error = TelematicsError("aucun appel attendu")
    washing.wash(MONDAY_7AM)
    for minute in range(0, 60, 5):
        washing.tick(MONDAY_7AM + timedelta(minutes=minute))
    assert (washing.car.wakes, washing.car.sent) == (0, [])
