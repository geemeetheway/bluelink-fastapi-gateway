# app/services/trip_estimate.py
"""La batterie suffit-elle pour ce trajet ? Réponse tirée de la consommation réelle."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving
from app.schemas.history import TripEstimate
from app.services import history, vehicle_settings, vehicles, weather

HISTORY_DAYS = 365
# En dessous, une moyenne ne veut rien dire.
MIN_DAYS = 3
MIN_DISTANCE_KM = 100
TEMPERATURE_SPREAD = 5
# Entre la réserve et cette marge au-dessus, le trajet est « juste ».
TIGHT_MARGIN = 10


def estimate(db: Session, vehicle_id: int, distance_km: float) -> TripEstimate:
    config = vehicle_settings.get_config(db, vehicle_id)
    latest = vehicles.get_latest_status(db, vehicle_id)
    level = latest.battery_level if latest else None
    outside = None
    place = history.last_place(latest, config)
    if config.weather_enabled and place:
        outside = weather.current_temperature(*place)

    rows = _driving_days(db, vehicle_id)
    basis = first_usable(("temperature", similar_to(rows, outside)), ("average", rows))
    result = TripEstimate(
        verdict=None, distance_km=distance_km, level=level, temperature_c=outside
    )
    if basis is None or level is None:
        return result

    result.basis, group = basis
    result.per_100_km = history.per_100_km(group)
    needed = distance_km * result.per_100_km / config.battery_kwh
    result.arrival_level = round(level - needed)
    margin = level - needed - config.reserve_percent
    result.verdict = "short" if margin < 0 else "tight" if margin < TIGHT_MARGIN else "enough"
    return result


def similar_to(rows: list[DailyDriving], outside: float | None) -> list[DailyDriving]:
    """Journées à une température proche."""
    return [
        row
        for row in rows
        if outside is not None
        and row.temperature_c is not None
        and abs(row.temperature_c - outside) <= TEMPERATURE_SPREAD
    ]


def first_usable(
    *groups: tuple[str, list[DailyDriving]],
) -> tuple[str, list[DailyDriving]] | None:
    """Le premier groupe assez fourni pour donner une moyenne."""
    for name, group in groups:
        if len(group) >= MIN_DAYS and sum(r.distance_km for r in group) >= MIN_DISTANCE_KM:
            return name, group
    return None


def _driving_days(db: Session, vehicle_id: int) -> list[DailyDriving]:
    since = history.local_today() - timedelta(days=HISTORY_DAYS)
    rows = history.driving_days(db, vehicle_id, since)
    return [row for row in rows if row.distance_km >= history.MIN_DISTANCE_KM]
