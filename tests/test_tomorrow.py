import io
import json
import zipfile
from datetime import date, datetime, timedelta

import pytest
from conftest import ADMIN_HEADERS
from pydantic import ValidationError

from app.db.models.history import DailyDriving, Prediction
from app.schemas.history import Tomorrow, VehicleConfig
from app.services import retention, tomorrow, vehicle_settings, vehicles, weather
from app.services.telematics.base import TelematicsError
from tests.test_automations import TORONTO, world  # noqa: F401

# Lundi soir. Demain est un mardi.
EIGHT_PM = datetime(2026, 12, 28, 20, 0, tzinfo=TORONTO)
TUESDAY = date(2026, 12, 29)
HOME = {"latitude": 46.8, "longitude": -71.2}


@pytest.fixture
def car(world, session_factory, monkeypatch):  # noqa: F811
    """
    77,4 kWh et 20 kWh aux 100 km : 100 km prennent 26 %. 60 km chaque jour de semaine
    depuis dix semaines, rien la fin de semaine. Il fera −8 °C.
    """
    sky = {"mean": -8.0, "asked": []}

    def mean_on(latitude, longitude, day):
        sky["asked"].append(day)
        return sky["mean"]

    monkeypatch.setattr(weather, "mean_on", mean_on)
    with session_factory() as db:
        for ago in range(1, 71):
            day = TUESDAY - timedelta(days=ago)
            if day.weekday() < 5 and ago > 1:
                db.add(driven(day, 60))
        db.commit()

    class Car:
        tonight = {"is_plugged": False, "battery_level": 60, **HOME}

        def configure(self, **config):
            base = {"weather_enabled": True, "home_latitude": 46.8, "home_longitude": -71.2}
            world.configure(**{**base, **config})

        def predict(self, now=EIGHT_PM, destination=None, **values):
            with session_factory() as db:
                latest = vehicles.get_latest_status(db, 1)
                for name, value in values.items():
                    setattr(latest, name, value)
                config = vehicle_settings.get_config(db, 1)
                return tomorrow.predict(db, 1, config, latest, now, destination)

        def drive(self, *rows):
            with session_factory() as db:
                for row in rows:
                    db.query(DailyDriving).filter_by(day=row.day).delete()
                    db.add(row)
                db.commit()

        def forget(self, *where):
            with session_factory() as db:
                db.query(DailyDriving).filter(*where).delete()
                db.commit()

        def predictions(self):
            with session_factory() as db:
                return db.query(Prediction).order_by(Prediction.day).all()

        def saved(self, *rows):
            with session_factory() as db:
                db.add_all(rows)
                db.commit()

    car = Car()
    car.sky, car.world = sky, world
    car.configure()
    world.reading(EIGHT_PM - timedelta(hours=1), **car.tonight)
    world.car.charge = car.tonight
    return car


def driven(day, distance, per_100=20.0, temperature=-8.0):
    return DailyDriving(
        vehicle_id=1,
        day=day,
        distance_km=distance,
        energy_kwh=distance * per_100 / 100,
        temperature_c=temperature,
    )


# --- La réponse -------------------------------------------------------
def test_an_ordinary_tuesday(car):
    found = car.predict()
    assert (found.day, found.verdict, found.missing) == (TUESDAY, "enough", None)
    assert (found.distance_km, found.distance_basis, found.days_known) == (60, "weekday", 10)
    assert (found.temperature_c, found.basis, found.per_100_km) == (-8, "temperature", 20)
    assert found.energy_kwh == 12
    # 11 heures à 1 % par jour : la perte à l'arrêt n'est pas encore connue.
    assert (found.night_loss, found.morning_level, found.return_level) == (0.5, 60, 44)
    assert car.sky["asked"] == [TUESDAY]


@pytest.mark.parametrize(
    ("level", "verdict"),
    [(35, "tight"), (36, "enough"), (26, "tight"), (25, "plug"), (5, "plug")],
)
def test_the_reserve_and_the_margin(car, level, verdict):
    """15,5 % pour rouler, 0,5 % perdus la nuit, 10 % de réserve, puis 10 % de marge."""
    assert car.predict(battery_level=level).verdict == verdict


def test_plugged_in_it_will_be_charged(car):
    found = car.predict(battery_level=20, is_plugged=True, charge_limit_ac=80)
    assert (found.verdict, found.morning_level, found.return_level) == ("enough", 80, 64)
    # Une batterie déjà au-dessus de la limite ne baisse pas.
    assert (
        car.predict(battery_level=90, is_plugged=True, charge_limit_ac=80).morning_level == 90
    )
    # Tard le soir, la nuit ne suffit plus : 5 heures à 7,2 kW.
    late = EIGHT_PM + timedelta(hours=6)
    assert car.predict(late, battery_level=20, is_plugged=True).morning_level == 56


def test_the_limit_must_go_up(car):
    car.drive(*[driven(TUESDAY - timedelta(weeks=w), 280) for w in range(1, 11)])
    found = car.predict(charge_limit_ac=80)
    assert (found.verdict, found.charge_to) == ("raise", 85)
    plugged = car.predict(is_plugged=True, charge_limit_ac=80)
    assert (plugged.verdict, plugged.charge_to) == ("raise", 85)
    assert car.predict(charge_limit_ac=90).verdict == "plug"


def test_too_far_for_one_charge(car):
    car.drive(*[driven(TUESDAY - timedelta(weeks=w), 380) for w in range(1, 11)])
    found = car.predict()
    assert (found.verdict, found.charge_to) == ("short", None)
    assert found.return_level < 0


# --- La distance ------------------------------------------------------
def test_four_times_out_of_five(car):
    distances = (80, 20, 300, 40, 50, 60, 70, 10, 200, 30)
    weeks = enumerate(distances, start=1)
    car.drive(*[driven(TUESDAY - timedelta(weeks=w), km) for w, km in weeks])
    assert car.predict().distance_km == 80  # 300 et 200 dépassent


def test_a_day_without_driving_counts(car):
    saturday = EIGHT_PM + timedelta(days=4)
    found = car.predict(saturday)
    assert found.day.weekday() == 5
    assert (found.distance_km, found.verdict) == (0, "enough")


def test_few_weeks_known_use_similar_days(car):
    car.forget(DailyDriving.day < TUESDAY - timedelta(days=20))
    found = car.predict()
    assert (found.distance_basis, found.days_known) == ("workdays", 13)
    assert car.predict(EIGHT_PM + timedelta(days=4)).distance_basis == "weekend"


def test_today_does_not_count(car):
    """Lundi, 200 km déjà faits : ce n'est pas un lundi complet, ni un mardi."""
    car.forget(DailyDriving.day < TUESDAY - timedelta(days=20))
    car.drive(driven(TUESDAY - timedelta(days=1), 900))
    found = car.predict()
    assert found.days_known == 13
    assert found.distance_km == 60


def test_only_the_last_weeks_count(car):
    car.drive(*[driven(TUESDAY - timedelta(weeks=w), 300) for w in range(13, 40)])
    assert car.predict().distance_km == 60


def test_after_midnight_it_is_still_the_same_tomorrow(car):
    assert car.predict(EIGHT_PM + timedelta(hours=7)).day == TUESDAY
    assert car.predict(EIGHT_PM + timedelta(hours=8)).day == TUESDAY + timedelta(days=1)


def test_a_destination(car):
    places = [{"name": "Chalet", "distance_km": 110}]
    car.configure(destinations=places)
    found = car.predict(destination="Chalet")
    assert (found.distance_km, found.distance_basis) == (220, "destination")
    assert found.destination == "Chalet"
    assert car.predict().distance_km == 60
    # Choisie pour demain seulement
    for day, distance in ((TUESDAY, 220), (TUESDAY - timedelta(days=1), 60)):
        choice = {"day": day.isoformat(), "destination": "Chalet"}
        car.configure(destinations=places, tomorrow=choice)
        assert car.predict().distance_km == distance
    car.configure(destinations=places, tomorrow={"day": str(TUESDAY), "destination": "Chalet"})
    assert car.predict(destination="").distance_km == 60
    car.configure(tomorrow={"day": str(TUESDAY), "destination": "Retirée"})
    assert car.predict().distance_km == 60


# --- La consommation --------------------------------------------------
def test_without_the_weather_the_last_month_counts(car):
    for ago in range(31, 71):
        day = TUESDAY - timedelta(days=ago)
        car.drive(driven(day, 60, per_100=14, temperature=15))
    car.sky["mean"] = None
    found = car.predict()
    assert (found.basis, found.per_100_km, found.temperature_c) == ("recent", 20, None)
    car.configure(weather_enabled=False, plug_reminder={"below_c": None})
    car.sky["asked"].clear()
    assert car.predict().basis == "recent"
    assert car.sky["asked"] == []


# --- Rien à dire ------------------------------------------------------
def test_no_answer_without_enough_data(car, session_factory):
    assert car.predict(battery_level=None).missing == "level"
    car.drive(*[driven(TUESDAY - timedelta(days=d), 0) for d in range(2, 71)])
    assert car.predict().missing == "consumption"
    car.forget(DailyDriving.day < TUESDAY - timedelta(days=4))
    found = car.predict()
    assert (found.missing, found.verdict, found.distance_km) == ("distance", None, None)
    with session_factory() as db:
        nothing = tomorrow.predict(db, 1, VehicleConfig(), None, EIGHT_PM)
        assert nothing.missing == "level"
        tomorrow.save(db, 1, nothing)
    assert car.predictions() == []


# --- Prévu et réel ----------------------------------------------------
def prediction(day, per_100=20.0, distance=60):
    return Prediction(
        vehicle_id=1,
        day=day,
        made_at=datetime(2026, 12, 1),
        distance_km=distance,
        energy_kwh=distance * per_100 / 100,
        per_100_km=per_100,
        morning_level=60,
        return_level=44,
    )


def test_learns_from_its_mistakes(car):
    """Depuis deux semaines, la voiture prend 10 % de plus que prévu."""
    days = [TUESDAY - timedelta(days=d) for d in range(2, 16)]
    days = [day for day in days if day.weekday() < 5]
    car.saved(*[prediction(day, per_100=18.2) for day in days[:4]])
    assert car.predict().correction == 1
    car.saved(prediction(days[4], per_100=18.2))
    found = car.predict()
    assert found.correction == 1.1
    assert (found.per_100_km, found.energy_kwh) == (20, 13.2)


@pytest.mark.parametrize(("announced", "correction"), [(5, 1.2), (60, 0.85)])
def test_a_correction_stays_reasonable(car, announced, correction):
    days = [TUESDAY - timedelta(weeks=w) for w in range(1, 7)]
    car.saved(*[prediction(day, per_100=announced) for day in days])
    assert car.predict().correction == correction


def test_days_without_driving_teach_nothing(car):
    saturdays = [TUESDAY - timedelta(days=3 + 7 * w) for w in range(8)]
    car.saved(*[prediction(day, per_100=10) for day in saturdays])
    assert car.predict().correction == 1


def test_very_short_days_teach_nothing(car):
    """Quelques kilomètres, surtout du chauffage : rien à en tirer."""
    days = [TUESDAY - timedelta(weeks=w) for w in range(1, 9)]
    car.drive(*[driven(day, 3, per_100=60) for day in days])
    car.saved(*[prediction(day) for day in days])
    assert car.predict().correction == 1


def test_the_evening_prediction_is_kept_once(car):
    for minute in range(0, 180, 20):
        car.world.tick(EIGHT_PM + timedelta(minutes=minute))
    [row] = car.predictions()
    assert (row.day, row.distance_km, row.energy_kwh) == (TUESDAY, 60, 12)
    assert (row.morning_level, row.return_level, row.per_100_km) == (60, 44, 20)
    assert (car.world.alerts, car.world.car.wakes) == ([], 0)


def test_not_predicted_too_early_nor_too_late(car):
    car.world.tick(EIGHT_PM - timedelta(minutes=1))
    car.world.tick(EIGHT_PM + timedelta(hours=2))
    assert car.predictions() == []


# --- L'alerte du soir -------------------------------------------------
def evening(car, level, plugged=False, place=HOME, **rule):
    car.configure(plug_reminder={"enabled": True, "when": "tomorrow", "below_c": None, **rule})
    car.tonight = {"is_plugged": plugged, "battery_level": level, **place}
    car.world.reading(EIGHT_PM - timedelta(minutes=5), **car.tonight)
    car.world.car.charge = car.tonight
    for minute in range(0, 180, 10):
        car.world.tick(EIGHT_PM + timedelta(minutes=minute))
    return car.world.alerts


def test_told_to_plug_in_for_tomorrow(car):
    assert evening(car, 20) == [
        "Branche ton auto : la batterie est à 20 %. Demain, environ 60 km à −8 °C : elle "
        "reviendrait avec environ 4 %. Relevé de 20 h."
    ]
    assert len(car.predictions()) == 1


def test_silent_when_it_is_enough(car):
    """À 45 %, l'ancienne règle aurait parlé."""
    assert evening(car, 45) == []


def test_told_anyway_on_request(car):
    assert evening(car, 60, also_fine=True) == [
        "Ça suffit pour demain : environ 60 km à −8 °C, et elle reviendrait avec environ "
        "44 %. Relevé de 20 h."
    ]


@pytest.mark.parametrize(
    "silent",
    [
        {"level": 20, "plugged": True},
        {"level": 20, "place": {"latitude": 46.9, "longitude": -71.2}},
        {"level": None},
    ],
)
def test_nothing_to_do(car, silent):
    assert evening(car, **silent) == []


@pytest.mark.parametrize("also_fine", [False, True])
def test_plugged_in_and_just_enough(car, also_fine):
    """Il n'y a rien de plus à faire ce soir."""
    car.drive(*[driven(TUESDAY - timedelta(weeks=w), 240) for w in range(1, 11)])
    assert car.predict(is_plugged=True, charge_limit_ac=80).verdict == "tight"
    place = {**HOME, "charge_limit_ac": 80}
    alerts = evening(car, 60, plugged=True, place=place, also_fine=also_fine)
    assert len(alerts) == also_fine
    if also_fine:
        assert alerts[0].startswith("C'est juste pour demain : environ 240 km")


def test_plugged_in_but_too_far(car):
    car.drive(*[driven(TUESDAY - timedelta(weeks=w), 380) for w in range(1, 11)])
    [alert] = evening(car, 60, plugged=True)
    assert alert.startswith("Prévois une recharge en route demain : environ 380 km")


@pytest.mark.parametrize(("level", "told"), [(34, True), (60, False)])
def test_without_a_prediction_the_level_decides(car, level, told):
    car.forget()
    alerts = evening(car, level)
    assert bool(alerts) is told
    if told:
        assert "Pas encore assez de données pour prévoir demain." in alerts[0]


def test_plugged_in_at_the_last_moment(car):
    car.configure(plug_reminder={"enabled": True, "when": "tomorrow", "below_c": None})
    car.world.reading(EIGHT_PM - timedelta(minutes=5), **{**car.tonight, "battery_level": 20})
    car.world.car.charge = {**car.tonight, "battery_level": 20, "is_plugged": True}
    car.world.tick(EIGHT_PM)
    assert car.world.alerts == []


def test_hyundai_not_answering_changes_nothing(car):
    car.world.car.error = TelematicsError("rien")
    [alert] = evening(car, 20)
    assert alert.endswith("Relevé de 19 h 55.")


def result(**values):
    base = {
        "day": TUESDAY,
        "reserve_percent": 10,
        "level": 30,
        "distance_km": 60,
        "return_level": 14,
        "temperature_c": -8,
    }
    return tomorrow.sentence(Tomorrow(**{**base, **values}))


def test_every_sentence():
    assert result(verdict="tight") == (
        "Branche ton auto si tu peux : la batterie est à 30 %. Demain, environ 60 km à "
        "−8 °C : elle reviendrait avec environ 14 %."
    )
    assert result(verdict="tight", plugged=True).startswith("C'est juste pour demain :")
    assert "il manquerait environ 5 %" in result(verdict="plug", return_level=-5)
    assert result(verdict="raise", charge_to=90).startswith(
        "Branche ton auto et monte la limite de recharge à 90 % : la batterie est à 30 %."
    )
    assert result(verdict="raise", charge_to=90, plugged=True).startswith("Monte la limite")
    assert result(verdict="enough", distance_km=0) == (
        "Ça suffit pour demain : d'habitude, tu roules peu le mardi."
    )
    assert "°C" not in result(verdict="plug", temperature_c=None)


def test_the_cold_condition_is_only_for_the_level(world):  # noqa: F811
    VehicleConfig(plug_reminder={"enabled": True, "when": "tomorrow"})
    with pytest.raises(ValidationError):
        VehicleConfig(plug_reminder={"enabled": True})


# --- Page, exportation, conservation ----------------------------------
def test_the_page(car, client):
    now = datetime.now(TORONTO)
    day = tomorrow.target_day(now)
    car.drive(*[driven(day - timedelta(days=d), 40) for d in range(2, 80)])
    car.saved(
        prediction(day - timedelta(days=2)),
        prediction(day - timedelta(days=1)),
        prediction(day - timedelta(days=100)),
    )
    body = client.get("/vehicles/1/tomorrow").json()
    assert (body["day"], body["distance_km"]) == (day.isoformat(), 40)
    # La journée en cours n'est pas finie.
    assert [item["day"] for item in body["past"]] == [
        (day - timedelta(days=2)).isoformat(),
        (day - timedelta(days=100)).isoformat(),
    ]
    assert body["past"][0] == {
        "day": (day - timedelta(days=2)).isoformat(),
        "distance_km": 60,
        "energy_kwh": 12,
        "actual_distance_km": 40,
        "actual_energy_kwh": 8,
    }
    assert body["past"][1]["actual_distance_km"] == 0


def test_export_and_retention(car, client, session_factory):
    car.saved(prediction(date(2020, 1, 1)), prediction(date.today()))
    archive = client.get("/admin/export", headers=ADMIN_HEADERS).content
    names = zipfile.ZipFile(io.BytesIO(archive))
    assert len(json.loads(names.read("predictions.json"))) == 2
    with session_factory() as db:
        kept = retention.get_retention(db).model_copy(update={"readings_days": 365})
        retention.save_retention(db, kept)
        retention.purge(db)
    assert [row.day for row in car.predictions()] == [date.today()]
