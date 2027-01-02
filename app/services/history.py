# app/services/history.py
"""Séances de recharge et consommation, calculées à partir des relevés."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from app.core.config import settings
from app.db.models.history import DailyDriving
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import (
    ChargeHistory,
    ChargeMonth,
    ChargeSession,
    ChargeShare,
    ConsumptionBand,
    ConsumptionDay,
    ConsumptionHistory,
    VehicleConfig,
)
from app.services import public_charges, weather
from app.services.telematics.base import DailyStats

# Part de l'énergie de la prise qui se rend à la batterie en recharge lente.
CHARGE_EFFICIENCY = 0.9
HOME_RADIUS_KM = 0.2
# Une petite remontée sans recharge vient du recalcul de la jauge.
MIN_UNPLUGGED_GAIN = 3
# Trop court pour une consommation représentative.
MIN_DISTANCE_KM = 5

TEMPERATURE_BANDS = (
    (-math.inf, -10, "Sous −10 °C"),
    (-10, 0, "−10 à 0 °C"),
    (0, 10, "0 à 10 °C"),
    (10, 20, "10 à 20 °C"),
    (20, math.inf, "20 °C et plus"),
)


def local_zone() -> ZoneInfo:
    return ZoneInfo(settings.TIMEZONE)


def local_today() -> date:
    return datetime.now(local_zone()).date()


def local_midnight(day: date) -> datetime:
    """Début de la journée locale, en UTC et sans fuseau, comme les relevés."""
    return datetime.combine(day, time(), local_zone()).astimezone(UTC).replace(tzinfo=None)


def last_place(
    latest: VehicleStatus | None, config: VehicleConfig
) -> tuple[float, float] | None:
    """Dernière position connue de la voiture. Si elle manque ou a été effacée, la maison."""
    if latest and latest.latitude is not None and latest.longitude is not None:
        return latest.latitude, latest.longitude
    if config.home_latitude is not None and config.home_longitude is not None:
        return config.home_latitude, config.home_longitude
    return None


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance à vol d'oiseau (formule de haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371 * math.asin(math.sqrt(a))


# ----------------------------------------------------------------------
# Recharge
# ----------------------------------------------------------------------
def find_sessions(readings: list[VehicleStatus], config: VehicleConfig) -> list[ChargeSession]:
    """
    Regroupe les relevés, du plus ancien au plus récent, en séances de recharge.

    Hyundai ne donne pas les kWh au Canada : on les estime par la hausse du
    niveau et la capacité de la batterie.
    """
    sessions: list[ChargeSession] = []
    current: list[VehicleStatus] = []

    def close() -> None:
        if len(current) > 1:
            session = _session(current, config)
            if session:
                sessions.append(session)
        current.clear()

    previous: VehicleStatus | None = None
    for reading in readings:
        if reading.battery_level is None:
            continue
        if previous is not None:
            gain = reading.battery_level - previous.battery_level
            if gain > 0 or (gain == 0 and previous.is_charging):
                if not current:
                    current.append(previous)
                current.append(reading)
            else:
                close()
        previous = reading
    close()
    return sessions


def _session(readings: list[VehicleStatus], config: VehicleConfig) -> ChargeSession | None:
    first, last = readings[0], readings[-1]
    gain = last.battery_level - first.battery_level
    plugged = any(r.is_charging or r.is_plugged for r in readings)
    if gain < (1 if plugged else MIN_UNPLUGGED_GAIN):
        return None
    energy = gain / 100 * config.battery_kwh / CHARGE_EFFICIENCY
    at_home = is_home_reading(last, config)
    return ChargeSession(
        started_at=first.timestamp,
        ended_at=last.timestamp,
        from_level=first.battery_level,
        to_level=last.battery_level,
        energy_kwh=round(energy, 1),
        at_home=at_home,
        cost=None if at_home is False else round(energy * config.price_cents / 100, 2),
    )


def is_home_reading(reading: VehicleStatus, config: VehicleConfig) -> bool | None:
    """Comme `is_home`, même si la position du relevé a été effacée."""
    if reading.position_erased:
        return reading.at_home
    return is_home(reading.latitude, reading.longitude, config)


def is_home(
    latitude: float | None, longitude: float | None, config: VehicleConfig
) -> bool | None:
    """Nul si la position ou la maison est inconnue."""
    here = (latitude, longitude)
    home = (config.home_latitude, config.home_longitude)
    if None in here or None in home:
        return None
    return distance_km(*here, *home) <= HOME_RADIUS_KM


def charge_sessions(
    db: Session, vehicle_id: int, config: VehicleConfig, first: date
) -> list[ChargeSession]:
    """Séances terminées depuis cette date locale, de la plus récente à la plus ancienne."""
    start = local_midnight(first)
    readings = db.scalars(
        select(VehicleStatus)
        .where(
            VehicleStatus.vehicle_id == vehicle_id,
            # Une recharge peut avoir commencé la veille.
            VehicleStatus.timestamp >= start - timedelta(days=2),
        )
        .options(defer(VehicleStatus.raw_payload))
        .order_by(VehicleStatus.timestamp)
    )
    sessions = public_charges.attach(
        find_sessions(list(readings), config),
        public_charges.list_since(db, vehicle_id, start - timedelta(days=2)),
    )
    sessions.sort(key=lambda session: session.ended_at, reverse=True)
    return [s for s in sessions if s.ended_at.replace(tzinfo=None) >= start]


def charge_history(
    db: Session, vehicle_id: int, config: VehicleConfig, days: int
) -> ChargeHistory:
    first = local_today() - timedelta(days=days)
    # Les mois sont complets, même si la période commence au milieu de l'un d'eux.
    sessions = charge_sessions(db, vehicle_id, config, first.replace(day=1))
    start = local_midnight(first)
    return ChargeHistory(
        sessions=[s for s in sessions if s.ended_at.replace(tzinfo=None) >= start],
        months=charge_months(sessions),
    )


def charge_months(sessions: list[ChargeSession]) -> list[ChargeMonth]:
    months: dict[str, list[ChargeSession]] = defaultdict(list)
    for session in sessions:
        months[session.ended_at.astimezone(local_zone()).strftime("%Y-%m")].append(session)
    return [_month(month, items) for month, items in months.items()]


def _month(month: str, items: list[ChargeSession]) -> ChargeMonth:
    unknown = [s for s in items if s.cost is None]
    return ChargeMonth(
        month=month,
        sessions=len(items),
        energy_kwh=_energy(items),
        cost=_cost(items),
        home=_share([s for s in items if s.at_home is not False]),
        public=_share([s for s in items if s.at_home is False]),
        unknown_sessions=len(unknown),
        unknown_energy_kwh=_energy(unknown),
    )


def _share(items: list[ChargeSession]) -> ChargeShare:
    measured = [s for s in items if s.cost is not None and s.energy_kwh > 0]
    price = _cost(measured) / _energy(measured) * 100 if measured else None
    return ChargeShare(
        sessions=len(items),
        energy_kwh=_energy(items),
        cost=_cost(items),
        cents_per_kwh=None if price is None else round(price, 1),
    )


def _energy(items: list[ChargeSession]) -> float:
    return round(sum(s.energy_kwh for s in items), 1)


def _cost(items: list[ChargeSession]) -> float:
    return round(sum(s.cost or 0 for s in items), 2)


# ----------------------------------------------------------------------
# Consommation
# ----------------------------------------------------------------------
def save_daily(db: Session, vehicle_id: int, stats: tuple[DailyStats, ...]) -> None:
    """Ajoute les journées fournies par Hyundai, ou met à jour celle en cours."""
    if not stats:
        return
    known = {
        row.day: row
        for row in db.scalars(
            select(DailyDriving).where(
                DailyDriving.vehicle_id == vehicle_id,
                DailyDriving.day.in_([s.day for s in stats]),
            )
        )
    }
    for stat in stats:
        row = known.get(stat.day)
        if row is None:
            row = DailyDriving(vehicle_id=vehicle_id, day=stat.day)
            known[stat.day] = row
            db.add(row)
        for name, value in asdict(stat).items():
            setattr(row, name, value)
    db.commit()


def fill_temperatures(
    db: Session, vehicle_id: int, latitude: float, longitude: float, today: date
) -> None:
    """
    Complète les journées terminées qui n'ont pas encore de température. Celles sans
    conduite aussi : le froid explique une partie de ce que la batterie perd à l'arrêt.
    """
    oldest = today - timedelta(days=weather.MAX_PAST_DAYS)
    rows = {
        row.day: row
        for row in db.scalars(
            select(DailyDriving).where(
                DailyDriving.vehicle_id == vehicle_id,
                DailyDriving.day < today,
                DailyDriving.day >= oldest,
            )
        )
    }
    first_reading = db.scalar(
        select(func.min(VehicleStatus.timestamp)).where(VehicleStatus.vehicle_id == vehicle_id)
    )
    first = min(rows, default=today)
    if first_reading is not None:
        local = first_reading.replace(tzinfo=UTC).astimezone(local_zone()).date()
        first = min(first, max(local, oldest))
    days = [first + timedelta(days=i) for i in range((today - first).days)]
    missing = [day for day in days if day not in rows or rows[day].temperature_c is None]
    if not missing:
        return
    means = weather.daily_means(latitude, longitude, (today - missing[0]).days)
    for day in missing:
        if day not in means:
            continue
        row = rows.get(day)
        if row is None:
            # Si Hyundai donne cette journée plus tard, elle sera complétée.
            row = DailyDriving(vehicle_id=vehicle_id, day=day, distance_km=0, energy_kwh=0)
            db.add(row)
        row.temperature_c = means[day]
    db.commit()


def consumption_history(db: Session, vehicle_id: int, days: int) -> ConsumptionHistory:
    rows = driving_days(db, vehicle_id, local_today() - timedelta(days=days))
    # Une journée très courte compte dans les totaux, mais fausserait le graphique.
    typical = [r for r in rows if r.distance_km >= MIN_DISTANCE_KM]
    bands = []
    for low, high, label in TEMPERATURE_BANDS:
        inside = [
            r for r in typical if r.temperature_c is not None and low <= r.temperature_c < high
        ]
        if inside:
            bands.append(
                ConsumptionBand(
                    label=label,
                    days=len(inside),
                    distance_km=round(sum(r.distance_km for r in inside), 1),
                    per_100_km=per_100_km(inside),
                )
            )
    return ConsumptionHistory(
        distance_km=round(sum(r.distance_km for r in rows), 1),
        energy_kwh=round(sum(r.energy_kwh for r in rows), 1),
        per_100_km=per_100_km(rows) if rows else None,
        days=[
            ConsumptionDay(
                day=r.day,
                distance_km=round(r.distance_km, 1),
                energy_kwh=round(r.energy_kwh, 1),
                per_100_km=per_100_km([r]),
                temperature_c=r.temperature_c,
            )
            for r in typical
        ],
        bands=bands,
    )


def driving_days(db: Session, vehicle_id: int, first: date) -> list[DailyDriving]:
    return list(
        db.scalars(
            select(DailyDriving)
            .where(
                DailyDriving.vehicle_id == vehicle_id,
                DailyDriving.day >= first,
                DailyDriving.distance_km > 0,
                DailyDriving.energy_kwh > 0,
            )
            .order_by(DailyDriving.day)
        )
    )


def per_100_km(rows: list[DailyDriving]) -> float:
    """Énergie totale sur distance totale : les longs trajets pèsent plus."""
    return round(sum(r.energy_kwh for r in rows) / sum(r.distance_km for r in rows) * 100, 1)
