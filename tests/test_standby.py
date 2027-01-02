from datetime import UTC, date, datetime, timedelta

import pytest

from app.db.models.history import DailyDriving, Operation
from app.db.models.vehicle import Vehicle
from app.schemas.history import VehicleConfig
from app.services import history, standby, vehicle_settings
from app.services.standby import Reading, Stay
from tests.test_automations import TORONTO, world  # noqa: F401

SIX_PM = datetime(2026, 12, 28, 18, 0, tzinfo=TORONTO)
START = datetime(2026, 12, 28, 23, 0)


def reading(hours, level, odometer=1000.0, resting=True, climate_on=False):
    return Reading(START + timedelta(hours=hours), level, odometer, resting, climate_on)


def stays(*readings, climate=()):
    started = [START + timedelta(hours=hours) for hours in climate]
    return standby.find_stays(list(readings), started)


def parked(days, loss, temperature=10.0, spells=1):
    return Stay(
        odometer_km=1,
        started_at=START,
        ended_at=START + timedelta(days=days),
        first_level=80,
        last_level=80 - loss,
        loss=loss,
        rest=timedelta(days=days),
        spells=spells,
        temperature_c=temperature,
    )


# --- Ce qui compte comme une perte ------------------------------------
def test_a_loss_between_two_readings_at_the_same_place():
    [stay] = stays(reading(0, 80), reading(12, 79), reading(24, 77))
    assert (stay.loss, stay.days, stay.spells) == (3, 1, 1)
    assert (stay.first_level, stay.last_level) == (80, 77)


def test_driving_separates_the_stays():
    found = stays(
        reading(0, 80), reading(10, 79), reading(11, 70, 1030.0), reading(20, 70, 1030.0)
    )
    assert [(stay.odometer_km, stay.loss) for stay in found] == [(1000, 1), (1030, 0)]


def test_plugged_in_is_not_at_rest():
    [stay] = stays(
        reading(0, 80),
        reading(5, 79),
        reading(6, 79, resting=False),
        reading(20, 74, resting=False),
        reading(21, 74),
        reading(30, 73),
    )
    assert (stay.loss, stay.rest) == (2, timedelta(hours=14))
    assert stay.spells == 2


def test_a_charge_nobody_saw_is_not_a_negative_loss():
    [stay] = stays(reading(0, 50), reading(10, 49), reading(20, 80), reading(30, 79))
    assert (stay.loss, stay.rest) == (2, timedelta(hours=20))


def test_the_gauge_going_up_a_little_counts():
    [stay] = stays(reading(0, 80), reading(10, 79), reading(20, 80))
    assert stay.loss == 0


@pytest.mark.parametrize(
    ("middle", "climate"),
    [
        # Démarrée par l'application, entre deux relevés ou juste avant le premier
        (reading(5, 75), [2]),
        (reading(5, 75), [-0.5]),
        # Démarrée ailleurs : la voiture le dit.
        (reading(5, 75, climate_on=True), []),
    ],
)
def test_remote_climate_is_left_out(middle, climate):
    last = [reading(12, 75), reading(20, 75)]
    [stay] = stays(reading(0, 80), middle, *last, climate=climate)
    assert stay.climate
    assert stay.loss == 0


def test_an_older_climate_session_changes_nothing():
    [stay] = stays(reading(0, 80), reading(5, 78), climate=[-1, 5])
    assert (stay.loss, stay.climate) == (2, False)


def test_a_single_reading_says_nothing():
    assert stays(reading(0, 80), reading(1, 70, 1030.0)) == []


# --- Ce qui est normal ------------------------------------------------
def test_the_normal_loss_follows_the_temperature():
    known = [parked(4, 2, 15), parked(4, 2, 12), parked(4, 8, -15), parked(4, 8, -12)]
    assert standby.normal_rate(known, 14) == 0.5
    assert standby.normal_rate(known, -14) == 2
    # Rien de semblable, ou température inconnue : toutes les journées
    assert standby.normal_rate(known, 35) == 1.25
    assert standby.normal_rate(known, None) == 1.25


def test_too_little_time_parked():
    assert standby.normal_rate([parked(2.9, 1)], 10) is None
    assert standby.normal_rate([parked(3, 1)], 10) == pytest.approx(1 / 3)
    assert standby.normal_rate([parked(3, -2)], 10) == 0


def test_a_stay_is_not_its_own_reference():
    long = parked(5, 5)
    assert standby.normal_rate([long, parked(4, 0)], 10, but=long) == 0


def test_a_past_problem_does_not_become_normal():
    usual = [parked(3, 1), parked(3, 2)]
    assert standby.normal_rate([*usual, parked(2, 20)], 10) == 0.5


@pytest.mark.parametrize(
    ("stay", "normal", "expected"),
    [
        (parked(0.5, 1), 0.5, False),  # l'arrondi
        (parked(0.5, 2), 0, False),
        (parked(0.5, 3), 0, True),
        (parked(0.5, 4), 0.5, True),
        (parked(0.5, 4, -10), 0.5, False),  # le froid fait baisser la jauge
        (parked(0.5, 4, None), 0.5, False),
        (parked(0.5, 6, -10), 0.5, True),
        (parked(7, 6), 0.5, False),
        (parked(7, 7), 0.5, True),
        (parked(7, 7), 1, False),
        (parked(1, 4, spells=2), 0.5, False),
    ],
)
def test_what_is_unusual(stay, normal, expected):
    assert standby.is_unusual(stay, normal) is expected


# --- Alerte -----------------------------------------------------------
@pytest.fixture
def home(world, session_factory):  # noqa: F811
    """Trois nuits tranquilles, puis un nouveau stationnement à 18 h, à 80 %."""

    def read(at, level, odometer=1000.0, temperature=8.0, **values):
        status = world.reading(at, battery_level=level, odometer_km=odometer, **values)
        with session_factory() as db:
            day = at.astimezone(TORONTO).date()
            if not db.query(DailyDriving).filter_by(day=day).first():
                row = DailyDriving(
                    vehicle_id=1,
                    day=day,
                    distance_km=0,
                    energy_kwh=0,
                    temperature_c=temperature,
                )
                db.add(row)
                db.commit()
        world.after(status, at)

    for index in range(4):
        evening = SIX_PM - timedelta(days=10 - index * 2)
        read(evening, 70, 900.0 + index)
        read(evening + timedelta(days=1), 70, 900.0 + index)
    world.read = read
    world.configure(alert_standby=True)
    read(SIX_PM, 80)
    return world


def test_an_unusual_loss_is_told_once(home):
    home.read(SIX_PM + timedelta(hours=6), 78)
    assert home.alerts == []
    home.read(SIX_PM + timedelta(hours=12), 76)
    assert home.alerts == [
        "La batterie a perdu 4 % en 12 heures sans rouler. D'habitude, elle ne perd presque "
        "rien. Vérifie ce qui est resté branché ou allumé dans l'auto."
    ]
    home.read(SIX_PM + timedelta(hours=20), 70)
    home.read(SIX_PM + timedelta(days=2), 60)
    assert len(home.alerts) == 1
    # Un autre stationnement a droit à la sienne.
    home.read(SIX_PM + timedelta(days=3), 50, 1040.0)
    home.read(SIX_PM + timedelta(days=5), 40, 1040.0)
    assert len(home.alerts) == 2
    assert "10 % en 2 jours" in home.alerts[1]


def test_the_usual_loss_is_told(home):
    home.read(SIX_PM - timedelta(days=1), 90, 950.0)
    home.read(SIX_PM - timedelta(hours=1), 88, 950.0)
    home.read(SIX_PM + timedelta(hours=12), 74)
    assert "D'habitude, c'est environ 0,4 % par jour." in home.alerts[0]


def test_silent_when_normal_or_off(home):
    home.read(SIX_PM + timedelta(hours=12), 79)
    home.configure(alert_standby=False)
    home.read(SIX_PM + timedelta(hours=24), 60)
    assert home.alerts == []


def test_silent_after_leaving(home):
    """La perte se voit, mais la voiture roule déjà."""
    home.configure(alert_standby=False)
    home.read(SIX_PM + timedelta(hours=12), 70)
    home.configure(alert_standby=True)
    home.read(SIX_PM + timedelta(hours=13), 65, 1020.0)
    assert home.alerts == []


def operation(at, kind, name=None, result="success"):
    at = at.astimezone(UTC).replace(tzinfo=None)
    return Operation(vehicle_id=1, at=at, kind=kind, name=name, source="auto", result=result)


@pytest.mark.parametrize(("wakes", "told"), [(2, False), (3, True)])
def test_our_own_wakes_are_a_possible_cause(home, session_factory, wakes, told):
    with session_factory() as db:
        for index in range(wakes):
            db.add(operation(SIX_PM + timedelta(hours=index + 1), "wake"))
        db.add(operation(SIX_PM - timedelta(hours=1), "wake"))
        db.add(operation(SIX_PM + timedelta(hours=1), "read"))
        db.commit()
    home.read(SIX_PM + timedelta(hours=12), 75)
    assert (f"réveillée {wakes} fois" in home.alerts[0]) is told


@pytest.mark.parametrize(("result", "alerts"), [("success", 0), ("failed", 1)])
def test_our_own_climate_is_not_a_problem(home, session_factory, result, alerts):
    with session_factory() as db:
        db.add(operation(SIX_PM + timedelta(hours=1), "command", "climate_start", result))
        db.commit()
    home.read(SIX_PM + timedelta(hours=12), 75)
    assert len(home.alerts) == alerts


def test_it_never_wakes_the_car(home):
    home.read(SIX_PM + timedelta(hours=12), 70)
    assert home.car.wakes == 0


# --- Page -------------------------------------------------------------
def test_the_page(home, client):
    home.read(SIX_PM + timedelta(hours=12), 76)
    body = client.get("/vehicles/1/history/standby").json()
    assert (body["percent_per_day"], body["kwh_per_day"]) == (0, 0)
    assert body["parked_days"] == 4.5
    assert body["bands"] == [{"label": "0 à 10 °C", "percent_per_day": 0}]
    last = body["periods"][0]
    assert (last["loss_percent"], last["loss_kwh"]) == (4, 3.1)
    assert (last["rest_hours"], last["percent_per_day"]) == (12, None)
    assert body["periods"][1]["percent_per_day"] == 0
    assert (last["unusual"], last["climate"], last["wakes"]) == (True, False, 0)
    assert [period["unusual"] for period in body["periods"][1:]] == [False] * 4


def test_a_slow_loss_is_compared_with_the_other_stays(home, client):
    home.read(SIX_PM + timedelta(days=7), 73)
    last = client.get("/vehicles/1/history/standby").json()["periods"][0]
    assert (last["percent_per_day"], last["unusual"]) == (1, True)
    assert len(home.alerts) == 1


def test_waiting_plugged_in_for_the_night_rate(home):
    """Branchée sans charger : la prise peut alimenter la voiture, ou non."""
    home.read(SIX_PM + timedelta(minutes=5), 80, is_plugged=True, is_charging=False)
    home.read(SIX_PM + timedelta(hours=12), 74, is_plugged=True, is_charging=False)
    assert home.alerts == []


def test_short_stops_are_not_listed(home, client):
    home.read(SIX_PM + timedelta(hours=7), 79)
    assert len(client.get("/vehicles/1/history/standby").json()["periods"]) == 4


def test_nothing_known(client):
    client.post("/vehicles", json={"nickname": "Ioniq"})
    body = client.get("/vehicles/1/history/standby").json()
    assert (body["percent_per_day"], body["periods"], body["bands"]) == (None, [], [])


# --- Température des journées sans conduite ---------------------------
def test_parked_days_get_a_temperature_too(session_factory, world, monkeypatch):  # noqa: F811
    today = date(2026, 12, 28)
    asked = []

    def means(latitude, longitude, days):
        asked.append(days)
        return {today - timedelta(days=i): -i * 1.0 for i in range(1, 4)}

    monkeypatch.setattr(history.weather, "daily_means", means)
    world.reading(SIX_PM - timedelta(days=4))
    with session_factory() as db:
        driven = DailyDriving(
            vehicle_id=1, day=today - timedelta(days=2), distance_km=40, energy_kwh=9
        )
        db.add(driven)
        db.commit()
        history.fill_temperatures(db, 1, 46.8, -71.2, today)
        rows = {row.day.day: row for row in db.query(DailyDriving)}
    # Le 24 n'est pas dans la réponse de la météo.
    assert {day: row.temperature_c for day, row in rows.items()} == {25: -3, 26: -2, 27: -1}
    assert [rows[day].distance_km for day in (25, 26, 27)] == [0, 40, 0]
    assert asked == [4]


def test_parked_days_change_no_average(client, session_factory):
    client.post("/vehicles", json={"nickname": "Ioniq"})
    with session_factory() as db:
        today = history.local_today()
        for ago, distance, energy in ((1, 50, 10), (2, 0, 0)):
            db.add(
                DailyDriving(
                    vehicle_id=1,
                    day=today - timedelta(days=ago),
                    distance_km=distance,
                    energy_kwh=energy,
                    temperature_c=1,
                )
            )
        db.commit()
    body = client.get("/vehicles/1/history/consumption").json()
    assert (body["per_100_km"], len(body["days"])) == (20, 1)


def test_off_at_first(session_factory):
    with session_factory() as db:
        db.add(Vehicle(nickname="Ioniq"))
        db.commit()
        assert vehicle_settings.get_config(db, 1).alert_standby is False
    assert VehicleConfig().alert_standby is False
