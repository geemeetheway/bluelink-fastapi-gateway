# app/services/assistant.py
"""
Commandes dites en français : « barre les portes », « chauffe l'auto à 22 ».

La phrase est comprise ici, par des règles simples : rien n'est envoyé ailleurs.
Dans le doute, on ne fait rien et on demande de répéter.
"""

from __future__ import annotations

import re
import time
import unicodedata
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy.orm import Session

from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.assistant import Spoken
from app.services import arrival, vehicle_settings, vehicles
from app.services.telematics.base import (
    Command,
    CommandState,
    TelematicsError,
    TelematicsProvider,
)

# La réponse attend la voiture, mais pas plus longtemps qu'une personne.
CONFIRM_ATTEMPTS = 18
CONFIRM_DELAY_SECONDS = 5


class Intent(StrEnum):
    BATTERY = "battery"
    DOORS = "doors"
    ARRIVAL = "arrival"
    LOCK = "lock"
    UNLOCK = "unlock"
    CLIMATE_START = "climate_start"
    CLIMATE_STOP = "climate_stop"


class NotUnderstood(Exception):
    pass


QUESTION = re.compile(
    r"^(est ce|quel|combien|c est|dis moi|a combien|il reste|reste)"
    r"|\b(sont|est) (elles?|ils?)\b"
    r"|^(les portes|l auto|la voiture|elle) (sont|est)\b"
)
# « Est-ce que tu peux verrouiller » demande une action, pas un renseignement.
POLITE = re.compile(r"^(est ce que )?(tu (peux|pourrais)|(peux|pourrais) tu|peut on) ")
NEGATION = re.compile(r"\b(ne|n|pas|jamais|annule)\b")
STOP = re.compile(r"\b(arret|etein|coup|ferm|stop)\w*")
DOORS = re.compile(r"\b(porte|portiere|serrure)s?\b")
BATTERY = re.compile(
    r"\b(batterie|autonomie|pourcentage|kilometre|km|charge|chargee|niveau)\w*"
)
UNLOCK = re.compile(
    r"\b(deverr?ouill|debarr?)\w*|\bouvr\w* (les |la |l )?(porte|auto|voiture)"
)
LOCK = re.compile(r"\b(verr?ouill|barr)\w*|\bferm\w* (les |la )?(porte|portiere)")
CLIMATE = re.compile(
    r"\b(climat|clim\b|chauff|rechauff|prechauff|degivr)\w*"
    # « Démarre l'auto », comme avec un démarreur à distance
    r"|\b(demarr\w*|part\w*|pars) (l auto|la voiture|le char|mon auto|mon char)\b"
)
TEMPERATURE = re.compile(r"\b(\d{2})(?: (5))? ?(?:degres?)?\b")
DURATION = re.compile(r"\b(\d{1,2}) ?min")
# « À quelle heure j'arrive au chalet », « préviens que j'arrive »
ARRIVAL = re.compile(r"\b(arriv\w*|rendue?s?)\b")
LEAVE_IN = re.compile(r"\bdans (\d{1,3}) ?min")


def _plain(text: str) -> str:
    """Minuscules, sans accents ni ponctuation."""
    text = unicodedata.normalize("NFKD", text.lower().replace("°", " degres "))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def understand(text: str) -> Intent:
    said = POLITE.sub("", _plain(text))
    if QUESTION.search(said):
        if DOORS.search(said) or LOCK.search(said) or UNLOCK.search(said):
            return Intent.DOORS
        if ARRIVAL.search(said):
            return Intent.ARRIVAL
        if BATTERY.search(said):
            return Intent.BATTERY
        raise NotUnderstood("Je peux te dire le niveau de la batterie ou l'état des portes.")
    if NEGATION.search(said):
        raise NotUnderstood("Je n'ai rien fait. Dis-moi plutôt ce que tu veux faire.")

    found = set()
    if UNLOCK.search(said):
        found.add(Intent.UNLOCK)
    if LOCK.search(said):
        found.add(Intent.LOCK)
    if CLIMATE.search(said):
        found.add(Intent.CLIMATE_STOP if STOP.search(said) else Intent.CLIMATE_START)
    if len(found) > 1:
        raise NotUnderstood("Une seule commande à la fois, s'il te plaît.")
    if found:
        # « Chauffe l'auto, j'arrive » reste une commande.
        return found.pop()
    if ARRIVAL.search(said):
        return Intent.ARRIVAL
    if BATTERY.search(said) and not re.search(
        r"\b(demarr|commenc|lanc|arret|branch)\w*", said
    ):
        return Intent.BATTERY
    raise NotUnderstood(
        "Je n'ai pas compris. Essaie « verrouille l'auto », « chauffe l'auto » "
        "ou « combien de batterie »."
    )


def _climate_options(text: str, db: Session, vehicle_id: int) -> dict:
    """Les réglages du préchauffage, sauf ce qui est précisé dans la phrase."""
    said = _plain(text)
    options = vehicle_settings.get_config(db, vehicle_id).preheat.model_dump(
        include={"temperature", "duration_minutes", "defrost", "heated_wheel"}
    )
    if match := DURATION.search(said):
        options["duration_minutes"] = min(max(int(match[1]), 1), 30)
        said = said.replace(match[0], "")
    if match := TEMPERATURE.search(said):
        degrees = int(match[1]) + (0.5 if match[2] else 0)
        options["temperature"] = min(max(degrees, 17), 27)
    return options


def answer(db: Session, vehicle: Vehicle, provider: TelematicsProvider, text: str) -> Spoken:
    try:
        intent = understand(text)
    except NotUnderstood as exc:
        return Spoken(ok=False, message=str(exc))
    if intent is Intent.UNLOCK:
        # Une voix entendue par le téléphone ne doit pas suffire à ouvrir l'auto.
        return Spoken(
            ok=False,
            intent=intent,
            needs_confirmation=True,
            message="Pour déverrouiller, confirme à l'écran dans l'application.",
        )
    if intent in (Intent.BATTERY, Intent.DOORS):
        return _describe(db, vehicle, provider, intent)
    if intent is Intent.ARRIVAL:
        return _arrival(db, vehicle, text)
    options = {}
    if intent is Intent.CLIMATE_START:
        options = _climate_options(text, db, vehicle.id)
    return _command(vehicle, provider, intent, options)


def _command(
    vehicle: Vehicle, provider: TelematicsProvider, intent: Intent, options: dict
) -> Spoken:
    try:
        external_id = vehicles.external_id_of(vehicle)
        action_id = provider.send_command(external_id, Command(intent.value), options)
        state = CommandState.PENDING
        for attempt in range(CONFIRM_ATTEMPTS):
            if attempt:
                time.sleep(CONFIRM_DELAY_SECONDS)
            state = provider.command_state(external_id, action_id)
            if state is not CommandState.PENDING:
                break
    except TelematicsError as exc:
        return Spoken(ok=False, intent=intent, message=str(exc))
    if state is CommandState.SUCCESS:
        return Spoken(ok=True, intent=intent, message=_done(intent, options))
    if state is CommandState.FAILED:
        return Spoken(ok=False, intent=intent, message="La voiture a refusé la commande.")
    return Spoken(
        ok=False,
        intent=intent,
        message="La voiture n'a pas confirmé. Vérifie son état avant de recommencer.",
    )


def _done(intent: Intent, options: dict) -> str:
    if intent is Intent.LOCK:
        return "C'est fait, la voiture est verrouillée."
    if intent is Intent.CLIMATE_STOP:
        return "C'est fait, la climatisation est arrêtée."
    degrees = f"{options['temperature']:g}".replace(".", ",")
    return f"C'est parti, {degrees} degrés pendant {options['duration_minutes']} minutes."


# ----------------------------------------------------------------------
# Heure d'arrivée
# ----------------------------------------------------------------------
def _arrival(db: Session, vehicle: Vehicle, text: str) -> Spoken:
    """Calcule, sans rien envoyer : la personne choisit ensuite à qui."""

    def refuse(message: str) -> Spoken:
        return Spoken(ok=False, intent=Intent.ARRIVAL, message=message)

    destinations = vehicle_settings.get_config(db, vehicle.id).destinations
    if not destinations:
        return refuse("Ajoute d'abord une destination, sous Avant de partir.")
    said = f" {_plain(text)} "
    # Le nom le plus long d'abord : « Chalet de Marie » avant « Chalet »
    named = sorted(
        (d for d in destinations if f" {_plain(d.name)} " in said),
        key=lambda d: len(d.name),
        reverse=True,
    )
    if not named and len(destinations) > 1:
        names = ", ".join(d.name for d in destinations)
        return refuse(f"Dis-moi où tu vas. Tes destinations : {names}.")
    [destination, *_] = named or destinations
    if destination.duration_minutes is None:
        return refuse(
            f"Il me manque la durée du trajet pour {destination.name}. "
            "Ajoute-la sous Avant de partir."
        )
    leave = LEAVE_IN.search(said)
    found = arrival.prepare(
        db,
        vehicle.id,
        destination.distance_km,
        destination.duration_minutes,
        datetime.now(UTC),
        leave_in=min(int(leave[1]), 720) if leave else 0,
    )
    return Spoken(
        ok=True,
        intent=Intent.ARRIVAL,
        message=arrival.spoken(found, destination.name),
        share=found.message,
    )


# ----------------------------------------------------------------------
# État
# ----------------------------------------------------------------------
def _describe(
    db: Session, vehicle: Vehicle, provider: TelematicsProvider, intent: Intent
) -> Spoken:
    try:
        # Dernier état connu des serveurs : la voiture n'est pas réveillée.
        latest = vehicles.refresh_status(db, vehicle, provider)
    except TelematicsError:
        latest = vehicles.get_latest_status(db, vehicle.id)
    if latest is None:
        return Spoken(ok=False, intent=intent, message="Aucun relevé de la voiture.")
    message = _battery(latest) if intent is Intent.BATTERY else _doors(latest)
    return Spoken(ok=True, intent=intent, message=f"{message} {age(latest.timestamp)}")


def _battery(latest: VehicleStatus) -> str:
    if latest.battery_level is None:
        return "Hyundai ne donne pas le niveau de la batterie."
    message = f"La batterie est à {latest.battery_level} %"
    if latest.total_range_km is not None:
        message += f", environ {latest.total_range_km:.0f} km d'autonomie"
    if latest.is_charging:
        message += ", en recharge"
    return message + "."


def _doors(latest: VehicleStatus) -> str:
    if latest.doors_locked is None:
        return "Hyundai ne donne pas l'état des portes."
    return f"Les portes sont {'' if latest.doors_locked else 'dé'}verrouillées."


def age(timestamp: datetime, now: datetime | None = None) -> str:
    """Toujours dit : un vieux relevé ne doit pas passer pour l'état présent."""
    now = now or datetime.now(UTC)
    minutes = int((now - timestamp.replace(tzinfo=UTC)).total_seconds() // 60)
    if minutes < 2:
        return "Relevé à l'instant."
    if minutes < 60:
        return f"Relevé il y a {minutes} minutes."
    hours = minutes // 60
    if hours < 48:
        return f"Relevé il y a {hours} heure{'s' if hours > 1 else ''}."
    return f"Relevé il y a {hours // 24} jours."
