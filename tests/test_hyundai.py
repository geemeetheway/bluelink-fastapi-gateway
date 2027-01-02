"""Le vrai code de hyundai_kia_connect_api, devant un faux serveur Hyundai."""

import json
import stat
from datetime import UTC, datetime, time

import pytest
from fake_hyundai import CAR_ID, CODE, PIN, VIN, FakeHyundai, _error
from hyundai_kia_connect_api import KiaUvoApiCA
from hyundai_kia_connect_api.exceptions import RequestTimeoutError

from app.core.config import Settings
from app.db.models.history import Operation
from app.db.models.vehicle import Vehicle
from app.services import vehicles as vehicle_service
from app.services.operations import RecordingProvider
from app.services.sync import sync_once
from app.services.telematics.base import (
    CarUnreachable,
    CodeMethod,
    Command,
    CommandState,
    InvalidRequest,
    LoginRequired,
    NotConfigured,
)
from app.services.telematics.hyundai import HyundaiProvider


@pytest.fixture
def server(monkeypatch):
    fake = FakeHyundai()
    for method in ("get", "post"):
        monkeypatch.setattr(
            KiaUvoApiCA.RetrySession, method, lambda _, url, **kw: fake.post(url, **kw)
        )
    return fake


@pytest.fixture
def config(tmp_path):
    return Settings(
        _env_file=None,
        BLUELINK_USERNAME="j@example.com",
        BLUELINK_PASSWORD="secret-mdp",
        BLUELINK_PIN=PIN,
        BLUELINK_TOKEN_FILE=tmp_path / "data" / "session.json",
    )


@pytest.fixture
def connected(server, config):
    provider = HyundaiProvider(config)
    provider.login()
    provider.send_code(CodeMethod.EMAIL)
    provider.verify_code(CODE)
    server.calls.clear()
    return provider


def test_login_with_verification_code(server, config):
    provider = HyundaiProvider(config)
    pending = provider.login()
    assert not pending.connected
    assert pending.code_methods == (CodeMethod.EMAIL, CodeMethod.SMS)
    provider.send_code(CodeMethod.SMS)
    assert server.bodies["mfa/sendotp"]["otpMethod"] == "S"
    with pytest.raises(InvalidRequest):
        provider.verify_code("111111")
    assert provider.verify_code(CODE).connected
    assert [v.vin for v in provider.list_vehicles()] == [VIN]


def test_session_survives_a_restart_without_storing_secrets(server, config, connected):
    path = config.BLUELINK_TOKEN_FILE
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "secret-mdp" not in path.read_text()
    assert not {"password", "pin"} & json.loads(path.read_text()).keys()

    restarted = HyundaiProvider(config)
    assert restarted.connection().connected
    assert restarted.fetch_status(CAR_ID).battery_level == 72
    assert server.count("v2/login") == 0


def test_session_of_another_account_is_ignored(config, connected):
    other = config.model_copy(update={"BLUELINK_USERNAME": "autre@example.com"})
    assert not HyundaiProvider(other).connection().connected


def test_status_mapping(server, connected):
    status = connected.fetch_status(CAR_ID)
    assert status.timestamp == datetime(2026, 12, 30, 15, tzinfo=UTC)
    assert status.battery_level == 72
    assert status.battery_12v_level == 88
    assert status.odometer_km == 24310
    assert status.doors_locked is True
    assert status.climate_on is False
    assert status.is_charging is True
    assert status.is_plugged is True
    assert status.total_range_km == 318
    assert status.remaining_charge_minutes == 95
    assert (status.charge_limit_ac, status.charge_limit_dc) == (90, 80)
    assert (status.latitude, status.longitude) == (46.8, -71.2)
    assert server.count("rltmvhclsts") == 0


def test_what_is_open(server, connected):
    assert connected.fetch_status(CAR_ID).openings is None
    sides = {"frontLeft": 0, "frontRight": 0, "backLeft": 0, "backRight": 1}
    server.openings = {"doorOpen": sides, "windowOpen": sides, "trunkOpen": False}
    openings = connected.fetch_status(CAR_ID).openings
    assert {name for name, is_open in openings.items() if is_open} == {
        "back_right_door",
        "back_right_window",
    }
    assert openings["trunk"] is False
    # Non fournis : ni ouverts, ni fermés
    assert not {"hood", "sunroof"} & set(openings)


def test_openings_without_a_time_are_not_trusted(server, connected):
    server.openings = {"trunkOpen": False}
    server.status_date = None
    assert connected.fetch_status(CAR_ID).openings is None


@pytest.mark.parametrize(("flag", "on"), [(1, True), (0, False)])
def test_schedule_set_in_the_car(server, connected, flag, on):
    assert connected.fetch_status(CAR_ID).charge_schedule_on is None
    server.schedule = {
        "reservFlag": flag,
        "offpeakPowerFlag": 1,
        "reservStartTime": {"time": "1130", "timeSection": 1},
        "reservEndTime": {"time": "1200", "timeSection": 0},
    }
    status = connected.fetch_status(CAR_ID)
    assert status.charge_schedule_on is on
    assert (status.charge_schedule_start, status.charge_schedule_end) == (
        time(23, 30),
        time(0),
    )


def _place(status):
    return status.latitude, status.longitude


def test_position_follows_the_odometer(server, connected):
    connected.fetch_status(CAR_ID)
    server.position = {"lat": 46.9, "lon": -71.3}
    # Remorquée : l'odomètre n'a pas avancé, la position n'est pas relue.
    assert _place(connected.fetch_status(CAR_ID)) == (46.8, -71.2)
    server.odometer += 12
    assert _place(connected.fetch_status(CAR_ID)) == (46.9, -71.3)
    assert server.count("fndmcr") == 2


def test_a_failed_position_is_unknown_then_read_again(server, connected):
    connected.fetch_status(CAR_ID)
    server.position = {"lat": 46.9, "lon": -71.3}
    server.odometer += 12
    server.overrides["fndmcr"] = _error("9999")
    assert _place(connected.fetch_status(CAR_ID)) == (None, None)
    del server.overrides["fndmcr"]
    assert _place(connected.fetch_status(CAR_ID)) == (46.9, -71.3)


def test_a_position_that_keeps_failing_is_not_insisted_on(server, connected):
    connected.fetch_status(CAR_ID)
    server.calls.clear()
    server.overrides["fndmcr"] = _error("9999")
    server.odometer += 12
    for _ in range(5):
        assert _place(connected.fetch_status(CAR_ID)) == (None, None)
    assert server.count("fndmcr") == server.count("vrfypin") == 2
    # Au trajet suivant, elle est redemandée.
    server.odometer += 5
    del server.overrides["fndmcr"]
    assert _place(connected.fetch_status(CAR_ID)) == (46.8, -71.2)


def test_daily_consumption(connected):
    [day] = connected.fetch_status(CAR_ID).daily  # la journée sans distance est ignorée
    assert (day.day.isoformat(), day.distance_km) == ("2026-12-29", 48)
    assert (day.energy_kwh, day.climate_kwh) == (9.6, 1.9)
    assert (day.drivetrain_kwh, day.accessories_kwh) == (7.1, 0.6)
    assert (day.battery_care_kwh, day.regen_kwh) == (0, 2.1)


def test_wake_car_queries_the_car(server, connected):
    connected.fetch_status(CAR_ID, wake_car=True)
    assert server.count("rltmvhclsts") == 1


@pytest.mark.parametrize(
    ("command", "options", "path"),
    [
        (Command.LOCK, {}, "drlck"),
        (Command.UNLOCK, {}, "drulck"),
        (Command.CLIMATE_STOP, {}, "evc/rfoff"),
        (Command.CHARGE_START, {}, "evc/rcstrt"),
        (Command.CHARGE_STOP, {}, "evc/rcstp"),
        (Command.CHARGE_LIMITS, {"ac": 90, "dc": 80}, "evc/setsoc"),
        (
            Command.CLIMATE_START,
            {
                "temperature": 21.5,
                "duration_minutes": 10,
                "defrost": True,
                "heated_wheel": True,
            },
            "evc/rfon",
        ),
    ],
)
def test_each_command_reaches_its_own_address(server, connected, command, options, path):
    action_id = connected.send_command(CAR_ID, command, options)
    sent = [c for c in server.calls if c not in ("vhcllst", "vrfypin")]
    assert sent == [path]
    assert connected.command_state(CAR_ID, action_id) is CommandState.SUCCESS


def test_charge_limits_are_not_swapped(server, connected):
    connected.send_command(CAR_ID, Command.CHARGE_LIMITS, {"ac": 90, "dc": 70})
    levels = {x["plugType"]: x["level"] for x in server.bodies["evc/setsoc"]["tsoc"]}
    assert levels == {0: 70, 1: 90}  # 0 = rapide (DC), 1 = lente (AC)


def test_charge_window(server, connected):
    options = {"enabled": True, "start": time(20, 15), "end": time(6, 0)}
    action_id = connected.send_command(CAR_ID, Command.CHARGE_SCHEDULE, options)
    assert connected.command_state(CAR_ID, action_id) is CommandState.SUCCESS
    body = server.bodies["v2/rc/ev/reschargeset"]
    assert (body["reservFlag"], body["offpeakPowerFlag"]) == (1, 1)
    assert body["reservStartTime"] == {"time": "0815", "timeSection": 1}
    assert body["reservEndTime"] == {"time": "0600", "timeSection": 0}
    assert "v2/rc/ev/reshvacset" not in server.calls  # le chauffage programmé reste intact

    connected.send_command(CAR_ID, Command.CHARGE_SCHEDULE, {**options, "enabled": False})
    assert server.bodies["v2/rc/ev/reschargeset"]["reservFlag"] == 0


def test_refused_password_is_never_retried(server, config, connected):
    """Insister avec un mot de passe refusé verrouillerait le compte."""
    server.overrides = {
        "vhcllst": _error("7403"),
        "gtothbyrftkn": _error("7602"),
        "v2/login": _error("7401"),
    }
    for _ in range(3):
        with pytest.raises(LoginRequired):
            connected.fetch_status(CAR_ID)
    assert server.count("v2/login") == 1
    assert not HyundaiProvider(config).connection().connected


def test_operations_log_holds_no_secret(server, config, session_factory):
    recorder = RecordingProvider(HyundaiProvider(config), session_factory)
    recorder.login()
    recorder.send_code(CodeMethod.EMAIL)
    with pytest.raises(InvalidRequest):
        recorder.verify_code("000111")
    recorder.login()
    recorder.send_code(CodeMethod.EMAIL)
    recorder.verify_code(CODE)
    server.overrides["vrfypin"] = _error("7312")
    with pytest.raises(InvalidRequest):
        recorder.send_command(CAR_ID, Command.LOCK, {})
    with session_factory() as db:
        rows = db.query(Operation).order_by(Operation.id).all()
        assert [row.result for row in rows].count("failed") == 2
        text = " ".join(str(value) for row in rows for value in vars(row).values())
    for secret in (PIN, CODE, "000111", "secret-mdp", "acces", "renouvellement", VIN):
        assert secret not in text


def test_refused_pin_stops_the_command(server, connected):
    server.overrides = {"vrfypin": _error("7312")}
    with pytest.raises(InvalidRequest, match="NIP"):
        connected.send_command(CAR_ID, Command.UNLOCK, {})
    assert server.count("drulck") == 0
    assert connected.connection().connected


def test_silent_car_is_reported_without_repeating_the_command(server, connected):
    server.overrides = {"drulck": RequestTimeoutError("délai")}
    with pytest.raises(CarUnreachable, match="peut-être été exécutée"):
        connected.send_command(CAR_ID, Command.UNLOCK, {})
    assert server.count("drulck") == 1


def test_missing_credentials(server):
    with pytest.raises(NotConfigured):
        HyundaiProvider(Settings(_env_file=None)).login()
    assert server.calls == []


def test_automatic_sync(server, config, connected, session_factory):
    with session_factory() as db:
        vehicle_service.import_vehicles(db, connected)
    sync_once(connected, session_factory)
    sync_once(connected, session_factory)
    server.status_date = "20261230160000"
    sync_once(connected, session_factory)
    with session_factory() as db:
        vehicle = db.query(Vehicle).one()
        assert len(vehicle_service.list_statuses(db, vehicle.id, 10)) == 2
    assert server.count("rltmvhclsts") == 0

    server.calls.clear()
    config.BLUELINK_TOKEN_FILE.unlink()
    sync_once(HyundaiProvider(config), session_factory)
    assert server.calls == []
