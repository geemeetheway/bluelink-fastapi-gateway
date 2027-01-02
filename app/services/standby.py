# app/services/standby.py
"""
Ce que la grosse batterie perd quand la voiture ne bouge pas.

Un stationnement est une suite de relevés au même odomètre. Ce qui a une autre cause n'y
compte pas : voiture branchée, en recharge, ou climatisée à distance. Hyundai ne dit pas
ce qui consomme : on constate une perte, on ne l'explique pas.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving, Operation
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import StandbyBand, StandbyHistory, StandbyPeriod
from app.services import history
from app.services.telematics.base import Command

POOL_DAYS = 365
# Une climatisation dure au plus 30 minutes, et le niveau suit un peu plus tard.
CLIMATE = timedelta(minutes=45)
# En % par jour, tant que les habitudes de la voiture ne sont pas connues. Prudent.
ASSUMED = 1.0
MIN_PARKED_DAYS = 3
SIMILAR_C = 8
# Chaque niveau est arrondi : une baisse mesurée peut dépasser la vraie de 1 %.
ROUNDING = 1
# Une batterie qui refroidit affiche un peu moins, une seule fois, sans rien perdre.
COLD_DROP = 2
# Ce qui reste, une fois la marge et la perte normale enlevées. Avec l'arrondi, une
# baisse de moins de 3 % n'est donc jamais inhabituelle.
MIN_EXCESS = 2
# Une plus courte ne dit rien : elle n'est pas montrée dans la liste.
LISTED_HOURS = 8
LISTED = 6


@dataclass(frozen=True)
class Reading:
    at: datetime
    level: int
    odometer_km: float
    resting: bool
    climate_on: bool


@dataclass
class Stay:
    """Heures en UTC. Seul ce qui s'est passé au repos compte dans la perte."""

    odometer_km: float
    started_at: datetime
    ended_at: datetime
    first_level: int
    last_level: int
    loss: int = 0
    rest: timedelta = timedelta()
    # Chaque reprise après une interruption ajoute un arrondi.
    spells: int = 0
    climate: bool = False
    temperature_c: float | None = None

    @property
    def days(self) -> float:
        return self.rest / timedelta(days=1)


# ----------------------------------------------------------------------
# Stationnements
# ----------------------------------------------------------------------
def find_stays(readings: list[Reading], climate: list[datetime]) -> list[Stay]:
    """`climate` : départs de climatisation demandés par l'application."""
    stays: list[Stay] = []
    for parked in _same_place(readings):
        first, last = parked[0], parked[-1]
        stay = Stay(first.odometer_km, first.at, last.at, first.level, last.level)
        was_resting = False
        for before, after in pairwise(parked):
            heated = (
                before.climate_on
                or after.climate_on
                or any(before.at - CLIMATE < at < after.at for at in climate)
            )
            charged = after.level - before.level >= history.MIN_UNPLUGGED_GAIN
            stay.climate |= heated
            resting = before.resting and after.resting and not (heated or charged)
            if resting:
                stay.loss += before.level - after.level
                stay.rest += after.at - before.at
                stay.spells += not was_resting
            was_resting = resting
        if stay.rest:
            stays.append(stay)
    return stays


def _same_place(readings: list[Reading]) -> Iterator[list[Reading]]:
    parked: list[Reading] = []
    for reading in readings:
        if parked and reading.odometer_km != parked[0].odometer_km:
            yield parked
            parked = []
        parked.append(reading)
    if parked:
        yield parked


def normal_rate(
    stays: list[Stay], temperature_c: float | None, but: Stay | None = None
) -> float | None:
    """
    Perte habituelle, en % par jour, par une température semblable si possible. Nulle
    tant que la voiture n'a pas passé assez de temps au repos.
    """
    # Une anomalie passée ne doit pas devenir la norme.
    usual = [stay for stay in stays if stay is not but and not is_unusual(stay, ASSUMED)]
    similar = [
        stay
        for stay in usual
        if None not in (temperature_c, stay.temperature_c)
        and abs(stay.temperature_c - temperature_c) <= SIMILAR_C
    ]
    for group in (similar, usual):
        days = sum(stay.days for stay in group)
        if days >= MIN_PARKED_DAYS:
            return max(0.0, sum(stay.loss for stay in group) / days)
    return None


def is_unusual(stay: Stay, normal: float) -> bool:
    cold = COLD_DROP if stay.temperature_c is None or stay.temperature_c < 0 else 0
    margin = ROUNDING * stay.spells + cold
    return stay.loss - margin - normal * stay.days >= MIN_EXCESS


# ----------------------------------------------------------------------
# Lecture
# ----------------------------------------------------------------------
def load(db: Session, vehicle_id: int, now: datetime) -> list[Stay]:
    """Stationnements de l'année, du plus ancien au plus récent."""
    since = now.astimezone(UTC).replace(tzinfo=None) - timedelta(days=POOL_DAYS)
    readings = [
        Reading(
            at=row.timestamp,
            level=row.battery_level,
            odometer_km=row.odometer_km,
            resting=not (row.is_plugged or row.is_charging),
            climate_on=bool(row.climate_on),
        )
        for row in db.execute(
            select(
                VehicleStatus.timestamp,
                VehicleStatus.battery_level,
                VehicleStatus.odometer_km,
                VehicleStatus.is_plugged,
                VehicleStatus.is_charging,
                VehicleStatus.climate_on,
            )
            .where(
                VehicleStatus.vehicle_id == vehicle_id,
                VehicleStatus.timestamp >= since,
                VehicleStatus.battery_level.is_not(None),
                VehicleStatus.odometer_km.is_not(None),
            )
            .order_by(VehicleStatus.timestamp)
        )
    ]
    climate = db.scalars(
        select(Operation.at).where(
            Operation.vehicle_id == vehicle_id,
            Operation.name == Command.CLIMATE_START.value,
            Operation.result != "failed",
            Operation.at >= since - CLIMATE,
        )
    )
    stays = find_stays(readings, list(climate))
    temperatures = {
        day: temperature
        for day, temperature in db.execute(
            select(DailyDriving.day, DailyDriving.temperature_c).where(
                DailyDriving.vehicle_id == vehicle_id,
                DailyDriving.temperature_c.is_not(None),
            )
        )
    }
    for stay in stays:
        stay.temperature_c = _temperature(stay, temperatures)
    return stays


def count_wakes(db: Session, vehicle_id: int, stay: Stay) -> int:
    """Réveils demandés par l'application, réussis ou non."""
    return db.scalar(
        select(func.count())
        .select_from(Operation)
        .where(
            Operation.vehicle_id == vehicle_id,
            Operation.kind == "wake",
            Operation.at.between(stay.started_at, stay.ended_at),
        )
    )


def _temperature(stay: Stay, temperatures: dict[date, float]) -> float | None:
    first, last = _local_day(stay.started_at), _local_day(stay.ended_at)
    days = (first + timedelta(days=i) for i in range((last - first).days + 1))
    known = [temperatures[day] for day in days if day in temperatures]
    return round(statistics.fmean(known), 1) if known else None


def _local_day(at: datetime) -> date:
    return at.replace(tzinfo=UTC).astimezone(history.local_zone()).date()


# ----------------------------------------------------------------------
# Page
# ----------------------------------------------------------------------
def standby_history(
    db: Session, vehicle_id: int, battery_kwh: float, now: datetime
) -> StandbyHistory:
    stays = load(db, vehicle_id, now)
    rate = normal_rate(stays, None)
    bands = []
    for low, high, label in history.TEMPERATURE_BANDS:
        inside = [s for s in stays if s.temperature_c is not None]
        inside = [s for s in inside if low <= s.temperature_c < high]
        usual = normal_rate(inside, None)
        if usual is not None:
            bands.append(StandbyBand(label=label, percent_per_day=round(usual, 1)))
    listed = [stay for stay in stays if stay.rest >= timedelta(hours=LISTED_HOURS)]
    return StandbyHistory(
        percent_per_day=None if rate is None else round(rate, 1),
        kwh_per_day=None if rate is None else round(rate / 100 * battery_kwh, 1),
        parked_days=round(sum(stay.days for stay in stays), 1),
        needed_days=MIN_PARKED_DAYS,
        bands=bands,
        periods=[
            _period(db, vehicle_id, stay, stays, battery_kwh)
            for stay in listed[: -LISTED - 1 : -1]
        ],
    )


def _period(
    db: Session, vehicle_id: int, stay: Stay, stays: list[Stay], battery_kwh: float
) -> StandbyPeriod:
    normal = normal_rate(stays, stay.temperature_c, but=stay)
    loss = max(0, stay.loss)
    return StandbyPeriod(
        started_at=stay.started_at,
        ended_at=stay.ended_at,
        rest_hours=round(stay.rest / timedelta(hours=1), 1),
        from_level=stay.first_level,
        to_level=stay.last_level,
        loss_percent=loss,
        loss_kwh=round(loss / 100 * battery_kwh, 1),
        # Sur une seule nuit, l'arrondi du niveau déciderait du résultat.
        percent_per_day=round(loss / stay.days, 1) if stay.days >= 1 else None,
        temperature_c=stay.temperature_c,
        wakes=count_wakes(db, vehicle_id, stay),
        climate=stay.climate,
        unusual=is_unusual(stay, ASSUMED if normal is None else normal),
    )
