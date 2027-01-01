from datetime import UTC, datetime, time, timedelta

import pytest

from app.db.models.history import Operation
from app.services.telematics.base import CarUnreachable
from tests.test_automations import TORONTO, world  # noqa: F401

SIX_PM = datetime(2026, 12, 28, 18, 0, tzinfo=TORONTO)
RULE = {"alert_not_charging": {"enabled": True, "minutes": 30}}
NIGHT = (time(23), time(6))
PLUGGED = {
    "is_plugged": True,
    "is_charging": False,
    "battery_level": 54,
    "charge_limit_ac": 80,
    "charge_limit_dc": 90,
}


def after(**delta):
    return SIX_PM + timedelta(**delta)


@pytest.fixture
def evening(world):  # noqa: F811
    """Arrivée à 17 h 50, branchée à 18 h. Rien d'autre tant qu'on ne réveille pas l'auto."""
    world.configure(**RULE)
    world.reading(after(minutes=-10), is_plugged=False, battery_level=54, odometer_km=100.0)
    world.reading(SIX_PM, **PLUGGED, odometer_km=100.0)
    world.car.charge = dict(PLUGGED)
    return world


def minutes(world, start, count):  # noqa: F811
    for minute in range(count):
        world.tick(start + timedelta(minutes=minute))


def schedule(on, start=None, end=None):
    return {
        "charge_schedule_on": on,
        "charge_schedule_start": start,
        "charge_schedule_end": end,
    }


# --- Le cas visé ------------------------------------------------------
def test_one_alert_after_checking_the_car(evening):
    minutes(evening, SIX_PM, 30)
    assert (evening.alerts, evening.car.wakes) == ([], 0)
    minutes(evening, after(minutes=30), 300)
    assert evening.car.wakes == 1
    assert evening.alerts == [
        "La voiture est branchée à 54 %, mais elle ne charge pas. Vérifie la borne, le "
        "disjoncteur et le câble, ou un horaire réglé dans l'auto. Ouvre l'application "
        "pour essayer de démarrer la recharge."
    ]


def test_the_car_was_charging_after_all(evening):
    evening.car.charge["is_charging"] = True
    minutes(evening, SIX_PM, 300)
    assert (evening.alerts, evening.car.wakes) == ([], 1)


def test_a_fresh_reading_needs_no_wake(evening):
    evening.reading(after(minutes=40), **PLUGGED, odometer_km=100.0)
    evening.tick(after(minutes=41))
    assert (len(evening.alerts), evening.car.wakes) == (1, 0)


def test_says_when_the_charge_finally_starts(evening):
    minutes(evening, SIX_PM, 60)
    evening.reading(after(hours=2), **{**PLUGGED, "is_charging": True, "battery_level": 55})
    minutes(evening, after(hours=2), 10)
    assert evening.alerts[1:] == ["La recharge est partie, à 55 %."]
    # Puis plus rien pour ce branchement, même si elle s'arrête.
    evening.reading(after(hours=3), **{**PLUGGED, "battery_level": 60})
    minutes(evening, after(hours=3), 120)
    assert len(evening.alerts) == 2


def test_each_plug_in_has_its_own_alert(evening):
    minutes(evening, SIX_PM, 60)
    next_day = after(days=1)
    evening.reading(after(hours=14), is_plugged=False, battery_level=54)
    evening.reading(next_day, **{**PLUGGED, "battery_level": 40})
    evening.car.charge["battery_level"] = 40
    minutes(evening, next_day, 60)
    assert len(evening.alerts) == 2
    assert "branchée à 40 %" in evening.alerts[1]


def test_an_unseen_drive_is_a_new_plug_in(evening):
    """Partie et rebranchée entre deux relevés : seul l'odomètre le montre."""
    minutes(evening, SIX_PM, 60)
    next_day = after(days=1)
    evening.reading(next_day, **PLUGGED, odometer_km=142.0)
    minutes(evening, next_day, 60)
    assert len(evening.alerts) == 2


# --- Aucune fausse alerte ---------------------------------------------
@pytest.mark.parametrize(
    "values",
    [
        {"battery_level": 79},
        {"battery_level": 80},
        {"battery_level": None},
        {"is_charging": None},
        {"is_charging": True},
        {"is_plugged": False},
        {"is_plugged": None},
    ],
)
def test_nothing_to_say(world, values):  # noqa: F811
    world.configure(**RULE)
    world.reading(SIX_PM, **{**PLUGGED, **values})
    minutes(world, SIX_PM, 90)
    assert (world.alerts, world.car.wakes) == ([], 0)


def test_off_by_default(evening):
    evening.configure()
    minutes(evening, SIX_PM, 90)
    assert (evening.alerts, evening.car.wakes) == ([], 0)


def test_a_charge_stopped_on_purpose(evening, session_factory):
    with session_factory() as db:
        at = after(minutes=5).astimezone(UTC).replace(tzinfo=None)
        db.add(
            Operation(
                vehicle_id=1,
                at=at,
                kind="command",
                name="charge_stop",
                source="manual",
                result="success",
            )
        )
        db.commit()
    minutes(evening, SIX_PM, 90)
    assert (evening.alerts, evening.car.wakes) == ([], 0)


@pytest.mark.parametrize("seen", [{"is_charging": True}, {"battery_level": 51}])
def test_a_charge_that_started_then_stopped(evening, seen):
    """C'est l'affaire de l'alerte « recharge arrêtée avant la limite »."""
    evening.reading(after(minutes=5), **{**PLUGGED, **seen}, odometer_km=100.0)
    evening.reading(after(minutes=10), **PLUGGED, odometer_km=100.0)
    minutes(evening, after(minutes=10), 90)
    assert (evening.alerts, evening.car.wakes) == ([], 0)


def test_waits_for_the_night_set_in_the_car(evening):
    evening.reading(after(minutes=1), **PLUGGED, **schedule(True, *NIGHT))
    evening.car.charge.update(schedule(True, *NIGHT))
    minutes(evening, SIX_PM, 5 * 60 + 30)
    assert (evening.alerts, evening.car.wakes) == ([], 0)
    minutes(evening, after(hours=5, minutes=30), 120)
    # L'horaire est connu : il n'est pas parmi les causes.
    assert evening.alerts == [
        "La voiture est branchée à 54 %, mais elle ne charge pas. La recharge devait "
        "commencer à 23 h. Vérifie la borne, le disjoncteur et le câble. Ouvre "
        "l'application pour essayer de démarrer la recharge."
    ]
    assert evening.car.wakes == 1


def test_the_night_goes_well(evening):
    evening.reading(after(minutes=1), **PLUGGED, **schedule(True, *NIGHT))
    evening.car.charge.update(schedule(True, *NIGHT), is_charging=True)
    minutes(evening, SIX_PM, 13 * 60)
    assert (evening.alerts, evening.car.wakes) == ([], 1)


def test_waits_for_the_window_this_app_just_wrote(evening):
    """Écrit dans la voiture, mais pas encore dans un relevé."""
    evening.configure(**RULE, off_peak={"enabled": True})
    minutes(evening, SIX_PM, 5 * 60)
    assert evening.alerts == []
    minutes(evening, after(hours=5), 60)
    assert len(evening.alerts) == 1


def test_a_schedule_switched_off_does_not_wait(evening):
    evening.reading(after(minutes=1), **PLUGGED, **schedule(False, *NIGHT))
    minutes(evening, SIX_PM, 60)
    assert len(evening.alerts) == 1


def test_a_night_missed_while_the_server_was_off(evening):
    evening.reading(after(minutes=1), **PLUGGED, **schedule(True, *NIGHT))
    evening.car.charge.update(schedule(True, *NIGHT))
    evening.tick(after(hours=13))  # 7 h, la plage est refermée
    assert len(evening.alerts) == 1
    assert "devait commencer à 23 h" in evening.alerts[0]


# --- Quand la voiture ne peut pas répondre ----------------------------
def test_an_unreachable_car_is_not_called_a_certainty(evening):
    evening.car.error = CarUnreachable("Pas de réponse.")
    minutes(evening, SIX_PM, 120)
    assert evening.car.wakes == 1
    [alert] = evening.alerts
    assert alert.startswith("Au dernier relevé, la voiture était branchée à 54 %")


def test_a_low_12v_battery_is_left_alone(evening, session_factory):
    from app.services import vehicle_settings

    evening.configure(**RULE, watch_12v={"enabled": True})
    with session_factory() as db:
        vehicle_settings.update_state(db, 1, low_12v=40)
    minutes(evening, SIX_PM, 60)
    assert evening.car.wakes == 0
    assert "n'a pas pu être réveillée" in evening.alerts[0]


# --- À l'écran --------------------------------------------------------
def test_the_page_shows_the_alert_until_it_charges(evening, client):
    url = "/vehicles/1/charge-alert"
    assert client.get(url).json() is None
    minutes(evening, SIX_PM, 60)
    shown = client.get(url).json()
    assert shown == {
        "level": 54,
        "expected_at": "2026-12-28T23:00:00Z",
        "planned": False,
        "schedule_known": False,
    }
    evening.reading(after(hours=2), **{**PLUGGED, "is_charging": True})
    assert client.get(url).json() is None


def test_unplugging_clears_the_alert(evening, client):
    minutes(evening, SIX_PM, 60)
    evening.reading(after(hours=2), is_plugged=False, battery_level=54)
    assert client.get("/vehicles/1/charge-alert").json() is None
    evening.tick(after(hours=2, minutes=1))
    # Une recharge rapide plus tard n'a rien à voir avec cette alerte.
    evening.reading(after(hours=5), **{**PLUGGED, "is_charging": True})
    evening.tick(after(hours=5, minutes=1))
    assert len(evening.alerts) == 1
