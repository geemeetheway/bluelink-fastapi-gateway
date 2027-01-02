# app/services/agenda.py
"""
Préchauffage avant un rendez-vous, selon un agenda lu à son adresse iCal privée.

L'adresse est un secret, et le contenu d'un agenda est personnel. Les rendez-vous ne
restent qu'en mémoire : rien ne va dans la base, le journal ou un message d'erreur.
"""

from __future__ import annotations

import html
import logging
import re
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

import recurring_ical_events
import requests
from icalendar import Calendar, Event

from app.core.config import settings
from app.schemas.history import AgendaPreheat, PlannedPreheat, Preheat
from app.services import history

logger = logging.getLogger(__name__)

HORIZON = timedelta(days=7)
READ_EVERY = timedelta(minutes=15)
# Juste avant d'agir : un rendez-vous a pu être déplacé ou annulé entre-temps.
JUST_BEFORE = timedelta(minutes=2)
# Agenda injoignable : après ce délai, ce qu'on savait ne vaut plus rien.
TRUST = timedelta(hours=2)
MAX_BYTES = 10_000_000
# Trop tard pour que ça serve
LATEST = timedelta(minutes=5)
# Deux préchauffages si rapprochés servent au même départ.
GAP = timedelta(minutes=15)

# « #auto », ou « #auto 45 » pour un trajet de 45 minutes
KEYWORD = re.compile(r"#auto(?![a-zà-ÿ])\s*(\d{1,3}(?!\d))?", re.IGNORECASE)
TRAVEL_MINUTES = range(5, 181)
ONLINE = re.compile(
    r"^https?://|\b(zoom|teams|google meet|meet\.google|webex|skype|facetime|visio\w*"
    r"|en ligne|online|virtuel\w*|t[ée]l[ée]phon\w*|phone)\b",
    re.IGNORECASE,
)


MEETING_LINK = re.compile(
    r"meet\.google\.com|zoom\.us|teams\.(microsoft|live)\.com|webex\.com", re.IGNORECASE
)


@dataclass(frozen=True)
class Appointment:
    starts_at: datetime
    title: str
    text: str
    has_place: bool
    online: bool


@dataclass(frozen=True)
class Reading:
    appointments: tuple[Appointment, ...] = ()
    read_at: datetime | None = None
    error: str | None = None
    failing_since: datetime | None = None


class Unreadable(Exception):
    """Le message est montré à l'utilisateur : jamais l'adresse, ni le contenu."""


class AgendaReader:
    """Garde les prochains rendez-vous en mémoire, pour ne pas les relire chaque minute."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last = Reading()
        self._tried_at: datetime | None = None

    @property
    def configured(self) -> bool:
        return settings.CALENDAR_URL is not None

    def read(self, now: datetime, max_age: timedelta = READ_EVERY) -> Reading:
        with self._lock:
            if self._tried_at is None or now - self._tried_at >= max_age:
                self._tried_at = now
                self._last = self._read(now)
            known = self._last
        if known.error and (known.read_at is None or now - known.read_at > TRUST):
            return replace(known, appointments=())
        return known

    def _read(self, now: datetime) -> Reading:
        try:
            found = parse(_download(settings.CALENDAR_URL.get_secret_value()), now)
        except Unreadable as exc:
            logger.warning("Agenda : %s", exc)
            since = self._last.failing_since or now
            return replace(self._last, error=str(exc), failing_since=since)
        return Reading(appointments=found, read_at=now)


reader = AgendaReader()


# ----------------------------------------------------------------------
# Lecture
# ----------------------------------------------------------------------
def _download(url: str) -> bytes:
    url = re.sub(r"^webcal://", "https://", url.strip(), flags=re.IGNORECASE)
    if not url.lower().startswith("https://"):
        raise Unreadable("L'adresse de l'agenda doit commencer par https:// dans .env.")
    try:
        with requests.get(url, timeout=(5, 20), stream=True) as response:
            if response.status_code in (401, 403, 404, 410):
                raise Unreadable(
                    "L'agenda refuse cette adresse. Elle a peut-être été réinitialisée : "
                    "copie la nouvelle dans .env."
                )
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_content(65_536):
                content += chunk
                if len(content) > MAX_BYTES:
                    raise Unreadable("Cet agenda est trop gros pour être lu.")
    except requests.RequestException:
        # Sans détail : le message d'origine contient l'adresse secrète.
        raise Unreadable("L'agenda ne répond pas.") from None
    return bytes(content)


def parse(content: bytes, now: datetime) -> tuple[Appointment, ...]:
    """Rendez-vous à heure fixe des prochains jours, répétitions comprises."""
    try:
        calendar = Calendar.from_ical(content)
        events = recurring_ical_events.of(calendar, skip_bad_series=True).between(
            now, now + HORIZON
        )
    except Exception:
        # Le contenu vient de l'extérieur : aucune erreur de format n'arrête la boucle,
        # et aucune ne cite ce qu'elle a lu.
        raise Unreadable("Cette adresse ne donne pas un agenda au format iCal.") from None
    owner = str(calendar.get("X-WR-CALNAME", "")).strip().lower()
    found = [_appointment(event) for event in events if not _is_ignored(event, owner)]
    return tuple(sorted(found, key=lambda appointment: appointment.starts_at))


def _is_ignored(event: Event, owner: str) -> bool:
    """Toute la journée, annulé, ou refusé par le propriétaire de l'agenda."""
    if not isinstance(event["DTSTART"].dt, datetime):
        return True
    if str(event.get("STATUS", "")).upper() == "CANCELLED":
        return True
    attendees = event.get("ATTENDEE", [])
    for attendee in attendees if isinstance(attendees, list) else [attendees]:
        # Un agenda Google principal porte le nom de son adresse courriel.
        address = str(attendee).lower().removeprefix("mailto:")
        if address == owner and attendee.params.get("PARTSTAT") == "DECLINED":
            return True
    return False


def _appointment(event: Event) -> Appointment:
    start = event["DTSTART"].dt
    if start.tzinfo is None:
        start = start.replace(tzinfo=history.local_zone())
    title = str(event.get("SUMMARY", "")).strip()
    place = str(event.get("LOCATION", "")).strip()
    text = html.unescape(f"{title}\n{event.get('DESCRIPTION', '')}")
    # Google ajoute souvent un lien Meet à une rencontre qui a un vrai lieu : le lieu gagne.
    linked = "X-GOOGLE-CONFERENCE" in event or MEETING_LINK.search(text)
    return Appointment(
        starts_at=start,
        title=title,
        text=text,
        has_place=bool(place),
        online=bool(ONLINE.search(place) if place else linked),
    )


# ----------------------------------------------------------------------
# Départs
# ----------------------------------------------------------------------
def counts(appointment: Appointment, rule: AgendaPreheat) -> bool:
    """« #auto » compte toujours : c'est un choix fait pour ce rendez-vous."""
    if KEYWORD.search(appointment.text):
        return True
    if rule.which == "keyword" or appointment.online:
        return False
    return rule.which == "all" or appointment.has_place


def plan(
    appointments: tuple[Appointment, ...],
    rule: AgendaPreheat,
    preheat: Preheat,
    now: datetime,
) -> list[PlannedPreheat]:
    """Prochains préchauffages, dans l'ordre. Ceux dont le départ est passé n'y sont plus."""
    length = timedelta(minutes=preheat.duration_minutes)
    planned = []
    for appointment in appointments:
        if not counts(appointment, rule):
            continue
        departs_at = appointment.starts_at - timedelta(minutes=_travel(appointment, rule))
        if departs_at > now:
            planned.append(
                PlannedPreheat(
                    title=appointment.title,
                    appointment_at=appointment.starts_at,
                    departs_at=departs_at,
                    preheat_at=departs_at - length,
                )
            )
    planned.sort(key=lambda item: item.preheat_at)

    warm_until: datetime | None = None
    for item in planned:
        usual = _usual_before(item.preheat_at, preheat)
        if item.appointment_at in rule.cancelled:
            item.state = "cancelled"
        elif usual and item.preheat_at < usual + length + GAP:
            item.state = "covered"
        elif warm_until and item.preheat_at < warm_until + GAP:
            item.state = "covered"
        else:
            warm_until = item.preheat_at + length
    return planned


def due(
    planned: list[PlannedPreheat], done: list[str], now: datetime
) -> PlannedPreheat | None:
    return next(
        (
            item
            for item in planned
            if item.preheat_at <= now < item.departs_at - LATEST
            and item.state != "cancelled"
            and item.appointment_at.isoformat() not in done
        ),
        None,
    )


def _travel(appointment: Appointment, rule: AgendaPreheat) -> int:
    found = KEYWORD.search(appointment.text)
    minutes = int(found[1]) if found and found[1] else 0
    return minutes if minutes in TRAVEL_MINUTES else rule.travel_minutes


def _usual_before(moment: datetime, preheat: Preheat) -> datetime | None:
    """Le préchauffage à l'horaire du même jour, s'il part avant ce moment."""
    local = moment.astimezone(history.local_zone())
    usual = datetime.combine(local.date(), preheat.at, local.tzinfo)
    planned = preheat.enabled and usual.weekday() in preheat.days
    return usual if planned and usual <= moment else None
