# app/services/charge_watch.py
"""
Branchée, mais ne charge pas : ce que disent les relevés depuis le branchement.

Dans le doute, rien à signaler : la voiture attend peut-être son horaire, a atteint
sa limite, ou quelqu'un a arrêté la recharge.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models.history import Operation
from app.db.models.vehicle_status import VehicleStatus
from app.services import charge_plan, history
from app.services.telematics.base import Command

Window = tuple[time, time]


@dataclass(frozen=True)
class Stuck:
    """La recharge aurait dû commencer à `expected_at`. Heures en UTC."""

    plugged_at: datetime
    expected_at: datetime
    # Vrai si c'est un horaire qui devait la faire partir
    planned: bool


def plugged_at(db: Session, latest: VehicleStatus) -> datetime | None:
    """
    Premier relevé de ce branchement, qui sert aussi à le reconnaître. Une voiture
    qui a roulé depuis a été débranchée, même si aucun relevé ne l'a montré.
    """
    if not latest.is_plugged:
        return None
    readings = VehicleStatus.vehicle_id == latest.vehicle_id
    elsewhere = [VehicleStatus.is_plugged.is_(False)]
    if latest.odometer_km is not None:
        elsewhere.append(VehicleStatus.odometer_km < latest.odometer_km)
    last = select(func.max(VehicleStatus.timestamp)).where(readings, or_(*elsewhere))
    before = db.scalar(last)
    first = select(func.min(VehicleStatus.timestamp)).where(
        readings, VehicleStatus.is_plugged.is_(True)
    )
    if before is not None:
        first = first.where(VehicleStatus.timestamp > before)
    start = db.scalar(first)
    return start.replace(tzinfo=UTC) if start else None


def find(
    db: Session, latest: VehicleStatus, windows: list[Window], now: datetime
) -> Stuck | None:
    """`windows` : plages de recharge connues, de l'application et de la voiture."""
    start = plugged_at(db, latest)
    if (
        start is None
        or latest.is_charging is not False
        or latest.battery_level is None
        # À 1 % près : la jauge est arrondie.
        or latest.battery_level >= _limit(latest) - 1
        or _has_charged(db, latest, start)
        or _was_stopped(db, latest.vehicle_id, start)
    ):
        return None

    local = now.astimezone(history.local_zone())
    expected = start
    for window in windows:
        opened = charge_plan.last_time(window[0], local)
        if opened > start:
            # Même si la plage est refermée : elle est passée sans que rien ne charge.
            expected = max(expected, opened.astimezone(UTC))
        elif not charge_plan.contains(*window, local):
            return None
    return Stuck(start, expected, planned=expected > start)


def car_windows(latest: VehicleStatus) -> list[Window]:
    """L'horaire réglé dans la voiture, par l'application ou à son écran."""
    start, end = latest.charge_schedule_start, latest.charge_schedule_end
    return [(start, end)] if latest.charge_schedule_on and start and end else []


def _limit(latest: VehicleStatus) -> int:
    return min([x for x in (latest.charge_limit_ac, latest.charge_limit_dc) if x], default=100)


def _has_charged(db: Session, latest: VehicleStatus, start: datetime) -> bool:
    """Une recharge partie puis arrêtée est l'affaire d'une autre alerte."""
    return bool(
        db.scalar(
            select(func.count())
            .select_from(VehicleStatus)
            .where(
                VehicleStatus.vehicle_id == latest.vehicle_id,
                VehicleStatus.timestamp >= start.replace(tzinfo=None),
                or_(
                    VehicleStatus.is_charging.is_(True),
                    # La jauge peut remonter un peu sans recharge.
                    VehicleStatus.battery_level
                    <= latest.battery_level - history.MIN_UNPLUGGED_GAIN,
                ),
            )
        )
    )


def _was_stopped(db: Session, vehicle_id: int, start: datetime) -> bool:
    return bool(
        db.scalar(
            select(func.count())
            .select_from(Operation)
            .where(
                Operation.vehicle_id == vehicle_id,
                Operation.name == Command.CHARGE_STOP.value,
                Operation.result != "failed",
                Operation.at >= start.replace(tzinfo=None),
            )
        )
    )
