from datetime import timedelta

import pytest

from app.db.models.history import DailyDriving
from app.db.models.vehicle_status import VehicleStatus
from app.services import history, trip_estimate


@pytest.fixture
def car(client, session_factory, monkeypatch):
    """Batterie de 80 kWh à 60 %, avec des journées froides et douces."""
    vehicle = client.post("/vehicles", json={"external_id": "a"}).json()["id"]
    outside = {"value": None}
    monkeypatch.setattr(
        trip_estimate.weather, "current_temperature", lambda *_: outside["value"]
    )

    def setup(level=60, days=((-15, 32), (-14, 32), (-13, 32), (15, 16), (16, 16), (17, 16))):
        config = client.get(f"/vehicles/{vehicle}/settings").json()
        config |= {"battery_kwh": 80, "weather_enabled": True, "reserve_percent": 10}
        client.put(f"/vehicles/{vehicle}/settings", json=config)
        with session_factory() as db:
            now = history.datetime(2026, 12, 31, 12)
            db.add(
                VehicleStatus(
                    vehicle_id=vehicle,
                    timestamp=now,
                    battery_level=level,
                    latitude=46.8,
                    longitude=-71.2,
                )
            )
            for index, (temperature, energy) in enumerate(days, start=1):
                db.add(
                    DailyDriving(
                        vehicle_id=vehicle,
                        day=history.local_today() - timedelta(days=index),
                        distance_km=100,
                        energy_kwh=energy,
                        temperature_c=temperature,
                    )
                )
            db.commit()

    def ask(distance):
        url = f"/vehicles/{vehicle}/trip-estimate"
        return client.get(url, params={"distance_km": distance}).json()

    setup.ask, setup.outside = ask, outside
    return setup


def test_cold_changes_the_answer(car):
    car()
    car.outside["value"] = 15.0
    warm = car.ask(150)
    car.outside["value"] = -14.0
    cold = car.ask(150)
    assert (warm["per_100_km"], warm["arrival_level"], warm["verdict"]) == (16, 30, "enough")
    assert (cold["per_100_km"], cold["arrival_level"], cold["verdict"]) == (32, 0, "short")


def test_tight_trip(car):
    car()
    car.outside["value"] = 15.0
    assert car.ask(210)["verdict"] == "tight"  # arrive à 18 %, réserve de 10 %


def test_unknown_weather_uses_the_average(car):
    car()
    answer = car.ask(100)
    assert (answer["basis"], answer["per_100_km"]) == ("average", 24)


@pytest.mark.parametrize("setup", [{"days": ((15, 16),)}, {"level": None}])
def test_not_enough_data_gives_no_verdict(car, setup):
    car(**setup)
    assert car.ask(100)["verdict"] is None
