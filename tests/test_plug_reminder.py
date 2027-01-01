from datetime import UTC, datetime, timedelta

import pytest

from app.schemas.history import VehicleConfig
from app.services import weather
from app.services.telematics.base import TelematicsError
from tests.test_automations import TORONTO, world  # noqa: F401

EIGHT_PM = datetime(2026, 12, 28, 20, 0, tzinfo=TORONTO)
HOME = {"latitude": 46.8, "longitude": -71.2}
AWAY = {"latitude": 46.9, "longitude": -71.2}
LOW = {"is_plugged": False, "battery_level": 34}


def after(**delta):
    return EIGHT_PM + timedelta(**delta)


@pytest.fixture
def evening(world, monkeypatch):  # noqa: F811
    """À la maison, débranchée, à 34 %, et une nuit à −22 °C."""
    night = {"lowest": -22.4, "calls": 0}

    def lowest(latitude, longitude, now, end):
        night["calls"] += 1
        night["until"] = end
        return night["lowest"]

    monkeypatch.setattr(weather, "lowest_until", lowest)
    world.night = night
    world.rule = lambda **values: world.configure(
        weather_enabled=True,
        home_latitude=46.8,
        home_longitude=-71.2,
        plug_reminder={"enabled": True, **values},
    )
    world.rule()
    world.reading(after(minutes=-80), **LOW, **HOME)
    world.car.charge = {**LOW, **HOME}
    return world


def minutes(world, start, count):  # noqa: F811
    for minute in range(count):
        world.tick(start + timedelta(minutes=minute))


# --- Le rappel --------------------------------------------------------
def test_one_reminder_per_evening(evening):
    minutes(evening, after(minutes=-30), 30)
    assert evening.alerts == []
    minutes(evening, EIGHT_PM, 180)
    assert evening.alerts == [
        "Branche ton auto : la batterie est à 34 %. −22 °C prévus cette nuit. Relevé de 20 h."
    ]
    assert evening.night["until"] == after(hours=12)
    minutes(evening, after(days=1), 10)
    assert len(evening.alerts) == 2


def test_the_car_is_never_woken(evening):
    minutes(evening, EIGHT_PM, 120)
    assert evening.car.wakes == 0


def test_the_age_of_the_reading_is_given(evening):
    evening.car.error = TelematicsError("Hyundai ne répond pas.")
    evening.tick(EIGHT_PM)
    assert evening.alerts[0].endswith("Relevé de 18 h 40.")
    evening.tick(after(days=1))
    assert evening.alerts[1].endswith("Relevé du 28 décembre à 18 h 40.")


def test_every_evening_without_the_weather(evening):
    evening.rule(below_c=None)
    evening.tick(EIGHT_PM)
    assert evening.alerts == ["Branche ton auto : la batterie est à 34 %. Relevé de 20 h."]
    assert evening.night["calls"] == 0


def test_unknown_weather_is_said(evening):
    evening.night["lowest"] = None
    evening.tick(EIGHT_PM)
    assert "La prévision de la nuit n'est pas disponible." in evening.alerts[0]


def test_waits_for_a_late_return(evening):
    evening.reading(after(minutes=-10), **LOW, **AWAY)
    minutes(evening, EIGHT_PM, 45)
    assert evening.alerts == []
    evening.reading(after(minutes=45), **LOW, **HOME)
    minutes(evening, after(minutes=46), 60)
    assert len(evening.alerts) == 1


# --- Aucune alerte ----------------------------------------------------
@pytest.mark.parametrize(
    "values",
    [
        {**LOW, **HOME, "is_plugged": True},
        {**LOW, **HOME, "is_plugged": None},
        {**LOW, **HOME, "battery_level": 50},
        {**LOW, **HOME, "battery_level": None},
        {**LOW, **AWAY},
        {**LOW, "latitude": None, "longitude": None},
    ],
)
@pytest.mark.parametrize("seen", ["before", "at_the_last_moment"])
def test_nothing_to_say(evening, values, seen):
    """Que ce soit déjà connu, ou découvert en relisant juste avant l'envoi."""
    if seen == "before":
        evening.reading(after(minutes=-5), **values)
    evening.car.charge = values
    minutes(evening, EIGHT_PM, 120)
    assert evening.alerts == []


@pytest.mark.parametrize("lowest", [-15, -14.9, 3])
def test_a_mild_night(evening, lowest):
    evening.night["lowest"] = lowest
    minutes(evening, EIGHT_PM, 120)
    assert evening.alerts == []
    # La prévision n'est demandée qu'une fois par soir.
    assert evening.night["calls"] == 1


def test_too_late_in_the_evening(evening):
    minutes(evening, after(hours=2), 60)
    assert evening.alerts == []


def test_an_unknown_home_says_nothing(evening):
    evening.configure(weather_enabled=True, plug_reminder={"enabled": True})
    minutes(evening, EIGHT_PM, 30)
    assert evening.alerts == []


def test_off_by_default(evening):
    evening.configure(home_latitude=46.8, home_longitude=-71.2)
    minutes(evening, EIGHT_PM, 30)
    assert evening.alerts == []


def test_a_late_reminder_does_not_repeat_after_midnight(evening):
    evening.rule(at="23:30")
    minutes(evening, after(hours=3, minutes=30), 180)
    assert len(evening.alerts) == 1


def test_the_cold_condition_needs_the_weather():
    with pytest.raises(ValueError, match="météo"):
        VehicleConfig(plug_reminder={"enabled": True})
    VehicleConfig(plug_reminder={"enabled": True, "below_c": None})


# --- La prévision -----------------------------------------------------
@pytest.fixture
def forecast(monkeypatch):
    sent = {}
    answer = {
        "utc_offset_seconds": -5 * 3600,
        "hourly": {
            "time": [f"2026-12-{28 + h // 24}T{h % 24:02}:00" for h in range(48)],
            # De plus en plus froid, puis −40 à 9 h le lendemain
            "temperature_2m": [float(-h) if h < 33 else -40.0 for h in range(48)],
        },
    }

    class Answer:
        def raise_for_status(self): ...
        def json(self):
            return answer

    def get(url, params, timeout):
        sent.update(params)
        return Answer()

    monkeypatch.setattr(weather.requests, "get", get)
    return sent, answer


def test_lowest_of_the_coming_night(forecast):
    sent, _ = forecast
    now = after(minutes=20).astimezone(UTC)
    assert weather.lowest_until(46.81391, -71.20802, now, after(hours=12)) == -32
    assert (sent["latitude"], sent["hourly"]) == (46.8, "temperature_2m")
    # Les heures déjà passées ne comptent pas.
    forecast[1]["hourly"]["temperature_2m"][3] = -60.0
    assert weather.lowest_until(46.8, -71.2, now, after(hours=12)) == -32


@pytest.mark.parametrize(
    "broken",
    [{}, {"hourly": {}}, {"hourly": {"time": ["2026-12-28T21:00"], "temperature_2m": []}}],
)
def test_an_unreadable_forecast_is_unknown(forecast, broken):
    answer = forecast[1]
    answer.pop("hourly")
    answer.update(broken)
    assert weather.lowest_until(46.8, -71.2, EIGHT_PM, after(hours=12)) is None


def test_missing_hours_are_unknown(forecast):
    forecast[1]["hourly"]["temperature_2m"] = [None] * 48
    assert weather.lowest_until(46.8, -71.2, EIGHT_PM, after(hours=12)) is None
