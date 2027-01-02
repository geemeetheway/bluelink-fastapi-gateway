from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.services import demo_history, history
from app.services.telematics.base import DailyStats

HOME = {"home_latitude": 46.8, "home_longitude": -71.2}


def reading(minutes, level, charging=False, plugged=False, at=(46.8, -71.2)):
    return VehicleStatus(
        timestamp=datetime(2026, 12, 1) + timedelta(minutes=minutes),
        battery_level=level,
        is_charging=charging,
        is_plugged=plugged,
        latitude=at[0],
        longitude=at[1],
    )


def test_session_energy_and_cost():
    readings = [
        reading(0, 55),
        reading(30, 50, charging=True, plugged=True),
        reading(60, 60, charging=True, plugged=True),
        reading(90, 80, plugged=True),
        reading(120, 80, plugged=True),
        reading(600, 70),
    ]
    config = VehicleConfig(battery_kwh=77.4, price_cents=10, **HOME)
    [session] = history.find_sessions(readings, config)
    assert (session.from_level, session.to_level) == (50, 80)
    assert session.energy_kwh == 25.8  # 30 % de 77,4 kWh, plus 10 % de pertes
    assert session.cost == 2.58
    assert session.at_home is True


def test_public_station_has_no_cost():
    away = (46.9, -71.2)
    readings = [reading(0, 20, True, True, away), reading(30, 70, False, True, away)]
    [session] = history.find_sessions(readings, VehicleConfig(**HOME))
    assert session.at_home is False
    assert session.cost is None


def test_two_separate_sessions():
    levels = [
        (0, 50, True),
        (30, 60, False),
        (60, 55, False),
        (90, 55, True),
        (120, 70, False),
    ]
    readings = [reading(m, level, c, True) for m, level, c in levels]
    sessions = history.find_sessions(readings, VehicleConfig())
    assert [(s.from_level, s.to_level) for s in sessions] == [(50, 60), (55, 70)]


def test_gauge_drift_is_not_a_charge():
    readings = [reading(0, 60), reading(30, 61), reading(60, 60)]
    assert history.find_sessions(readings, VehicleConfig()) == []


def test_missing_level_is_skipped():
    readings = [reading(0, 40, True, True), reading(30, None), reading(60, 50, False, True)]
    [session] = history.find_sessions(readings, VehicleConfig())
    assert (session.from_level, session.to_level) == (40, 50)


def test_distance():
    assert history.distance_km(46.8, -71.2, 46.8, -71.2) == 0
    assert history.distance_km(46.8139, -71.2080, 45.5019, -73.5674) == pytest.approx(
        233, 0.02
    )


def test_consumption_by_temperature(client, session_factory, monkeypatch):
    vehicle = client.post("/vehicles", json={"external_id": "a"}).json()["id"]
    today = datetime.now(UTC).date()
    cold, warm = today - timedelta(days=3), today - timedelta(days=2)
    means = {cold: -15.0, warm: 15.0}
    monkeypatch.setattr(history.weather, "daily_means", lambda *_: means)
    with session_factory() as db:
        stats = (
            DailyStats(cold, 50, 14),
            DailyStats(warm, 100, 16),
            DailyStats(today - timedelta(days=1), 2, 1),  # trop court
        )
        history.save_daily(db, vehicle, stats)
        history.save_daily(db, vehicle, stats)  # une deuxième lecture ne double rien
        history.fill_temperatures(db, vehicle, 46.8, -71.2, today)
    data = client.get(f"/vehicles/{vehicle}/history/consumption").json()
    assert data["distance_km"] == 152  # comme l'odomètre, courtes journées comprises
    assert data["per_100_km"] == 20.4
    assert len(data["days"]) == 2  # mais pas dans le graphique
    assert [(b["label"], b["per_100_km"]) for b in data["bands"]] == [
        ("Sous −10 °C", 28),
        ("10 à 20 °C", 16),
    ]


def test_weather_never_receives_the_exact_position(monkeypatch):
    sent = {}

    class Answer:
        def raise_for_status(self): ...
        def json(self):
            return {"current": {"temperature_2m": -12.4}}

    def get(url, params, timeout):
        sent.update(params)
        return Answer()

    monkeypatch.setattr(history.weather.requests, "get", get)
    assert history.weather.current_temperature(46.81391, -71.20802) == -12.4
    assert (sent["latitude"], sent["longitude"]) == (46.8, -71.2)


def test_weather_failure_is_unknown_not_zero(monkeypatch):
    def fail(*_, **__):
        raise history.weather.requests.ConnectionError

    monkeypatch.setattr(history.weather.requests, "get", fail)
    assert history.weather.current_temperature(46.8, -71.2) is None
    assert history.weather.daily_means(46.8, -71.2, 5) == {}


def test_demo_car_has_a_history(client):
    client.post("/bluelink/login")
    client.post("/bluelink/code/verify", json={"code": "123456"})
    car = client.post("/bluelink/vehicles/import").json()[0]["id"]
    charges = client.get(f"/vehicles/{car}/history/charges").json()
    assert charges["sessions"]
    assert sum(m["sessions"] for m in charges["months"]) >= len(charges["sessions"])
    count = len(client.get(f"/vehicles/{car}/history/consumption").json()["days"])
    client.post("/bluelink/vehicles/import")
    assert len(client.get(f"/vehicles/{car}/history/consumption").json()["days"]) == count


# --- Réglages ---------------------------------------------------------
def test_settings_start_inactive_and_are_saved(client):
    url = f"/vehicles/{client.post('/vehicles', json={'external_id': 'a'}).json()['id']}"
    config = client.get(f"{url}/settings").json()
    assert not config["preheat"]["enabled"]
    assert not config["low_battery"]["enabled"]
    assert not config["alert_unlocked"]["enabled"]
    assert not config["alert_charge_stopped"]
    assert not config["weather_enabled"]
    config["low_battery"] = {"enabled": True, "threshold": 30}
    assert client.put(f"{url}/settings", json=config).status_code == 200
    assert client.get(f"{url}/settings").json()["low_battery"]["threshold"] == 30
    assert client.post(f"{url}/settings/home").status_code == 409


def test_cold_condition_needs_weather(client):
    url = f"/vehicles/{client.post('/vehicles', json={'external_id': 'a'}).json()['id']}"
    config = client.get(f"{url}/settings").json()
    config["preheat"]["enabled"] = True
    assert client.put(f"{url}/settings", json=config).status_code == 422
    config["preheat"]["below_c"] = None
    assert client.put(f"{url}/settings", json=config).status_code == 200


@pytest.mark.parametrize(
    ("endpoint", "expected"),
    [
        ("https://fcm.googleapis.com/fcm/send/abc", 204),
        ("http://fcm.googleapis.com/fcm/send/abc", 422),
        ("https://192.168.1.1/admin", 422),
        ("https://fcm.googleapis.com.exemple.org/x", 422),
    ],
)
def test_only_known_push_services(client, endpoint, expected):
    body = {"endpoint": endpoint, "keys": {"p256dh": "a", "auth": "b"}}
    assert client.post("/push/subscriptions", json=body).status_code == expected


@pytest.mark.parametrize("hour", range(0, 24, 2))
def test_the_made_up_history_never_comes_from_the_future(session_factory, monkeypatch, hour):
    now = datetime(2027, 1, 2, hour, 20, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(demo_history, "datetime", Clock)
    with session_factory() as db:
        vehicle = Vehicle(external_id="demo")
        db.add(vehicle)
        db.commit()
        demo_history.seed(db, vehicle)
        last = db.scalar(select(func.max(VehicleStatus.timestamp)))
    assert last.replace(tzinfo=UTC) < now
