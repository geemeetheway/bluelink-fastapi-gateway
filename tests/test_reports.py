from datetime import date, datetime

import pytest

from app.db.models.history import DailyDriving, Event
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.services import reports
from tests.test_automations import TORONTO, world  # noqa: F401

HOME = (46.8, -71.2)
AWAY = (46.9, -71.4)
CONFIG = VehicleConfig(
    battery_kwh=90,
    price_cents=10,
    home_latitude=HOME[0],
    home_longitude=HOME[1],
    gas_l_per_100_km=8,
    gas_price=1.5,
)
JANUARY_FIRST = datetime(2027, 1, 1, 8, 0, 30, tzinfo=TORONTO)


def charge(db, at, place, start=50, end=80):
    for hour, level, charging in ((at, start, True), (at.replace(minute=30), end, False)):
        db.add(
            VehicleStatus(
                vehicle_id=1,
                timestamp=hour,
                battery_level=level,
                is_charging=charging,
                is_plugged=True,
                latitude=place[0],
                longitude=place[1],
            )
        )


def fill(db):
    for day, km in (
        (date(2026, 11, 30), 200),
        (date(2026, 12, 1), 100),
        (date(2026, 12, 31), 3),
    ):
        db.add(DailyDriving(vehicle_id=1, day=day, distance_km=km, energy_kwh=km / 5))
    charge(db, datetime(2026, 12, 10, 3), HOME)
    charge(db, datetime(2026, 12, 20, 18), AWAY)
    # 1er janvier 3 h UTC : encore le 31 décembre à Québec
    charge(db, datetime(2027, 1, 1, 3), HOME, 60, 70)
    db.commit()


@pytest.fixture
def filled(client, session_factory):
    client.post("/vehicles", json={"external_id": "a"})
    with session_factory() as db:
        fill(db)
        yield db


def test_month_totals(filled):
    december, november = reports.monthly_reports(filled, 1, CONFIG, 13, date(2027, 1, 1))
    assert (december.month, december.complete) == ("2026-12", True)
    assert december.distance_km == 103
    assert december.per_100_km == 20
    assert december.charged_kwh == 70  # 30, 30 et 10 kWh
    assert december.cost == 4
    assert (december.unknown_sessions, december.unknown_energy_kwh) == (1, 30)
    assert december.gas_cost == pytest.approx(103 * 0.08 * 1.5)
    assert december.savings == pytest.approx(12.36 - 4)
    assert (november.distance_km, november.charged_kwh) == (200, 0)


def test_current_month_is_not_complete(filled):
    assert (
        reports.monthly_reports(filled, 1, CONFIG, 1, date(2026, 12, 31))[0].complete is False
    )


def test_no_savings_without_a_comparison(filled):
    [report, _] = reports.monthly_reports(filled, 1, VehicleConfig(), 13, date(2027, 1, 1))
    assert (report.gas_cost, report.savings) == (None, None)
    assert "essence" not in reports.summary(report)


def test_same_totals_as_the_history_screen(client):
    client.post("/bluelink/login")
    client.post("/bluelink/code/verify", json={"code": "123456"})
    car = client.post("/bluelink/vehicles/import").json()[0]["id"]
    months = client.get(f"/vehicles/{car}/history/charges?days=90").json()["months"]
    by_month = {r["month"]: r for r in client.get(f"/vehicles/{car}/reports").json()}
    assert months
    for month in months:
        report = by_month[month["month"]]
        assert report["charged_kwh"] == month["energy_kwh"]
        assert report["cost"] == month["cost"]


def test_sent_once_on_the_first(world, session_factory):  # noqa: F811
    with session_factory() as db:
        fill(db)
    world.configure(**CONFIG.model_dump(exclude={"monthly_report"}), monthly_report=True)
    world.car.connected = False  # le rapport ne demande rien à Hyundai
    world.tick(JANUARY_FIRST.replace(hour=7))
    assert world.alerts == []
    world.tick(JANUARY_FIRST)
    world.tick(JANUARY_FIRST.replace(day=2))
    assert world.alerts == [
        "Décembre : 103 km, 70 kWh rechargés, 4,00 $. "
        "Économie d'environ 8 $ sur l'essence. 1 recharge publique à coût inconnu."
    ]
    with session_factory() as db:
        assert db.query(Event).count() == 1


@pytest.mark.parametrize(
    ("enabled", "day", "sent"), [(True, 7, 1), (True, 8, 0), (False, 1, 0)]
)
def test_late_start_and_switched_off(world, session_factory, enabled, day, sent):  # noqa: F811
    with session_factory() as db:
        fill(db)
    world.configure(monthly_report=enabled)
    world.tick(JANUARY_FIRST.replace(day=day))
    assert len(world.alerts) == sent


def test_first_of_month():
    assert reports.first_of_month(date(2027, 1, 31), 1) == date(2026, 12, 1)
    assert reports.first_of_month(date(2026, 12, 5)) == date(2026, 12, 1)
