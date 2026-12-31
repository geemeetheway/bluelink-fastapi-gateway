import pytest
from pydantic import SecretStr

from app.core.config import Settings, settings
from app.services.telematics.demo import DEMO_CODE


@pytest.fixture
def car(client):
    """Véhicule simulé, connecté et importé."""
    assert client.post("/bluelink/login").json()["code_required"] is True
    assert client.post("/bluelink/code/send", json={"method": "email"}).status_code == 204
    assert client.post("/bluelink/code/verify", json={"code": DEMO_CODE}).json()["connected"]
    return client.post("/bluelink/vehicles/import").json()[0]


# --- Authentification -------------------------------------------------
def test_health_is_public(client):
    assert client.get("/health", headers={"X-API-Key": ""}).status_code == 200


def test_every_other_route_requires_the_key(client):
    routes = {
        (method.upper(), path.removeprefix("/api/v1"))
        for path, methods in client.app.openapi()["paths"].items()
        for method in methods
    } - {("GET", "/health")}
    assert len(routes) > 15
    for method, path in routes:
        url = path.replace("{vehicle_id}", "1").replace("{action_id}", "a")
        for key in ("", "mauvaise-cle-de-seize"):
            response = client.request(method, url, headers={"X-API-Key": key})
            assert response.status_code == 401, (method, path)


@pytest.mark.parametrize("key", [None, SecretStr("trop-courte")])
def test_refuses_everything_without_a_proper_key(client, monkeypatch, key):
    monkeypatch.setattr(settings, "API_KEY", key)
    sent = key.get_secret_value() if key else ""
    assert client.get("/vehicles", headers={"X-API-Key": sent}).status_code == 503


def test_unknown_api_address_is_not_found(client):
    assert client.get("/inexistant").status_code == 404


# --- Réglages ---------------------------------------------------------
def test_starts_without_bluelink_credentials(monkeypatch):
    monkeypatch.delenv("API_KEY")
    assert Settings(_env_file=None).BLUELINK_USERNAME is None


@pytest.mark.parametrize("prefix", ["MYBLUELINK_", "BLUELINK_"])
def test_accepts_both_variable_names(monkeypatch, prefix):
    monkeypatch.setenv(f"{prefix}USERNAME", "jimmy")
    assert Settings(_env_file=None).BLUELINK_USERNAME == "jimmy"


def test_rejects_too_frequent_sync(monkeypatch):
    monkeypatch.setenv("BLUELINK_SYNC_MINUTES", "1")
    with pytest.raises(ValueError):
        Settings(_env_file=None)


# --- Véhicules --------------------------------------------------------
def test_duplicate_vehicle_is_a_conflict(client):
    vehicle = {"external_id": "a", "vin": "V1", "nickname": "Ioniq"}
    assert client.post("/vehicles", json=vehicle).status_code == 201
    assert client.post("/vehicles", json=vehicle).status_code == 409
    assert len(client.get("/vehicles").json()) == 1


def test_unknown_vehicle(client):
    assert client.get("/vehicles/99").status_code == 404
    assert client.post("/vehicles/99/commands/unlock").status_code == 404


def test_vehicle_without_hyundai_link_cannot_receive_commands(client):
    vehicle = client.post("/vehicles", json={"vin": "V1"}).json()
    assert client.post(f"/vehicles/{vehicle['id']}/commands/lock").status_code == 422


# --- Connexion et état ------------------------------------------------
def test_login_required_before_reading(client):
    vehicle = client.post("/vehicles", json={"external_id": "a"}).json()
    assert client.post(f"/vehicles/{vehicle['id']}/status/refresh").status_code == 409


def test_no_status_yet(client):
    vehicle = client.post("/vehicles", json={"external_id": "a"}).json()
    assert client.get(f"/vehicles/{vehicle['id']}/status/latest").status_code == 404


def test_wrong_code(client):
    client.post("/bluelink/login")
    response = client.post("/bluelink/code/verify", json={"code": "000000"})
    assert response.status_code == 422
    assert client.get("/bluelink").json()["connected"] is False


def test_import_twice_keeps_one_vehicle_and_the_nickname(client, car):
    again = client.post("/bluelink/vehicles/import").json()
    assert [v["id"] for v in again] == [car["id"]]


def test_same_reading_is_stored_once(client, car):
    url = f"/vehicles/{car['id']}"
    first = client.post(f"{url}/status/refresh").json()
    second = client.post(f"{url}/status/refresh").json()
    assert first["id"] == second["id"]
    assert first["timestamp"].endswith("Z")
    woken = client.post(f"{url}/status/refresh", params={"wake_car": True}).json()
    assert woken["id"] != first["id"]
    assert [s["id"] for s in client.get(f"{url}/statuses?limit=2").json()] == [
        woken["id"],
        first["id"],
    ]


# --- Commandes --------------------------------------------------------
@pytest.mark.parametrize(
    ("path", "body", "expected"),
    [
        ("unlock", None, {"doors_locked": False}),
        ("climate/start", {"temperature": 21.5}, {"climate_on": True}),
        ("charge/start", None, {"is_charging": True}),
        (
            "charge/limits",
            {"ac": 90, "dc": 70},
            {"charge_limit_ac": 90, "charge_limit_dc": 70},
        ),
    ],
)
def test_command_changes_the_car(client, car, path, body, expected):
    url = f"/vehicles/{car['id']}"
    sent = client.post(f"{url}/commands/{path}", json=body)
    assert sent.status_code == 202
    assert sent.json()["state"] == "pending"
    followed = client.get(f"{url}/commands/{sent.json()['action_id']}").json()
    assert followed["state"] == "success"
    status = client.post(f"{url}/status/refresh").json()
    assert {k: status[k] for k in expected} == expected


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("climate/start", {"temperature": 40}),
        ("climate/start", {"temperature": 21.3}),
        ("climate/start", {"duration_minutes": 90}),
        ("charge/limits", {"ac": 40, "dc": 80}),
        ("charge/limits", {"ac": 85, "dc": 80}),
    ],
)
def test_out_of_range_options_are_rejected(client, car, path, body):
    response = client.post(f"/vehicles/{car['id']}/commands/{path}", json=body)
    assert response.status_code == 422
