import random
from datetime import date, timedelta

import pytest

from app.db.models.history import DailyDriving
from app.db.models.vehicle import Vehicle
from app.services import eco, history
from app.services.telematics.base import DailyStats

# Un dimanche
TODAY = date(2027, 1, 31)
SPLIT = {
    "drivetrain_kwh": 8.0,
    "climate_kwh": 2.0,
    "accessories_kwh": 0.5,
    "battery_care_kwh": 0.1,
}


def normal(temperature, distance):
    """Consommation fictive, aux 100 km : le froid et les courtes journées coûtent."""
    return 15 + max(0, 18 - temperature) * (0.3 + 4 / distance)


def driving(days_ago, temperature, distance=50, factor=1.0, heating=0.0):
    """`factor` : sur tout sauf le chauffage; `heating` : kWh aux 100 km de plus."""
    climate = max(0, 18 - temperature) * 0.15
    total = normal(temperature, distance) * factor + heating
    return DailyDriving(
        day=TODAY - timedelta(days=days_ago),
        distance_km=distance,
        energy_kwh=total * distance / 100,
        climate_kwh=(climate + heating) * distance / 100,
        temperature_c=temperature,
    )


def winter(count=120, seed=3):
    """De −28 à 5 °C, sans rien dans les 40 derniers jours."""
    rng = random.Random(seed)
    return [
        driving(40 + i, round(rng.uniform(-28, 5), 1), rng.choice((45, 50, 55)))
        for i in range(count, 0, -1)
    ]


def day(history_, days_ago):
    wanted = TODAY - timedelta(days=days_ago)
    return next(d for d in history_.days if d.day == wanted)


# --- Le froid ne fait pas baisser le score ----------------------------
@pytest.mark.parametrize("temperature", [-27, -20, -10, 0, 4])
def test_the_cold_alone_does_not_lower_the_score(temperature):
    found = day(eco.summarize([*winter(), driving(1, temperature)], TODAY), 1)
    assert found.score is None or 97 <= found.score <= 103
    if temperature in (-20, -10, 0):
        assert found.score is not None


def test_colder_than_ever_has_no_score():
    """Comparée seulement à des journées plus douces, elle paraîtrait mauvaise."""
    found = day(eco.summarize([*winter(), driving(1, -31)], TODAY), 1)
    assert (found.score, found.effects, found.main) == (None, None, None)


def test_a_cold_week_keeps_its_score():
    week = [driving(i, temperature) for i, temperature in enumerate((-22, -20, -21, -19, -23))]
    recent = eco.summarize([*winter(), *week[::-1]], TODAY).recent
    assert 97 <= recent.score <= 103
    assert recent.main == "temperature"
    assert recent.effects.temperature > 2
    assert recent.temperature_c == -21


def test_short_days_are_explained_not_punished():
    short = [driving(200 + i, -10 + i % 7, 12) for i in range(30)]
    rows = [*short[::-1], *winter(), driving(1, -7, 12)]
    result = eco.summarize(rows, TODAY)
    found = day(result, 1)
    assert 97 <= found.score <= 103
    assert found.main == "distance"
    assert found.effects.distance > 3
    total = sum(found.effects.model_dump().values())
    assert total == pytest.approx(found.per_100_km - result.usual_per_100_km, abs=0.15)


# --- Ce qui fait bouger le score --------------------------------------
def test_using_more_lowers_the_score():
    found = day(eco.summarize([*winter(), driving(1, -10, factor=1.25)], TODAY), 1)
    assert 78 <= found.score <= 82
    assert found.main == "driving"
    better = day(eco.summarize([*winter(), driving(1, -10, factor=0.9)], TODAY), 1)
    assert 108 <= better.score <= 114


def test_more_heating_is_told_apart_from_driving():
    found = day(eco.summarize([*winter(), driving(1, -10, heating=4)], TODAY), 1)
    assert found.main == "heating"
    assert found.effects.heating == pytest.approx(4, abs=0.5)
    assert abs(found.effects.driving) < 0.8


def test_without_the_heating_nothing_is_invented():
    extra = driving(1, -10, heating=4)
    extra.climate_kwh = None
    found = day(eco.summarize([*winter(), extra], TODAY), 1)
    assert found.effects.heating == 0
    assert found.effects.driving == pytest.approx(4, abs=0.8)


def test_heating_is_compared_only_if_every_similar_day_has_it():
    """Une moitié de groupe pencherait vers le froid ou vers le doux."""
    rows = winter()
    for row in rows[::2]:
        row.climate_kwh = None
    found = day(eco.summarize([*rows, driving(1, -10, heating=4)], TODAY), 1)
    assert found.effects.heating == 0


def test_the_causes_add_up_to_the_difference():
    result = eco.summarize([*winter(), driving(1, -15, 50, 1.1, heating=2)], TODAY)
    found = day(result, 1)
    total = sum(found.effects.model_dump().values())
    assert total == pytest.approx(found.per_100_km - result.usual_per_100_km, abs=0.15)


def test_an_ordinary_day_has_no_cause():
    rows = [driving(50 + i, 15 + 0.1 * (i % 9)) for i in range(20, 0, -1)]
    rows += [driving(i, 15) for i in range(40, 0, -1)]
    found = day(eco.summarize(rows, TODAY), 1)
    assert (found.score, found.main) == (100, None)


def test_the_advice_goes_to_what_can_change():
    """Le froid coûte plus que le chauffage, mais personne n'y peut rien."""
    rows = [driving(i, -20 + i % 3, heating=2) for i in range(8, 0, -1)]
    recent = eco.summarize([*winter(), *rows], TODAY).recent
    assert (recent.main, recent.advice) == ("temperature", "heating")
    rows = [driving(i, -20 + i % 3) for i in range(8, 0, -1)]
    recent = eco.summarize([*winter(), *rows], TODAY).recent
    assert (recent.main, recent.advice) == ("temperature", "temperature")


# --- Trop peu de données ----------------------------------------------
@pytest.mark.parametrize(("each_side", "scored"), [(2, False), (3, True)])
def test_needs_enough_similar_days(each_side, scored):
    rows = [driving(50 + i, -10 - 0.5 * i) for i in range(each_side)]
    rows += [driving(70 + i, -9 + 0.5 * i) for i in range(20)]
    found = day(eco.summarize([*rows, driving(1, -9.5)], TODAY), 1)
    assert (found.score is not None) is scored


def test_other_distances_and_temperatures_do_not_count():
    rows = [driving(50 + i, -10 + 0.1 * (i % 10 - 5), 76) for i in range(20)]
    rows += [driving(80 + i, -4.9 if i % 2 else -15.1) for i in range(20)]
    assert day(eco.summarize([*rows, driving(1, -10)], TODAY), 1).score is None


def test_a_day_without_temperature():
    unknown = driving(1, -10)
    unknown.temperature_c = None
    result = eco.summarize([*winter(), unknown], TODAY)
    assert day(result, 1).score is None
    assert result.days_with_temperature == 120


def test_nothing_known():
    result = eco.summarize([], TODAY)
    assert (result.usual_per_100_km, result.recent.score, result.split) == (None, None, None)
    assert (result.weeks, result.months, result.days) == ([], [], [])


def test_a_period_needs_enough_days():
    rows = [*winter(), *[driving(i, -10) for i in range(4, 0, -1)]]
    recent = eco.summarize(rows, TODAY).recent
    assert (recent.score, recent.scored_days, recent.advice) == (None, 4, None)
    assert eco.summarize([*rows, driving(0, -10)], TODAY).recent.score is not None


# --- Tendance ---------------------------------------------------------
def test_weeks_and_months():
    worse = [driving(20 + i, -10, factor=1.15) for i in range(7, 0, -1)]
    better = [driving(i, -10, factor=0.9) for i in range(6, -1, -1)]
    result = eco.summarize([*winter(), *worse, *better], TODAY)
    assert result.weeks[-1].start == date(2027, 1, 25)
    assert result.weeks[-1].days == 7
    assert result.weeks[-1].score > 105
    [earlier] = [week for week in result.weeks if week.start == date(2027, 1, 4)]
    assert earlier.score < 92
    assert [month.start for month in result.months[:2]] == [
        date(2027, 1, 1),
        date(2026, 12, 1),
    ]
    assert len(result.days) == 7
    assert result.days[0].day == TODAY


def test_a_week_without_driving_keeps_its_place():
    rows = [driving(40, -10), driving(3, -10)]
    weeks = eco.summarize(rows, TODAY).weeks
    assert [week.start for week in weeks] == [
        date(2026, 12, 21) + timedelta(weeks=i) for i in range(6)
    ]
    assert [week.days for week in weeks] == [1, 0, 0, 0, 0, 1]
    old = [driving(200, -10), driving(3, -10)]
    assert len(eco.summarize(old, TODAY).weeks) == eco.WEEKS


def test_a_bad_week_is_not_compared_to_itself():
    week = [driving(i, -10 + 0.1 * i, factor=1.2) for i in range(7, 0, -1)]
    recent = eco.summarize([*winter(), *week], TODAY).recent
    assert 81 <= recent.score <= 86
    assert recent.main == recent.advice == "driving"


def test_long_days_weigh_more():
    similar = [driving(60 + i, -10 + 0.1 * (i % 9 - 4), 200) for i in range(20)]
    rows = [*similar, *winter()]
    rows += [driving(i, -10) for i in range(6, 1, -1)]
    rows.append(driving(1, -10, 200, factor=1.5))
    assert eco.summarize(rows, TODAY).recent.score < 90


def test_where_the_energy_goes():
    rows = [
        _with_split(3, 2.5),
        _with_split(2, None),
        driving(1, -10),  # journée d'avant la mise à jour : chauffage seul
        _with_split(31, 9),
    ]
    split = eco.summarize(rows, TODAY).split
    assert (split.days, split.drivetrain_kwh, split.climate_kwh) == (2, 16, 4)
    assert (split.accessories_kwh, split.battery_care_kwh) == (1, 0.2)
    assert split.regen_kwh == 2.5


def _with_split(days_ago, regen):
    row = driving(days_ago, -10)
    for name, value in {**SPLIT, "regen_kwh": regen}.items():
        setattr(row, name, value)
    return row


# --- Enregistrement et route ------------------------------------------
def test_the_split_is_kept_and_completed(session_factory):
    with session_factory() as db:
        db.add(Vehicle(external_id="car"))
        db.commit()
        known = DailyStats(day=TODAY, distance_km=48, energy_kwh=9)
        history.save_daily(db, 1, (known,))
        row = db.query(DailyDriving).one()
        row.temperature_c = -4
        db.commit()
        later = DailyStats(day=TODAY, distance_km=52, energy_kwh=10.6, regen_kwh=2, **SPLIT)
        history.save_daily(db, 1, (later,))
        row = db.query(DailyDriving).one()
        assert (row.distance_km, row.drivetrain_kwh, row.regen_kwh) == (52, 8, 2)
        assert row.temperature_c == -4


def test_the_route(client, provider):
    provider.login()
    provider.verify_code("123456")
    client.post("/bluelink/vehicles/import")
    body = client.get("/vehicles/1/history/eco").json()
    assert body["recent"]["score"] is not None
    assert body["days"][0]["day"] > body["days"][-1]["day"]
    split = body["split"]
    assert split["drivetrain_kwh"] > split["climate_kwh"] > 0
    assert client.get("/vehicles/9/history/eco").status_code == 404


def test_very_short_days_are_ignored(session_factory):
    with session_factory() as db:
        db.add(Vehicle(external_id="car"))
        db.commit()
        today = history.local_today()
        for ago, distance in ((1, 4), (2, 5), (400, 50)):
            stat = DailyStats(
                day=today - timedelta(days=ago), distance_km=distance, energy_kwh=2
            )
            history.save_daily(db, 1, (stat,))
        assert [d.distance_km for d in eco.eco_history(db, 1).days] == [5]
