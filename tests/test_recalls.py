"""Réponses de Transports Canada imitées : même structure, textes abrégés."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
import requests

from app.db.models.history import Event
from app.db.models.recall import Recall, RecallCheck
from app.db.models.vehicle import Vehicle
from app.services import transport_canada, vehicles
from app.services.sync import sync_once
from tests.test_automations import TORONTO, world  # noqa: F401

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=TORONTO)
VIN = "KM8TEST0000000001"

ICCU = (
    "Problème : Avec le temps, l'ICCU pourrait être endommagée.\n\n"
    "Remarque : Le présent rappel remplace le rappel numéro 2024-174 de Transports "
    "Canada. Les véhicules déjà réparés devront l'être de nouveau.\n\n"
    "Risques pour la sécurité : Une perte de puissance.\n\n"
    "Mesures correctives : Mettre à jour le logiciel."
)
OLD_ICCU = (
    "Ce rappel a été remplacé par le rappel numéro 2024-701 de Transports Canada. "
    "Problème : L'ICCU pourrait être endommagée. Risques pour la sécurité : Une perte "
    "de puissance. Mesures correctives : Mettre à jour le logiciel."
)
AXLE = "Problème : Arbre. Risques pour la sécurité : Panne. Mesures correctives : Remplacer."


def row(**fields):
    return [
        {"Name": name.replace("_", " ") if name[0:2].istitle() else name, "Value": value}
        for name, value in (
            (name, {"Type": "System.String", "Literal": literal})
            for name, literal in fields.items()
        )
    ]


class TransportCanada:
    def __init__(self):
        self.down = self.details_down = False
        self.calls = []
        self.recalls = {}
        self.add("2024174", "IONIQ 5", "04/03/2024", OLD_ICCU)
        self.add("2024701", "IONIQ 5", "11/18/2024", ICCU)
        self.add("2024800", "IONIQ 6", "12/01/2024", AXLE)

    def add(self, number, model, day, text):
        self.recalls[number] = (model, day, text)

    def get(self, url, params, timeout):
        self.calls.append(url)
        path = url.removeprefix(transport_canada.URL + "/")
        details = path.startswith("recall-summary")
        response = requests.Response()
        response.status_code = 503 if self.down or (details and self.details_down) else 200
        if details:
            _, _, text = self.recalls[path.rsplit("/", 1)[1]]
            rows = [
                row(
                    SYSTEM_TYPE_ETXT="High Voltage",
                    SYSTEM_TYPE_FTXT="Haute tension",
                    COMMENT_ETXT="Issue: Long English text, longer than the French one. " * 9,
                    COMMENT_FTXT=text,
                )
            ]
        else:
            rows = [
                row(
                    Recall_number=number,
                    Model_name=model,
                    Make_name="HYUNDAI",
                    Year="2024",
                    Recall_date=f"{day} 12:00:00 AM",
                )
                for number, (model, day, _) in self.recalls.items()
            ]
        response._content = json.dumps({"ResultSet": rows}).encode()
        return response


@pytest.fixture
def canada(monkeypatch):
    service = TransportCanada()
    monkeypatch.setattr(transport_canada.requests, "get", service.get)
    return service


@pytest.fixture
def ioniq(world, canada, session_factory):  # noqa: F811
    with session_factory() as db:
        car = db.get(Vehicle, 1)
        car.vin, car.model, car.model_year = VIN, "IONIQ 5", 2024
        db.commit()
    return world


@pytest.fixture
def api(client, ioniq):
    """Les mêmes données, par l'API."""

    def call(method="GET", path="", expected=200, **body):
        response = client.request(method, f"/vehicles/1/recalls{path}", json=body or None)
        assert response.status_code == expected, response.text
        return response.json()

    return call


# --- Lire la réponse --------------------------------------------------
def test_reads_the_official_text():
    sections = transport_canada.split_text(ICCU)
    assert sections["issue"] == "Avec le temps, l'ICCU pourrait être endommagée."
    assert sections["note"].endswith("devront l'être de nouveau.")
    assert sections["risk"] == "Une perte de puissance."
    assert sections["remedy"] == "Mettre à jour le logiciel."


def test_keeps_text_without_headings():
    assert transport_canada.split_text("Un texte\nsans titre.") == {
        "issue": "Un texte sans titre."
    }
    assert transport_canada.split_text(OLD_ICCU)["issue"].startswith("Ce rappel a été")
    english = transport_canada.split_text("Issue: A.\nSafety Risk: B.\nCorrective Actions: C.")
    assert english == {"issue": "A.", "risk": "B.", "remedy": "C."}


@pytest.mark.parametrize(
    ("listed", "expected"),
    [
        ("IONIQ 5", True),
        ("Ioniq5", True),
        ("IONIQ 5 N", True),
        ("IONIQ 6", False),
        ("IONIQ", False),
        ("IONIQ 50", False),
    ],
)
def test_same_model(listed, expected):
    assert transport_canada.same_model("IONIQ 5", listed) is expected


def test_replacement_in_both_directions(canada):
    new, old = (transport_canada.get_details(n) for n in ("2024701", "2024174"))
    assert (new.replaces, new.replaced_by) == (["2024174"], None)
    assert (old.replaces, old.replaced_by) == ([], "2024701")
    assert new.system == "Haute tension"


def test_a_cited_recall_is_not_always_replaced(canada):
    text = "Problème : La réparation du rappel R0277 (rappel numéro 2025-054) a échoué."
    canada.add("2025193", "IONIQ 5", "04/15/2025", text)
    assert transport_canada.get_details("2025193").replaces == []
    text += " Remarque : Ce rappel remplace le rappel R0277 (rappel numéro 2025-054)."
    canada.add("2025193", "IONIQ 5", "04/15/2025", text)
    assert transport_canada.get_details("2025193").replaces == ["2025054"]


@pytest.mark.parametrize("body", ["<html>", "[]", '{"ResultSet": [[{"Name": "X"}]]}', "{}"])
def test_an_unreadable_answer_is_a_failure(monkeypatch, body):
    response = requests.Response()
    response.status_code, response._content = 200, body.encode()
    monkeypatch.setattr(transport_canada.requests, "get", lambda *a, **k: response)
    with pytest.raises(transport_canada.Unavailable):
        transport_canada.list_recalls(2024)


# --- Chaque semaine ---------------------------------------------------
def test_one_alert_per_recall(ioniq, canada):
    for minute in range(3):
        ioniq.tick(NOON + timedelta(minutes=minute))
    [alert] = ioniq.alerts
    assert alert == (
        "Le rappel de sécurité 2024-701 (Haute tension) vise le modèle IONIQ 5 2024. "
        "Il remplace le 2024-174 : une réparation déjà faite peut être à refaire. "
        "Vérifie si ta voiture est touchée."
    )
    calls = len(canada.calls)
    ioniq.tick(NOON + timedelta(days=6))
    assert len(canada.calls) == calls

    canada.add("2026900", "IONIQ 5", "01/02/2027", AXLE)
    ioniq.tick(NOON + timedelta(days=7))
    ioniq.tick(NOON + timedelta(days=14))
    assert len(ioniq.alerts) == 2
    assert "2026-900" in ioniq.alerts[1]


def test_several_recalls_make_one_first_alert(ioniq, canada):
    canada.add("2024062", "IONIQ 5", "02/02/2024", AXLE)
    ioniq.tick(NOON)
    [alert] = ioniq.alerts
    assert alert.startswith("2 rappels de sécurité visent le modèle IONIQ 5 2024 : ")


def test_works_without_a_hyundai_session(ioniq):
    ioniq.car.connected = False
    ioniq.tick(NOON)
    assert len(ioniq.alerts) == 1


def test_nothing_at_night_or_when_disabled(ioniq, canada):
    ioniq.tick(NOON.replace(hour=3))
    ioniq.configure(recalls={"enabled": False})
    ioniq.tick(NOON)
    assert (canada.calls, ioniq.alerts) == ([], [])


def test_the_serial_number_stays_home(ioniq, canada, session_factory):
    ioniq.tick(NOON)
    assert not any(VIN in url for url in canada.calls)
    with session_factory() as db:
        assert not any(VIN in event.message for event in db.query(Event))


def test_a_failure_is_never_no_recall(ioniq, canada, api):
    assert api()["checked_at"] is None
    canada.down = True
    ioniq.tick(NOON)
    seen = api()
    assert (seen["failed"], seen["checked_at"], seen["recalls"]) == (True, None, [])

    # Nouvel essai six heures plus tard, pas avant.
    canada.down = False
    ioniq.tick(NOON + timedelta(hours=5))
    assert api()["failed"] is True
    ioniq.tick(NOON + timedelta(hours=6))
    seen = api()
    assert (seen["failed"], len(seen["recalls"])) == (False, 2)

    # Ensuite, un échec garde les rappels et la date de la dernière réussite.
    canada.down = True
    ioniq.tick(NOON + timedelta(days=8))
    later = api()
    assert (later["failed"], later["checked_at"]) == (True, seen["checked_at"])
    assert later["recalls"] == seen["recalls"]


def test_a_month_of_failures_is_told_once(ioniq, canada):
    canada.down = True
    for day in range(0, 70):
        ioniq.tick(NOON + timedelta(days=day))
    [told] = ioniq.alerts
    assert "depuis un mois" in told


def test_recalls_do_not_vanish(ioniq, canada, api):
    ioniq.tick(NOON)
    canada.recalls = {"2024800": canada.recalls["2024800"]}
    ioniq.tick(NOON + timedelta(days=7))
    seen = api()
    assert (seen["failed"], len(seen["recalls"])) == (True, 2)


def test_missing_details_are_read_later(ioniq, canada, api):
    canada.details_down = True
    ioniq.tick(NOON)
    assert [r["issue"] for r in api()["recalls"]] == [None, None]
    assert api()["failed"] is False
    canada.details_down = False
    ioniq.tick(NOON + timedelta(hours=6))
    assert all(r["issue"] for r in api()["recalls"])
    assert len(ioniq.alerts) == 1


def test_an_unknown_name_shows_the_names_in_use(ioniq, canada, api):
    ioniq.configure(recalls={"model": "IONIQ CINQ"})
    ioniq.tick(NOON)
    seen = api()
    assert (seen["recalls"], seen["other_models"]) == ([], ["IONIQ 5", "IONIQ 6"])
    # Corriger le nom relance la recherche sans attendre une semaine.
    ioniq.configure(recalls={"model": "IONIQ 5"})
    assert api()["checked_at"] is None
    ioniq.tick(NOON + timedelta(minutes=1))
    assert (len(api()["recalls"]), api()["other_models"]) == (2, [])


# --- Cette voiture ----------------------------------------------------
def test_the_model_and_the_car_are_two_questions(ioniq, api):
    ioniq.tick(NOON)
    new, old = api()["recalls"]
    assert (new["number"], new["answer"], new["replaced_by"]) == ("2024-701", None, None)
    assert (old["number"], old["replaced_by"]) == ("2024-174", "2024-701")
    assert new["day"] == "2024-11-18"
    assert new["url"].endswith("canada-2024701-hyundai")
    assert api()["vin_check"] == "open"

    api("POST", "/vin-check", expected=409)
    seen = api("PUT", "/2024-701", answer="clear")
    # L'ancien rappel, remplacé, ne demande plus de réponse.
    assert (seen["vin_check"], seen["recalls"][0]["answer"]) == ("ok", "clear")
    assert seen["vin_checked_at"] is not None


def test_answers_are_checked(ioniq, api):
    ioniq.tick(NOON)
    tomorrow = (datetime.now(TORONTO).date() + timedelta(days=1)).isoformat()
    api("PUT", "/2024-701", expected=422, answer="repaired")
    api("PUT", "/2024-701", expected=422, answer="clear", repaired_on="2025-02-01")
    api("PUT", "/2024-701", expected=422, answer="repaired", repaired_on=tomorrow)
    api("PUT", "/2099-999", expected=404, answer="clear")
    seen = api("PUT", "/2024-701", answer="repaired", repaired_on="2025-02-01")
    assert seen["recalls"][0]["repaired_on"] == "2025-02-01"


def test_an_old_recall_stays_open_if_the_new_one_is_for_other_cars(ioniq, canada, api):
    del canada.recalls["2024701"]
    ioniq.tick(NOON)
    [old] = api()["recalls"]
    assert (old["replaced_by"], api()["vin_check"]) == (None, "open")


def test_a_repair_is_reminded_every_month(ioniq, api, session_factory):
    ioniq.tick(NOON)
    api("PUT", "/2024-701", answer="to_repair")
    with session_factory() as db:
        db.get(RecallCheck, 1).repair_told_at = NOON.astimezone(UTC)
        db.commit()
    for day in range(0, 65):
        ioniq.tick(NOON + timedelta(days=day))
    assert len(ioniq.alerts) == 3
    assert ioniq.alerts[1] == (
        "Ta voiture attend encore sa réparation : rappel 2024-701. "
        "Prends rendez-vous chez un concessionnaire Hyundai."
    )
    api("PUT", "/2024-701", answer="repaired", repaired_on="2026-12-30")
    ioniq.tick(NOON + timedelta(days=100))
    assert len(ioniq.alerts) == 3


def test_the_serial_number_is_checked_again_after_six_months(api, session_factory):
    assert api()["vin_check"] == "never"
    assert api("POST", "/vin-check")["vin_check"] == "ok"
    with session_factory() as db:
        db.get(RecallCheck, 1).vin_checked_at = datetime.now(UTC) - timedelta(days=183)
        db.commit()
    assert api()["vin_check"] == "due"


def test_a_new_recall_reopens_the_check(ioniq, canada, api):
    ioniq.tick(NOON)
    api("PUT", "/2024-701", answer="clear")
    canada.add("2026900", "IONIQ 5", "01/02/2027", AXLE)
    ioniq.tick(NOON + timedelta(days=7))
    assert api()["vin_check"] == "open"


# --- Vérifier maintenant ----------------------------------------------
def test_manual_check_is_written_but_not_pushed(ioniq, canada, api):
    seen = api("POST", "/check")
    assert (len(seen["recalls"]), ioniq.alerts) == (2, [])
    assert [kind for kind, _ in ioniq.journal()] == ["alert"]
    calls = len(canada.calls)
    api("POST", "/check")
    assert len(canada.calls) == calls
    ioniq.tick(datetime.now(UTC).replace(hour=17))
    assert ioniq.alerts == []


def test_an_unknown_car_cannot_be_checked(world, client, canada):  # noqa: F811
    assert client.get("/vehicles/1/recalls").json()["model"] is None
    assert client.post("/vehicles/1/recalls/check").status_code == 409
    world.tick(NOON)
    assert canada.calls == []


# --- Modèle et année --------------------------------------------------
def test_import_keeps_model_and_year(client, provider, session_factory, canada):
    provider._connected = True
    client.post("/bluelink/vehicles/import")
    with session_factory() as db:
        car = db.query(Vehicle).one()
        assert (car.model, car.model_year) == ("IONIQ 5", 2024)
        # Importée avant cette version : complétée à la lecture suivante.
        car.model = car.model_year = None
        db.commit()
    sync_once(provider, session_factory, NOON)
    with session_factory() as db:
        assert vehicles.list_vehicles(db)[0].model_year == 2024


def test_reading_writes_nothing(api, session_factory):
    api()
    with session_factory() as db:
        assert db.query(RecallCheck).count() == 0


def test_recalls_leave_with_the_vehicle(ioniq, session_factory):
    ioniq.tick(NOON)
    with session_factory() as db:
        db.delete(db.get(Vehicle, 1))
        db.commit()
        assert db.query(Recall).count() == db.query(RecallCheck).count() == 0


def test_dates_are_read_in_both_formats():
    assert transport_canada._day("11/18/2024 12:00:00 AM") == date(2024, 11, 18)
    assert transport_canada._day("2024-11-18T00:00:00") == date(2024, 11, 18)
    assert transport_canada._day("") is None
