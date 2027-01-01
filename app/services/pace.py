# app/services/pace.py
"""
Rythme des lectures automatiques. Une lecture demande à Hyundai ce qu'elle sait déjà :
elle ne réveille jamais la voiture, mais Hyundai peut en refuser si elles sont trop
nombreuses.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Literal

from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import VehicleConfig
from app.services import charge_plan, history
from app.services.telematics.base import RateLimited, TelematicsError

# Après un échec qui n'est pas un refus : une panne passagère, sans doute
CALM = timedelta(hours=2)


@dataclass(frozen=True)
class Pace:
    """`slowed` : le rythme rapide est suspendu après un échec."""

    state: Literal["off", "usual", "fast", "slowed"]
    minutes: int


def current(
    config: VehicleConfig,
    latest: VehicleStatus | None,
    now: datetime,
    usual: int,
    slowed_until: datetime | None,
) -> Pace:
    """`usual` : intervalle habituel, en minutes. 0 : aucune lecture automatique."""
    if not usual:
        return Pace("off", 0)
    if config.pace.minutes >= usual or not _wants_fast(config, latest, now):
        return Pace("usual", usual)
    if slowed_until is not None and now < slowed_until:
        return Pace("slowed", usual)
    return Pace("fast", config.pace.minutes)


def _wants_fast(config: VehicleConfig, latest: VehicleStatus | None, now: datetime) -> bool:
    rule = config.pace
    met = []
    if rule.awake:
        local = now.astimezone(history.local_zone())
        met.append(charge_plan.contains(rule.wake_at, rule.sleep_at, local))
    if rule.away:
        # Maison ou position inconnue : pas de raison d'accélérer
        met.append(latest is not None and history.is_home_reading(latest, config) is False)
    return bool(met) and (all(met) if rule.both else any(met))


def slow_down_until(error: TelematicsError, now: datetime) -> datetime:
    """Un refus pour trop de requêtes vaut pour la journée."""
    if isinstance(error, RateLimited):
        return charge_plan.next_time(time(), now.astimezone(history.local_zone())).astimezone(
            UTC
        )
    return now + CALM
