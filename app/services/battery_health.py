# app/services/battery_health.py
"""
Capacité réelle de la batterie, estimée entre deux recharges.

Hyundai donne l'énergie consommée chaque jour et le niveau de la batterie. Si
12 kWh font baisser le niveau de 20 %, la batterie en contient environ 60.
L'état de santé officiel (SOH) n'est pas fourni au Canada.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.db.models.history import DailyDriving
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import BatteryHealth, BatteryMonth, VehicleConfig
from app.services import history

# Le niveau est arrondi au pour cent : une petite baisse est trop imprécise.
MIN_DROP = 20
# Sous cette moyenne, le froid réduit la capacité utilisable, sans lien avec l'usure.
MIN_TEMPERATURE = -5
# La distance des journées doit correspondre à celle de l'odomètre.
DISTANCE_TOLERANCE_KM = 2
MIN_WINDOWS_PER_MONTH = 3
PLAUSIBLE = (0.5, 1.2)


def battery_health(
    db: Session, vehicle_id: int, config: VehicleConfig, days: int
) -> BatteryHealth:
    since = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days)
    readings = list(
        db.scalars(
            select(VehicleStatus)
            .where(
                VehicleStatus.vehicle_id == vehicle_id,
                VehicleStatus.timestamp >= since,
                VehicleStatus.battery_level.is_not(None),
                VehicleStatus.odometer_km.is_not(None),
            )
            .options(defer(VehicleStatus.raw_payload))
            .order_by(VehicleStatus.timestamp)
        )
    )
    driving = {
        row.day: row
        for row in db.scalars(
            select(DailyDriving).where(DailyDriving.vehicle_id == vehicle_id)
        )
    }
    by_month: dict[str, list[float]] = defaultdict(list)
    for first, last in _discharges(readings):
        capacity = _capacity(first, last, driving)
        if capacity and PLAUSIBLE[0] <= capacity / config.battery_kwh <= PLAUSIBLE[1]:
            by_month[_local_day(last).strftime("%Y-%m")].append(capacity)

    months = [
        BatteryMonth(
            month=month,
            windows=len(values),
            capacity_kwh=round(statistics.median(values), 1),
            margin_kwh=round(max(statistics.stdev(values), 0.5), 1),
            percent=round(statistics.median(values) / config.battery_kwh * 100),
        )
        for month, values in sorted(by_month.items(), reverse=True)
        if len(values) >= MIN_WINDOWS_PER_MONTH
    ]
    return BatteryHealth(reference_kwh=config.battery_kwh, months=months)


def _discharges(
    readings: list[VehicleStatus],
) -> list[tuple[VehicleStatus, VehicleStatus]]:
    """Périodes où le niveau ne fait que baisser, d'une recharge à la suivante."""
    windows = []
    start: VehicleStatus | None = None
    previous: VehicleStatus | None = None
    for reading in readings:
        rising = previous is not None and reading.battery_level > previous.battery_level
        if start is None or rising or reading.is_charging:
            if start is not None and previous is not None and rising:
                windows.append((start, previous))
            elif start is not None and reading.is_charging and not rising:
                windows.append((start, reading))
            start = None if reading.is_charging else reading
        previous = reading
    return [(a, b) for a, b in windows if a.battery_level - b.battery_level >= MIN_DROP]


def _capacity(
    first: VehicleStatus, last: VehicleStatus, driving: dict[date, DailyDriving]
) -> float | None:
    """
    Énergie des journées de la période, divisée par la baisse du niveau.

    Les journées ne donnent pas l'heure : on garde seulement les périodes où
    leur distance totale est celle de l'odomètre, avec ou sans le premier et le
    dernier jour.
    """
    driven = last.odometer_km - first.odometer_km
    begin, end = _local_day(first), _local_day(last)
    for skip_first, skip_last in ((1, 0), (0, 0), (1, 1), (0, 1)):
        rows = [
            driving[day]
            for day in _days(begin + timedelta(skip_first), end - timedelta(skip_last))
            if day in driving
        ]
        if not rows or abs(sum(r.distance_km for r in rows) - driven) > DISTANCE_TOLERANCE_KM:
            continue
        known = [r.temperature_c for r in rows if r.temperature_c is not None]
        if known and statistics.fmean(known) < MIN_TEMPERATURE:
            return None
        drop = first.battery_level - last.battery_level
        return sum(r.energy_kwh for r in rows) / drop * 100
    return None


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def _local_day(reading: VehicleStatus) -> date:
    return reading.timestamp.replace(tzinfo=UTC).astimezone(history.local_zone()).date()
