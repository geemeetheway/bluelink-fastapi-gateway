import io
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from conftest import ADMIN_HEADERS

from app.db.models.history import PushSubscription, Trip
from app.db.models.parking import ParkingSpot
from app.db.models.vehicle import Vehicle
from app.schemas.history import VehicleConfig
from app.schemas.parking import ParkingCreate, ParkingReminder
from app.services import notifications, parking, trips, vehicle_settings, vehicles
from app.services.telematics.base import TelematicsError
from tests.test_automations import TORONTO, world  # noqa: F401

TWO_PM = datetime(2026, 12, 28, 14, 0, tzinfo=TORONTO)
HERE = {"latitude": 46.8, "longitude": -71.2}
AWAY = {"latitude": 46.9, "longitude": -71.2}


def at(**delta):
    return TWO_PM + timedelta(**delta)


def naive(moment):
    return moment.astimezone(UTC).replace(tzinfo=None)


@pytest.fixture
def town(world, session_factory, monkeypatch):  # noqa: F811
    """Stationnée à 14 h; le dernier relevé date de midi, avant l'arrivée."""
    clock = {"now": TWO_PM}
    sent, answer = [], {"sent": 1}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"].astimezone(tz)

    def notify(db, title, body, url="/", **options):
        sent.append({"title": title, "body": body, "url": url, **options})
        return answer["sent"]

    monkeypatch.setattr(parking, "datetime", Clock)
    monkeypatch.setattr(parking, "utcnow", lambda: naive(clock["now"]))
    monkeypatch.setattr(notifications, "notify", notify)
    world.reading(at(hours=-2), odometer_km=1000.0, **AWAY)
    world.car.charge = {"odometer_km": 1000.0, **AWAY}
    with session_factory() as db:
        db.add(PushSubscription(endpoint="https://fcm.googleapis.com/a", p256dh="a", auth="a"))
        db.commit()

    def act(action, *args, now=None):
        clock["now"] = now or clock["now"]
        with session_factory() as db:
            action(db, db.get(ParkingSpot, 1), *args)

    def park(now=TWO_PM, place=HERE, **reminder):
        clock["now"] = now
        with session_factory() as db:
            latest = vehicles.get_latest_status(db, 1)
            spot = parking.park(db, 1, ParkingCreate(**place), latest)
            if reminder:
                parking.set_reminder(db, spot, ParkingReminder(**reminder))

    def minutes(start, count):
        for minute in range(count):
            clock["now"] = start + timedelta(minutes=minute)
            world.tick(clock["now"])

    def spot():
        with session_factory() as db:
            return db.get(ParkingSpot, 1)

    world.sent, world.answer, world.act = sent, answer, act
    world.park, world.minutes, world.spot = park, minutes, spot
    # Hyundai ne sait rien de neuf, sauf si le test le dit.
    world.car.error = TelematicsError("rien de neuf")
    return world


def bodies(town):
    return [alert["body"] for alert in town.sent]


# --- L'alerte ---------------------------------------------------------
def test_one_alert_before_the_end(town):
    town.park(minutes=90)
    town.minutes(at(), 75)
    assert town.sent == []
    town.minutes(at(minutes=75), 60)
    [alert] = town.sent
    assert (alert["title"], alert["body"]) == (
        "Stationnement",
        "Ton stationnement finit à 15 h 30.",
    )
    assert alert["url"] == "/#voiture/stationnement"
    assert [button["action"] for button in alert["actions"]] == ["extend", "cancel"]
    assert town.journal() == [("alert", "Ton stationnement finit à 15 h 30.")]
    assert town.car.wakes == 0


def test_the_note_is_in_the_alert_but_not_in_the_journal(town):
    town.park(minutes=60)
    town.act(lambda db, spot: (setattr(spot, "note", "Étage P2"), db.commit()))
    town.minutes(at(minutes=45), 1)
    assert bodies(town) == ["Ton stationnement finit à 15 h. Étage P2."]
    assert "P2" not in str(town.journal())


@pytest.mark.parametrize(
    ("reminder", "first"),
    [
        ({"minutes": 60, "lead_minutes": 30}, 30),
        ({"minutes": 10}, 5),  # plus court que le délai : à mi-chemin
        ({"until": "14:45"}, 30),
    ],
)
def test_when_the_alert_goes_out(town, reminder, first):
    town.park(**reminder)
    town.minutes(at(), first)
    assert town.sent == []
    town.minutes(at(minutes=first), 1)
    assert len(town.sent) == 1


def test_an_hour_already_passed_means_tomorrow(town):
    town.park(at(hours=9), until="01:00")
    assert town.spot().ends_at == naive(at(hours=11))


def test_works_without_a_hyundai_session(town, monkeypatch):
    town.park(minutes=60)
    town.car.connected = False

    def forbidden(*_, **__):
        raise AssertionError("Hyundai ne doit pas être appelé")

    monkeypatch.setattr(town.car, "fetch_status", forbidden)
    town.minutes(at(minutes=45), 1)
    assert len(town.sent) == 1


def test_nobody_reached_is_tried_again(town):
    town.park(minutes=60)
    town.answer["sent"] = 0
    town.minutes(at(minutes=45), 3)
    assert len(town.sent) == 3
    assert town.journal() == []
    town.answer["sent"] = 1
    town.minutes(at(minutes=48), 5)
    assert len(town.sent) == 4
    assert len(town.journal()) == 1


def test_without_any_device_the_journal_says_so(town, session_factory):
    with session_factory() as db:
        db.query(PushSubscription).delete()
        db.commit()
    town.answer["sent"] = 0
    town.park(minutes=60)
    town.minutes(at(minutes=45), 3)
    [(kind, message)] = town.journal()
    assert kind == "error"
    assert "Aucun appareil" in message


def test_the_server_comes_back_late(town):
    town.park(minutes=60)
    town.minutes(at(minutes=70), 2)
    assert bodies(town) == ["Ton stationnement est fini depuis 15 h."]


def test_the_server_comes_back_too_late(town):
    town.park(minutes=60)
    town.minutes(at(hours=3), 2)
    assert town.sent == []
    [(kind, message)] = town.journal()
    assert kind == "error"
    assert "n'a pas pu partir" in message


# --- Prolonger et annuler ---------------------------------------------
def test_extending_brings_a_new_alert(town):
    town.park(minutes=60)
    town.minutes(at(minutes=45), 1)
    town.act(parking.extend, 30, now=at(minutes=50))
    town.minutes(at(minutes=50), 60)
    assert bodies(town) == [
        "Ton stationnement finit à 15 h.",
        "Ton stationnement finit à 15 h 30.",
    ]


def test_extending_after_the_end_counts_from_now(town):
    town.park(minutes=60)
    town.act(parking.extend, 30, now=at(minutes=80))
    assert town.spot().ends_at == naive(at(minutes=110))


def test_extending_while_the_alert_is_leaving(town, monkeypatch, session_factory):
    """La place est lue, l'alerte part, puis la prolongation s'enregistre."""
    town.park(minutes=60)
    with session_factory() as db:
        before = db.get(ParkingSpot, 1)
        town.minutes(at(minutes=45), 1)
        parking.extend(db, before, 30)
    town.minutes(at(minutes=46), 60)
    assert len(town.sent) == 2


def test_extended_while_hyundai_is_read(town, monkeypatch):
    """L'ancienne heure n'est plus la bonne : rien ne part."""
    town.park(minutes=60)
    town.minutes(at(minutes=44), 1)
    read = town.car.fetch_status

    def slow(*args, **kwargs):
        town.act(parking.extend, 30)
        return read(*args, **kwargs)

    monkeypatch.setattr(town.car, "fetch_status", slow)
    town.minutes(at(minutes=45), 1)
    assert town.sent == []


def test_cancelling_keeps_the_place(town):
    town.park(minutes=60)
    town.act(parking.cancel)
    town.minutes(at(), 180)
    assert town.sent == []
    assert town.spot().latitude == HERE["latitude"]


# --- Départ de la voiture ---------------------------------------------
def test_the_arrival_is_not_a_departure(town):
    """L'odomètre monte au premier relevé, parce que la voiture est venue jusqu'ici."""
    town.park(minutes=120)
    town.reading(at(seconds=30), odometer_km=1012.0, **HERE)
    town.minutes(at(minutes=1), 104)
    assert town.sent == []
    assert town.spot() is not None
    town.minutes(at(minutes=105), 2)
    assert len(town.sent) == 1


@pytest.mark.parametrize("place", [HERE, {}])
def test_an_arrival_seen_late_is_not_a_departure_either(town, place):
    """Même sans la position du téléphone."""
    town.park(minutes=120, place=place)
    town.reading(at(minutes=10), odometer_km=1012.0)
    town.minutes(at(minutes=11), 1)
    assert town.spot() is not None


def test_a_reading_from_before_proves_nothing(town):
    """Même si l'odomètre a fait un bond de dernière minute."""
    town.reading(at(seconds=-30), odometer_km=1008.0)
    town.park(minutes=120)
    town.reading(at(seconds=-10), odometer_km=1012.0, **AWAY)
    town.minutes(at(minutes=1), 1)
    assert town.spot() is not None


@pytest.mark.parametrize("place", [HERE, {}])
def test_leaving_cancels_the_reminder(town, place):
    town.park(minutes=120, place=place)
    town.reading(at(seconds=-40), odometer_km=1012.0, **HERE)
    town.minutes(at(minutes=1), 20)
    town.reading(at(minutes=30), odometer_km=1020.0, **AWAY)
    town.minutes(at(minutes=31), 120)
    assert bodies(town) == ["La voiture est repartie : le rappel de stationnement est annulé."]
    assert town.spot() is None


def test_leaving_after_the_alert_is_silent(town):
    town.park(minutes=60)
    town.reading(at(seconds=-40), odometer_km=1012.0, **HERE)
    town.minutes(at(minutes=44), 2)
    town.reading(at(minutes=50), odometer_km=1020.0, **AWAY)
    town.minutes(at(minutes=51), 60)
    assert bodies(town) == ["Ton stationnement finit à 15 h."]
    assert town.spot() is None


def test_leaving_without_a_reminder_says_nothing(town):
    town.park()
    town.reading(at(seconds=-40), odometer_km=1012.0, **HERE)
    town.minutes(at(minutes=1), 1)
    town.reading(at(minutes=50), odometer_km=1020.0, **AWAY)
    town.minutes(at(minutes=51), 1)
    assert town.spot() is None
    assert town.sent == town.journal() == []


def test_looks_once_more_just_before_the_alert(town):
    town.park(minutes=60)
    town.reading(at(seconds=-40), odometer_km=1012.0, **HERE)
    town.minutes(at(minutes=1), 1)
    town.car.error = None
    town.car.charge = {"odometer_km": 1020.0, **AWAY}
    town.minutes(at(minutes=45), 1)
    assert bodies(town) == ["La voiture est repartie : le rappel de stationnement est annulé."]
    assert town.car.wakes == 0


@pytest.mark.parametrize(
    "seen",
    [
        {"odometer_km": 1012.0, **HERE},  # pas bougé
        {"odometer_km": 1012.3, **AWAY},  # déplacée de quelques places
        {"odometer_km": 1020.0, "latitude": 46.801, "longitude": -71.2},  # revenue ici
        {"odometer_km": None, **AWAY},
    ],
)
def test_in_doubt_the_alert_goes_out(town, seen):
    town.park(minutes=60)
    town.reading(at(seconds=-40), odometer_km=1012.0, **HERE)
    town.minutes(at(minutes=1), 1)
    town.reading(at(minutes=20), **seen)
    town.minutes(at(minutes=21), 30)
    assert bodies(town) == ["Ton stationnement finit à 15 h."]


def test_an_odometer_never_known_changes_nothing(town, session_factory):
    with session_factory() as db:
        vehicles.get_latest_status(db, 1).odometer_km = None
        db.commit()
    town.park(minutes=60)
    town.minutes(at(minutes=1), 45)
    assert len(town.sent) == 1


def test_a_new_place_survives_the_departure_from_the_last_one(town, session_factory):
    town.park(minutes=60)
    with session_factory() as db:
        old = db.get(ParkingSpot, 1)
        town.park(at(minutes=20), place=AWAY)
        parking.leave(db, old)
    assert town.spot().latitude == AWAY["latitude"]


# --- Lieux effacés ----------------------------------------------------
def test_places_follow_the_retention(town, session_factory):
    town.park()
    town.act(lambda db, spot: (setattr(spot, "note", "Étage P2"), db.commit()))
    config = VehicleConfig(position_days=30)
    with session_factory() as db:
        day = TWO_PM.date()
        trips.forget_old_positions(db, 1, config, day + timedelta(days=30))
        assert town.spot() is not None
        trips.forget_old_positions(db, 1, config, day + timedelta(days=31))
    assert town.spot() is None


def test_erasing_everything_keeps_a_running_reminder(town, session_factory):
    town.park(minutes=60)
    town.act(lambda db, spot: (setattr(spot, "note", "Étage P2"), db.commit()))
    with session_factory() as db:
        trips.forget_all(db, 1, vehicle_settings.get_config(db, 1))
    spot = town.spot()
    assert (spot.latitude, spot.longitude, spot.accuracy_m, spot.note) == (None,) * 4
    town.minutes(at(minutes=45), 1)
    assert bodies(town) == ["Ton stationnement finit à 15 h."]


@pytest.mark.parametrize(
    ("arrived", "kept"),
    [
        (at(minutes=-2), False),  # celui qui a mené ici
        (at(hours=3), True),  # un autre, plus tard
    ],
)
def test_erasing_one_trip(town, session_factory, arrived, kept):
    town.park()
    with session_factory() as db:
        trip = Trip(
            vehicle_id=1,
            left_after=naive(arrived - timedelta(minutes=30)),
            arrived_at=naive(arrived),
            distance_km=5,
        )
        db.add(trip)
        db.commit()
        trips.forget_trip(db, trip, VehicleConfig())
    assert (town.spot() is not None) is kept


# --- Routes -----------------------------------------------------------
@pytest.fixture
def car(client, provider):
    provider._connected = True
    client.post("/vehicles", json={"external_id": "demo", "nickname": "Ioniq"})
    client.post("/vehicles/1/status/refresh")
    return client


URL = "/vehicles/1/parking"


def test_noting_a_place(car):
    assert car.get(URL).json() is None
    phone = {"latitude": 46.81, "longitude": -71.21, "accuracy_m": 12.4}
    noted = car.put(URL, json=phone).json()
    assert (noted["latitude"], noted["accuracy_m"]) == (46.81, 12)
    assert (noted["position_source"], noted["position_at"]) == ("phone", noted["parked_at"])
    assert (noted["ends_at"], noted["alerted"], noted["devices"]) == (None, False, 0)
    assert car.put(f"{URL}/note", json={"note": "  P2, rangée C "}).json()["note"] == (
        "P2, rangée C"
    )
    assert car.put(f"{URL}/note", json={"note": " "}).json()["note"] is None
    assert car.delete(URL).status_code == 204
    assert car.get(URL).json() is None


def test_without_the_phone_the_car_gives_its_own_time(car):
    noted = car.put(URL, json={}).json()
    latest = car.get("/vehicles/1/status/latest").json()
    assert (noted["position_source"], noted["latitude"]) == ("car", latest["latitude"])
    assert noted["position_at"] == latest["timestamp"] != noted["parked_at"]
    assert noted["accuracy_m"] is None


def test_the_reminder(car):
    car.put(URL, json={})
    assert car.post(f"{URL}/reminder/extend", json={"minutes": 30}).status_code == 409
    first = car.put(f"{URL}/reminder", json={"minutes": 60, "lead_minutes": 10}).json()
    end = datetime.fromisoformat(first["ends_at"])
    assert end - datetime.fromisoformat(first["alert_at"]) == timedelta(minutes=10)
    longer = car.post(f"{URL}/reminder/extend", json={"minutes": 30}).json()
    assert datetime.fromisoformat(longer["ends_at"]) - end == timedelta(minutes=30)
    cancelled = car.delete(f"{URL}/reminder").json()
    assert (cancelled["ends_at"], cancelled["alert_at"]) == (None, None)
    assert cancelled["position_source"] == "car"
    # Noter une nouvelle place repart à neuf.
    car.put(f"{URL}/reminder", json={"minutes": 60})
    assert car.put(URL, json={}).json()["ends_at"] is None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"minutes": 60, "until": "15:00"},
        {"minutes": 5},
        {"minutes": 1441},
        {"minutes": 60, "lead_minutes": 0},
    ],
)
def test_unclear_reminders_are_refused(car, body):
    car.put(URL, json={})
    assert car.put(f"{URL}/reminder", json=body).status_code == 422


def test_half_a_position_is_refused(car):
    assert car.put(URL, json={"latitude": 46.8}).status_code == 422


def test_nothing_noted(car):
    assert car.delete(URL).status_code == 404
    assert car.put(f"{URL}/reminder", json={"minutes": 60}).status_code == 404


def test_a_car_without_reminders_is_refused(car):
    """Le rappel ne partirait jamais : mieux vaut le dire."""
    car.post("/vehicles", json={"nickname": "Ajoutée à la main"})
    assert car.put("/vehicles/2/parking", json={}).status_code == 422


# --- Boutons de l'alerte ----------------------------------------------
@pytest.fixture
def button(car, session_factory):
    car.put(URL, json={})
    car.put(f"{URL}/reminder", json={"minutes": 60})
    with session_factory() as db:
        token = parking.claim_alert(db, db.get(ParkingSpot, 1))

    def press(action, token=token):
        # Le téléphone verrouillé n'a pas la clé d'API.
        headers = {"X-API-Key": "", "X-Parking-Token": token}
        return car.post("/parking/alert", json={"action": action}, headers=headers)

    return press


def test_extending_from_the_alert(car, button):
    before = car.get(URL).json()
    assert before["alerted"] is True
    answer = button("extend")
    assert answer.status_code == 200
    after = car.get(URL).json()
    assert datetime.fromisoformat(after["ends_at"]) - datetime.fromisoformat(
        before["ends_at"]
    ) == timedelta(minutes=30)
    assert after["alerted"] is False
    assert answer.json()["title"].startswith("Rappel repoussé à ")
    assert button("extend").status_code == 401  # une seule fois


def test_cancelling_from_the_alert(car, button):
    assert button("cancel").json()["title"] == "Rappel annulé"
    assert car.get(URL).json()["ends_at"] is None
    assert button("extend").status_code == 401


@pytest.mark.parametrize("token", ["", "autre", "cle-de-test-assez-longue"])
def test_any_other_token_is_refused(car, button, token):
    assert button("extend", token).status_code == 401


def test_the_token_opens_nothing_else(car, button, session_factory):
    with session_factory() as db:
        spot = db.get(ParkingSpot, 1)
        token = parking.claim_alert(db, spot)
        assert token is None  # déjà partie
        assert len(spot.action_hash) == 64
    headers = {"X-API-Key": "", "X-Parking-Token": "x"}
    assert car.get(URL, headers=headers).status_code == 401
    assert car.post("/vehicles/1/commands/unlock", headers=headers).status_code == 401


def test_the_export_leaves_the_button_out(car, button, session_factory):
    with session_factory() as db:
        fingerprint = db.get(ParkingSpot, 1).action_hash
    archive = zipfile.ZipFile(
        io.BytesIO(car.get("/admin/export", headers=ADMIN_HEADERS).content)
    )
    assert "parking_spots.json" in archive.namelist()
    assert fingerprint not in archive.read("parking_spots.json").decode()


def test_a_changed_reminder_cancels_the_buttons(car, button):
    car.post(f"{URL}/reminder/extend", json={"minutes": 30})
    assert button("cancel").status_code == 401


def test_deleting_the_car_deletes_its_place(car, session_factory):
    car.put(URL, json={})
    with session_factory() as db:
        db.delete(db.get(Vehicle, 1))
        db.commit()
        assert db.get(ParkingSpot, 1) is None
