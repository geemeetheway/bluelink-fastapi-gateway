# app/services/battery_12v.py
"""
Surveillance de la batterie 12 V.

Hyundai donne un pourcentage, sans dire ce qui est normal. On compare donc la
voiture à elle-même : le niveau le plus bas de chaque journée, contre celui des
semaines précédentes. Un seuil choisi par l'utilisateur complète la comparaison.
"""

from __future__ import annotations

import statistics
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import Battery12V, Battery12VDay
from app.services import history

# Deux relevés plus rapprochés peuvent décrire le même moment.
MIN_GAP = timedelta(minutes=30)
# Les derniers jours ne servent pas de référence : une baisse lente la fausserait.
RECENT_DAYS = 7
REFERENCE_DAYS = 60
MIN_REFERENCE_DAYS = 7
# Une baisse compte à partir de trois journées de suite sous la normale.
UNUSUAL_DAYS = 3
MIN_MARGIN = 10
# Une batterie faible peut remonter chaque soir et retomber chaque matin : on attend
# deux bonnes journées avant de considérer le problème comme réglé.
SETTLED_DAYS = 2
# Il faut remonter un peu plus haut que le seuil pour parler de retour à la normale.
RECOVERY_MARGIN = 5


def analyse(
    db: Session, vehicle_id: int, threshold: int, now: datetime, days: int = 90
) -> Battery12V:
    """`now` a un fuseau horaire."""
    today = now.astimezone(history.local_zone()).date()
    first = today - timedelta(days=max(days, REFERENCE_DAYS + RECENT_DAYS))
    readings = [
        (at.replace(tzinfo=UTC), level)
        for at, level in db.execute(
            select(VehicleStatus.timestamp, VehicleStatus.battery_12v_level)
            .where(
                VehicleStatus.vehicle_id == vehicle_id,
                VehicleStatus.timestamp >= history.local_midnight(first),
                # Une batterie vraiment à 0 % ne pourrait rien transmettre.
                VehicleStatus.battery_12v_level > 0,
            )
            .order_by(VehicleStatus.timestamp)
        )
    ]
    lowest: dict[date, int] = {}
    for at, level in readings:
        day = at.astimezone(history.local_zone()).date()
        lowest[day] = min(level, lowest.get(day, level))

    usual, floor, known = _normal(lowest, today)
    level = readings[-1][1] if readings else None
    if level is None:
        state = "unknown"
    elif _confirmed_low(readings, threshold):
        state = "low"
    elif level < threshold:
        state = "check"
    elif floor is not None and level < floor and _unusual(lowest, floor):
        state = "falling"
    else:
        state = "ok"
    return Battery12V(
        state=state,
        level=level,
        read_at=readings[-1][0] if readings else None,
        usual=usual,
        reference_days=known,
        needed_days=MIN_REFERENCE_DAYS,
        settled=_settled(lowest, max(threshold + RECOVERY_MARGIN, floor or 0)),
        days=[
            Battery12VDay(day=day, lowest=lowest.get(day))
            for day in (today - timedelta(days=i) for i in range(days - 1, -1, -1))
        ],
    )


def _normal(lowest: dict[date, int], today: date) -> tuple[int | None, float | None, int]:
    """Niveau habituel, limite sous laquelle il est inhabituel, et journées utilisées."""
    end = today - timedelta(days=RECENT_DAYS)
    start = end - timedelta(days=REFERENCE_DAYS)
    values = [level for day, level in lowest.items() if start <= day < end]
    if len(values) < MIN_REFERENCE_DAYS:
        return None, None, len(values)
    usual = statistics.median(values)
    # Une voiture dont le niveau varie beaucoup a droit à une plus grande marge.
    spread = statistics.median(abs(value - usual) for value in values)
    return round(usual), usual - max(MIN_MARGIN, 3 * spread), len(values)


def _confirmed_low(readings: list[tuple[datetime, int]], threshold: int) -> bool:
    """Le dernier relevé est bas, et celui d'avant, à distance suffisante, aussi."""
    last_at, last = readings[-1]
    if last >= threshold:
        return False
    for at, level in reversed(readings[:-1]):
        if last_at - at >= MIN_GAP:
            return level < threshold
    return False


def _unusual(lowest: dict[date, int], floor: float) -> bool:
    recent = [lowest[day] for day in sorted(lowest)[-UNUSUAL_DAYS:]]
    return len(recent) == UNUSUAL_DAYS and max(recent) < floor


def _settled(lowest: dict[date, int], limit: float) -> bool:
    recent = [lowest[day] for day in sorted(lowest)[-SETTLED_DAYS:]]
    return len(recent) == SETTLED_DAYS and min(recent) >= limit
