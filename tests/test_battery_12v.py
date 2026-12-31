from datetime import datetime, timedelta

import pytest

from app.services import battery_12v
from app.services.telematics.base import CarUnreachable, Command
from tests.test_automations import MONDAY_7AM, PREHEAT, TORONTO, world  # noqa: F401

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=TORONTO)
WATCH = {"watch_12v": {"enabled": True, "threshold": 50}}


def days_ago(days, hours=0):
    return NOW - timedelta(days=days, hours=hours)


def usual_weeks(world, levels=(84, 86, 88)):  # noqa: F811
    """Trois semaines ordinaires, terminées il y a huit jours."""
    for day in range(8, 29):
        world.reading(days_ago(day), battery_12v_level=levels[day % len(levels)])


def analyse(session_factory, threshold=50, days=90):
    with session_factory() as db:
        return battery_12v.analyse(db, 1, threshold, NOW, days)


def read(world, level, at=NOW, **values):  # noqa: F811
    world.after(world.reading(at, battery_12v_level=level, **values), at)


# --- Ce qui est normal ------------------------------------------------
def test_learns_what_is_usual(world, session_factory):  # noqa: F811
    assert analyse(session_factory).state == "unknown"
    world.reading(NOW, battery_12v_level=85)
    found = analyse(session_factory)
    assert (found.state, found.usual, found.reference_days) == ("ok", None, 0)
    usual_weeks(world)
    found = analyse(session_factory)
    assert (found.usual, found.reference_days) == (86, 21)
    assert [d.lowest for d in found.days][-1] == 85
    assert (len(found.days), found.days[-3].lowest) == (90, None)


def test_only_the_lowest_level_of_a_day_counts(world, session_factory):  # noqa: F811
    for hours, level in ((1, 90), (3, 71), (5, 88)):
        world.reading(days_ago(0, hours), battery_12v_level=level)
    assert analyse(session_factory).days[-1].lowest == 71


def test_zero_is_not_a_level(world, session_factory):  # noqa: F811
    world.reading(days_ago(1), battery_12v_level=0)
    assert analyse(session_factory).state == "unknown"


def test_falling_takes_three_days(world, session_factory):  # noqa: F811
    usual_weeks(world)
    world.reading(days_ago(2), battery_12v_level=70)
    world.reading(days_ago(1), battery_12v_level=69)
    assert analyse(session_factory).state == "ok"
    world.reading(days_ago(0), battery_12v_level=68)
    assert analyse(session_factory).state == "falling"


def test_a_level_already_back_is_not_falling(world):  # noqa: F811
    usual_weeks(world)
    world.configure(**WATCH)
    for day in (2, 1, 0):
        world.reading(days_ago(day, 3), battery_12v_level=60)
    read(world, 91)
    assert world.alerts == []


def test_a_car_that_varies_a_lot_gets_more_room(world, session_factory):  # noqa: F811
    usual_weeks(world, levels=(70, 80, 90))
    for day in (2, 1, 0):
        world.reading(days_ago(day), battery_12v_level=62)
    assert analyse(session_factory).state == "ok"


# --- Alertes ----------------------------------------------------------
def test_off_by_default(world):  # noqa: F811
    world.configure()
    read(world, 30, days_ago(0, 2))
    read(world, 30)
    assert (world.alerts, world.car.wakes) == ([], 0)


def test_two_low_readings_raise_one_alert(world):  # noqa: F811
    usual_weeks(world)
    world.configure(**WATCH)
    read(world, 46, days_ago(0, 2))
    assert world.alerts == []
    read(world, 45)
    assert world.alerts == [
        "La batterie 12 V est basse : 45 %, contre 86 % d'habitude. Roule ou branche "
        "l'auto. Réveils et préchauffage automatiques en pause."
    ]
    for day in (1, 2, 3):
        read(world, 44, NOW + timedelta(days=day))
    assert len(world.alerts) == 1
    read(world, 34, NOW + timedelta(days=4))  # nettement pire
    assert len(world.alerts) == 2


def test_two_close_readings_are_the_same_moment(world):  # noqa: F811
    world.configure(**WATCH)
    read(world, 45, NOW - timedelta(minutes=5))
    read(world, 45)
    assert world.alerts == []


def test_a_single_low_reading_is_checked_once(world):  # noqa: F811
    world.configure(**WATCH)
    status = world.reading(NOW, battery_12v_level=40)
    world.after(status, NOW + timedelta(minutes=10))
    assert world.car.wakes == 0  # trop tôt

    later = NOW + timedelta(minutes=40)
    world.car.now, world.car.level_12v = later, 82  # une fausse alerte
    world.after(status, later)
    assert (world.car.wakes, world.alerts) == (1, [])


def test_the_check_confirms(world):  # noqa: F811
    world.configure(**WATCH)
    status = world.reading(NOW, battery_12v_level=40)
    later = NOW + timedelta(minutes=40)
    world.car.now, world.car.level_12v = later, 41
    world.after(status, later)
    assert len(world.alerts) == 1
    assert "41 %. Roule" in world.alerts[0]


def test_low_then_silent(world):  # noqa: F811
    world.configure(**WATCH)
    status = world.reading(NOW, battery_12v_level=40)
    world.car.error = CarUnreachable("La voiture ne répond pas.")
    for hours in (1, 2, 3):
        world.after(status, NOW + timedelta(hours=hours))
    assert (world.car.wakes, len(world.alerts)) == (1, 1)
    assert "ne répond plus" in world.alerts[0]
    assert "peut-être seulement le réseau" in world.alerts[0]


def test_a_slow_fall_becomes_critical(world):  # noqa: F811
    usual_weeks(world)
    world.configure(**WATCH)
    for day in (2, 1, 0):
        read(world, 54, days_ago(day))
    assert world.alerts == [
        "La batterie 12 V baisse : 54 %, contre 86 % d'habitude. À surveiller."
    ]
    read(world, 49, NOW + timedelta(hours=3))
    read(world, 48, NOW + timedelta(hours=6))
    assert len(world.alerts) == 2
    assert "est basse" in world.alerts[1]


# --- Pause ------------------------------------------------------------
@pytest.fixture
def paused(world):  # noqa: F811
    def configure(**config):
        world.configure(**WATCH, **config)
        for hours in (3, 1):
            at = MONDAY_7AM - timedelta(hours=hours)
            read(world, 45, at, is_plugged=False, battery_level=60, doors_locked=True)
        assert len(world.alerts) == 1
        world.alerts.clear()
        return world

    return configure


def test_preheat_waits_and_says_so_once(paused):
    world = paused(**PREHEAT)  # noqa: F811
    world.tick()
    world.tick(MONDAY_7AM + timedelta(days=1))
    assert (world.car.sent, world.alerts) == ([], [])
    assert world.journal()[1:] == [("action", "Préchauffage en pause : batterie 12 V à 45 %.")]


def test_everything_resumes_when_the_level_is_back(paused):
    world = paused(**PREHEAT)  # noqa: F811
    world.tick()
    evening = MONDAY_7AM + timedelta(hours=10)
    read(world, 52, evening)  # encore trop près du seuil
    assert world.alerts == []
    read(world, 78, evening + timedelta(hours=1))
    assert world.alerts == ["Batterie 12 V revenue à 78 %. Les automatisations reprennent."]
    world.tick(MONDAY_7AM + timedelta(days=1))
    assert [command for command, _ in world.car.sent] == [Command.CLIMATE_START]


def test_a_new_fall_is_announced_after_two_good_days(paused):
    world = paused()  # noqa: F811
    for day in (1, 2):
        read(world, 80, NOW + timedelta(days=day))
    world.alerts.clear()
    for hours in (0, 2):
        read(world, 45, NOW + timedelta(days=3, hours=hours))
    assert len(world.alerts) == 1


def test_low_every_morning_is_one_problem(world):  # noqa: F811
    world.configure(**WATCH, **PREHEAT)
    for day in range(4):
        morning = MONDAY_7AM + timedelta(days=day, hours=-3)
        read(world, 45, morning)
        read(world, 44, morning + timedelta(hours=2))
        read(world, 90, morning + timedelta(hours=14))
    assert [message.split(".")[0] for message in world.alerts] == [
        "La batterie 12 V est basse : 44 %",
        "Batterie 12 V revenue à 90 %",
    ]
    # Le journal garde tout, et la pause s'applique chaque matin.
    assert sum("reprennent" in message for _, message in world.journal()) == 4


def test_charging_is_never_paused(paused):
    world = paused(low_battery={"enabled": True, "threshold": 30})  # noqa: F811
    read(world, 44, NOW, is_plugged=True, is_charging=False, battery_level=20)
    assert [command for command, _ in world.car.sent] == [Command.CHARGE_START]


def test_night_window_is_written_once_the_level_is_back(paused):
    world = paused()  # noqa: F811
    world.configure(**WATCH, off_peak={"enabled": True})
    world.tick(NOW)
    world.tick(NOW + timedelta(minutes=1))
    assert world.car.sent == []
    assert "Changement de l'horaire de recharge en pause" in world.journal()[-1][1]
    read(world, 80, NOW + timedelta(hours=1), is_plugged=False, battery_level=60)
    assert [command for command, _ in world.car.sent] == [Command.CHARGE_SCHEDULE]


def test_unlocked_doors_are_reported_without_a_wake(paused):
    world = paused(alert_unlocked={"enabled": True, "minutes": 10})  # noqa: F811
    read(world, 44, NOW, doors_locked=False)
    for minutes in (15, 16):
        world.tick(NOW + timedelta(minutes=minutes))
    assert world.car.wakes == 0
    assert len(world.alerts) == 1
    assert "déverrouillées au dernier relevé" in world.alerts[0]


def test_switching_it_off_ends_the_pause(paused):
    world = paused()  # noqa: F811
    world.configure(**PREHEAT)
    world.tick()
    assert [command for command, _ in world.car.sent] == [Command.CLIMATE_START]


# --- API --------------------------------------------------------------
def test_route(client):
    client.post("/bluelink/login")
    client.post("/bluelink/code/verify", json={"code": "123456"})
    car = client.post("/bluelink/vehicles/import").json()[0]["id"]
    data = client.get(f"/vehicles/{car}/history/battery-12v?days=30").json()
    assert (data["state"], data["paused"], len(data["days"])) == ("ok", False, 30)
    assert 80 <= data["usual"] <= 92
    assert client.get(f"/vehicles/{car}/history/battery-12v?days=3").status_code == 422
