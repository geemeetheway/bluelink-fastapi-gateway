import random
from datetime import datetime, time, timedelta

import pytest

from app.schemas.history import OffPeak
from app.services import charge_plan
from app.services.telematics.base import CarUnreachable, Command, InvalidRequest
from tests.test_automations import MONDAY_7AM, TORONTO, world  # noqa: F401

NIGHT = OffPeak(enabled=True)
EVENING = datetime(2026, 12, 28, 18, 0, tzinfo=TORONTO)


def plan(level, now=EVENING, rule=NIGHT, limit=80):
    return charge_plan.make_plan(rule, now, level, limit, 77.4)


def hours(p):
    return p.start.time(), p.end.time()


# --- Calcul -----------------------------------------------------------
def test_the_night_is_enough():
    p = plan(50)
    assert (hours(p), p.extended, p.ready) == ((time(23), time(6)), False, True)


def test_starts_earlier_when_the_night_is_too_short():
    p = plan(10)  # 54 kWh à 7,2 kW, avec les marges : 9,6 h
    assert (hours(p), p.extended, p.ready) == ((time(20, 15), time(6)), True, True)


def test_ends_later_when_plugged_in_late():
    p = plan(50, EVENING.replace(hour=23, minute=59) + timedelta(hours=2))
    assert (hours(p), p.extended, p.ready) == ((time(23), time(6, 15)), True, True)


def test_plugged_in_after_the_night():
    p = plan(75, EVENING.replace(hour=6, minute=10))
    assert (hours(p), p.extended, p.ready) == ((time(23), time(7)), True, True)


def test_not_enough_time():
    p = plan(10, EVENING.replace(hour=5))
    assert (hours(p), p.ready) == ((time(23), time(7)), False)


def test_departure_during_the_night():
    rule = OffPeak(enabled=True, departure=time(4))
    assert plan(50, rule=rule).extended is False
    assert hours(plan(20, rule=rule)) == (time(19, 45), time(6))


def test_every_situation():
    """La plage contient toujours la nuit, et suffit chaque fois que c'est possible."""
    rng = random.Random(1)
    for _ in range(3000):
        now = EVENING.replace(
            hour=rng.randrange(24), minute=rng.randrange(60), second=rng.randrange(60)
        )
        rule = OffPeak(
            enabled=True,
            start=time(rng.randrange(24), rng.choice((0, 30))),
            end=time(rng.randrange(24), rng.choice((15, 45))),
            departure=time(rng.randrange(24), rng.randrange(60)),
            charger_kw=rng.choice((3.6, 7.2, 11)),
        )
        level = rng.randrange(5, 79)
        p = plan(level, now, rule)
        written = (p.start.time(), p.end.time())
        case = (now, rule, level, p)

        assert p.end - p.start < timedelta(hours=24), case
        opened = charge_plan.last_time(rule.start, now)
        closed = charge_plan.next_time(rule.end, opened)
        # Au-delà de 23 h par jour, la plage est presque continue.
        almost_all_day = p.end - p.start >= charge_plan.MAX_WINDOW - timedelta(minutes=15)
        wide = charge_plan.next_time(written[1], charge_plan.last_time(written[0], opened))
        assert almost_all_day or wide >= closed, case

        # Minutes de recharge disponibles avant le départ, avec cette plage
        departure = charge_plan.next_time(rule.departure, now)
        needed = (80 - level) / 100 * 77.4 / (rule.charger_kw * 0.9) * 1.15
        minutes = int((departure - now).total_seconds() // 60)
        available = sum(
            charge_plan.contains(*written, now + timedelta(minutes=m)) for m in range(minutes)
        )
        if p.ready and needed < 22:
            assert available / 60 >= needed - 0.1, case


# --- Dans la voiture --------------------------------------------------
def schedules(world):  # noqa: F811
    return [
        (o["enabled"], o["start"], o["end"])
        for command, o in world.car.sent
        if command is Command.CHARGE_SCHEDULE
    ]


def enable(world, **values):  # noqa: F811
    world.configure(off_peak={"enabled": True, **values})
    world.tick(EVENING)
    world.tick(EVENING + timedelta(minutes=1))


BASE = (True, time(23), time(6))


def test_written_once_then_left_alone(world):  # noqa: F811
    world.reading(is_plugged=False, battery_level=60)
    enable(world)
    assert schedules(world) == [BASE]
    for minutes in (30, 60, 240):
        at = EVENING + timedelta(minutes=minutes)
        world.after(
            world.reading(at, is_plugged=True, battery_level=60, charge_limit_ac=80), at
        )
    assert schedules(world) == [BASE]
    assert world.alerts == []  # dans le journal, sans déranger


def test_settings_must_be_stable_before_writing(world):  # noqa: F811
    world.reading(is_plugged=False, battery_level=60)
    for minute, hour in enumerate((20, 21, 22)):
        world.configure(off_peak={"enabled": True, "start": f"{hour}:00"})
        world.tick(EVENING + timedelta(minutes=minute))
    world.tick(EVENING + timedelta(minutes=3))
    assert schedules(world) == [(True, time(22), time(6))]


def test_extended_then_restored(world):  # noqa: F811
    world.reading(is_plugged=False, battery_level=60)
    enable(world)
    at = EVENING + timedelta(minutes=30)
    low = {"is_plugged": True, "battery_level": 10, "charge_limit_ac": 80}
    world.after(world.reading(at, is_charging=False, **low), at)
    assert schedules(world)[1:] == [(True, time(20, 15), time(6))]

    at = EVENING.replace(hour=21)
    world.after(world.reading(at, is_charging=True, **{**low, "battery_level": 16}), at)
    assert len(schedules(world)) == 2  # recharge en cours, à temps

    at = MONDAY_7AM + timedelta(days=1)
    world.after(world.reading(at, is_plugged=False, battery_level=80, charge_limit_ac=80), at)
    assert schedules(world)[2:] == [BASE]


def test_warns_once_when_it_cannot_be_ready(world):  # noqa: F811
    world.reading(is_plugged=False, battery_level=60)
    enable(world)
    for hour in (3, 4):
        at = EVENING.replace(day=29, hour=hour)
        reading = world.reading(at, is_plugged=True, battery_level=8, charge_limit_ac=90)
        world.after(reading, at)
    assert world.alerts == [
        "La batterie n'atteindra pas 90 % avant 7 h, même en chargeant dès maintenant."
    ]


def test_removed_when_switched_off(world):  # noqa: F811
    world.reading(is_plugged=False, battery_level=60)
    enable(world)
    world.configure()
    world.tick(EVENING + timedelta(minutes=5))
    world.tick(EVENING + timedelta(minutes=6))
    world.tick(EVENING + timedelta(minutes=7))
    assert schedules(world) == [BASE, (False, time(23), time(6))]


@pytest.mark.parametrize(
    ("error", "after_two_hours"), [(CarUnreachable("absente"), 2), (InvalidRequest("NIP"), 1)]
)
def test_failure_is_retried_but_never_a_refused_pin(world, error, after_two_hours):  # noqa: F811
    world.reading(is_plugged=False, battery_level=60)
    world.car.error = error
    enable(world)
    for minutes in (10, 130):
        at = EVENING + timedelta(minutes=minutes)
        world.after(world.reading(at, is_plugged=False, battery_level=60), at)
    assert len(schedules(world)) == after_two_hours
    assert len(world.alerts) == after_two_hours


def test_daily_limit(world):  # noqa: F811
    world.reading(is_plugged=False, battery_level=60)
    for change in range(14):
        world.configure(off_peak={"enabled": True, "end": f"05:{change:02}"})
        world.tick(EVENING + timedelta(minutes=2 * change))
        world.tick(EVENING + timedelta(minutes=2 * change + 1))
    assert len(schedules(world)) == 10
    assert len(world.alerts) == 1


def test_waiting_for_the_night_is_not_an_interrupted_charge(world):  # noqa: F811
    world.configure(off_peak={"enabled": True}, alert_charge_stopped=True)
    world.reading(is_plugged=False, battery_level=60)
    enable_at = EVENING
    world.tick(enable_at)
    world.tick(enable_at + timedelta(minutes=1))
    values = {"is_plugged": True, "battery_level": 60, "charge_limit_ac": 80}
    for minutes, charging in ((10, True), (40, False)):
        at = EVENING + timedelta(minutes=minutes)
        world.after(world.reading(at, is_charging=charging, **values), at)
    assert world.alerts == []


def test_off_by_default(world):  # noqa: F811
    world.configure()
    world.after(world.reading(is_plugged=True, battery_level=30), EVENING)
    world.tick(EVENING)
    assert world.car.sent == []
