# app/services/storm.py
"""
Mode tempête : devancer le préchauffage, avec dégivrage, quand la nuit apporte de
la neige ou du verglas. Ce module calcule; les automatisations agissent.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from app.schemas.history import Preheat, StormMode
from app.services import charge_plan
from app.services.weather import Night

# La veille, à partir de cette heure : on annonce ce qui s'en vient.
EVENING = time(19, 0)
# Ce qui tombe avant est réputé parti avec le dernier trajet.
NIGHT = timedelta(hours=12)
# Une séance de climatisation dure au plus 30 minutes.
MAX_SESSION = 30
# Assez pour glacer le pare-brise
ICE_MM = 0.1
# Estimation prudente, dégivrage et grand froid compris
CLIMATE_KW = 5


def next_preheat(rule: Preheat, local: datetime) -> datetime | None:
    """Prochain préchauffage habituel, après ce moment. Nul si aucun jour n'est choisi."""
    for days in range(8):
        day = local.date() + timedelta(days=days)
        start = datetime.combine(day, rule.at, local.tzinfo)
        if day.weekday() in rule.days and start > local:
            return start
    return None


def early_start(rule: StormMode, usual: datetime) -> datetime:
    return usual - timedelta(minutes=rule.advance_minutes)


def evening_before(usual: datetime) -> datetime:
    return charge_plan.last_time(EVENING, usual - timedelta(minutes=1))


def night_of(rule: Preheat, usual: datetime) -> tuple[datetime, datetime]:
    """Période dont la neige compte, jusqu'à la fin du préchauffage."""
    return usual - NIGHT, usual + timedelta(minutes=rule.duration_minutes)


def is_storm(rule: StormMode, night: Night) -> bool:
    return night.snow_cm >= rule.snow_cm or night.ice_mm >= ICE_MM


def sessions(rule: Preheat, storm: StormMode) -> tuple[int, int]:
    """Minutes de la première séance, et de la seconde (0 si une suffit)."""
    total = rule.duration_minutes + storm.advance_minutes
    return min(total, MAX_SESSION), max(0, total - MAX_SESSION)


def percent_used(minutes: int, battery_kwh: float) -> float:
    return CLIMATE_KW * minutes / 60 / battery_kwh * 100


def describe(snow_cm: float, ice_mm: float) -> str:
    parts = []
    if snow_cm >= 1:
        parts.append(f"environ {round(snow_cm)} cm de neige")
    elif snow_cm > 0:
        parts.append("moins de 1 cm de neige")
    if ice_mm >= ICE_MM:
        parts.append("de la pluie verglaçante")
    return " et ".join(parts)
