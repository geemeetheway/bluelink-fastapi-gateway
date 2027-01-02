import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import ADMIN_HEADERS

from app.db.models.public_charge import ChargeReceipt, PublicCharge
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.schemas.public_charge import PublicChargeWrite
from app.services import history, public_charges, reports, vehicle_settings
from tests.test_reports import AWAY, CONFIG, HOME, charge

URL = "/vehicles/1/public-charges"
NOON = datetime(2026, 12, 20, 12, 0)
JPEG = b"\xff\xd8\xff\xe0" + b"photo" * 50
PDF = b"%PDF-1.7 recu"


@pytest.fixture
def road(client, session_factory):
    """Le 20 décembre : une recharge à une borne, de 12 h à 12 h 30, estimée à 30 kWh."""
    client.post("/vehicles", json={"external_id": "a"})
    db = session_factory()
    vehicle_settings.save_config(db, 1, CONFIG)
    charge(db, NOON, AWAY)
    db.commit()

    def pay(at, cost=12.5, **values):
        payload = PublicChargeWrite(at=at.replace(tzinfo=UTC), cost=cost, **values)
        return public_charges.save(db, PublicCharge(vehicle_id=1), payload)

    def sessions(first=date(2026, 12, 1)):
        return history.charge_sessions(db, 1, CONFIG, first)

    db.pay, db.sessions = pay, sessions
    yield db
    db.close()


# --- Rattachement -----------------------------------------------------
@pytest.mark.parametrize("minutes", [0, 15, 30, 90, -60])
def test_a_payment_finds_its_charge(road, minutes):
    road.pay(NOON + timedelta(minutes=minutes), network="FLO")
    [session] = road.sessions()
    assert (session.cost, session.energy_kwh, session.at_home) == (12.5, 30, False)
    assert (session.from_level, session.to_level) == (50, 80)
    assert [c.network for c in session.charges] == ["FLO"]


@pytest.mark.parametrize("minutes", [91, -61])
def test_a_payment_alone_is_shown(road, minutes):
    at = NOON + timedelta(minutes=minutes)
    road.pay(at, energy_kwh=8)
    alone, detected = sorted(road.sessions(), key=lambda s: s.from_level is not None)
    assert detected.cost is None
    assert (alone.from_level, alone.to_level) == (None, None)
    assert (alone.cost, alone.energy_kwh, alone.at_home) == (12.5, 8, False)
    assert alone.ended_at == at.replace(tzinfo=UTC)


def test_the_closest_charge_wins(road):
    charge(road, NOON + timedelta(hours=2), AWAY, 80, 90)
    road.commit()
    road.pay(NOON + timedelta(minutes=100))  # 70 min après l'une, 20 avant l'autre
    later, first = road.sessions()
    assert (first.cost, later.cost) == (None, 12.5)


def test_a_charge_at_home_never_takes_a_payment(road):
    charge(road, NOON + timedelta(days=1), HOME)
    road.commit()
    road.pay(NOON + timedelta(days=1, minutes=10))
    home = next(s for s in road.sessions() if s.at_home)
    assert (home.cost, home.charges) == (3, [])
    assert len(road.sessions()) == 3


def test_a_payment_settles_an_unknown_place(road):
    """Sans maison définie, une recharge est comptée au prix de la maison."""
    nowhere = VehicleConfig(battery_kwh=90, price_cents=10)
    [before] = history.charge_sessions(road, 1, nowhere, date(2026, 12, 1))
    road.pay(NOON)
    [after] = history.charge_sessions(road, 1, nowhere, date(2026, 12, 1))
    assert (before.at_home, before.cost) == (None, 3)
    assert (after.at_home, after.cost) == (False, 12.5)


def test_measured_energy_replaces_the_estimate_when_complete(road):
    road.pay(NOON, energy_kwh=14.2)
    assert road.sessions()[0].energy_kwh == 14.2
    road.pay(NOON + timedelta(minutes=20), cost=2)
    [session] = road.sessions()
    assert (session.cost, session.energy_kwh) == (14.5, 30)  # une énergie manque


def test_a_free_charge_is_not_an_unknown_cost(road):
    road.pay(NOON, cost=0)
    [month] = history.charge_months(road.sessions())
    assert (month.unknown_sessions, month.public.cost, month.public.cents_per_kwh) == (0, 0, 0)


def test_the_period_keeps_a_payment_made_just_after(road):
    """La recharge finit avant minuit, le paiement est daté d'après."""
    charge(road, datetime(2026, 12, 11, 4, 0), AWAY)  # finit le 10 à 23 h 30
    road.commit()
    road.pay(datetime(2026, 12, 11, 5, 10))  # le 11 à 0 h 10
    assert len(road.sessions(date(2026, 12, 11))) == 1


def test_the_period_keeps_a_payment_made_just_before(road):
    """Payé le 10 à 23 h 50, mais la recharge finit le 11 à 0 h 20."""
    charge(road, datetime(2026, 12, 11, 4, 50), AWAY)
    road.flush()
    for status in road.query(VehicleStatus).filter_by(timestamp=datetime(2026, 12, 11, 4, 30)):
        status.timestamp = datetime(2026, 12, 11, 5, 20)
    road.commit()
    road.pay(datetime(2026, 12, 11, 4, 50))
    assert [s.cost for s in road.sessions(date(2026, 12, 11))] == [None, 12.5]


def test_payments_of_another_car_stay_there(road):
    road.add(Vehicle(external_id="b"))
    road.commit()
    payload = PublicChargeWrite(at=NOON.replace(tzinfo=UTC), cost=99)
    public_charges.save(road, PublicCharge(vehicle_id=2), payload)
    assert [s.cost for s in road.sessions()] == [None]


# --- Maison et bornes -------------------------------------------------
def test_an_unknown_place_counts_as_home(road):
    nowhere = VehicleConfig(battery_kwh=90, price_cents=10)
    sessions = history.charge_sessions(road, 1, nowhere, date(2026, 12, 1))
    [month] = history.charge_months(sessions)
    assert (month.home.sessions, month.public.sessions) == (1, 0)


def test_home_and_public_by_month(road):
    charge(road, datetime(2026, 12, 10, 3), HOME)
    charge(road, datetime(2026, 12, 15, 18), AWAY, 40, 60)
    road.commit()
    road.pay(NOON, cost=12, energy_kwh=24)
    road.pay(datetime(2026, 12, 18, 12), cost=5)  # non détectée, énergie inconnue
    [december] = reports.monthly_reports(road, 1, CONFIG, 1, date(2026, 12, 31))
    home, public = december.home, december.public
    assert (home.sessions, home.energy_kwh, home.cost, home.cents_per_kwh) == (1, 30, 3, 10)
    assert (public.sessions, public.energy_kwh, public.cost) == (3, 44, 17)
    assert public.cents_per_kwh == 50  # sans le 5 $ dont l'énergie est inconnue
    assert (december.unknown_sessions, december.unknown_energy_kwh) == (1, 20)
    assert (december.cost, december.charged_kwh) == (20, 74)


def test_savings_and_message_count_the_payments(road):
    from app.db.models.history import DailyDriving

    road.add(
        DailyDriving(vehicle_id=1, day=date(2026, 12, 20), distance_km=100, energy_kwh=20)
    )
    road.commit()

    def december():
        return reports.monthly_reports(road, 1, CONFIG, 1, date(2026, 12, 31))[0]

    assert december().savings == 12
    assert "1 recharge publique à coût inconnu" in reports.summary(december())
    road.pay(NOON, cost=7)
    assert december().savings == 5
    assert "inconnu" not in reports.summary(december())


# --- Routes -----------------------------------------------------------
BODY = {"at": "2026-12-20T12:30:00Z", "cost": 9.99, "network": " FLO ", "note": None}


def test_add_change_and_delete(client, road):
    created = client.post(URL, json=BODY)
    assert created.status_code == 201
    saved = created.json()
    assert (saved["network"], saved["cost"], saved["receipt"]) == ("FLO", 9.99, None)
    assert saved["at"] == "2026-12-20T12:30:00Z"
    one = f"{URL}/{saved['id']}"
    changed = client.put(one, json={**BODY, "cost": 3, "energy_kwh": 7.5}).json()
    assert (changed["id"], changed["cost"], changed["energy_kwh"]) == (saved["id"], 3, 7.5)
    shown = client.get("/vehicles/1/history/charges?days=365").json()["sessions"]
    assert [c["id"] for s in shown for c in s["charges"]] == [saved["id"]]
    assert client.delete(one).status_code == 204
    assert client.put(one, json=BODY).status_code == 404


def test_the_hour_may_come_in_local_time(client, road):
    local = {**BODY, "at": "2026-12-20T07:30:00-05:00"}
    assert client.post(URL, json=local).status_code == 201
    assert road.query(PublicCharge.at).scalar() == datetime(2026, 12, 20, 12, 30)


@pytest.mark.parametrize(
    "changes",
    [
        {"cost": -1},
        {"cost": None},
        {"energy_kwh": 0},
        {"at": "2026-12-20T12:30:00"},
        {"at": "2126-12-20T12:30:00Z"},
        {"network": ""},
    ],
)
def test_refused_values(client, road, changes):
    assert client.post(URL, json={**BODY, **changes}).status_code == 422


def test_another_car_cannot_reach_it(client, road):
    client.post("/vehicles", json={"external_id": "b"})
    one = client.post(URL, json=BODY).json()["id"]
    other = f"/vehicles/2/public-charges/{one}"
    assert client.put(other, json=BODY).status_code == 404
    assert client.delete(other).status_code == 404
    assert client.get(f"{other}/receipt").status_code == 404


# --- Reçus ------------------------------------------------------------
@pytest.fixture
def receipt(client, road):
    return f"{URL}/{client.post(URL, json=BODY).json()['id']}/receipt"


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (JPEG, "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n...", "image/png"),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
        (PDF, "application/pdf"),
    ],
)
def test_receipt_types(client, receipt, data, kind):
    assert client.put(receipt, content=data).json()["receipt"] == kind
    answer = client.get(receipt)
    assert (answer.content, answer.headers["content-type"]) == (data, kind)
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in answer.headers["cache-control"]


@pytest.mark.parametrize("data", [b"", b"<html><script>", b"<svg onload=x>", b"GIF89a"])
def test_anything_else_is_refused(client, receipt, data):
    """Le type annoncé ne compte pas : le contenu décide."""
    answer = client.put(receipt, content=data, headers={"Content-Type": "image/jpeg"})
    assert answer.status_code == 415
    assert client.get(receipt).status_code == 404


def test_a_heavy_receipt_is_refused(client, receipt):
    limit = public_charges.MAX_RECEIPT_BYTES
    assert client.put(receipt, content=JPEG.ljust(limit, b"0")).status_code == 200
    assert client.put(receipt, content=JPEG.ljust(limit + 1, b"0")).status_code == 413


def test_replace_and_remove_a_receipt(client, receipt):
    client.put(receipt, content=JPEG)
    client.put(receipt, content=PDF)
    assert client.get(receipt).content == PDF
    assert client.delete(receipt).status_code == 204
    assert client.get(receipt).status_code == 404


def test_receipts_are_exported(client, receipt):
    client.put(receipt, content=JPEG)
    answer = client.get("/admin/export", headers=ADMIN_HEADERS)
    archive = zipfile.ZipFile(io.BytesIO(answer.content))
    [row] = json.loads(archive.read("public_charges.json"))
    assert (row["cost"], row["network"]) == (9.99, "FLO")
    assert archive.read(f"recus/{row['id']}.jpg") == JPEG
    assert json.loads(archive.read("charge_receipts.json")) == [
        {"charge_id": row["id"], "content_type": "image/jpeg"}
    ]


@pytest.mark.parametrize("what", ["charge", "vehicle"])
def test_receipts_disappear_with_the_rest(client, receipt, road, what):
    client.put(receipt, content=JPEG)
    if what == "charge":
        client.delete(receipt.removesuffix("/receipt"))
    else:
        road.delete(road.get(Vehicle, 1))
        road.commit()
    road.expire_all()
    assert road.query(ChargeReceipt).count() == road.query(PublicCharge).count() == 0
