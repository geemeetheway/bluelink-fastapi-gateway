from datetime import datetime, timedelta

import pytest

from app.db.models.history import DailyDriving
from app.db.models.vehicle_status import VehicleStatus
from app.services import arrival, history
from app.services.assistant import Intent, NotUnderstood, understand
from tests.test_automations import TORONTO

FIVE = datetime(2027, 1, 2, 17, 5, 40, tzinfo=TORONTO)


def plain(text):
    return text.replace("\u00a0", " ")


@pytest.fixture
def car(client, session_factory, monkeypatch):
    """77,4 kWh à 60 %, et 20 kWh aux 100 km : 26 % par 100 km."""
    client.post("/vehicles", json={"external_id": "a", "nickname": "Ioniq"})
    with session_factory() as db:
        now = datetime(2027, 1, 2, 12)
        db.add(VehicleStatus(vehicle_id=1, timestamp=now, battery_level=60))
        for ago in range(1, 5):
            day = history.local_today() - timedelta(days=ago)
            db.add(DailyDriving(vehicle_id=1, day=day, distance_km=50, energy_kwh=10))
        db.commit()

    class Car:
        now = FIVE

        def prepare(self, distance=50, duration=33, **options):
            with session_factory() as db:
                found = arrival.prepare(db, 1, distance, duration, self.now, **options)
            return found.model_copy(update={"message": plain(found.message)})

        def destinations(self, *places):
            config = client.get("/vehicles/1/settings").json()
            config["destinations"] = [
                {"name": name, "distance_km": 50, "duration_minutes": minutes}
                for name, minutes in places
            ]
            assert client.put("/vehicles/1/settings", json=config).status_code == 200

        def say(self, text):
            answer = client.post("/assistant/say", json={"text": text}).json()
            share = answer["share"]
            return {
                **answer,
                "message": plain(answer["message"]),
                "share": share and plain(share),
            }

        def forget_driving(self):
            with session_factory() as db:
                db.query(DailyDriving).delete()
                db.commit()

    return Car()


# --- Message ----------------------------------------------------------
def test_the_message(car):
    found = car.prepare()
    assert found.message == (
        "Je pars maintenant. J'arrive vers 17 h 40, avec environ 47 % de batterie. "
        "Calculé à 17 h 05."
    )
    assert found.arrives_at == datetime(2027, 1, 2, 17, 40, tzinfo=TORONTO)
    assert found.arrival_level == 47


def test_leaving_later_gives_a_time_and_not_a_delay(car):
    """« Dans 15 minutes », lu plus tard, tromperait."""
    message = car.prepare(leave_in=15).message
    assert message.startswith("Je pars vers 17 h 20. J'arrive vers 17 h 55,")
    assert message.endswith("Calculé à 17 h 05.")


@pytest.mark.parametrize(
    ("duration", "arrives"),
    [(30, "17 h 35"), (31, "17 h 40"), (35, "17 h 40"), (36, "17 h 45"), (415, "minuit")],
)
def test_the_time_is_rounded_up(car, duration, arrives):
    assert f"vers {arrives}," in car.prepare(duration=duration).message


def test_the_destination_is_only_named_on_request(car):
    assert "direction" not in car.prepare().message
    assert car.prepare(place="Chalet").message.startswith(
        "Je pars maintenant, direction Chalet. J'arrive"
    )


def test_the_battery_can_be_left_out(car):
    found = car.prepare(with_battery=False)
    assert found.message == "Je pars maintenant. J'arrive vers 17 h 40. Calculé à 17 h 05."


def test_without_enough_battery_or_data(car):
    far = car.prepare(distance=400)
    assert far.arrival_level < 0
    assert "%" not in far.message
    assert car.prepare(distance=232).arrival_level == 0
    assert "environ 0 %" in car.prepare(distance=232).message
    car.forget_driving()
    unknown = car.prepare()
    assert unknown.arrival_level is None
    assert "%" not in unknown.message


def test_times_and_percentages_stay_on_one_line(car, session_factory):
    with session_factory() as db:
        message = arrival.prepare(db, 1, 50, 33, FIVE).message
    assert "17\u00a0h\u00a040" in message
    assert "47\u00a0%" in message


# --- Route ------------------------------------------------------------
def test_the_route(car, client):
    asked = {"distance_km": 50, "duration_minutes": 40, "leave_in": 10}
    body = client.get("/vehicles/1/arrival", params=asked).json()
    arrives = datetime.fromisoformat(body["arrives_at"])
    wait = arrives - datetime.now(TORONTO)
    assert timedelta(minutes=49) < wait <= timedelta(minutes=55)
    assert "batterie" in body["message"]
    quiet = {**asked, "battery": False, "place": "Travail"}
    message = client.get("/vehicles/1/arrival", params=quiet).json()["message"]
    assert "batterie" not in message
    assert "direction Travail" in message


@pytest.mark.parametrize(
    "wrong", [{"duration_minutes": 0}, {"distance_km": 0}, {"leave_in": -1}]
)
def test_impossible_values(car, client, wrong):
    asked = {"distance_km": 50, "duration_minutes": 40, **wrong}
    assert client.get("/vehicles/1/arrival", params=asked).status_code == 422


def test_destinations_saved_before_have_no_duration(client):
    client.post("/vehicles", json={"external_id": "a"})
    config = client.get("/vehicles/1/settings").json()
    config["destinations"] = [{"name": "Travail", "distance_km": 12}]
    saved = client.put("/vehicles/1/settings", json=config).json()
    assert saved["destinations"][0]["duration_minutes"] is None


# --- À la voix --------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("À quelle heure j'arrive au chalet ?", Intent.ARRIVAL),
        ("Dis-moi quand j'arrive au travail", Intent.ARRIVAL),
        ("Préviens Marie que j'arrive", Intent.ARRIVAL),
        ("Combien de batterie en arrivant au chalet", Intent.ARRIVAL),
        ("Partage mon heure d'arrivée", Intent.ARRIVAL),
        ("Je vais être rendu quand au travail", Intent.ARRIVAL),
        # Une commande reste une commande.
        ("Chauffe l'auto, j'arrive", Intent.CLIMATE_START),
        ("Débarre les portes, j'arrive", Intent.UNLOCK),
        ("Combien de batterie", Intent.BATTERY),
        ("Est-ce que les portes sont barrées", Intent.DOORS),
    ],
)
def test_understanding_the_arrival(text, intent):
    assert understand(text) is intent


@pytest.mark.parametrize("text", ["Je n'arrive pas à ouvrir", "Je n'arrive plus"])
def test_not_managing_is_not_arriving(text):
    with pytest.raises(NotUnderstood):
        understand(text)


def test_asking_aloud(car):
    car.destinations(("Chalet", 90), ("Chalet de Marie", 30), ("Travail", 20))
    answer = car.say("à quelle heure j'arrive au chalet de Marie")
    assert answer["ok"]
    assert answer["message"].startswith("Chalet de Marie : arrivée vers ")
    assert "47 % de batterie" in answer["message"]
    assert answer["share"].startswith("Je pars maintenant. J'arrive vers ")
    assert "Marie" not in answer["share"]
    later = car.say("j'arrive quand au travail si je pars dans 45 minutes")
    assert later["share"].startswith("Je pars vers ")


def test_asking_aloud_without_saying_where(car):
    assert "Ajoute d'abord une destination" in car.say("quand est-ce que j'arrive")["message"]
    car.destinations(("Chalet", 90))
    assert car.say("quand est-ce que j'arrive")["ok"]
    car.destinations(("Chalet", 90), ("Travail", 20))
    answer = car.say("quand est-ce que j'arrive")
    assert (answer["ok"], answer["share"]) == (False, None)
    assert "Chalet, Travail" in answer["message"]


def test_asking_aloud_without_a_duration(car):
    car.destinations(("Travail", None))
    answer = car.say("à quelle heure j'arrive au travail")
    assert not answer["ok"]
    assert "durée" in answer["message"]


def test_aloud_a_charge_on_the_way_is_told_to_the_driver_only(car, client):
    car.destinations(("Loin", 300))
    config = client.get("/vehicles/1/settings").json()
    config["destinations"][0]["distance_km"] = 400
    client.put("/vehicles/1/settings", json=config)
    answer = car.say("quand est-ce que j'arrive")
    assert "recharger en route" in answer["message"]
    assert "recharger" not in answer["share"]
