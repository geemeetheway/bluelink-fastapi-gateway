from datetime import UTC, datetime, timedelta

import pytest
from conftest import ADMIN_HEADERS, API_HEADERS
from pydantic import SecretStr

from app.core.config import settings
from app.services import assistant, vehicles
from app.services.assistant import Intent, NotUnderstood, understand
from app.services.telematics.base import CarUnreachable, Command, CommandState

ASSIST = {"X-API-Key": "cle-raccourci-de-test"}
READ = {"X-API-Key": "cle-lecture-de-test-1"}


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("Verrouille l'auto", Intent.LOCK),
        ("Barre les portes !", Intent.LOCK),
        ("peux-tu verrouiller la voiture", Intent.LOCK),
        ("Est-ce que tu peux barrer l'auto ?", Intent.LOCK),
        ("ferme les portes", Intent.LOCK),
        ("Déverrouille l'auto", Intent.UNLOCK),
        ("débarre les portes", Intent.UNLOCK),
        ("ouvre la voiture", Intent.UNLOCK),
        ("Démarre le chauffage", Intent.CLIMATE_START),
        ("chauffe l'auto à 22 degrés", Intent.CLIMATE_START),
        ("pars l'auto", Intent.CLIMATE_START),
        ("démarre mon char", Intent.CLIMATE_START),
        ("dégivre le pare-brise", Intent.CLIMATE_START),
        ("arrête la climatisation", Intent.CLIMATE_STOP),
        ("ferme le chauffage", Intent.CLIMATE_STOP),
        ("éteins la clim", Intent.CLIMATE_STOP),
        ("Combien de batterie ?", Intent.BATTERY),
        ("quel est le niveau de charge", Intent.BATTERY),
        ("batterie", Intent.BATTERY),
        ("Est-ce que l'auto est chargée ?", Intent.BATTERY),
        ("Est-ce que les portes sont barrées ?", Intent.DOORS),
        ("les portes sont-elles verrouillées", Intent.DOORS),
        ("Est-ce que l'auto est débarrée ?", Intent.DOORS),
    ],
)
def test_understands_everyday_french(text, intent):
    assert understand(text) is intent


@pytest.mark.parametrize(
    "text",
    [
        "Bonjour",
        "ne verrouille pas l'auto",
        "déverrouille pas les portes",
        "barre les portes et démarre le chauffage",
        "verrouille puis déverrouille",
        "démarre la recharge",
        "quel temps fait-il",
        "annule le chauffage",
        "...",
    ],
)
def test_does_nothing_when_unsure(text):
    with pytest.raises(NotUnderstood):
        understand(text)


@pytest.fixture
def car(client, provider, monkeypatch):
    monkeypatch.setattr(settings, "ASSIST_API_KEY", SecretStr(ASSIST["X-API-Key"]))
    monkeypatch.setattr(settings, "READ_API_KEY", SecretStr(READ["X-API-Key"]))
    monkeypatch.setattr(vehicles.time, "sleep", lambda _: None)
    provider._connected = True
    provider.sent = []
    real = provider.send_command

    def send(external_id, command, options):
        provider.sent.append((command, options))
        return real(external_id, command, options)

    monkeypatch.setattr(provider, "send_command", send)
    client.post("/vehicles", json={"external_id": "demo"})
    return client


def say(client, text, headers=ASSIST):
    response = client.post("/assistant/say", json={"text": text}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_command_is_announced_once_confirmed(car, provider, monkeypatch):
    states = iter([CommandState.PENDING, CommandState.PENDING, CommandState.SUCCESS])
    monkeypatch.setattr(provider, "command_state", lambda *_: next(states))
    answer = say(car, "verrouille l'auto")
    assert (answer["ok"], answer["message"]) == (
        True,
        "C'est fait, la voiture est verrouillée.",
    )


def test_unconfirmed_command_is_not_announced_as_done(car, provider, monkeypatch):
    monkeypatch.setattr(provider, "command_state", lambda *_: CommandState.PENDING)
    answer = say(car, "verrouille l'auto")
    assert answer["ok"] is False
    assert "n'a pas confirmé" in answer["message"]


def test_failure_is_explained(car, provider, monkeypatch):
    def fail(*_):
        raise CarUnreachable("La voiture ne répond pas.")

    monkeypatch.setattr(provider, "send_command", fail)
    assert say(car, "barre l'auto")["message"] == "La voiture ne répond pas."


def test_voice_never_unlocks(car, provider):
    for headers in (ASSIST, API_HEADERS):
        answer = say(car, "déverrouille l'auto", headers)
        assert (answer["ok"], answer["needs_confirmation"]) == (False, True)
    assert provider.sent == []


@pytest.mark.parametrize(
    ("text", "temperature", "minutes"),
    [
        ("chauffe l'auto", 21, 20),
        ("chauffe l'auto à 23 degrés", 23, 20),
        ("chauffe l'auto à 22,5°", 22.5, 20),
        ("démarre le chauffage pendant 10 minutes", 21, 10),
        ("mets le chauffage à 24 pendant 25 minutes", 24, 25),
        ("chauffe à 45 degrés pendant 90 minutes", 27, 30),
    ],
)
def test_climate_details(car, provider, text, temperature, minutes):
    assert say(car, text)["ok"]
    [(command, options)] = provider.sent
    assert command is Command.CLIMATE_START
    assert (options["temperature"], options["duration_minutes"]) == (temperature, minutes)


def test_status_says_how_old_it_is(car, provider, monkeypatch):
    assert say(car, "combien de batterie")["message"] == (
        "La batterie est à 72 %, environ 318 km d'autonomie. Relevé à l'instant."
    )
    assert say(car, "est-ce que les portes sont barrées")["message"] == (
        "Les portes sont verrouillées. Relevé à l'instant."
    )
    provider._connected = False  # le dernier relevé connu reste utile
    assert "72 %" in say(car, "batterie")["message"]


def test_age():
    now = datetime(2026, 12, 31, 12, tzinfo=UTC)
    ages = {5: "5 minutes", 60: "1 heure", 180: "3 heures", 60 * 72: "3 jours"}
    for minutes, text in ages.items():
        read_at = (now - timedelta(minutes=minutes)).replace(tzinfo=None)
        assert assistant.age(read_at, now) == f"Relevé il y a {text}."


def test_shortcut_key_opens_nothing_else(car):
    for method, path in (
        ("POST", "/vehicles/1/commands/unlock"),
        ("GET", "/vehicles"),
        ("GET", "/vehicles/1/trips"),
        ("GET", "/admin/health"),
    ):
        assert car.request(method, path, headers=ASSIST).status_code == 401, path
    for headers in (READ, ADMIN_HEADERS):
        body = {"text": "verrouille"}
        assert car.post("/assistant/say", json=body, headers=headers).status_code == 401


def test_identical_keys_are_refused(car, monkeypatch):
    monkeypatch.setattr(settings, "ASSIST_API_KEY", settings.API_KEY)
    assert car.get("/vehicles").status_code == 503


def test_without_a_car(client):
    assert client.post("/assistant/say", json={"text": "batterie"}).status_code == 404
