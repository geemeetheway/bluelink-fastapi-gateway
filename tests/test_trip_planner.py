import random
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import pytest

from app.db.models.history import DailyDriving
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.schemas.planner import Point, TripRequest
from app.services import (
    charging_stations,
    history,
    places,
    routing,
    trip_planner,
    vehicle_settings,
)
from app.services.charging_stations import Listing, Offer, Station
from tests.test_automations import MONDAY_7AM, world  # noqa: F401

NOW = datetime(2027, 1, 2, 15, tzinfo=UTC)
# Un degré de longitude fait ici 76 km, sur une route toute droite.
LATITUDE, START = 46.8, -71.2
KM = 1 / 76.1
CIRCUIT = "Circuit électrique"


def at(km, off=0.0):
    """Un point à tant de kilomètres vers l'est, et un peu au nord de la route."""
    return LATITUDE + off / 111.2, START + km * KM


def station(number, km, *offers, off=0.0, network=CIRCUIT, pricing=None):
    latitude, longitude = at(km, off)
    return Station(
        id=number,
        name=f"Halte {number}",
        address="1 rue Inventée",
        latitude=latitude,
        longitude=longitude,
        network=network,
        pricing=pricing,
        hours=None,
        confirmed_on=date(2026, 12, 20),
        offers=offers or (Offer("ccs", 100, 2),),
    )


class Roads:
    """Une route droite à 100 km/h. `detours` : kilomètres de plus vers un point."""

    def __init__(self):
        self.detours, self.calls, self.ferry, self.speed = {}, [], False, 100

    def route(self, points):
        self.calls.append(points)
        legs = []
        for first, last in pairwise(points):
            km = history.distance_km(*first, *last)
            km += self.detours.get(last, 0) + self.detours.get(first, 0)
            steps = [routing.Step(km / 4, km / 4 / self.speed * 60)] * 4
            shape = [
                (
                    first[0] + (last[0] - first[0]) * part / 200,
                    first[1] + (last[1] - first[1]) * part / 200,
                )
                for part in range(201)
            ]
            legs.append(routing.Leg(steps, shape))
        return routing.Route(legs, self.ferry)


@pytest.fixture
def trip(client, session_factory, monkeypatch):
    """Une voiture à 46,8 N, qui consomme 20 kWh aux 100 km."""
    client.post("/vehicles", json={"external_id": "a"})
    roads = Roads()
    monkeypatch.setattr(routing, "route", roads.route)
    state = routing.MapState(NOW, "quebec", None, None, None)
    monkeypatch.setattr(routing.store, "state", lambda: state)
    roads.stations = ()
    monkeypatch.setattr(
        charging_stations.store, "get", lambda now: Listing(tuple(roads.stations), NOW)
    )
    roads.weather = []

    def outside(*place):
        roads.weather.append(place)
        return roads.outside

    roads.outside = None
    monkeypatch.setattr(trip_planner.weather, "current_temperature", outside)
    monkeypatch.setattr(
        trip_planner.weather, "mean_on", lambda *place: outside(*place[:2], place[2])
    )
    db = session_factory()
    db.add(
        VehicleStatus(
            vehicle_id=1,
            timestamp=datetime(2027, 1, 2, 14),
            battery_level=80,
            latitude=LATITUDE,
            longitude=START,
        )
    )

    def drive(km, per_100_km, temperature=None, days=4, first=date(2026, 12, 1)):
        for index in range(days):
            db.add(
                DailyDriving(
                    vehicle_id=1,
                    day=first + timedelta(days=index),
                    distance_km=km,
                    energy_kwh=km * per_100_km / 100,
                    temperature_c=temperature,
                )
            )
        db.commit()

    def configure(**config):
        planner = {"caution_percent": 0, **config.pop("planner", {})}
        vehicle_settings.save_config(
            db, 1, VehicleConfig(battery_kwh=80, planner=planner, **config)
        )

    def plan(km, **request):
        latitude, longitude = at(km)
        body = TripRequest(
            **{
                "origin": "car",
                "destination": Point(latitude=latitude, longitude=longitude),
                **request,
            }
        )
        return trip_planner.plan(db, 1, body, NOW)

    # De longues journées : rien n'est ajouté pour l'autoroute.
    drive(200, 20)
    configure()
    roads.drive, roads.configure, roads.plan, roads.db = drive, configure, plan, db
    yield roads
    db.close()


def check(found, plan, per_km=20 / 80):
    """Refait le voyage kilomètre par kilomètre : jamais sous la réserve."""
    level, position = float(found.start_level), 0.0
    for stop in plan.stops:
        level -= (stop.km - position) * per_km
        assert level >= found.reserve - 0.1, stop
        assert stop.arrival_level <= level + 0.1
        assert stop.arrival_level < stop.departure_level <= 100
        assert stop.cost is None or stop.cost >= 0
        # Le niveau annoncé est arrondi vers le bas : on repart de là.
        level, position = float(stop.departure_level), stop.km
    level -= (plan.distance_km - position) * per_km
    assert level >= found.wanted_arrival - 0.1
    assert plan.arrival_level <= level + 0.1


# --- Sans arrêt -------------------------------------------------------------
def test_no_stop_when_the_battery_is_enough(trip):
    trip.stations = [station(1, 100)]
    found = trip.plan(200)
    assert (found.verdict, found.start_level, found.basis) == ("ok", 80, "long_trips")
    assert found.per_100_km == 20
    assert found.cheapest.stops == [] and found.cheapest == found.balanced
    assert found.cheapest.cost == 0
    assert found.cheapest.arrival_level == 29 or found.cheapest.arrival_level == 30
    assert found.cheapest.minutes == pytest.approx(120, abs=1)


def test_says_the_level_that_avoids_the_stop(trip):
    trip.stations = [station(1, 150)]
    found = trip.plan(320)
    assert len(found.cheapest.stops) == 1
    assert found.level_without_stop in (90, 91)
    assert trip.plan(370).level_without_stop is None
    assert trip.plan(320, start_level=found.level_without_stop).cheapest.stops == []


# --- Réserve -----------------------------------------------------------------
@pytest.mark.parametrize("seed", range(60))
def test_never_below_the_reserve(trip, seed):
    """Des bornes au hasard : le plan tient, ou il est déclaré impossible."""
    rng = random.Random(seed)
    length = rng.randint(250, 900)
    trip.configure(reserve_percent=rng.choice((5, 10, 20)))
    trip.stations = [
        station(
            number,
            rng.uniform(5, length - 5),
            *rng.sample(
                (
                    Offer("ccs", 50, 1),
                    Offer("ccs", 100, 2),
                    Offer("ccs", 180, 4),
                    Offer("ccs", None, 1),
                    Offer("tesla", 250, 8),
                ),
                rng.randint(1, 2),
            ),
            off=rng.uniform(0, 7),
            network=rng.choice((CIRCUIT, "FLO")),
        )
        for number in range(rng.randint(3, 40))
    ]
    for one in trip.stations:
        # De vraies rues, parfois bien plus longues que prévu
        trip.detours[one.latitude, one.longitude] = rng.choice((0, 0, 3, 25))
    found = trip.plan(
        length, start_level=rng.randint(30, 100), arrival_level=rng.choice((0, 10, 40))
    )
    assert found.verdict in ("ok", "impossible")
    if found.verdict == "impossible":
        assert found.cheapest is None and found.stuck_after_km < found.distance_km + 1
        return
    for plan in (found.cheapest, found.balanced):
        check(found, plan)
    if not (found.cheapest.unknown_costs or found.balanced.unknown_costs):
        assert found.cheapest.cost <= found.balanced.cost + 0.5
    assert found.balanced.minutes <= found.cheapest.minutes + 1


def test_the_wanted_arrival_level_is_kept(trip):
    trip.stations = [station(1, 150)]
    found = trip.plan(250, arrival_level=50)
    assert found.wanted_arrival == 50
    assert found.cheapest.arrival_level >= 50
    assert trip.plan(200, arrival_level=3).wanted_arrival == 10


def test_a_real_detour_is_measured_before_it_is_proposed(trip):
    """La première est de l'autre côté du fleuve : à vol d'oiseau, elle semble parfaite."""
    trip.stations = [station(1, 200, Offer("ccs", 350, 8), off=2), station(2, 210)]
    trip.detours[at(200, 2)] = 60
    found = trip.plan(400)
    for plan in (found.cheapest, found.balanced):
        assert [stop.name for stop in plan.stops] == ["Halte 2"]
        check(found, plan)


@pytest.mark.parametrize("seed", range(15))
def test_few_tries_still_give_a_measured_plan(trip, monkeypatch, seed):
    """Après trop d'essais, on garde ce qui a été mesuré : jamais une supposition."""
    monkeypatch.setattr(trip_planner, "MAX_ROUTES", 2)
    rng = random.Random(seed)
    trip.stations = [station(n, 40 + 40 * n, off=rng.uniform(0, 5)) for n in range(12)]
    for one in trip.stations:
        trip.detours[one.latitude, one.longitude] = rng.choice((10, 30, 50))
    found = trip.plan(520)
    assert len(trip.calls) <= 3
    for plan in (found.cheapest, found.balanced):
        if plan:
            check(found, plan)


# --- Pressé ou non -------------------------------------------------------------
def test_cheap_or_quick(trip):
    trip.stations = [station(1, 200, Offer("ccs", 50, 2), Offer("ccs", 180, 4))]
    found = trip.plan(400)
    [cheap], [quick] = found.cheapest.stops, found.balanced.stops
    assert (cheap.power_kw, quick.power_kw) == (50, 180)
    assert cheap.cost < quick.cost and quick.minutes < cheap.minutes
    assert found.balanced.minutes < found.cheapest.minutes


def test_an_unknown_price_is_said_and_avoided(trip):
    trip.stations = [
        station(1, 200, Offer("ccs", 50, 2)),
        station(2, 205, Offer("ccs", 50, 2), network="FLO", pricing="0,45 $ / kWh"),
    ]
    assert trip.plan(400).cheapest.stops[0].name == "Halte 1"
    trip.stations = trip.stations[1:]
    found = trip.plan(400).cheapest
    [stop] = found.stops
    assert (stop.cost, stop.pricing) == (None, "0,45 $ / kWh")
    assert (found.cost, found.unknown_costs) == (0, 1)


def test_a_single_port_loses_to_two(trip):
    trip.stations = [
        station(1, 200, Offer("ccs", 100, 1)),
        station(2, 201, Offer("ccs", 100, 2)),
    ]
    found = trip.plan(400)
    assert found.cheapest.stops[0].name == found.balanced.stops[0].name == "Halte 2"


def test_tesla_is_a_setting(trip):
    trip.stations = [
        station(1, 200, Offer("tesla", 250, 8), network="Tesla"),
        station(2, 205, Offer("ccs", 24, 1)),
    ]
    assert trip.plan(400).balanced.stops[0].plug == "tesla"
    trip.configure(planner={"tesla": False})
    found = trip.plan(400)
    assert found.balanced.stops[0].plug == "ccs"
    assert found.balanced.stops[0].backup is None


def test_the_usual_level_is_exceeded_only_if_it_helps(trip):
    trip.stations = [station(1, 150), station(2, 300), station(3, 590)]
    found = trip.plan(600)
    levels = [stop.departure_level for stop in found.cheapest.stops]
    # De 300 à 600 km : 75 % et la réserve. Un peu plus que d'habitude évite un arrêt.
    assert len(levels) == 2 and max(levels) in (85, 86)
    check(found, found.cheapest)
    # Monter à 97 % ne vaut pas le coup s'il y a une autre borne en route.
    trip.stations = [station(1, 200), station(2, 300)]
    found = trip.plan(548)
    for plan in (found.cheapest, found.balanced):
        assert [stop.departure_level <= 80 for stop in plan.stops] == [True, True]


def test_a_stop_has_what_is_needed_to_get_there(trip):
    trip.stations = [station(1, 200), station(2, 207, network="FLO")]
    trip.ferry = True
    found = trip.plan(400)
    [stop] = found.balanced.stops
    assert stop.name == "Halte 1"
    assert stop.km == pytest.approx(200, abs=1)
    assert stop.after_minutes == pytest.approx(120, abs=1)
    assert stop.backup.name == "Halte 2"
    assert stop.backup.km == pytest.approx(7, abs=0.2)
    assert found.ferry
    assert (found.stations_at, found.map_at) == (NOW, NOW)
    assert found.prices_on == date(2027, 1, 2)
    driving = found.balanced.distance_km / 100 * 60
    extra = 5 * len(found.balanced.stops) + found.balanced.charging_minutes
    assert found.balanced.minutes == pytest.approx(driving + extra, abs=2)


# --- Impossible ------------------------------------------------------------
def test_impossible_is_said_with_what_would_help(trip):
    trip.stations = [station(1, 320)]
    found = trip.plan(500)
    assert found.verdict == "impossible"
    assert found.cheapest is None and found.balanced is None
    # 70 % utilisables, à 0,25 % le kilomètre
    assert found.stuck_after_km == pytest.approx(280, abs=1)
    assert found.level_needed in (90, 91)
    assert trip.plan(500, start_level=found.level_needed).verdict == "ok"
    assert trip.plan(500, start_level=found.level_needed - 2).verdict == "impossible"


def test_impossible_even_when_full(trip):
    trip.stations = [station(1, 200)]
    found = trip.plan(900)
    assert (found.verdict, found.level_needed) == ("impossible", None)
    assert found.stuck_after_km == pytest.approx(200 + 360, abs=2)
    trip.stations = []
    assert trip.plan(900).stuck_after_km == pytest.approx(280, abs=1)


def test_far_stations_are_ignored(trip):
    trip.stations = [station(1, 200, off=9)]
    assert trip.plan(400).verdict == "impossible"
    # En diagonale, une borne peut être entre les deux villes et loin de la route.
    there = Point(latitude=LATITUDE + 250 / 111.2, longitude=at(250)[1])
    trip.stations = [station(1, 125, off=20)]
    assert trip.plan(0, destination=there).verdict == "impossible"
    trip.stations = [station(1, 125, off=122)]
    assert trip.plan(0, destination=there).verdict == "ok"


# --- Consommation ------------------------------------------------------------
def test_without_enough_driving(trip):
    trip.db.query(DailyDriving).delete()
    trip.drive(50, 20, days=2)
    found = trip.plan(200)
    assert (found.verdict, found.basis, found.per_100_km) == ("no_history", None, None)
    assert found.distance_km == pytest.approx(200, abs=1)


@pytest.mark.parametrize(("speed", "expected"), [(70, 20), (90, 22), (100, 24), (120, 24)])
def test_short_days_say_nothing_about_the_highway(trip, speed, expected):
    trip.db.query(DailyDriving).delete()
    trip.drive(60, 20)
    trip.speed = speed
    found = trip.plan(200)
    assert (found.basis, found.per_100_km) == ("average", pytest.approx(expected, abs=0.1))


def test_caution_is_added(trip):
    trip.configure(planner={"caution_percent": 20})
    assert trip.plan(200).per_100_km == 24
    assert VehicleConfig().planner.caution_percent == 10
    assert VehicleConfig().planner.tesla is True


def test_similar_days_come_first(trip):
    trip.drive(60, 30, -15, first=date(2026, 11, 1))
    trip.drive(200, 25, -14, first=date(2026, 11, 10))
    trip.configure(weather_enabled=True)
    trip.outside = -15.0
    found = trip.plan(150)
    assert (found.basis, found.per_100_km, found.temperature_c) == ("long_trips", 25, -15)


def test_a_cold_never_seen_is_worse_than_the_average(trip):
    trip.db.query(DailyDriving).delete()
    trip.drive(200, 20, 10)
    trip.configure(weather_enabled=True)
    trip.outside, trip.speed = -10.0, 60
    found = trip.plan(150)
    # 20 degrés de moins, à 1,5 % chacun
    assert (found.basis, found.per_100_km) == ("average", 26)
    trip.outside = 25.0
    assert trip.plan(150).per_100_km == 20


def test_the_cold_slows_the_charge(trip):
    trip.stations = [station(1, 200, Offer("ccs", 350, 4))]
    trip.configure(weather_enabled=True)
    for day in range(4):
        trip.db.query(DailyDriving).filter_by(day=date(2026, 12, 1 + day)).update(
            {"temperature_c": 0}
        )
    trip.db.commit()
    mild = trip.plan(400).balanced
    trip.outside = 0.0
    cold = trip.plan(400).balanced
    assert cold.charging_minutes > mild.charging_minutes


# --- Vie privée ----------------------------------------------------------------
def test_only_the_departure_goes_to_the_weather(trip):
    trip.plan(200)
    assert trip.weather == []
    trip.configure(weather_enabled=True)
    trip.plan(200)
    trip.plan(200, departs_at=NOW + timedelta(days=2))
    trip.plan(200, departs_at=NOW + timedelta(days=3))
    assert trip.weather == [(LATITUDE, START), (LATITUDE, START, date(2027, 1, 4))]


def test_nothing_is_written(trip, caplog):
    tables = [table for table in DailyDriving.metadata.sorted_tables]
    before = [trip.db.execute(table.select()).all() for table in tables]
    trip.stations = [station(1, 200)]
    trip.plan(400)
    assert [trip.db.execute(table.select()).all() for table in tables] == before
    assert "46." not in caplog.text and "-7" not in caplog.text


# --- Départ ------------------------------------------------------------------
def test_other_departures(trip):
    latitude, longitude = at(50)
    trip.plan(200, origin=Point(latitude=latitude, longitude=longitude))
    assert trip.calls[-1][0] == (latitude, longitude)
    with pytest.raises(trip_planner.Refused, match="maison"):
        trip.plan(200, origin="home")
    trip.configure(home_latitude=46.5, home_longitude=-71.5)
    trip.plan(200, origin="home")
    assert trip.calls[-1][0] == (46.5, -71.5)


def test_an_unknown_position_or_level(trip):
    trip.db.query(VehicleStatus).update({"latitude": None, "battery_level": None})
    trip.db.commit()
    with pytest.raises(trip_planner.Refused, match="position"):
        trip.plan(200)
    with pytest.raises(trip_planner.Refused, match="niveau"):
        trip.plan(200, origin=Point(latitude=46, longitude=-71))


# --- API ------------------------------------------------------------------------
BODY = {"origin": "car", "destination": {"latitude": 46.8, "longitude": -69.0}}


def test_the_api(client, trip, monkeypatch):
    answer = client.post("/vehicles/1/trip-plan", json=BODY)
    assert answer.status_code == 200 and answer.json()["verdict"] == "ok"
    for failure, status in (
        (routing.OffMap("Pas sur la carte."), 422),
        (routing.Unavailable("Carte absente."), 503),
        (charging_stations.Unavailable("Clé absente."), 503),
        (trip_planner.Refused("Position inconnue."), 422),
    ):

        def fail(*_, failure=failure):
            raise failure

        monkeypatch.setattr(routing, "route", fail)
        answer = client.post("/vehicles/1/trip-plan", json=BODY)
        assert (answer.status_code, answer.json()["detail"]) == (status, str(failure))
    assert client.post("/vehicles/2/trip-plan", json=BODY).status_code == 404


def test_the_planner_state_and_its_actions(client, monkeypatch, tmp_path):
    maps = routing.MapStore(tmp_path, "https://exemple.ca/quebec-latest.osm.pbf")
    done = []
    monkeypatch.setattr(routing, "store", maps)
    monkeypatch.setattr(maps, "start", lambda: done.append("start"))
    monkeypatch.setattr(charging_stations, "store", charging_stations.StationStore(tmp_path))
    state = client.get("/planner").json()
    assert state["map"] == {
        "name": "quebec",
        "built_at": None,
        "stage": None,
        "percent": None,
        "error": None,
    }
    assert state["stations"] == {"configured": False, "fetched_at": None, "count": 0}
    assert client.post("/planner/map").status_code == 202
    monkeypatch.setattr(maps, "remove", lambda: done.append("remove"))
    monkeypatch.setattr(maps, "cancel", lambda: done.append("cancel"))
    client.delete("/planner/map")
    maps._stage = "build"
    client.delete("/planner/map")
    assert done == ["start", "remove", "cancel"]


def test_places(client, monkeypatch):
    monkeypatch.setattr(places, "search", lambda text: [])
    assert client.post("/planner/places", json={"text": "Gaspé"}).json() == []
    assert client.post("/planner/places", json={"text": " a "}).status_code == 422

    def fail(_):
        raise places.Unavailable("Réessaie.")

    monkeypatch.setattr(places, "search", fail)
    assert client.post("/planner/places", json={"text": "Gaspé"}).status_code == 503


@pytest.mark.parametrize("path", ["/planner", "/planner/map", "/planner/places"])
def test_needs_the_main_key(client, path):
    method = "GET" if path == "/planner" else "POST"
    assert client.request(method, path, headers={"X-API-Key": "x"}).status_code == 401


# --- Préchauffage du départ --------------------------------------------------
LEAVING = MONDAY_7AM + timedelta(minutes=30)


@pytest.fixture
def leaving(world):  # noqa: F811
    world.configure(
        planner={"preheat_for": LEAVING}, preheat={"duration_minutes": 20, "below_c": None}
    )
    world.reading(is_plugged=True)
    return world


def test_preheats_once_before_leaving(leaving):
    for minute in range(0, 45):
        leaving.tick(MONDAY_7AM + timedelta(minutes=minute))
        assert len(leaving.car.sent) == (minute >= 10)
    assert "voyage" in leaving.alerts[0]
    # Un nouveau départ préchauffe de nouveau.
    later = LEAVING + timedelta(days=1)
    leaving.configure(planner={"preheat_for": later}, preheat={"below_c": None})
    leaving.tick(later - timedelta(minutes=8))
    assert len(leaving.car.sent) == 2


def test_a_refusal_is_told_once(leaving):
    leaving.configure(
        planner={"preheat_for": LEAVING}, preheat={"below_c": None, "only_plugged": True}
    )
    leaving.car.charge = {"is_plugged": False}
    for minute in range(0, 30):
        leaving.tick(MONDAY_7AM + timedelta(minutes=minute))
    assert leaving.car.sent == []
    assert leaving.alerts == [
        "Préchauffage pour ton voyage sauté : la voiture n'est pas branchée."
    ]


def test_a_closed_session_is_told_before_leaving_only(leaving):
    leaving.car.connected = False
    leaving.tick(LEAVING + timedelta(minutes=1))
    assert leaving.alerts == []
    leaving.tick(LEAVING - timedelta(hours=1))
    assert "Reconnecte-toi" in leaving.alerts[0]


def test_too_late_to_preheat(leaving):
    leaving.tick(LEAVING - timedelta(minutes=5))
    assert leaving.car.sent == []


def test_another_preheating_is_enough(leaving):
    leaving.configure(
        planner={"preheat_for": LEAVING},
        preheat={"enabled": True, "at": "07:05", "duration_minutes": 20, "below_c": None},
    )
    for minute in range(0, 30):
        leaving.tick(MONDAY_7AM + timedelta(minutes=minute))
    assert len(leaving.car.sent) == 1
