from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import requests
from pydantic import SecretStr, ValidationError

from app.core.config import settings
from app.schemas.history import AgendaPreheat, Preheat, VehicleConfig
from app.services import agenda
from app.services.telematics.base import Command
from tests.test_automations import TORONTO, world  # noqa: F401
from tests.test_storm import SEVEN_AM, SEVEN_PM, night, starts  # noqa: F401

# Un samedi
NOON = datetime(2027, 1, 2, 12, 0, tzinfo=TORONTO)
TWO_PM = NOON + timedelta(hours=2)
SECRET = "https://calendar.example.com/private-abc123/basic.ics"


def event(starts_at, title="Dentiste", place="12, rue Principale", uid=None, extra=""):
    if isinstance(starts_at, datetime):
        start = f"DTSTART:{starts_at.astimezone(UTC):%Y%m%dT%H%M%SZ}"
    else:
        start = starts_at
    lines = ["BEGIN:VEVENT", start, f"UID:{uid or title}", "DTSTAMP:20270101T000000Z"]
    lines += [f"SUMMARY:{title}"] if title else []
    lines += [f"LOCATION:{place}"] if place else []
    return "\r\n".join([*lines, *extra.split("\n"), "END:VEVENT"]).replace("\r\n\r\n", "\r\n")


def ical(*events, name="jimmy@example.com"):
    head = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Essai//FR", f"X-WR-CALNAME:{name}"]
    return "\r\n".join([*head, *events, "END:VCALENDAR", ""]).encode()


def planned(*events, now=NOON, preheat=None, **rule):
    found = agenda.parse(ical(*events), now)
    return agenda.plan(found, AgendaPreheat(**rule), Preheat(**(preheat or {})), now)


# --- Quels rendez-vous comptent ---------------------------------------
def test_the_start_leaves_time_to_warm_up_and_to_drive():
    [item] = planned(event(TWO_PM), travel_minutes=25, preheat={"duration_minutes": 15})
    assert item.departs_at == TWO_PM - timedelta(minutes=25)
    assert item.preheat_at == TWO_PM - timedelta(minutes=40)
    assert (item.title, item.state) == ("Dentiste", "planned")


@pytest.mark.parametrize(
    ("which", "place", "extra", "expected"),
    [
        ("place", "12, rue Principale", "", True),
        ("place", "", "", False),
        ("all", "", "", True),
        ("keyword", "12, rue Principale", "", False),
        # En ligne
        ("place", "https://zoom.us/j/1", "", False),
        ("place", "Réunion Microsoft Teams", "", False),
        ("all", "Téléphone", "", False),
        ("all", "", "X-GOOGLE-CONFERENCE:https://meet.google.com/a", False),
        ("all", "", "DESCRIPTION:https://teams.microsoft.com/l/x", False),
        # Un vrai lieu, avec un lien ajouté par Google
        ("place", "12, rue Principale", "X-GOOGLE-CONFERENCE:https://meet.google.com/a", True),
    ],
)
def test_which_appointments_count(which, place, extra, expected):
    items = planned(event(TWO_PM, place=place, extra=extra), which=which)
    assert bool(items) is expected


@pytest.mark.parametrize("which", ["place", "keyword", "all"])
@pytest.mark.parametrize(
    "marked",
    [{"title": "Souper #auto"}, {"extra": "DESCRIPTION:Apporter le vin. #AUTO"}],
)
def test_the_keyword_always_counts(which, marked):
    assert planned(event(TWO_PM, place="", **marked), which=which)
    assert planned(event(TWO_PM, **{**marked, "place": "https://zoom.us/j/1"}), which=which)


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("#auto 45", 45),
        ("#auto45", 45),
        ("#auto&nbsp;45 min", 45),
        ("#auto", 30),
        ("#auto 3", 30),
        ("#auto 400", 30),
        ("#auto 2027", 30),
    ],
)
def test_travel_time_in_the_appointment(text, minutes):
    [item] = planned(event(TWO_PM, extra=f"DESCRIPTION:{text}"), travel_minutes=30)
    assert item.departs_at == TWO_PM - timedelta(minutes=minutes)


def test_another_word_is_not_the_keyword():
    assert not planned(event(TWO_PM, title="Salon #automobile"), which="keyword")


@pytest.mark.parametrize(
    "ignored",
    [
        event("DTSTART;VALUE=DATE:20270103", extra="DESCRIPTION:#auto"),
        event(TWO_PM, extra="STATUS:CANCELLED"),
        event(TWO_PM, extra="ATTENDEE;PARTSTAT=DECLINED:mailto:Jimmy@example.com"),
        event(NOON - timedelta(hours=1), extra="DTEND:20270102T190000Z"),  # en cours
        event(NOON + timedelta(minutes=20)),  # départ déjà passé
        event(NOON + timedelta(days=8)),
    ],
)
@pytest.mark.parametrize("which", ["place", "all"])
def test_what_never_counts(ignored, which):
    assert planned(ignored, which=which) == []


def test_someone_else_declining_changes_nothing():
    extra = (
        "ATTENDEE;PARTSTAT=DECLINED:mailto:autre@example.com\n"
        "ATTENDEE;PARTSTAT=ACCEPTED:mailto:jimmy@example.com"
    )
    assert planned(event(TWO_PM, extra=extra))


# --- Heures et répétitions --------------------------------------------
def test_time_zones():
    zone = "DTSTART;TZID=Europe/Paris:20270102T200000"
    floating = "DTSTART:20270102T140000"
    for start in (zone, floating):
        [item] = planned(event(start))
        assert item.appointment_at == TWO_PM


def test_a_weekly_appointment_moved_and_cancelled_once():
    """Le samedi à 14 h, sauf le 9, déplacé à 16 h. Le 16 est retiré."""
    first = TWO_PM - timedelta(weeks=5)
    weekly = event(first, uid="cours", extra="RRULE:FREQ=WEEKLY\nEXDATE:20270116T190000Z")
    moved = event(
        TWO_PM + timedelta(weeks=1, hours=2),
        uid="cours",
        extra="RECURRENCE-ID:20270109T190000Z",
    )

    def times(now):
        return [item.appointment_at for item in planned(weekly, moved, now=now)]

    assert times(NOON) == [TWO_PM]
    assert times(NOON + timedelta(weeks=1)) == [TWO_PM + timedelta(weeks=1, hours=2)]
    assert times(NOON + timedelta(weeks=2)) == []


def test_daylight_saving_time():
    """Passage à l'heure d'été le 14 mars : le rendez-vous reste à 14 h."""
    weekly = event("DTSTART;TZID=America/Toronto:20270307T140000", extra="RRULE:FREQ=WEEKLY")
    [item] = planned(weekly, now=datetime(2027, 3, 12, 12, tzinfo=TORONTO))
    assert item.appointment_at == datetime(2027, 3, 14, 18, tzinfo=UTC)


# --- Un seul préchauffage par départ ----------------------------------
def at_7(**changes):
    return {"enabled": True, "at": "07:00", "days": [5], "duration_minutes": 20, **changes}


@pytest.mark.parametrize(
    ("start", "preheat", "state"),
    [
        ((7, 0), at_7(), "covered"),
        ((7, 34), at_7(), "covered"),
        ((7, 35), at_7(), "planned"),
        ((6, 59), at_7(), "planned"),
        ((7, 10), at_7(enabled=False), "planned"),
        ((7, 10), at_7(days=[0]), "planned"),
    ],
)
def test_the_usual_schedule_may_do_it(start, preheat, state):
    begins = datetime(2027, 1, 2, *start, tzinfo=TORONTO)
    appointment = event(begins + timedelta(minutes=50))
    [item] = planned(appointment, now=begins - timedelta(hours=2), preheat=preheat)
    assert (item.preheat_at, item.state) == (begins, state)


def test_two_appointments_in_a_row():
    items = planned(
        event(TWO_PM, "Un"),
        event(TWO_PM + timedelta(minutes=34), "Deux"),
        event(TWO_PM + timedelta(minutes=36), "Trois"),
        cancelled=[],
    )
    assert [item.state for item in items] == ["planned", "covered", "planned"]
    # Le premier annulé, le deuxième reprend sa place.
    items = planned(
        event(TWO_PM, "Un"),
        event(TWO_PM + timedelta(minutes=34), "Deux"),
        cancelled=[TWO_PM.astimezone(UTC)],
    )
    assert [item.state for item in items] == ["cancelled", "planned"]


def test_a_long_drive_comes_first_even_for_a_later_appointment():
    items = planned(
        event(TWO_PM, "Proche"),
        event(TWO_PM + timedelta(hours=1), "Loin", extra="DESCRIPTION:#auto 120"),
        now=NOON - timedelta(hours=2),
    )
    assert [item.title for item in items] == ["Loin", "Proche"]
    assert [item.state for item in items] == ["planned", "covered"]


# --- Lecture à l'adresse privée ---------------------------------------
@pytest.fixture
def web(monkeypatch):
    """Ce que répond le service d'agenda."""
    answer = SimpleNamespace(status=200, content=ical(event(TWO_PM)), error=None, calls=[])

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        @property
        def status_code(self):
            return answer.status

        def raise_for_status(self):
            if answer.status >= 400:
                raise requests.HTTPError(f"{answer.status} for url: {SECRET}")

        def iter_content(self, size):
            for index in range(0, len(answer.content), size):
                yield answer.content[index : index + size]

    def get(url, **options):
        answer.calls.append(url)
        if answer.error:
            raise answer.error
        return Response()

    monkeypatch.setattr(agenda.requests, "get", get)
    monkeypatch.setattr(settings, "CALENDAR_URL", SecretStr(SECRET))
    monkeypatch.setattr(agenda, "reader", agenda.AgendaReader())
    return answer


def minute(count):
    return NOON + timedelta(minutes=count)


def test_the_calendar_is_not_read_every_minute(web):
    for index in range(31):
        agenda.reader.read(minute(index))
    assert len(web.calls) == 3
    agenda.reader.read(minute(31), agenda.JUST_BEFORE)
    assert len(web.calls) == 3
    agenda.reader.read(minute(32), agenda.JUST_BEFORE)
    assert len(web.calls) == 4


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"error": requests.ConnectionError(f"Max retries: {SECRET}")}, "ne répond pas"),
        ({"status": 500}, "ne répond pas"),
        ({"status": 404}, "réinitialisée"),
        ({"content": b"<html>Connexion</html>"}, "format iCal"),
        ({"content": b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:secret"}, "format iCal"),
        ({"content": b"x" * (agenda.MAX_BYTES + 1)}, "trop gros"),
    ],
)
def test_failures_never_show_the_address_nor_the_content(web, caplog, change, message):
    vars(web).update(change)
    reading = agenda.reader.read(NOON)
    assert message in reading.error
    assert reading.failing_since == NOON
    shown = reading.error + caplog.text
    assert "abc123" not in shown
    assert "secret" not in shown.lower()


def test_an_address_in_clear_is_refused(web, monkeypatch):
    monkeypatch.setattr(settings, "CALENDAR_URL", SecretStr("http://example.com/a.ics"))
    assert "https" in agenda.reader.read(NOON).error
    assert web.calls == []
    monkeypatch.setattr(settings, "CALENDAR_URL", SecretStr("webcal://example.com/a.ics"))
    monkeypatch.setattr(agenda, "reader", agenda.AgendaReader())
    assert agenda.reader.read(NOON).error is None
    assert web.calls == ["https://example.com/a.ics"]


def test_what_was_known_is_kept_for_a_while(web):
    agenda.reader.read(NOON)
    web.status = 500
    reading = agenda.reader.read(minute(120))
    assert len(reading.appointments) == 1
    assert reading.failing_since == minute(120)
    later = agenda.reader.read(minute(121))
    assert later.appointments == ()
    assert later.read_at == NOON
    web.status = 200
    assert agenda.reader.read(minute(140)).error is None


def test_a_broken_series_does_not_hide_the_others(web):
    broken = event(TWO_PM, uid="cassé", extra="RRULE:FREQ=JAMAIS")
    web.content = ical(broken, event(TWO_PM, "Bon"))
    titles = [item.title for item in agenda.reader.read(NOON).appointments]
    assert "Bon" in titles


# --- Automatisation ---------------------------------------------------
BEGINS = TWO_PM - timedelta(minutes=50)


@pytest.fixture
def busy(world, web):  # noqa: F811
    """Rendez-vous à 14 h, 30 minutes de route, 20 minutes de chauffage."""

    def setup(preheat=None, **rule):
        world.configure(
            preheat={"below_c": None, **(preheat or {})}, agenda={"enabled": True, **rule}
        )

    def run(start, count):
        for index in range(count):
            world.tick(start + timedelta(minutes=index))

    world.web, world.setup, world.run = web, setup, run
    world.reading(NOON - timedelta(hours=1), is_plugged=True)
    world.car.charge = {"is_plugged": True}
    setup()
    return world


def test_preheats_once_before_leaving(busy):
    busy.run(NOON, 69)
    assert busy.car.sent == []
    busy.run(NOON + timedelta(minutes=69), 60)
    [(command, options)] = busy.car.sent
    assert command is Command.CLIMATE_START
    assert options["duration_minutes"] == 20
    assert busy.journal() == [
        ("action", "Préchauffage pour ton agenda : c'est parti (avant ton départ).")
    ]


def test_starts_on_the_minute(busy):
    busy.tick(BEGINS - timedelta(minutes=1))
    assert busy.car.sent == []
    busy.tick(BEGINS)
    assert len(busy.car.sent) == 1


def test_nothing_of_the_appointment_is_kept(busy, session_factory):
    busy.run(BEGINS, 3)
    with session_factory() as db:
        for table in ("vehicle_settings", "events"):
            rows = db.connection().exec_driver_sql(f"SELECT * FROM {table}").all()
            assert "Dentiste" not in str(rows)
            assert "rue Principale" not in str(rows)


@pytest.mark.parametrize("when", [timedelta(hours=-1), timedelta(0)])
def test_an_appointment_cancelled_even_at_the_last_minute(busy, when):
    busy.tick(BEGINS - timedelta(minutes=10))
    busy.web.content = ical()
    busy.tick(BEGINS)
    assert busy.car.sent == []


def test_an_appointment_moved_at_the_last_minute(busy):
    busy.tick(BEGINS - timedelta(minutes=10))
    busy.web.content = ical(event(TWO_PM + timedelta(hours=1)))
    busy.run(BEGINS, 59)
    assert busy.car.sent == []
    busy.tick(BEGINS + timedelta(hours=1))
    assert len(busy.car.sent) == 1


def test_moved_just_after_the_preheating(busy):
    """Repoussé de dix minutes : l'auto est déjà chaude."""
    busy.tick(BEGINS)
    busy.web.content = ical(event(TWO_PM + timedelta(minutes=10)))
    busy.run(BEGINS, 30)
    assert len(busy.car.sent) == 1


def test_cancelled_from_the_page(busy):
    busy.setup(cancelled=[TWO_PM])
    busy.run(BEGINS, 30)
    assert busy.car.sent == []
    assert busy.journal() == []


def test_off_or_without_an_address(busy, monkeypatch):
    busy.setup(enabled=False)
    busy.run(BEGINS, 5)
    busy.setup()
    monkeypatch.setattr(settings, "CALENDAR_URL", None)
    busy.run(BEGINS, 5)
    assert (busy.car.sent, busy.web.calls) == ([], [])


def test_a_late_start_is_still_useful_but_not_at_the_door(busy):
    busy.tick(TWO_PM - timedelta(minutes=35))
    assert busy.car.sent == []
    busy.tick(TWO_PM - timedelta(minutes=36))
    assert len(busy.car.sent) == 1


def test_the_usual_schedule_and_an_appointment_share_one_preheating(busy):
    usual = {"enabled": True, "at": "13:00", "days": [5]}
    busy.setup(preheat=usual)
    busy.run(NOON, 120)
    assert len(busy.car.sent) == 1
    assert "horaire" in busy.journal()[0][1]


def test_an_appointment_just_before_the_usual_schedule(busy):
    busy.setup(preheat={"enabled": True, "at": "13:30", "days": [5]})
    busy.run(NOON, 120)
    assert len(busy.car.sent) == 1
    assert "agenda" in busy.journal()[0][1]
    assert "vient d'être préchauffée" in busy.journal()[1][1]


def test_two_departures_far_apart_get_two(busy):
    busy.setup(preheat={"enabled": True, "at": "12:30", "days": [5]})
    busy.run(NOON, 120)
    assert len(busy.car.sent) == 2


def test_the_usual_conditions_apply(busy):
    busy.setup(preheat={"only_plugged": True})
    busy.car.charge = {"is_plugged": False}
    busy.run(BEGINS, 20)
    assert busy.car.sent == []
    assert busy.alerts == [
        "Préchauffage pour ton agenda sauté : la voiture n'est pas branchée."
    ]


def test_two_skipped_appointments_are_each_told_once(busy):
    busy.web.content = ical(event(TWO_PM, "Un"), event(TWO_PM + timedelta(minutes=5), "Deux"))
    busy.setup(preheat={"only_plugged": True})
    busy.car.charge = {"is_plugged": False}
    busy.run(BEGINS, 40)
    assert len(busy.journal()) == 2


def test_too_mild_is_not_worth_an_alert(busy, session_factory):
    busy.configure(
        weather_enabled=True,
        home_latitude=46.8,
        home_longitude=-71.2,
        preheat={"below_c": 0},
        agenda={"enabled": True},
    )
    busy.outside["value"] = 8.0
    busy.run(BEGINS, 20)
    assert (busy.car.sent, busy.alerts) == ([], [])
    assert "8 °C" in busy.journal()[0][1]


def test_already_warm_or_driving(busy):
    busy.car.charge = {"is_plugged": False, "climate_on": True}
    busy.run(BEGINS, 20)
    assert busy.car.sent == []
    assert "déjà en marche" in busy.journal()[0][1]


def test_a_full_day_does_not_warm_the_car_all_day(busy):
    hours = [event(TWO_PM + timedelta(hours=i), f"Visite {i}") for i in range(8)]
    busy.web.content = ical(*hours)
    busy.run(NOON, 600)
    assert len(busy.car.sent) == 4
    assert len([m for _, m in busy.journal() if "déjà 4" in m]) == 4
    # Le lendemain repart à neuf.
    tomorrow = [event(TWO_PM + timedelta(days=1))]
    busy.web.content = ical(*tomorrow)
    busy.run(BEGINS + timedelta(days=1), 5)
    assert len(busy.car.sent) == 5


def test_a_calendar_that_stops_answering(busy):
    busy.web.status = 404
    busy.run(NOON, 355)
    assert busy.alerts == []
    busy.run(NOON + timedelta(minutes=355), 120)
    [alert] = busy.alerts
    assert "réinitialisée" in alert
    busy.web.status = 200
    busy.run(NOON + timedelta(hours=8), 20)
    busy.web.status = 500
    busy.run(NOON + timedelta(hours=9), 400)
    assert len(busy.alerts) == 2


def test_the_storm_mode_does_not_start_a_second_time(night, web):  # noqa: F811
    """Rendez-vous à 7 h 18 : l'agenda chauffe dès 6 h 28, la tempête attendait 6 h 30."""
    appointment = SEVEN_AM + timedelta(minutes=18)
    web.content = ical(event(appointment))
    night.configure(
        weather_enabled=True,
        home_latitude=46.8,
        home_longitude=-71.2,
        preheat={"enabled": True, "at": "07:00", "below_c": None},
        storm={"enabled": True},
        agenda={"enabled": True},
    )
    for index in range(150):
        night.tick(SEVEN_PM + timedelta(minutes=index))
    for index in range(60):
        night.tick(SEVEN_AM - timedelta(minutes=50 - index))
    assert starts(night) == [20]


def test_the_cold_condition_needs_the_weather():
    with pytest.raises(ValidationError):
        VehicleConfig(agenda={"enabled": True})
    VehicleConfig(agenda={"enabled": True}, weather_enabled=True)
    VehicleConfig(agenda={"enabled": True}, preheat={"below_c": None})


# --- Page -------------------------------------------------------------
def test_the_page(client, web):
    client.post("/vehicles", json={"nickname": "Ioniq"})
    soon = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=5)
    web.content = ical(event(soon), event(soon, "Appel", place=""))
    body = client.get("/vehicles/1/agenda").json()
    assert (body["configured"], body["error"], body["appointments"]) == (True, None, 2)
    [item] = body["planned"]
    assert item["title"] == "Dentiste"
    assert datetime.fromisoformat(item["appointment_at"]) == soon
    client.get("/vehicles/1/agenda")
    client.get("/vehicles/1/agenda?refresh=true")
    assert len(web.calls) == 1  # relu à l'instant : pas plus d'une fois par 30 secondes
    config = client.get("/vehicles/1/settings").json()
    config["agenda"]["cancelled"] = [item["appointment_at"]]
    assert client.put("/vehicles/1/settings", json=config).status_code == 200
    assert client.get("/vehicles/1/agenda").json()["planned"][0]["state"] == "cancelled"


def test_the_page_without_an_address(client, monkeypatch):
    monkeypatch.setattr(settings, "CALENDAR_URL", None)
    client.post("/vehicles", json={"nickname": "Ioniq"})
    body = client.get("/vehicles/1/agenda").json()
    assert (body["configured"], body["planned"]) == (False, [])
