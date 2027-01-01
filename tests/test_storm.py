from datetime import UTC, datetime, timedelta

import pytest

from app.db.models.history import Operation
from app.schemas.history import Preheat, StormMode, VehicleConfig
from app.services import storm, weather
from app.services.telematics.base import CarUnreachable, Command
from app.services.weather import Night
from tests.test_automations import TORONTO, world  # noqa: F401

# Lundi soir; le préchauffage habituel est mardi à 7 h, pour 20 minutes.
SEVEN_PM = datetime(2026, 12, 28, 19, 0, tzinfo=TORONTO)
SEVEN_AM = SEVEN_PM + timedelta(hours=12)
HOME = {"latitude": 46.8, "longitude": -71.2}
SNOW = Night(snow_cm=12.3, ice_mm=0, lowest=-9.4)
QUIET = Night(snow_cm=0, ice_mm=0, lowest=-3)
ICE = Night(snow_cm=0, ice_mm=2.5, lowest=-1)


@pytest.fixture
def night(world, monkeypatch):  # noqa: F811
    """À la maison, débranchée, à 70 %, et 12 cm de neige prévus."""
    sky = {"night": SNOW, "periods": []}

    def forecast(latitude, longitude, start, end):
        sky["periods"].append((start, end))
        return sky["night"]

    monkeypatch.setattr(weather, "night", forecast)
    monkeypatch.setattr(weather, "current_temperature", lambda *_: -9.0)
    world.sky = sky

    def configure(preheat=None, **mode):
        world.configure(
            weather_enabled=True,
            home_latitude=46.8,
            home_longitude=-71.2,
            preheat={"enabled": True, "at": "07:00", "below_c": None, **(preheat or {})},
            storm={"enabled": True, **mode},
        )

    world.setup = configure
    configure()
    world.car.charge = {"is_plugged": False, "battery_level": 70, **HOME}
    world.reading(SEVEN_PM - timedelta(hours=1), is_plugged=False, battery_level=70)
    return world


def minutes(world, start, count):  # noqa: F811
    for minute in range(count):
        world.tick(start + timedelta(minutes=minute))


def starts(world):  # noqa: F811
    return [
        options["duration_minutes"]
        for command, options in world.car.sent
        if command is Command.CLIMATE_START
    ]


def whole_night(world):  # noqa: F811
    """De 18 h à 7 h 30, toutes les minutes autour des moments utiles."""
    minutes(world, SEVEN_PM - timedelta(hours=1), 150)
    minutes(world, SEVEN_AM - timedelta(minutes=45), 75)


# --- La nuit qui va bien ----------------------------------------------
def test_leaves_earlier_with_defrost(night):
    whole_night(night)
    # 50 minutes en deux séances, et pas une troisième à 7 h
    assert starts(night) == [30, 20]
    assert all(options["defrost"] for _, options in night.car.sent)
    assert night.alerts == [
        "D'ici 7 h : environ 12 cm de neige, minimum de −9 °C. Le préchauffage partira à "
        "6 h 30. Tu peux l'annuler dans l'application.",
        "Préchauffage devancé : c'est parti (environ 12 cm de neige).",
        "Suite du préchauffage : c'est parti (mode tempête).",
    ]
    assert night.car.wakes == 0


def test_when_each_session_starts(night):
    night.tick(SEVEN_PM)
    night.tick(SEVEN_AM - timedelta(minutes=31))
    assert starts(night) == []
    night.tick(SEVEN_AM - timedelta(minutes=30))
    assert starts(night) == [30]
    night.tick(SEVEN_AM)
    assert starts(night) == [30]
    night.tick(SEVEN_AM + timedelta(minutes=1))
    assert starts(night) == [30, 20]


def test_one_session_when_it_is_enough(night):
    night.setup(preheat={"duration_minutes": 10}, advance_minutes=20)
    whole_night(night)
    assert starts(night) == [30]


def test_the_forecast_covers_the_night(night):
    night.tick(SEVEN_PM)
    [(start, end)] = night.sky["periods"]
    assert (start, end) == (SEVEN_PM, SEVEN_AM + timedelta(minutes=20))


def test_ice_always_counts(night):
    night.sky["night"] = ICE
    whole_night(night)
    assert starts(night) == [30, 20]
    assert "de la pluie verglaçante, minimum de −1 °C" in night.alerts[0]


def test_ice_beats_the_cold_condition(night):
    """Habituellement sauté au-dessus de 0 °C, mais le pare-brise est glacé."""
    night.sky["night"] = ICE
    night.setup(preheat={"below_c": -5})
    whole_night(night)
    assert starts(night) == [30, 20]


def test_snow_that_was_not_expected_the_evening_before(night):
    night.sky["night"] = QUIET
    minutes(night, SEVEN_PM, 90)
    assert night.alerts == []
    night.sky["night"] = SNOW
    minutes(night, SEVEN_AM - timedelta(minutes=45), 75)
    assert starts(night) == [30, 20]


# --- L'heure habituelle est gardée ------------------------------------
def test_off_by_default(night):
    night.setup(enabled=False)
    whole_night(night)
    assert starts(night) == [20]
    assert night.sky["periods"] == []


def test_without_a_forecast(night):
    night.sky["night"] = None
    whole_night(night)
    assert starts(night) == [20]
    # Un essai par heure le soir, et un dernier le matin
    assert len(night.sky["periods"]) == 3


def test_the_evening_forecast_holds_if_the_morning_one_is_missing(night):
    minutes(night, SEVEN_PM, 10)
    night.sky["night"] = None
    minutes(night, SEVEN_AM - timedelta(minutes=45), 75)
    assert starts(night) == [30, 20]


@pytest.mark.parametrize("snow", [0, 1.9])
def test_not_enough_snow(night, snow):
    night.sky["night"] = Night(snow, 0, -5)
    whole_night(night)
    assert starts(night) == [20]
    assert len(night.alerts) == 1  # le préchauffage habituel


def test_the_storm_went_elsewhere(night):
    minutes(night, SEVEN_PM, 10)
    night.sky["night"] = QUIET
    minutes(night, SEVEN_AM - timedelta(minutes=45), 75)
    assert starts(night) == [20]
    messages = [message for _, message in night.journal()]
    assert "Moins de neige que prévu : le préchauffage garde son heure." in messages


def test_cancelled_for_one_night(night):
    night.tick(SEVEN_PM)
    night.setup(cancelled_on="2026-12-29")
    minutes(night, SEVEN_AM - timedelta(minutes=45), 75)
    assert starts(night) == [20]
    # Le lendemain, tout revient.
    minutes(night, SEVEN_AM + timedelta(days=1, minutes=-45), 75)
    assert starts(night) == [20, 30, 20]


@pytest.mark.parametrize(("latitude", "expected"), [(46.8, [20]), (46.9, [30, 20])])
def test_a_garage_at_home(night, latitude, expected):
    night.setup(garage_at_home=True)
    night.car.charge["latitude"] = latitude
    night.reading(SEVEN_PM, latitude=latitude, is_plugged=False, battery_level=70)
    whole_night(night)
    assert starts(night) == expected


def test_no_preheating_planned(night):
    night.setup(preheat={"days": [2]})  # mercredi
    whole_night(night)
    assert (starts(night), night.alerts) == ([], [])


def test_a_refused_start_leaves_the_usual_time(night):
    minutes(night, SEVEN_PM, 10)
    night.car.error = CarUnreachable("Aucune réponse.")
    minutes(night, SEVEN_AM - timedelta(minutes=45), 30)
    assert len(starts(night)) == 1
    night.car.error = None
    minutes(night, SEVEN_AM, 30)
    assert starts(night) == [30, 20]


def test_only_when_plugged(night):
    night.setup(preheat={"only_plugged": True})
    whole_night(night)
    assert starts(night) == []
    assert "si la voiture est branchée" in night.alerts[0]
    assert night.alerts[1:] == ["Préchauffage sauté : la voiture n'est pas branchée."]


# --- Batterie ---------------------------------------------------------
@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (36, [30, 20]),  # 50 minutes prennent environ 5,4 %
        (35, [20]),
        (33, [20]),  # 20 minutes prennent environ 2,2 %
        (32, []),
    ],
)
def test_the_minimum_is_kept(night, level, expected):
    night.car.charge["battery_level"] = level
    whole_night(night)
    assert starts(night) == expected
    if not expected:
        assert "tu veux garder 30 %" in night.alerts[-1]


def test_a_plugged_car_has_no_minimum(night):
    night.car.charge.update(battery_level=20, is_plugged=True)
    whole_night(night)
    assert starts(night) == [30, 20]


def test_the_second_session_checks_again(night):
    minutes(night, SEVEN_AM - timedelta(minutes=45), 20)
    assert starts(night) == [30]
    night.car.charge["battery_level"] = 31
    minutes(night, SEVEN_AM - timedelta(minutes=25), 45)
    assert starts(night) == [30]


def test_no_second_session_once_the_car_has_left(night):
    night.car.charge["odometer_km"] = 1000.0
    minutes(night, SEVEN_AM - timedelta(minutes=45), 20)
    night.car.charge["odometer_km"] = 1004.0
    minutes(night, SEVEN_AM - timedelta(minutes=25), 45)
    assert starts(night) == [30]


def test_no_second_session_after_a_manual_stop(night, session_factory):
    minutes(night, SEVEN_AM - timedelta(minutes=45), 20)
    with session_factory() as db:
        at = (SEVEN_AM - timedelta(minutes=20)).astimezone(UTC).replace(tzinfo=None)
        db.add(
            Operation(
                vehicle_id=1,
                at=at,
                kind="command",
                name="climate_stop",
                source="manual",
                result="success",
            )
        )
        db.commit()
    minutes(night, SEVEN_AM - timedelta(minutes=19), 45)
    assert starts(night) == [30]


# --- Calculs et réglages ----------------------------------------------
def test_next_preheat_skips_days_off():
    rule = Preheat(days=[0, 1, 2, 3, 4])
    friday = datetime(2027, 1, 1, 7, 0, tzinfo=TORONTO)
    assert storm.next_preheat(rule, friday - timedelta(minutes=1)) == friday
    assert storm.next_preheat(rule, friday) == friday + timedelta(days=3)
    assert storm.next_preheat(Preheat(days=[]), friday) is None


def test_the_evening_before_an_evening_departure():
    at = datetime(2027, 1, 1, 22, 0, tzinfo=TORONTO)
    assert storm.evening_before(at) == at.replace(hour=19)
    assert storm.evening_before(at.replace(hour=16)) == at.replace(
        year=2026, month=12, day=31, hour=19
    )


def test_two_sessions_are_the_most():
    longest = Preheat(duration_minutes=30), StormMode(advance_minutes=30)
    assert storm.sessions(*longest) == (30, 30)


def test_the_mode_needs_the_weather():
    with pytest.raises(ValueError, match="météo"):
        VehicleConfig(storm={"enabled": True})


# --- À l'écran --------------------------------------------------------
def test_the_page_shows_the_plan(night, client, monkeypatch):
    from app.api.v1 import routes_history

    clock = {"now": SEVEN_PM}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"].astimezone(tz)

    monkeypatch.setattr(routes_history, "datetime", Clock)
    url = "/vehicles/1/storm"
    assert client.get(url).json() is None
    night.tick(SEVEN_PM)
    assert client.get(url).json() == {
        "day": "2026-12-29",
        "starts_at": "2026-12-29T11:30:00Z",
        "usual_at": "2026-12-29T12:00:00Z",
        "snow_cm": 12.3,
        "ice": False,
        "lowest": -9.4,
    }
    clock["now"] = SEVEN_AM - timedelta(minutes=30)
    night.tick(clock["now"])
    assert client.get(url).json() is None


# --- La prévision -----------------------------------------------------
@pytest.fixture
def sky(monkeypatch):
    sent, hours = {}, range(72)
    hourly = {
        "time": [f"2026-12-{27 + h // 24}T{h % 24:02}:00" for h in hours],
        "snowfall": [1.0] * 72,
        "precipitation": [2.0] * 72,
        "weather_code": [73] * 72,
        "temperature_2m": [-5.0] * 72,
    }

    class Answer:
        def raise_for_status(self): ...
        def json(self):
            return {"utc_offset_seconds": -18000, "hourly": hourly}

    def get(url, params, timeout):
        sent.update(params)
        return Answer()

    monkeypatch.setattr(weather.requests, "get", get)
    return sent, hourly


def test_adds_up_the_hours_of_the_night(sky):
    sent, hourly = sky
    evening = 24 + 19
    hourly["snowfall"][evening] = 50.0  # tombée avant 19 h
    hourly["snowfall"][evening + 13] = 50.0  # après le départ
    hourly["weather_code"][evening + 2 : evening + 4] = [66, 56]
    hourly["temperature_2m"][evening + 8] = -14.5
    found = weather.night(46.81391, -71.20802, SEVEN_PM, SEVEN_AM + timedelta(minutes=20))
    assert found == Night(snow_cm=12, ice_mm=4, lowest=-14.5)
    assert (sent["latitude"], sent["past_days"], sent["forecast_days"]) == (46.8, 1, 2)
    assert sent["hourly"] == "snowfall,precipitation,weather_code,temperature_2m"


@pytest.mark.parametrize("hole", ["missing", "short"])
def test_an_incomplete_night_is_unknown(sky, hole):
    _, hourly = sky
    if hole == "missing":
        hourly["snowfall"][24 + 22] = None
    else:
        for values in hourly.values():
            del values[24 + 22 :]
    assert weather.night(46.8, -71.2, SEVEN_PM, SEVEN_AM) is None
