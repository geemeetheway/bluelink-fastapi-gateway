from datetime import UTC, datetime, time, timedelta

import pytest

from app.db.models.history import PushSubscription, Trip
from app.db.models.vehicle import Vehicle
from app.schemas.history import VehicleConfig, ZoneWatch
from app.services import notifications, vehicle_settings, zones
from app.services.telematics.base import Snapshot
from app.services.vehicles import refresh_status
from tests.test_automations import TORONTO, world  # noqa: F401

# Nuit de lundi à mardi
ELEVEN_PM = datetime(2026, 12, 28, 23, 0, tzinfo=TORONTO)
HOME = {"latitude": 46.8, "longitude": -71.2}
FAR = {"latitude": 46.84, "longitude": -71.2}  # 4,4 km au nord
MAISON = {"name": "Maison", **HOME, "radius_m": 300}


def at(**delta):
    return ELEVEN_PM + timedelta(**delta)


@pytest.fixture
def street(world, session_factory, monkeypatch):  # noqa: F811
    """À la maison depuis 18 h, surveillée de 23 h à 6 h."""
    sent, answer = [], {"sent": 1}

    def notify(db, title, body, url="/", **options):
        sent.append({"title": title, "body": body, "url": url, **options})
        return answer["sent"]

    monkeypatch.setattr(notifications, "notify", notify)

    def watch(**rule):
        world.configure(zones={"enabled": True, "places": [MAISON], **rule})

    def seen(moment, place, km, count=1, **values):
        """Un relevé, puis la tâche de fond qui le voit."""
        world.reading(moment, odometer_km=km, **place, **values)
        for minute in range(count):
            world.tick(moment + timedelta(minutes=5 + minute))

    def state():
        with session_factory() as db:
            return dict(vehicle_settings.get_row(db, 1).state)

    world.watch, world.seen, world.state = watch, seen, state
    world.sent, world.answer = sent, answer
    watch()
    seen(at(hours=-5), HOME, 1000.0)
    return world


def bodies(street):
    return [alert["body"] for alert in street.sent]


LEFT = "La voiture est sortie de la zone « Maison ». Relevé de 3 h 12."


# --- La sortie --------------------------------------------------------
def test_one_alert_per_exit(street):
    street.seen(at(hours=4, minutes=12), FAR, 1006.0, count=30)
    street.seen(at(hours=5), {**FAR, "latitude": 46.9}, 1015.0, count=30)
    [alert] = street.sent
    assert alert["title"] == "Ioniq"
    assert alert["body"] == f"{LEFT} Touche pour voir où elle est."
    assert alert["url"] == "/#voiture"
    assert street.journal() == [("alert", LEFT)]
    assert street.car.wakes == 0
    assert street.car.sent == []


def test_back_home_then_gone_again(street):
    street.seen(at(hours=1), FAR, 1006.0)
    street.seen(at(hours=2), HOME, 1012.0, count=5)
    assert street.journal()[-1] == (
        "action",
        "La voiture est de retour : zone « Maison ».",
    )
    assert street.state()["zone_exit"] is None
    street.seen(at(hours=3), FAR, 1018.0)
    assert len(street.sent) == 2


def test_nothing_is_watched_until_enabled(street):
    street.watch(enabled=False)
    street.tick(at(minutes=-1))
    street.seen(at(hours=1), FAR, 1006.0)
    assert street.sent == street.journal() == []
    # Activée pendant qu'elle est ailleurs : ce n'est pas une sortie.
    street.watch()
    street.seen(at(hours=2), FAR, 1006.0)
    assert street.sent == []


def test_disabling_forgets_everything(street):
    street.seen(at(hours=1), FAR, 1006.0)
    street.watch(enabled=False)
    street.tick(at(hours=2))
    assert street.state()["zones_inside"] is None
    assert street.state()["zone_exit"] is None


def test_works_without_a_hyundai_session(street):
    street.car.connected = False
    street.seen(at(hours=1), FAR, 1006.0)
    assert any("sortie" in body for body in bodies(street))


def test_a_lost_session_is_reported_when_only_zones_are_watched(street):
    street.car.connected = False
    street.tick(at(hours=1))
    assert "Session Hyundai fermée" in bodies(street)[0]


# --- Dans le doute, rien ----------------------------------------------
@pytest.mark.parametrize(
    ("place", "km"),
    [
        ({"latitude": None, "longitude": None}, 1006.0),
        ({"latitude": 46.8032, "longitude": -71.2}, 1006.0),  # 56 m après le bord
        (FAR, 1000.0),  # la position saute, mais la voiture n'a pas roulé
        (FAR, None),
    ],
)
def test_a_doubtful_position_triggers_nothing(street, place, km):
    street.seen(at(hours=1), place, km, count=5)
    assert street.sent == street.journal() == []
    # La vraie sortie compte encore ensuite.
    street.seen(at(hours=2), FAR, 1009.0)
    assert len(street.sent) == 1


def test_a_position_received_late_still_counts(street, session_factory):
    """Hyundai complète parfois le même relevé à la lecture suivante."""
    moment = at(hours=1)
    status = street.reading(moment, odometer_km=1006.0, latitude=None, longitude=None)
    street.tick(moment + timedelta(minutes=5))
    assert street.sent == []
    with session_factory() as db:
        status = db.merge(status)
        status.latitude, status.longitude = FAR["latitude"], FAR["longitude"]
        db.commit()
    street.tick(moment + timedelta(minutes=35))
    assert len(street.sent) == 1


def test_moving_the_zone_is_not_an_exit(street):
    street.seen(at(hours=1), HOME, 1003.0)
    street.watch(places=[{**MAISON, "latitude": 46.9}])
    street.seen(at(hours=2), HOME, 1005.0)
    assert street.sent == []


def test_an_erased_position_triggers_nothing(street, session_factory):
    from app.services import trips

    with session_factory() as db:
        trips.forget_all(db, 1, vehicle_settings.get_config(db, 1))
    street.tick(at(hours=1))
    assert street.sent == []


# --- Heures et jours --------------------------------------------------
@pytest.mark.parametrize(
    ("moment", "rule", "expected"),
    [
        (at(minutes=-1), {}, 0),  # 22 h 59
        (at(), {}, 1),
        (at(hours=6, minutes=59), {}, 1),  # 5 h 59 mardi
        (at(hours=7), {}, 0),
        (at(hours=4), {"days": [0]}, 1),  # mardi 3 h : la nuit de lundi
        (at(hours=4), {"days": [1]}, 0),
        (at(hours=4), {"days": []}, 0),
        (at(hours=14), {"all_day": True}, 1),
        (at(hours=14), {"all_day": True, "days": [0]}, 0),
        (at(hours=14), {"start": "12:00", "end": "15:00"}, 1),
        (at(hours=17), {"start": "12:00", "end": "15:00"}, 0),
    ],
)
def test_only_during_the_chosen_hours(street, moment, rule, expected):
    street.watch(**rule)
    street.seen(moment, FAR, 1006.0, count=3)
    assert len(street.sent) == expected


def test_an_exit_outside_the_hours_is_not_told_later(street):
    street.seen(at(hours=-1), FAR, 1006.0)
    street.seen(at(hours=1), {**FAR, "latitude": 46.9}, 1012.0)
    assert street.sent == []


def test_a_reading_from_the_night_seen_in_the_morning(street):
    """L'ordinateur était éteint : l'heure du relevé compte, pas celle d'aujourd'hui."""
    street.reading(at(hours=4, minutes=12), odometer_km=1006.0, **FAR)
    street.tick(at(hours=10))
    assert bodies(street) == [f"{LEFT} Touche pour voir où elle est."]


def test_pausing_for_one_night(street):
    street.watch(paused_until=at(hours=7).isoformat())
    street.seen(at(hours=1), FAR, 1006.0)
    assert street.sent == []
    street.seen(at(hours=2), HOME, 1012.0)
    street.seen(at(hours=25), FAR, 1018.0)
    assert len(street.sent) == 1


@pytest.mark.parametrize(
    ("rule", "now", "expected"),
    [
        ({}, at(hours=-5), (at(), at(hours=7))),
        ({}, at(hours=3), (at(), at(hours=7))),
        ({}, at(hours=7), (at(days=1), at(days=1, hours=7))),
        ({"days": [4]}, at(), (at(days=4), at(days=4, hours=7))),
        ({"days": []}, at(), None),
        ({"all_day": True}, at(), (at(hours=-23), at(hours=1))),
    ],
)
def test_next_window(rule, now, expected):
    assert zones.next_window(ZoneWatch(**rule), now) == expected


# --- Plusieurs zones --------------------------------------------------
def test_leaving_two_zones_at_once_is_one_alert(street):
    big = {"name": "Quartier", **HOME, "radius_m": 1500}
    city = {"name": "Ville", **HOME, "radius_m": 20_000}
    street.watch(places=[MAISON, big, city])
    street.seen(at(minutes=-30), HOME, 1001.0)
    street.seen(at(hours=1), FAR, 1006.0, count=5)
    [body] = bodies(street)
    assert body.startswith("La voiture est sortie des zones « Maison » et « Quartier ».")


# --- L'envoi ----------------------------------------------------------
def test_nobody_reached_is_tried_again(street):
    street.answer["sent"] = 0
    street.seen(at(hours=1), FAR, 1006.0, count=4)
    assert len(street.sent) == 4
    assert len(street.journal()) == 1
    street.answer["sent"] = 1
    for minute in range(20, 25):
        street.tick(at(hours=1, minutes=minute))
    assert len(street.sent) == 5


def test_gives_up_after_two_hours(street):
    street.answer["sent"] = 0
    street.seen(at(hours=1), FAR, 1006.0)
    street.tick(at(hours=3, minutes=5))
    assert len(street.sent) == 1


def test_no_position_is_kept_with_the_alert(street):
    street.seen(at(hours=1), FAR, 1006.0)
    exit_ = street.state()["zone_exit"]
    assert "46.8" not in str(exit_)
    assert "46.8" not in str(street.journal())
    assert "46.8" not in str(street.sent)


# --- Réglages ---------------------------------------------------------
@pytest.mark.parametrize(
    "rule",
    [
        {"places": [MAISON, {**MAISON, "name": "maison "}]},
        {"places": [{**MAISON, "name": "  "}]},
        {"places": [{**MAISON, "radius_m": 50}]},
        {"places": [{**MAISON, "latitude": 146}]},
        {"start": "06:00", "end": "06:00"},
        {"paused_until": "2026-12-28T23:00:00"},
    ],
)
def test_refused_settings(rule):
    with pytest.raises(ValueError):
        VehicleConfig(zones=rule)


def test_off_by_default():
    rule = VehicleConfig().zones
    assert (rule.enabled, rule.places) == (False, [])
    assert (rule.start, rule.end) == (time(23), time(6))


# --- Routes -----------------------------------------------------------
def test_zone_state(client, session_factory):
    client.post("/vehicles", json={"external_id": "demo"})
    with session_factory() as db:
        config = VehicleConfig(zones={"enabled": True, "places": [MAISON]})
        vehicle_settings.save_config(db, 1, config)
        [home] = config.zones.places
        vehicle_settings.update_state(
            db,
            1,
            zones_inside={zones.zone_key(home): 1000.0},
            zone_exit={"names": ["Chalet"], "at": "2026-12-29T08:12:00+00:00"},
        )
    state = client.get("/vehicles/1/zones").json()
    assert state["inside"] == ["Maison"]
    assert state["exit"] == {"names": ["Chalet"], "at": "2026-12-29T08:12:00Z"}
    start, end = (datetime.fromisoformat(state[f"window_{x}"]) for x in ("start", "end"))
    assert end - start == timedelta(hours=7)
    assert state["sync_minutes"] >= 0

    # « C'est prévu », et une pause
    saved = client.get("/vehicles/1/settings").json()
    saved["zones"] |= {
        "acknowledged": state["exit"]["at"],
        "paused_until": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
    }
    assert client.put("/vehicles/1/settings", json=saved).status_code == 200
    state = client.get("/vehicles/1/zones").json()
    assert state["exit"] is None


def test_zone_state_when_nothing_is_set(client):
    client.post("/vehicles", json={"external_id": "demo"})
    state = client.get("/vehicles/1/zones").json()
    assert (state["inside"], state["exit"]) == ([], None)


# --- Position d'arrivée connue plus tard ------------------------------
def test_the_trip_gets_its_arrival_later(session_factory):
    class Car:
        name = "python"
        answer = None

        def fetch_status(self, *_, **__):
            return self.answer

    car = Car()
    noon = datetime(2026, 12, 28, 17, 0, tzinfo=UTC)
    with session_factory() as db:
        vehicle = Vehicle(external_id="demo")
        db.add_all([vehicle, PushSubscription(endpoint="x", p256dh="x", auth="x")])
        db.commit()
        for moment, km, place in (
            (noon - timedelta(hours=1), 990, HOME),
            (noon, 1000, {}),  # jamais connue
            (noon + timedelta(hours=1), 1010, {}),
            (noon + timedelta(hours=1), 1010, FAR),
        ):
            car.answer = Snapshot(timestamp=moment, odometer_km=km, **place)
            refresh_status(db, vehicle, car)
        arrivals = db.query(Trip.to_latitude).order_by(Trip.arrived_at).all()
        assert arrivals == [(None,), (FAR["latitude"],)]
