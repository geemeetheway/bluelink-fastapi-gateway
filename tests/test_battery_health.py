from datetime import date, datetime, timedelta

from app.db.models.history import DailyDriving
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.services import battery_health, history

CONFIG = VehicleConfig(battery_kwh=80)


def fill(db, cycles, energy=15, temperature=10, gauge_error=(0, 0, 0)):
    """Chaque cycle : recharge le soir à 80 %, 75 km le lendemain, puis 60 %."""
    first = history.local_today().replace(day=1) - timedelta(days=20)
    odometer = 1000
    for cycle in range(cycles):
        evening = datetime.combine(first + timedelta(days=2 * cycle), datetime.min.time())
        evening += timedelta(hours=23)
        next_day = date(evening.year, evening.month, evening.day) + timedelta(days=1)
        low = 60 + gauge_error[cycle % 3]
        for at, level, charging, km in (
            (evening, 80, False, odometer),
            (evening + timedelta(days=1), low, True, odometer + 75),
        ):
            db.add(
                VehicleStatus(
                    vehicle_id=1,
                    timestamp=at,
                    battery_level=level,
                    is_charging=charging,
                    odometer_km=km,
                )
            )
        db.add(
            DailyDriving(
                vehicle_id=1,
                day=next_day,
                distance_km=75,
                energy_kwh=energy,
                temperature_c=temperature,
            )
        )
        odometer += 75
    db.commit()


def result(client, session_factory, **options):
    client.post("/vehicles", json={"external_id": "a"})
    with session_factory() as db:
        fill(db, **options)
        return battery_health.battery_health(db, 1, CONFIG, 365).months


def test_capacity(client, session_factory):
    [month] = result(client, session_factory, cycles=3)
    assert (month.capacity_kwh, month.percent, month.windows) == (75, 94, 3)


def test_margin_reflects_the_scatter(client, session_factory):
    [month] = result(client, session_factory, cycles=3, gauge_error=(-1, 0, 0))
    assert month.margin_kwh > 1


def test_too_few_periods(client, session_factory):
    assert result(client, session_factory, cycles=2) == []


def test_very_cold_periods_are_ignored(client, session_factory):
    assert result(client, session_factory, cycles=4, temperature=-15) == []


def test_missing_driving_day_is_not_guessed(client, session_factory):
    client.post("/vehicles", json={"external_id": "a"})
    with session_factory() as db:
        fill(db, cycles=3)
        for row in db.query(DailyDriving):
            row.distance_km = 40  # ne correspond plus à l'odomètre
        db.commit()
        assert battery_health.battery_health(db, 1, CONFIG, 365).months == []


def test_demo_car(client):
    client.post("/bluelink/login")
    client.post("/bluelink/code/verify", json={"code": "123456"})
    car = client.post("/bluelink/vehicles/import").json()[0]["id"]
    months = client.get(f"/vehicles/{car}/history/battery").json()["months"]
    assert months
    assert all(90 <= m["percent"] <= 102 for m in months)
