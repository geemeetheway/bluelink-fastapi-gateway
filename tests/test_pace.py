from datetime import UTC, datetime, timedelta

import pytest

from app.db.models.history import Event
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.services import sync, vehicle_settings
from app.services.sync import LoopState, sync_due
from app.services.telematics.base import RateLimited, TelematicsError
from tests.test_automations import TORONTO, world  # noqa: F401

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=TORONTO)
HOME = {"latitude": 46.8, "longitude": -71.2}
AWAY = {"latitude": 46.9, "longitude": -71.2}
MIDNIGHT = NOON + timedelta(hours=12)


def naive(moment):
    return moment.astimezone(UTC).replace(tzinfo=None)


@pytest.fixture
def loop(world, session_factory, monkeypatch):  # noqa: F811
    """Une lecture toutes les 30 minutes; l'intervalle rapide est de 10 minutes."""
    reads = []
    original = world.car.fetch_status

    def fetch(external_id, *, wake_car=False):
        reads.append((external_id, world.car.now))
        return original(external_id, wake_car=wake_car)

    monkeypatch.setattr(world.car, "fetch_status", fetch)
    monkeypatch.setattr(world.car, "list_vehicles", list, raising=False)

    def configure(place=HOME, **pace):
        world.car.charge = dict(place)
        world.configure(home_latitude=46.8, home_longitude=-71.2, pace={"minutes": 10, **pace})

    def run(start=NOON, minutes=60, **state):
        """Nombre de lectures en `minutes`, la dernière venant d'être faite."""
        with session_factory() as db:
            db.query(VehicleStatus).delete()
            db.commit()
        world.reading(start - timedelta(seconds=1), **world.car.charge)
        world.state = LoopState(
            started_at=naive(start), sync_minutes=state.pop("usual", 30), **state
        )
        reads.clear()
        for minute in range(1, minutes + 1):
            world.car.now = start + timedelta(minutes=minute)
            sync_due(world.car, world.state, session_factory, world.car.now)
        return len(reads)

    world.pace, world.run, world.reads = configure, run, reads
    return world


# --- Quand lire plus souvent ------------------------------------------
@pytest.mark.parametrize(
    ("pace", "awake_home", "awake_away", "asleep_home", "asleep_away"),
    [
        ({}, 2, 2, 2, 2),
        ({"awake": True}, 6, 6, 2, 2),
        ({"away": True}, 2, 6, 2, 6),
        ({"awake": True, "away": True}, 2, 6, 2, 2),
        ({"awake": True, "away": True, "both": False}, 6, 6, 2, 6),
    ],
)
def test_reads_per_hour(loop, pace, awake_home, awake_away, asleep_home, asleep_away):
    for start, place, expected in (
        (NOON, HOME, awake_home),
        (NOON, AWAY, awake_away),
        (MIDNIGHT, HOME, asleep_home),
        (MIDNIGHT, AWAY, asleep_away),
    ):
        loop.pace(place, **pace)
        assert loop.run(start) == expected, (start, place)
    assert loop.car.wakes == 0


def test_sleeping_after_midnight(loop):
    loop.pace(awake=True, wake_at="09:00", sleep_at="01:00")
    assert loop.run(MIDNIGHT, 50) == 5
    assert loop.run(MIDNIGHT + timedelta(hours=2)) == 2


def test_waking_up_reads_at_once(loop):
    """Lue à 6 h 15, réveil à 6 h 30 : pas besoin d'attendre 6 h 45."""
    loop.pace(awake=True)
    start = NOON.replace(hour=6, minute=15)
    loop.run(start)
    assert loop.reads[0][1] == start + timedelta(minutes=15)


@pytest.mark.parametrize("place", [{"latitude": None, "longitude": None}, AWAY])
def test_an_unknown_home_or_position_changes_nothing(loop, place):
    loop.pace(place, away=True)
    if place is AWAY:
        loop.configure(pace={"minutes": 10, "away": True})
    assert loop.run() == 2


def test_never_slower_than_usual(loop):
    loop.pace(awake=True, minutes=45)
    assert loop.run() == 2


def test_no_automatic_reading_stays_off(loop):
    loop.pace(awake=True)
    assert loop.run(usual=0) == 0
    assert loop.state.next_sync is None


def test_each_car_has_its_own_pace(loop, session_factory):
    loop.pace(awake=True)
    with session_factory() as db:
        db.add_all([Vehicle(external_id="deux"), Vehicle(nickname="Ajoutée à la main")])
        db.commit()
    loop.run()
    cars = [car for car, _ in loop.reads]
    assert (cars.count("car"), cars.count("deux"), len(cars)) == (6, 2, 8)
    assert loop.state.next_sync == naive(NOON + timedelta(minutes=70))
    assert set(loop.state.next_reads) == {1, 2}


# --- Quand Hyundai refuse ---------------------------------------------
def test_refused_for_the_day(loop):
    loop.pace(awake=True, sleep_at="23:59")
    loop.car.error = RateLimited("Trop de requêtes")
    start = NOON + timedelta(hours=9)
    assert loop.run(start, 180) == 6  # 21 h 10, puis aux 30 minutes
    [(kind, message)] = loop.journal()
    assert kind == "error"
    assert message == (
        "Lecture refusée ou impossible : retour à une lecture toutes les 30 minutes "
        "jusqu'à minuit."
    )
    assert loop.state.slowed_until[1] == MIDNIGHT


def test_a_passing_failure_slows_down_for_two_hours(loop, session_factory):
    loop.pace(awake=True)
    loop.car.error = TelematicsError("Serveurs injoignables")
    assert loop.run(NOON, 10) == 1
    loop.car.error = None
    loop.reads.clear()
    for minute in range(11, 191):
        loop.car.now = NOON + timedelta(minutes=minute)
        sync_due(loop.car, loop.state, session_factory, loop.car.now)
    minutes = [int((at - NOON).total_seconds() / 60) for _, at in loop.reads]
    assert minutes == [40, 70, 100, 130, 140, 150, 160, 170, 180, 190]


def test_a_failure_at_the_usual_pace_is_not_worth_a_line(loop):
    loop.pace()
    loop.car.error = TelematicsError("Serveurs injoignables")
    assert loop.run() == 2
    assert loop.journal() == []


def test_a_closed_session_does_not_use_up_a_turn(loop, session_factory):
    loop.pace()
    loop.car.connected = False
    assert loop.run() == 0
    loop.car.connected = True
    sync_due(loop.car, loop.state, session_factory, NOON + timedelta(minutes=61))
    assert len(loop.reads) == 1


# --- Réglages et route ------------------------------------------------
def test_off_by_default():
    pace = VehicleConfig().pace
    assert (pace.awake, pace.away) == (False, False)


@pytest.mark.parametrize("pace", [{"minutes": 4}, {"wake_at": "07:00", "sleep_at": "07:00"}])
def test_refused_settings(pace):
    with pytest.raises(ValueError):
        VehicleConfig(pace=pace)


def test_pace_route(client, session_factory, monkeypatch):
    client.post("/vehicles", json={"external_id": "demo"})
    state = LoopState(sync_minutes=30)
    monkeypatch.setattr("app.api.v1.routes_history.loop_state", state)
    with session_factory() as db:
        rule = {"awake": True, "wake_at": "00:00", "sleep_at": "23:59", "minutes": 15}
        vehicle_settings.save_config(db, 1, VehicleConfig(pace=rule))

    def read():
        return client.get("/vehicles/1/pace").json()

    expected = {"state": "fast", "minutes": 15, "usual_minutes": 30, "slowed_until": None}
    assert read() == expected
    state.slowed_until[1] = datetime.now(UTC) + timedelta(hours=1)
    assert (read()["state"], read()["minutes"]) == ("slowed", 30)
    assert read()["slowed_until"]
    state.sync_minutes = 0
    assert (read()["state"], read()["slowed_until"]) == ("off", None)


def test_the_loop_survives_a_deleted_car(loop, session_factory):
    loop.pace(awake=True)
    loop.run()
    with session_factory() as db:
        db.query(Event).delete()
        db.delete(db.get(Vehicle, 1))
        db.commit()
    sync.sync_due(loop.car, loop.state, session_factory, NOON + timedelta(hours=3))
    assert loop.state.next_reads == {}
