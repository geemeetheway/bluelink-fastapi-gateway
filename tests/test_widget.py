import pytest
from conftest import ADMIN_HEADERS, API_HEADERS
from pydantic import SecretStr

from app.core.config import settings

READ = {"X-API-Key": "cle-lecture-de-test-1"}
ASSIST = {"X-API-Key": "cle-raccourci-de-test"}


@pytest.fixture
def car(client, provider, monkeypatch):
    monkeypatch.setattr(settings, "READ_API_KEY", SecretStr(READ["X-API-Key"]))
    monkeypatch.setattr(settings, "ASSIST_API_KEY", SecretStr(ASSIST["X-API-Key"]))
    provider._connected = True
    client.post("/vehicles", json={"external_id": "demo", "vin": "VINSECRET1234"})
    return client


def test_widget_reads_only_what_is_stored(car, provider, monkeypatch):
    assert car.get("/widget", headers=READ).status_code == 404
    car.post("/vehicles/1/status/refresh")
    monkeypatch.setattr(provider, "fetch_status", None)  # aucun appel à Hyundai
    data = car.get("/widget", headers=READ).json()
    assert set(data) == {
        "name",
        "battery_level",
        "range_km",
        "doors_locked",
        "is_charging",
        "read_at",
    }
    assert (data["battery_level"], data["doors_locked"]) == (72, True)


def test_read_key_opens_nothing_else(car):
    paths = [
        (method.upper(), path.removeprefix("/api/v1"))
        for path, methods in car.app.openapi()["paths"].items()
        for method in methods
        if path not in ("/api/v1/health", "/api/v1/widget")
    ]
    assert len(paths) > 40
    for method, path in paths:
        for name in ("vehicle_id", "trip_id", "device_id"):
            path = path.replace(f"{{{name}}}", "1")
        response = car.request(method, path.replace("{action_id}", "a"), headers=READ)
        assert response.status_code == 401, (method, path)


def test_keys_accepted_by_the_widget(car):
    car.post("/vehicles/1/status/refresh")
    for headers, expected in (
        (READ, 200),
        (ASSIST, 200),
        (API_HEADERS, 200),
        (ADMIN_HEADERS, 401),
        ({"X-API-Key": ""}, 401),
    ):
        assert car.get("/widget", headers=headers).status_code == expected
