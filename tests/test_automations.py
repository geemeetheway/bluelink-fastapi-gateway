from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.db.models.history import Event
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.services import automations, vehicle_settings
from app.services.sync import run_timed_rules
from app.services.telematics.base import (
    CarUnreachable,
    Command,
    CommandState,
    Connection,
    Snapshot,
)

TORONTO = ZoneInfo("America/Toronto")
MONDAY_7AM = datetime(2026, 12, 28, 7, 0, 30, tzinfo=TORONTO)


class FakeCar:
    name = "python"

    def __init__(self):
        self.connected = True
        self.sent = []
        self.result = CommandState.SUCCESS
        self.error = None
        self.wakes = 0
        self.doors_locked = True
        self.level_12v = None
        self.charge = {}
        self.now = MONDAY_7AM

    def connection(self):
        return Connection(self.connected)

    def send_command(self, external_id, command, options):
        self.sent.append((command, options))
        if self.error:
            raise self.error
        return "tx"

    def command_state(self, external_id, action_id):
        return self.result

    def fetch_status(self, external_id, *, wake_car=False):
        self.wakes += wake_car
        if self.error:
            raise self.error
        return Snapshot(
            timestamp=self.now,
            doors_locked=self.doors_locked,
            battery_12v_level=self.level_12v,
            **self.charge,
        )


@pytest.fixture
def world(session_factory, monkeypatch):
    """Un véhicule, sa configuration, et les alertes envoyées."""
    alerts = []
    monkeypatch.setattr(
        automations.notifications, "notify", lambda db, title, body, *_: alerts.append(body)
    )
    monkeypatch.setattr(automations.time, "sleep", lambda _: None)
    outside = {"value": -12.0}
    monkeypatch.setattr(
        automations.weather, "current_temperature", lambda *_: outside["value"]
    )
    with session_factory() as db:
        db.add(Vehicle(external_id="car", nickname="Ioniq"))
        db.commit()

    class World:
        car = FakeCar()

        def configure(self, **config):
            with session_factory() as db:
                vehicle_settings.save_config(db, 1, VehicleConfig(**config))

        def reading(self, at=MONDAY_7AM - timedelta(minutes=20), **values):
            values = {"latitude": 46.8, "longitude": -71.2, **values}
            naive = at.astimezone(UTC).replace(tzinfo=None)
            with session_factory() as db:
                status = VehicleStatus(vehicle_id=1, timestamp=naive, **values)
                db.add(status)
                db.commit()
                return status

        def tick(self, now=MONDAY_7AM):
            self.car.now = now
            run_timed_rules(self.car, session_factory, now)

        def after(self, status, now=MONDAY_7AM):
            with session_factory() as db:
                rules = automations.Automations(
                    db, db.get(Vehicle, 1), self.car, now, sleep=lambda _: None
                )
                rules.after_reading(status)

        def journal(self):
            with session_factory() as db:
                return [(e.kind, e.message) for e in db.query(Event).order_by(Event.id)]

    world = World()
    world.alerts = alerts
    world.outside = outside
    world.car = FakeCar()
    return world


PREHEAT = {"weather_enabled": True, "preheat": {"enabled": True, "at": "07:00", "below_c": 0}}


# --- Préchauffage -----------------------------------------------------
def test_nothing_happens_by_default(world):
    status = world.reading(battery_level=5, is_plugged=True, is_charging=False)
    world.reading(at=MONDAY_7AM - timedelta(hours=2), doors_locked=False)
    world.tick()
    world.after(status)
    assert world.car.sent == []
    assert world.car.wakes == 0
    assert world.journal() == []


def test_preheat_runs_once_on_a_cold_weekday(world):
    world.configure(**PREHEAT)
    world.reading(is_plugged=True)
    world.tick(MONDAY_7AM - timedelta(minutes=1))
    assert world.car.sent == []
    for minute in range(12):
        world.tick(MONDAY_7AM + timedelta(minutes=minute))
    [(command, options)] = world.car.sent
    assert command is Command.CLIMATE_START
    assert options == {
        "temperature": 21,
        "duration_minutes": 20,
        "defrost": True,
        "heated_wheel": True,
    }
    assert world.journal() == [("action", "Préchauffage : c'est parti (−12 °C dehors).")]
    world.tick(MONDAY_7AM + timedelta(days=1))
    assert len(world.car.sent) == 2


@pytest.mark.parametrize(
    "now",
    [
        MONDAY_7AM + timedelta(days=5),  # samedi
        MONDAY_7AM + timedelta(minutes=11),  # ordinateur réveillé trop tard
    ],
)
def test_preheat_stays_quiet_outside_its_schedule(world, now):
    world.configure(**PREHEAT)
    world.reading()
    world.tick(now)
    assert world.car.sent == []


@pytest.mark.parametrize("outside", [3.0, None])
def test_preheat_is_skipped_when_warm_or_unknown(world, outside):
    world.configure(**PREHEAT)
    world.reading()
    world.outside["value"] = outside
    world.tick()
    assert world.car.sent == []
    assert "sauté" in world.journal()[0][1]


def test_preheat_only_when_plugged(world):
    world.configure(preheat={"enabled": True, "below_c": None, "only_plugged": True})
    world.reading(is_plugged=False)
    world.tick()
    assert world.car.sent == []


def test_failed_command_is_reported_and_not_repeated(world):
    world.configure(preheat={"enabled": True, "below_c": None})
    world.car.error = CarUnreachable("Aucune réponse.")
    world.tick()
    world.tick(MONDAY_7AM + timedelta(minutes=2))
    assert len(world.car.sent) == 1
    assert world.journal()[0][0] == "error"


def test_unconfirmed_command_is_not_called_a_success(world):
    world.configure(preheat={"enabled": True, "below_c": None})
    world.car.result = CommandState.PENDING
    world.tick()
    assert world.journal() == [
        ("error", "Préchauffage : la voiture n'a pas confirmé (horaire).")
    ]


def test_lost_session_is_reported_once(world):
    world.configure(preheat={"enabled": True, "below_c": None})
    world.car.connected = False
    world.tick()
    world.tick(MONDAY_7AM + timedelta(minutes=1))
    assert world.car.sent == []
    assert len(world.alerts) == 1
    assert "Reconnecte-toi" in world.alerts[0]


# --- Recharge ---------------------------------------------------------
def test_low_battery_starts_charging_once(world):
    world.configure(low_battery={"enabled": True, "threshold": 20})
    status = world.reading(battery_level=15, is_plugged=True, is_charging=False)
    world.after(status)
    world.after(status, MONDAY_7AM + timedelta(hours=1))
    assert [c for c, _ in world.car.sent] == [Command.CHARGE_START]
    world.after(status, MONDAY_7AM + timedelta(hours=7))
    assert len(world.car.sent) == 2


@pytest.mark.parametrize(
    "values",
    [
        {"battery_level": 15, "is_plugged": False, "is_charging": False},
        {"battery_level": 15, "is_plugged": True, "is_charging": True},
        {"battery_level": 20, "is_plugged": True, "is_charging": False},
        {"battery_level": None, "is_plugged": True, "is_charging": False},
        {"battery_level": 15, "is_plugged": True, "is_charging": None},
    ],
)
def test_low_battery_stays_quiet(world, values):
    world.configure(low_battery={"enabled": True, "threshold": 20})
    world.after(world.reading(**values))
    assert world.car.sent == []


def charge(world, minutes, level, charging, plugged=True):
    return world.reading(
        at=MONDAY_7AM + timedelta(minutes=minutes),
        battery_level=level,
        is_charging=charging,
        is_plugged=plugged,
        charge_limit_ac=80,
        charge_limit_dc=80,
    )


@pytest.mark.parametrize(
    ("level", "plugged", "expected"), [(64, True, 1), (80, True, 0), (64, False, 0)]
)
def test_charge_stopped_early(world, level, plugged, expected):
    world.configure(alert_charge_stopped=True)
    world.after(charge(world, 0, 60, True))
    stopped = charge(world, 30, level, False, plugged)
    world.after(stopped)
    world.after(stopped)
    assert len(world.alerts) == expected


# --- Portes -----------------------------------------------------------
UNLOCKED = {"alert_unlocked": {"enabled": True, "minutes": 10}}


def test_doors_are_checked_on_the_car_before_alerting(world):
    world.configure(**UNLOCKED)
    world.reading(doors_locked=False)
    world.car.doors_locked = True  # verrouillée juste après le dernier relevé
    world.tick()
    world.tick(MONDAY_7AM + timedelta(minutes=1))
    assert world.car.wakes == 1
    assert world.alerts == []


def test_doors_left_unlocked(world):
    world.configure(**UNLOCKED)
    world.reading(doors_locked=False)
    world.car.doors_locked = False
    for minute in range(30):
        world.tick(MONDAY_7AM + timedelta(minutes=minute))
    assert len(world.alerts) == 1
    assert world.car.wakes == 1


def test_recent_reading_waits(world):
    world.configure(**UNLOCKED)
    world.reading(at=MONDAY_7AM - timedelta(minutes=5), doors_locked=False)
    world.tick()
    assert world.car.wakes == 0


def test_wakes_are_limited_each_day(world):
    world.configure(**UNLOCKED)
    for hour in range(12):
        now = MONDAY_7AM + timedelta(hours=hour)
        world.car.doors_locked = True
        world.reading(at=now - timedelta(minutes=15), doors_locked=False)
        world.tick(now)
    assert world.car.wakes == automations.MAX_WAKES_PER_DAY
