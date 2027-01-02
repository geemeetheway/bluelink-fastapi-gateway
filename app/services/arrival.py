# app/services/arrival.py
"""
« J'arrive vers 17 h 40 » : un message à envoyer soi-même avant de partir.

Rien n'est suivi ni envoyé d'ici. Le message ne contient jamais de position, et il nomme
la destination seulement si la personne le demande.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.schemas.history import Arrival
from app.services import history, trip_estimate
from app.services.wording import clock_text

# « Vers » : arrondi vers le haut, pour ne pas promettre trop tôt.
STEP_MINUTES = 5
# « 17 h 40 » et « 45 % » ne se coupent pas en fin de ligne.
NBSP = "\u00a0"


def prepare(
    db: Session,
    vehicle_id: int,
    distance_km: float,
    duration_minutes: int,
    now: datetime,
    *,
    leave_in: int = 0,
    place: str | None = None,
    with_battery: bool = True,
) -> Arrival:
    departs_at = now + timedelta(minutes=leave_in)
    arrives_at = _round_up(departs_at + timedelta(minutes=duration_minutes))
    level = trip_estimate.estimate(db, vehicle_id, distance_km).arrival_level
    # Sous zéro, il faudra recharger en route : la personne à prévenir n'en a pas besoin.
    battery = battery_text(level) if with_battery else ""
    leaving = "Je pars maintenant" if leave_in == 0 else f"Je pars vers {_clock(departs_at)}"
    direction = f", direction {place}" if place else ""
    return Arrival(
        arrives_at=arrives_at,
        arrival_level=level,
        message=f"{leaving}{direction}. J'arrive vers {_clock(arrives_at)}{battery}. "
        f"Calculé à {_clock(now)}.",
    )


def battery_text(level: int | None) -> str:
    return "" if level is None or level < 0 else f", avec environ {level}{NBSP}% de batterie"


def spoken(arrival: Arrival, place: str) -> str:
    """Réponse à voix haute, pour la personne qui part."""
    level = arrival.arrival_level
    text = f"{place} : arrivée vers {_clock(arrival.arrives_at)}{battery_text(level)}."
    if level is not None and level < 0:
        text += " Attention, il faudra recharger en route, et ce temps n'est pas compté."
    return text


def _round_up(moment: datetime) -> datetime:
    moment = moment.replace(second=0, microsecond=0)
    return moment + timedelta(minutes=-moment.minute % STEP_MINUTES)


def _clock(moment: datetime) -> str:
    return clock_text(moment.astimezone(history.local_zone()).time()).replace(" ", NBSP)
