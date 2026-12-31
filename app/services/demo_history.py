# app/services/demo_history.py
"""Cinq mois d'historique inventé pour la voiture simulée."""

from __future__ import annotations

import math
import random
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.services import trips

DAYS = 150
BATTERY_KWH = 77.4
# Légère usure, pour que le suivi ait quelque chose à montrer
REAL_KWH = 74.5
HOME = (46.8139, -71.2080)
PUBLIC_STATION = (46.7785, -71.2860)
# Lieux publics de la région de Québec
OUTINGS = ((46.8290, -71.2210), (46.7687, -71.2920), (46.8876, -71.1460), (46.7440, -71.4640))
# Celui de la voiture simulée, pour que le dernier trajet concorde
FINAL_ODOMETER = 24_310.0


def seed(db: Session, vehicle: Vehicle) -> None:
    """Sans effet si le véhicule a déjà des données."""
    known = select(DailyDriving.id).where(DailyDriving.vehicle_id == vehicle.id).limit(1)
    if db.scalars(known).first() is not None:
        return
    rng = random.Random(5)
    today = datetime.now(UTC).date()
    distances = [rng.choice((0, 14, 32, 48, 48, 55, 75, 110)) for _ in range(DAYS)]
    level, odometer = 80.0, FINAL_ODOMETER - sum(distances)
    for index, distance in enumerate(distances):
        day = today - timedelta(days=DAYS - index)
        outside = _outside(day, rng)
        per_100_km = 16.5 + max(0, 18 - outside) * 0.32 + rng.uniform(-1, 1)
        energy = distance * per_100_km / 100
        if distance:
            db.add(
                DailyDriving(
                    vehicle_id=vehicle.id,
                    day=day,
                    distance_km=distance,
                    energy_kwh=round(energy, 2),
                    climate_kwh=round(energy * max(0.03, (12 - outside) / 120), 2),
                    temperature_c=round(outside, 1),
                )
            )
        used = energy / REAL_KWH * 100
        public = level - used < 50 and rng.random() < 0.25
        if distance:
            stops = (
                (time(13, 10), 0.5, rng.choice(OUTINGS)),
                (time(21, 30), 1, PUBLIC_STATION if public else HOME),
            )
            for at, share, place in stops:
                arrival = _reading(
                    vehicle,
                    datetime.combine(day, at) + timedelta(minutes=rng.randint(0, 50)),
                    round(level - used * share),
                    odometer + distance * share,
                    place,
                )
                db.add(arrival)
                db.flush()
                trips.record(db, arrival)
        odometer += distance
        level -= used
        if level < 50:
            _charge(db, vehicle, day, round(level), 80, odometer, public)
            level = 80.0
    db.commit()


def _outside(day: date, rng: random.Random) -> float:
    """Climat approximatif de Québec : froid en janvier, chaud en juillet."""
    season = math.cos((day.timetuple().tm_yday - 20) / 365 * 2 * math.pi)
    return 4.5 - 16 * season + rng.uniform(-6, 6)


def _reading(
    vehicle: Vehicle,
    at: datetime,
    level: int,
    odometer: float,
    place: tuple[float, float],
    **values,
) -> VehicleStatus:
    return VehicleStatus(
        vehicle_id=vehicle.id,
        timestamp=at,
        battery_level=level,
        odometer_km=odometer,
        doors_locked=True,
        climate_on=False,
        charge_limit_ac=80,
        charge_limit_dc=80,
        latitude=place[0],
        longitude=place[1],
        **{"is_charging": False, "is_plugged": False, **values},
    )


def _charge(
    db: Session,
    vehicle: Vehicle,
    day: date,
    start: int,
    end: int,
    odometer: float,
    public: bool,
) -> None:
    begin = datetime.combine(day, time(23, 0))
    levels = [*range(start, end, 9), end]
    for index, level in enumerate(levels):
        at = begin + timedelta(minutes=30 * index)
        db.add(
            _reading(
                vehicle,
                at,
                level,
                odometer,
                PUBLIC_STATION if public else HOME,
                is_charging=level < end,
                is_plugged=True,
            )
        )
