# app/services/demo_history.py
"""Cinq mois d'historique inventé pour la voiture simulée."""

from __future__ import annotations

import math
import random
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving, Operation
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.services import trips

DAYS = 150
OPERATION_DAYS = 30
# La dernière recharge part à 23 h UTC et finit dans la nuit : un relevé daté du futur
# passerait pour le plus récent.
NIGHT = timedelta(hours=6)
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
    rng, habits = random.Random(5), random.Random(11)
    today = (datetime.now(UTC) - NIGHT).date()
    distances = [rng.choice((0, 14, 32, 48, 48, 55, 75, 110)) for _ in range(DAYS)]
    level, odometer = 80.0, FINAL_ODOMETER - sum(distances)
    for index, distance in enumerate(distances):
        day = today - timedelta(days=DAYS - index)
        outside = _outside(day, rng)
        per_100_km = 16.5 + max(0, 18 - outside) * 0.32 + rng.uniform(-1, 1)
        energy = distance * per_100_km / 100
        if distance:
            heating = energy * max(0.03, (12 - outside) / 120) * habits.uniform(0.7, 1.4)
            accessories = 0.3 + distance * 0.004
            care = max(0, -5 - outside) * 0.04
            drivetrain = energy - heating - accessories - care
            db.add(
                DailyDriving(
                    vehicle_id=vehicle.id,
                    day=day,
                    distance_km=distance,
                    energy_kwh=round(energy, 2),
                    drivetrain_kwh=round(drivetrain, 2),
                    climate_kwh=round(heating, 2),
                    accessories_kwh=round(accessories, 2),
                    battery_care_kwh=round(care, 2),
                    regen_kwh=round(drivetrain * 0.25, 2),
                    temperature_c=round(outside, 1),
                )
            )
        # Le matin, au même endroit que la veille, avec parfois 1 % de moins
        morning = _reading(
            vehicle,
            datetime.combine(day, time(11, 20)),
            round(level) - (habits.random() < 0.3),
            odometer,
            HOME,
        )
        db.add(morning)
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
    _operations(db, vehicle, rng)
    db.commit()


def _operations(db: Session, vehicle: Vehicle, rng: random.Random) -> None:
    """Un mois de lectures et de commandes, avec quelques échecs."""
    now = datetime.now(UTC).replace(tzinfo=None)
    rows = []

    def add(at: datetime, kind: str, duration: int, chance: float, **values) -> None:
        failed = rng.random() < chance
        rows.append(
            {
                "vehicle_id": vehicle.id,
                "at": at,
                "kind": kind,
                "name": None,
                "source": "auto",
                "result": "failed" if failed else "success",
                "duration_ms": duration,
                "error": "La voiture ne répond pas." if failed else None,
                **values,
            }
        )

    for half_hour in range(48 * OPERATION_DAYS, 0, -1):
        at = now - timedelta(minutes=30 * half_hour)
        add(at, "read", rng.randint(600, 2400), 0.01)
        if rng.random() < 0.05:
            wake = rng.randint(14_000, 45_000)
            add(at + timedelta(minutes=3), "wake", wake, 0.08, source="manual")
        if rng.random() < 0.06:
            name = rng.choice(("lock", "lock", "unlock", "climate_start", "charge_start"))
            at += timedelta(minutes=7)
            duration = rng.randint(9_000, 38_000)
            add(at, "command", duration, 0.05, name=name, source="manual")
    db.execute(insert(Operation), rows)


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
        # Baisse un peu quand l'auto a dormi au froid
        battery_12v_level=80 + at.toordinal() * 7 % 13,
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
