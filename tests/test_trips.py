from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from app.db.models.history import Trip
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.services import history, trips, vehicle_settings, vehicles
from app.services.telematics.demo import DemoProvider

HOME = (46.80, -71.20)
WORK = (46.90, -71.40)
START = datetime.now(UTC).replace(microsecond=0) - timedelta(days=2)


class Car(DemoProvider):
    """Voiture dont on choisit chaque relevé."""

    def __init__(self):
        super().__init__()
        self._connected = True

    def set(self, hours, odometer, place, level=80, charging=False):
        self._car = replace(
            self._car,
            timestamp=START + timedelta(hours=hours),
            odometer_km=odometer,
            battery_level=level,
            is_charging=charging,
            latitude=place[0],
            longitude=place[1],
        )


@pytest.fixture
def setup(client, session_factory):
    car_id = client.post("/vehicles", json={"external_id": "a"}).json()["id"]
    provider = Car()
    with session_factory() as db:
        vehicle = db.get(Vehicle, car_id)
        config = VehicleConfig(battery_kwh=80, home_latitude=HOME[0], home_longitude=HOME[1])
        vehicle_settings.save_config(db, car_id, config)

        def read(*args, **kwargs):
            provider.set(*args, **kwargs)
            return vehicles.refresh_status(db, vehicle, provider)

        yield client, db, car_id, read


def two_trips(read):
    read(0, 1000, HOME, level=80)
    read(1, 1030, WORK, level=74)
    read(9, 1060, HOME, level=68)


def listed(client, car_id):
    return client.get(f"/vehicles/{car_id}/trips").json()


def test_trips_match_the_odometer(setup):
    client, _, car_id, read = setup
    two_trips(read)
    read(9, 1060, HOME, level=68)  # même relevé, lu une deuxième fois
    back, out = listed(client, car_id)
    assert back["distance_km"] + out["distance_km"] == 60
    assert (out["arrival"], out["at_home"], out["energy_kwh"]) == (list(WORK), False, 4.8)
    assert (back["origin"], back["at_home"]) == (list(WORK), True)


def test_an_older_reading_is_not_counted_twice(setup):
    client, _, car_id, read = setup
    read(0, 1000, HOME)
    read(2, 1050, WORK)
    read(1, 1020, WORK)
    assert [t["distance_km"] for t in listed(client, car_id)] == [50]


def test_energy_is_unknown_after_a_charge(setup):
    client, _, car_id, read = setup
    read(0, 1000, HOME, level=40)
    read(9, 1030, WORK, level=74)
    assert listed(client, car_id)[0]["energy_kwh"] is None


def test_deleted_trip_does_not_come_back(setup):
    client, db, car_id, read = setup
    read(0, 1000, HOME)
    read(1, 1030, WORK)
    [trip] = listed(client, car_id)
    assert client.delete(f"/vehicles/{car_id}/trips/{trip['id']}").status_code == 204
    status = read(1, 1030, WORK)  # Hyundai renvoie encore la même position
    assert listed(client, car_id) == []
    assert (status.latitude, status.raw_payload, status.at_home) == (None, None, False)

    read(9, 1060, HOME)
    [following] = listed(client, car_id)
    assert following["origin"] is None
    assert following["arrival"] == list(HOME)


def test_deleting_a_trip_hides_where_the_next_one_started(setup):
    client, _, car_id, read = setup
    two_trips(read)
    _, out = listed(client, car_id)
    client.delete(f"/vehicles/{car_id}/trips/{out['id']}")
    [back] = listed(client, car_id)
    assert back["origin"] is None
    assert back["arrival"] == list(HOME)


def test_delete_everything(setup):
    client, db, car_id, read = setup
    two_trips(read)
    assert client.delete(f"/vehicles/{car_id}/trips").status_code == 204
    assert listed(client, car_id) == []
    db.expire_all()
    rows = db.query(VehicleStatus).all()
    assert {(r.latitude, r.longitude, r.raw_payload) for r in rows} == {(None, None, None)}
    assert [r.odometer_km for r in rows] == [1000, 1030, 1060]


def test_public_charge_stays_public_once_erased(setup):
    client, _, car_id, read = setup
    read(0, 1000, HOME, level=60)
    read(1, 1030, WORK, level=50, charging=True)
    read(2, 1030, WORK, level=80)
    client.delete(f"/vehicles/{car_id}/trips")
    [session] = client.get(f"/vehicles/{car_id}/history/charges").json()["sessions"]
    assert (session["at_home"], session["cost"]) == (False, None)


def test_retention_keeps_distances(setup):
    client, db, car_id, read = setup
    two_trips(read)
    config = vehicle_settings.get_config(db, car_id)
    trips.forget_old_positions(db, car_id, config, date.max)  # sans limite : rien
    assert listed(client, car_id)[0]["arrival"]
    config.position_days = 30
    trips.forget_old_positions(db, car_id, config, history.local_today())
    assert listed(client, car_id)[0]["arrival"]
    trips.forget_old_positions(db, car_id, config, history.local_today() + timedelta(days=40))
    db.expire_all()
    assert [(t.distance_km, t.to_latitude, t.from_latitude) for t in db.query(Trip)] == [
        (30, None, None),
        (30, None, None),
    ]


def test_home_replaces_an_erased_position():
    config = VehicleConfig(home_latitude=HOME[0], home_longitude=HOME[1])
    assert history.last_place(VehicleStatus(), config) == HOME
    assert history.last_place(None, VehicleConfig()) is None


def test_export(setup):
    client, _, car_id, read = setup
    two_trips(read)
    response = client.get(f"/vehicles/{car_id}/trips/export")
    assert "trajets.csv" in response.headers["content-disposition"]
    lines = response.content.decode("utf-8-sig").splitlines()
    assert len(lines) == 3
    assert ";30,0;74;68;4,8;46,8;-71,2" in lines[1]


def test_trip_of_another_car(setup):
    client, _, car_id, read = setup
    two_trips(read)
    other = client.post("/vehicles", json={"external_id": "b"}).json()["id"]
    trip = listed(client, car_id)[0]["id"]
    assert client.delete(f"/vehicles/{other}/trips/{trip}").status_code == 404
    assert len(listed(client, car_id)) == 2


def test_demo_car_trips_match_the_odometer(client, session_factory):
    client.post("/bluelink/login")
    client.post("/bluelink/code/verify", json={"code": "123456"})
    car = client.post("/bluelink/vehicles/import").json()[0]["id"]
    client.post(f"/vehicles/{car}/status/refresh")
    with session_factory() as db:
        odometer = [r.odometer_km for r in db.query(VehicleStatus)]
        # Le premier relevé suit la première sortie : elle n'a pas de point de départ.
        assert sum(t.distance_km for t in db.query(Trip)) == pytest.approx(
            max(odometer) - min(odometer)
        )
