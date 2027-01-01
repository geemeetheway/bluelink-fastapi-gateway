import io
import json
import re
import zipfile

import pytest
from conftest import ADMIN_HEADERS, API_HEADERS
from pydantic import SecretStr

from app.core.config import settings
from app.db.models.family import FamilyAccess
from app.db.models.vehicle import Vehicle
from app.main import app
from app.services.telematics import get_provider

ADMIN = {"headers": ADMIN_HEADERS}
OPEN = {("GET", "/health"), ("GET", "/family")}


@pytest.fixture
def car(client, provider):
    """Une voiture avec un relevé, puis un fournisseur qui n'accepte plus aucun appel."""
    provider._connected = True
    client.post("/vehicles", json={"external_id": "demo", "vin": "VINSECRET1234"})
    client.post("/vehicles/1/status/refresh")

    class Untouchable:
        def __getattr__(self, name):
            raise AssertionError(f"Hyundai a été appelé : {name}")

    app.dependency_overrides[get_provider] = Untouchable
    return client


@pytest.fixture
def invite(car):
    def create(name="Maman", **values):
        response = car.post("/admin/family", json={"name": name, **values}, **ADMIN)
        assert response.status_code == 201
        created = response.json()
        return created["id"], {"X-API-Key": created["key"]}

    return create


def routes():
    return [
        (method.upper(), path.removeprefix("/api/v1"))
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    ]


# --- Ce que la clé n'ouvre pas ----------------------------------------
def test_the_key_opens_nothing_else(car, invite):
    """Aucune commande, aucun réglage, aucun réveil : toutes les routes, une par une."""
    _, family = invite(show_position=True)
    closed = [route for route in routes() if route not in OPEN]
    assert len(closed) > 60
    assert ("POST", "/vehicles/{vehicle_id}/commands/unlock") in closed
    for method, path in closed:
        response = car.request(method, re.sub(r"{\w+}", "1", path), headers=family, json={})
        assert response.status_code == 401, (method, path)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_the_family_page_only_reads(car, invite, method):
    _, family = invite()
    assert car.request(method, "/family", headers=family, json={}).status_code == 405


def test_no_other_key_opens_the_family_page(car, monkeypatch):
    for name in ("READ_API_KEY", "ASSIST_API_KEY"):
        monkeypatch.setattr(settings, name, SecretStr(f"{name}-de-test-assez-longue"))
    keys = [None, "", API_HEADERS["X-API-Key"], ADMIN_HEADERS["X-API-Key"]]
    keys += [f"{name}-de-test-assez-longue" for name in ("READ_API_KEY", "ASSIST_API_KEY")]
    for key in keys:
        headers = {"X-API-Key": key or ""}
        assert car.get("/family", headers=headers).status_code == 401


def test_only_the_administration_manages_access(car, invite):
    invite()
    for method, path in (
        ("GET", "/admin/family"),
        ("POST", "/admin/family"),
        ("PATCH", "/admin/family/1"),
        ("DELETE", "/admin/family/1"),
    ):
        assert car.request(method, path, json={"name": "x"}).status_code == 401


# --- Ce qu'elle montre ------------------------------------------------
def test_shows_the_car_without_calling_hyundai(car, invite):
    _, family = invite()
    response = car.get("/family", headers=family)
    assert response.headers["cache-control"] == "no-store"
    assert "VINSECRET" not in response.text
    data = response.json()
    assert data["person"] == "Maman"
    [shown] = data["cars"]
    assert set(shown) == {
        "name",
        "battery_level",
        "range_km",
        "charge_limit",
        "is_charging",
        "is_plugged",
        "remaining_charge_minutes",
        "doors_locked",
        "read_at",
        "latitude",
        "longitude",
    }
    assert (shown["battery_level"], shown["doors_locked"]) == (72, True)


def test_the_position_is_hidden_until_shared(car, invite):
    access, family = invite()

    def position():
        [shown] = car.get("/family", headers=family).json()["cars"]
        return shown["latitude"], shown["longitude"]

    assert position() == (None, None)
    for shared, expected in ((True, (46.8139, -71.208)), (False, (None, None))):
        url = f"/admin/family/{access}"
        changed = car.patch(url, json={"show_position": shared}, **ADMIN).json()
        assert (changed["show_position"], changed["name"]) == (shared, "Maman")
        assert position() == expected


def test_hidden_and_unlinked_cars_stay_private(car, invite, session_factory):
    _, family = invite()
    car.post("/vehicles", json={"nickname": "Ajoutée à la main"})
    assert len(car.get("/family", headers=family).json()["cars"]) == 1
    for field, hidden, back in (("is_active", False, True), ("external_id", None, "demo")):
        for value, shown in ((hidden, 0), (back, 1)):
            with session_factory() as db:
                setattr(db.get(Vehicle, 1), field, value)
                db.commit()
            assert len(car.get("/family", headers=family).json()["cars"]) == shown


# --- Gérer les accès --------------------------------------------------
def test_removing_one_access_leaves_the_others(car, invite):
    first, mother = invite("Maman")
    _, father = invite("Papa", show_position=True)
    assert mother != father
    assert car.get("/family", headers=mother).status_code == 200
    assert car.delete(f"/admin/family/{first}", **ADMIN).status_code == 204
    assert car.get("/family", headers=mother).status_code == 401
    assert car.get("/family", headers=father).json()["person"] == "Papa"
    assert car.delete(f"/admin/family/{first}", **ADMIN).status_code == 404


def test_the_key_is_shown_once_and_never_kept(car, invite, session_factory):
    _, family = invite()
    key = family["X-API-Key"]
    assert len(key) > 40
    assert "key" not in car.get("/admin/family", **ADMIN).json()[0]
    with session_factory() as db:
        [row] = db.query(FamilyAccess)
        stored = [str(getattr(row, c.name)) for c in FamilyAccess.__table__.columns]
        fingerprint = row.key_hash
    assert not any(key in value for value in stored)
    archive = zipfile.ZipFile(io.BytesIO(car.get("/admin/export", **ADMIN).content))
    exported = "".join(archive.read(name).decode() for name in archive.namelist())
    assert "Maman" in exported
    assert key not in exported
    assert fingerprint not in exported


def test_last_use(car, invite, session_factory):
    access, family = invite()

    def last_use():
        return car.get("/admin/family", **ADMIN).json()[0]["last_used_at"]

    assert last_use() is None
    car.get("/family", headers=family)
    first = last_use()
    assert first is not None
    car.get("/family", headers=family)
    assert last_use() == first  # à une minute près
    with session_factory() as db:
        row = db.get(FamilyAccess, access)
        row.last_used_at = row.last_used_at.replace(year=2020)
        db.commit()
    car.get("/family", headers=family)
    assert last_use() >= first


@pytest.mark.parametrize("name", ["", "   ", "x" * 41, None])
def test_a_name_is_required(car, name):
    body = json.dumps({"name": name})
    headers = {**ADMIN_HEADERS, "Content-Type": "application/json"}
    assert car.post("/admin/family", content=body, headers=headers).status_code == 422
