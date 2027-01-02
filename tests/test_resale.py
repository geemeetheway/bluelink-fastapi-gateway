import io
import json
import re
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import pytest
from conftest import ADMIN_HEADERS
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.graphics.shapes import String

from app.db.models.history import Trip
from app.db.models.maintenance import (
    MaintenanceEntry,
    MaintenanceItem,
    MaintenanceReceipt,
    TireSet,
)
from app.db.models.public_charge import PublicCharge
from app.db.models.recall import Recall, RecallCheck
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import BatteryMonth
from app.schemas.resale import ResaleChoice
from app.services import receipts, resale, resale_pdf, vehicle_settings
from app.services.resale import Gap
from tests.test_battery_health import CONFIG as BATTERY
from tests.test_battery_health import fill as discharge
from tests.test_reports import AWAY, CONFIG, HOME, charge

VIN = "KM8TEST0000000001"
NOW = datetime(2027, 1, 2, 15, 0, tzinfo=UTC)
TODAY = date(2027, 1, 2)
SECRETS = ("rue des Érables", "46.8", "46,8", "-71", "Famille Tremblay", "FLO", "127,50")


def reading(db, day, km=None, hour=17, **values):
    at = datetime(day.year, day.month, day.day, hour)
    db.add(VehicleStatus(vehicle_id=1, timestamp=at, odometer_km=km, **values))


@pytest.fixture
def car(client, session_factory):
    """Du 1er octobre au 2 janvier, 40 km par jour, avec douze jours de silence."""
    client.post("/vehicles", json={"external_id": "a", "nickname": "Famille Tremblay"})
    db = session_factory()
    vehicle = db.get(Vehicle, 1)
    vehicle.vin, vehicle.model, vehicle.model_year = VIN, "IONIQ 5", 2024
    vehicle_settings.save_config(db, 1, CONFIG)
    first = date(2026, 10, 1)
    for index in range(94):
        day = first + timedelta(days=index)
        if not date(2026, 11, 5) < day < date(2026, 11, 17):
            reading(db, day, 20_000 + 40 * index, latitude=AWAY[0], longitude=AWAY[1])
    db.commit()

    def collect(**choice):
        return resale.collect(db, vehicle, CONFIG, ResaleChoice(**choice), NOW)

    def log(day=date(2026, 12, 1), title="Inspection annuelle", receipt=None, **values):
        entry = MaintenanceEntry(
            vehicle_id=1, done_on=day, title=title, odometer_km=22_000, **values
        )
        db.add(entry)
        db.flush()
        if receipt:
            kind = receipts.content_type(receipt) or "image/jpeg"
            db.add(MaintenanceReceipt(entry_id=entry.id, content_type=kind, data=receipt))
        db.commit()
        return entry

    db.collect, db.log = collect, log
    yield db
    db.close()


def pages(content: bytes) -> list[str]:
    found = [page.extract_text() for page in PdfReader(io.BytesIO(content)).pages]
    return [re.sub(r"\s+", " ", text) for text in found]


def written(data) -> str:
    return " ".join(pages(resale_pdf.render(data)))


def photo(size=(300, 400), kind="JPEG", mode="RGB", **options) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, "white").save(out, kind, **options)
    return out.getvalue()


def blank_pdf(count=1, password=None) -> bytes:
    writer = PdfWriter()
    for _ in range(count):
        writer.add_blank_page(300, 500)
    if password:
        writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


# --- Période et interruptions ------------------------------------------
def test_period_and_gaps(car):
    data = car.collect()
    assert data.period == (date(2026, 10, 1), TODAY)
    assert data.gaps == [Gap(date(2026, 11, 5), date(2026, 11, 17), 480)]
    text = written(data)
    assert "préparé le 2 janvier 2027" in text
    assert "Du 1er octobre 2026 au 2 janvier 2027. Rien n'a été enregistré avant." in text
    assert "5 novembre 2026 17 novembre 2026 480 km" in text


@pytest.mark.parametrize(("silence", "expected"), [(7, 0), (8, 1)])
def test_a_gap_lasts_more_than_seven_days(silence, expected):
    first = TODAY - timedelta(days=silence)
    assert len(resale.find_gaps([(first, 10.0), (TODAY, 20.0)], TODAY)) == expected


def test_silence_until_today_is_a_gap():
    """La distance reste inconnue : rien n'a été reçu depuis."""
    last = TODAY - timedelta(days=30)
    assert resale.find_gaps([(last, 10.0)], TODAY) == [Gap(last, TODAY, None)]


def test_a_gap_uses_the_last_known_odometer():
    days = [(date(2026, 12, 1), 100.0), (date(2026, 12, 2), None), (TODAY, 400.0)]
    assert resale.find_gaps(days, TODAY)[0].km == 300


def test_no_gap_is_said(car):
    data = car.collect()
    data.gaps.clear()
    text = written(data)
    assert "Aucune interruption de plus de sept jours." in text
    assert "En gris" not in text


def test_days_are_local(car):
    """Un relevé de 2 h UTC le 3 janvier est encore du 2 janvier ici."""
    reading(car, date(2027, 1, 3), 23_800, hour=2)
    car.commit()
    data = car.collect()
    assert data.period[1] == TODAY
    assert data.kilometres[-1] == (TODAY, 23_800)


def test_the_last_known_odometer_of_the_day_counts(car):
    """Le dernier relevé de la journée ne donne pas toujours l'odomètre."""
    reading(car, TODAY, 23_750, hour=18)
    reading(car, TODAY, None, hour=19)
    car.commit()
    assert car.collect().kilometres[-1] == (TODAY, 23_750)


def test_a_car_without_any_reading(client, session_factory):
    client.post("/vehicles", json={"external_id": "a"})
    answer = client.get("/vehicles/1/resale")
    [text] = pages(answer.content)
    assert "Données de la voiture Aucune" in text
    assert "Pas assez de relevés" in text
    assert "Pas assez de mesures pour donner une estimation." in text
    assert "Aucune recharge dans les données." in text
    assert "Aucun travail n'est noté" in text
    assert "n'a pas encore été consultée" in text


# --- Parties ------------------------------------------------------------
TITLES = {
    "kilometres": "Kilomètres",
    "battery": "Capacité estimée de la batterie",
    "charging": "Habitudes de recharge",
    "maintenance": "Entretien Selon",
    "recalls": "Rappels de sécurité",
}


@pytest.mark.parametrize("section", TITLES)
def test_only_the_chosen_sections(car, section):
    car.log()
    text = written(car.collect(section=[section]))
    assert [name for name, title in TITLES.items() if title in text] == [section]


def test_kilometres(car):
    data = car.collect()
    assert (data.odometer, len(data.kilometres)) == (23_720, 83)
    text = written(data)
    assert "Odomètre 23 720 km" in text
    assert "3 720 km du 1er octobre 2026 au 2 janvier 2027, soit environ 1 216 km" in text
    assert "L'odomètre indiquait 20 000 km au premier relevé." in text


def test_capacity_is_an_estimate_with_its_margin(car):
    data = car.collect(section=["battery"])
    data.battery.months += [
        BatteryMonth(month=month, windows=4, capacity_kwh=kwh, margin_kwh=1.2, percent=part)
        for month, kwh, part in (("2026-12", 74.1, 96), ("2026-10", 74.9, 97))
    ]
    text = written(data)
    assert "Environ 74,1 kWh, à 1,2 kWh près, en décembre 2026. C'est 96 %" in text
    assert "Octobre 2026 74,9 ± 1,2 kWh 97 % 4" in text
    for month in ("Novembre 2026", "Janvier 2027"):
        assert f"{month} Pas assez de mesures" in text
    assert "Septembre 2026" not in text
    assert "Comment cette estimation est faite" in text
    assert "pas une mesure de Hyundai" in text
    assert "ne remplace pas un test de batterie fait par un concessionnaire" in text


def test_capacity_covers_the_whole_period(client, session_factory):
    client.post("/vehicles", json={"external_id": "a"})
    with session_factory() as db:
        vehicle_settings.save_config(db, 1, BATTERY)
        discharge(db, cycles=3)
    text = " ".join(pages(client.get("/vehicles/1/resale?section=battery").content))
    assert "Environ 75,0 kWh, à 0,5 kWh près" in text
    assert "de la capacité de référence, 80,0 kWh" in text


def test_charging_habits(car):
    charge(car, datetime(2026, 12, 10, 12), HOME, 40, 80)
    charge(car, datetime(2026, 12, 12, 12), HOME, 60, 81)
    charge(car, datetime(2026, 12, 20, 12), AWAY, 50, 100)
    charge(car, datetime(2026, 9, 1, 12), HOME, 50, 90)
    car.add(PublicCharge(vehicle_id=1, at=datetime(2026, 12, 25, 12), cost=5, energy_kwh=10))
    car.commit()
    found = car.collect().charging
    assert (found.home.sessions, found.public.sessions, found.unknown.sessions) == (3, 2, 0)
    assert found.levels == (1, 2, 1)
    assert found.sessions == 5
    text = written(car.collect(section=["charging"]))
    assert "À la maison 3" in text
    assert "91 à 100 % 1 25 %" in text
    assert "Lieu inconnu" not in text


def test_an_unknown_home_is_not_called_a_public_charge(car):
    charge(car, datetime(2026, 12, 10, 12), HOME, 40, 80)
    car.commit()
    config = CONFIG.model_copy(update={"home_latitude": None, "home_longitude": None})
    choice = ResaleChoice(section=["charging"])
    data = resale.collect(car, car.get(Vehicle, 1), config, choice, NOW)
    text = written(data)
    assert "Lieu inconnu 1" in text
    assert "maison" not in text and "Ailleurs" not in text


def test_maintenance_and_tires(car):
    tires = TireSet(vehicle_id=1, name="Nokian", season="winter", start_km=8000)
    car.add(tires)
    car.flush()
    car.log(date(2026, 11, 20), "Pose : Nokian", tire_set_id=tires.id)
    car.log(date(2026, 12, 5), "Freins <b> & étriers 🔧")
    text = written(car.collect(section=["maintenance"]))
    assert "5 décembre 2026 Freins <b> & étriers 22 000 km" in text
    assert "Nokian Hiver Sur la voiture 9 720 km" in text


def test_recalls(car):
    answers = {"2024174": None, "2024701": "repaired", "2025001": "to_repair", "2025002": None}
    for number, answer in {**answers, "2025003": "clear"}.items():
        car.add(
            Recall(
                vehicle_id=1,
                number=number,
                model="IONIQ 5",
                model_year=2024,
                first_seen_at=NOW,
                system="Haute tension",
                answer=answer,
                repaired_on=date(2025, 1, 15) if answer == "repaired" else None,
                replaces=["2024174"] if number == "2024701" else [],
            )
        )
    car.add(
        RecallCheck(
            vehicle_id=1,
            target="IONIQ 5 2024",
            checked_at=datetime(2026, 12, 31, 2, tzinfo=UTC),  # Le 30 au soir ici
            other_models=[],
        )
    )
    car.commit()
    text = written(car.collect(section=["recalls"]))
    assert "consultée le 30 décembre 2026" in text
    assert "2024-701 Haute tension Réparé le 15 janvier 2025" in text
    assert "2024-174 Haute tension Remplacé par 2024-701" in text
    assert "2025-001 Haute tension À réparer" in text
    assert "2025-002 Haute tension Pas vérifié" in text
    assert "2025-003 Haute tension Ne touche pas cette voiture" in text
    assert "Le numéro de série n'a pas été vérifié chez Hyundai." in text


# --- Ce qui n'y est pas -------------------------------------------------
def test_no_place_trip_address_cost_or_note(car):
    place = "123 rue des Érables"
    charge(car, datetime(2026, 12, 20, 12), AWAY)
    car.add_all(
        [
            PublicCharge(
                vehicle_id=1, at=datetime(2026, 12, 20, 12), cost=9, network="FLO", note=place
            ),
            MaintenanceItem(
                vehicle_id=1,
                name="Permutation",
                every_km=10_000,
                since_on=TODAY,
                since_km=0,
                note=place,
            ),
            Trip(
                vehicle_id=1,
                left_after=datetime(2026, 12, 20, 9),
                arrived_at=datetime(2026, 12, 20, 10),
                distance_km=61,
            ),
        ]
    )
    car.log(note=place, cost=127.5, receipt=photo())
    data = car.collect()
    # La mise en page ne reçoit même pas ces données.
    for secret in ("rue des Érables", "127.5", "FLO", "Famille Tremblay", VIN):
        assert secret not in repr(data), secret
    content = resale_pdf.render(data)
    text = " ".join(pages(content))
    assert "Inspection annuelle" in text
    for secret in (*SECRETS, VIN, "61 km", "nnexe"):
        assert secret not in text, secret
    metadata = str(PdfReader(io.BytesIO(content)).metadata)
    assert "IONIQ 5" in metadata
    assert not any(secret in metadata for secret in (*SECRETS, VIN))


def test_the_serial_number_only_on_request(car):
    assert car.collect().vin is None
    assert f"Numéro de série {VIN}" in written(car.collect(vin=True))


# --- Documents joints ---------------------------------------------------
def test_annexes_in_order_with_their_pages(car):
    car.log(date(2026, 10, 5), "Freins", receipt=photo((3000, 1000)))
    car.log(date(2026, 11, 5), "Test de batterie", receipt=blank_pdf(3))
    car.log(date(2026, 12, 5), "Filtre", receipt=photo(kind="PNG", mode="RGBA"))
    car.log(date(2026, 12, 6), "Sans document")
    found = pages(resale_pdf.render(car.collect(section=["maintenance"], receipts=True)))
    assert len(found) == 1 + 1 + 3 + 1
    main, png, *scans, jpeg = found
    assert "Filtre (annexe 1)" in main and "Sans document 22 000 km" in main
    assert "1 Filtre, 5 décembre 2026 Page 2" in main
    assert "2 Test de batterie, 5 novembre 2026 Pages 3 à 5" in main
    assert "3 Freins, 5 octobre 2026 Page 6" in main
    assert "Page 1 de 6" in main
    assert "Annexe 1 : Filtre" in png and "Page 2 de 6" in png
    assert scans == ["", "", ""]
    assert "Annexe 3 : Freins" in jpeg and "Page 6 de 6" in jpeg


def test_a_large_photo_is_reduced(car):
    car.log(receipt=photo((3000, 1500)))
    content = resale_pdf.render(car.collect(section=["maintenance"], receipts=True))
    [image] = PdfReader(io.BytesIO(content)).pages[1].images
    assert image.image.size == (2000, 1000)


@pytest.mark.parametrize(
    "broken", [b"%PDF-1.7 abime", blank_pdf(password="secret"), b"\xff\xd8\xff coupee"]
)
def test_an_unreadable_document_is_said(car, broken):
    car.log(receipt=broken)
    [text] = pages(resale_pdf.render(car.collect(section=["maintenance"], receipts=True)))
    assert "1er décembre 2026 Fichier illisible, à remettre à part" in text
    assert "Page 1 de 1" in text


def test_documents_need_the_maintenance_section(car):
    car.log(receipt=photo())
    assert car.collect(section=["recalls"], receipts=True).documents == []
    assert car.collect(receipts=False).documents == []


def test_a_photo_loses_its_hidden_position(car):
    exif = Image.Exif()
    exif[0x0112] = 6  # Tournée d'un quart de tour
    exif[0x010E] = "123 rue des Erables"
    exif.get_ifd(0x8825)[2] = (46.0, 48.0, 50.0)
    original = photo((400, 200), exif=exif)
    assert b"Erables" in original
    car.log(receipt=original)
    content = resale_pdf.render(car.collect(section=["maintenance"], receipts=True))
    [image] = PdfReader(io.BytesIO(content)).pages[1].images
    assert b"Erables" not in image.data and not image.image.getexif()
    assert image.image.size == (200, 400)


# --- API ----------------------------------------------------------------
def test_the_api(client, car):
    answer = client.get("/vehicles/1/resale", params={"section": ["battery", "recalls"]})
    assert answer.headers["content-type"] == "application/pdf"
    assert "attachment" in answer.headers["content-disposition"]
    assert "no-store" in answer.headers["cache-control"]
    text = " ".join(pages(answer.content))
    assert "Capacité estimée" in text and "Kilomètres" not in text and VIN not in text
    assert VIN in " ".join(pages(client.get("/vehicles/1/resale?vin=true").content))


@pytest.mark.parametrize("query", ["section=trips", "position=true", "section="])
def test_unknown_choices_are_refused(client, car, query):
    assert client.get(f"/vehicles/1/resale?{query}").status_code == 422


def test_needs_the_main_key(client, car):
    assert client.get("/vehicles/1/resale", headers={"X-API-Key": "x"}).status_code == 401
    assert client.get("/vehicles/2/resale").status_code == 404


# --- Documents du carnet --------------------------------------------------
LOG = "/vehicles/1/maintenance/log"


@pytest.fixture
def document(client, car):
    return f"{LOG}/{car.log().id}/receipt"


def test_a_document_follows_its_line(client, car, document):
    other = car.log(date(2026, 12, 2), "Freins")
    assert client.get(document).status_code == 404
    data = photo()
    lines = client.put(document, content=data).json()["log"]
    assert [(line["title"], line["receipt"]) for line in lines] == [
        ("Freins", None),
        ("Inspection annuelle", "image/jpeg"),
    ]
    answer = client.get(document)
    assert (answer.content, answer.headers["content-type"]) == (data, "image/jpeg")
    assert 'filename="entretien-1.jpg"' in answer.headers["content-disposition"]
    assert client.get(f"{LOG}/{other.id}/receipt").status_code == 404
    assert (
        client.put(document, content=blank_pdf()).json()["log"][1]["receipt"].endswith("pdf")
    )
    assert client.delete(document).json()["log"][1]["receipt"] is None
    assert client.get(document).status_code == 404


def test_a_document_is_checked_and_belongs_to_its_car(client, document):
    assert client.put(document, content=b"<html>").status_code == 415
    heavy = b"%PDF-".ljust(receipts.MAX_BYTES + 1, b"0")
    assert client.put(document, content=heavy).status_code == 413
    client.post("/vehicles", json={"external_id": "b"})
    other = document.replace("/vehicles/1/", "/vehicles/2/")
    assert client.put(other, content=photo()).status_code == 404


def test_documents_are_exported_and_erased_with_their_line(client, car, document):
    data = photo()
    client.put(document, content=data)
    export = client.get("/admin/export", headers=ADMIN_HEADERS)
    archive = zipfile.ZipFile(io.BytesIO(export.content))
    assert archive.read("factures/1.jpg") == data
    assert json.loads(archive.read("maintenance_receipts.json")) == [
        {"entry_id": 1, "content_type": "image/jpeg"}
    ]
    client.delete(document.removesuffix("/receipt"))
    car.expire_all()
    assert car.query(MaintenanceReceipt).count() == 0


@pytest.mark.parametrize("today", [TODAY, date(2026, 12, 31), date(2026, 6, 15)])
def test_dates_never_touch_under_a_chart(car, today):
    """D'un jour à dix ans : au plus six dates, lisibles et dans la page."""
    data = car.collect()
    for length in [*range(1, 90), *range(90, 3650, 11)]:
        first = today - timedelta(days=length)
        plot = resale_pdf._plot(
            replace(data, period=(first, today), prepared_on=today, gaps=[]), 0, 100
        )
        labels = [s for s in plot.drawing.contents if isinstance(s, String) and s.y == 4]
        spans = sorted(label.getBounds()[::2] for label in labels)
        assert 2 <= len(spans) <= 6
        assert all(a[1] < b[0] for a, b in pairwise(spans)), (length, spans)
        assert spans[-1][1] < resale_pdf.WIDTH + resale_pdf.MARGIN / 2


def test_a_perfect_battery_still_has_a_chart(car):
    data = car.collect(section=["battery"])
    months = [
        BatteryMonth(month=m, windows=3, capacity_kwh=77.4, margin_kwh=0.5, percent=100)
        for m in ("2026-12", "2026-11")
    ]
    data.battery.months += months
    assert "En gris : périodes sans données." in written(data)
    data.gaps.clear()
    text = written(data)
    assert "Ligne pointillée" in text and "En gris" not in text
