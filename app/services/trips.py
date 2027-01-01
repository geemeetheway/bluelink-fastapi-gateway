# app/services/trips.py
"""
Journal des trajets, déduit de l'odomètre.

Hyundai ne donne pas le détail des trajets au Canada. Quand l'odomètre a
augmenté entre deux relevés, la voiture a roulé : on note où elle est arrivée.
L'heure de départ et le parcours restent inconnus.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models.history import Trip
from app.db.models.parking import ParkingSpot
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import TripRead, VehicleConfig
from app.services import history, parking


def record(db: Session, status: VehicleStatus) -> None:
    """
    À appeler une fois par nouveau relevé. Un relevé plus ancien que le dernier
    connu est ignoré : sa distance est déjà comptée.
    """
    if status.odometer_km is None:
        return
    previous = db.scalars(
        select(VehicleStatus)
        .where(
            VehicleStatus.vehicle_id == status.vehicle_id,
            VehicleStatus.id != status.id,
            VehicleStatus.odometer_km.is_not(None),
        )
        .order_by(VehicleStatus.timestamp.desc())
        .limit(1)
    ).first()
    if (
        previous is None
        or previous.timestamp >= status.timestamp
        or status.odometer_km <= previous.odometer_km
    ):
        return
    charged = previous.is_charging or (status.battery_level or 0) > (
        previous.battery_level or 0
    )
    db.add(
        Trip(
            vehicle_id=status.vehicle_id,
            left_after=previous.timestamp,
            arrived_at=status.timestamp,
            distance_km=round(status.odometer_km - previous.odometer_km, 1),
            # Une recharge entre les deux relevés fausserait l'énergie du trajet.
            from_level=None if charged else previous.battery_level,
            to_level=None if charged else status.battery_level,
            from_latitude=previous.latitude,
            from_longitude=previous.longitude,
            to_latitude=status.latitude,
            to_longitude=status.longitude,
        )
    )
    db.commit()


def complete_arrival(db: Session, status: VehicleStatus) -> None:
    """La position d'arrivée est parfois connue seulement à la lecture suivante."""
    if status.latitude is None:
        return
    db.execute(
        update(Trip)
        .where(Trip.vehicle_id == status.vehicle_id, Trip.arrived_at == status.timestamp)
        .values(to_latitude=status.latitude, to_longitude=status.longitude)
    )
    db.commit()


def list_trips(
    db: Session, vehicle_id: int, config: VehicleConfig, days: int
) -> list[TripRead]:
    """Du plus récent au plus ancien."""
    since = history.local_midnight(history.local_today() - timedelta(days=days))
    rows = db.scalars(
        select(Trip)
        .where(Trip.vehicle_id == vehicle_id, Trip.arrived_at >= since)
        .order_by(Trip.arrived_at.desc())
    )
    return [_read(row, config) for row in rows]


def _read(trip: Trip, config: VehicleConfig) -> TripRead:
    energy = None
    if trip.from_level is not None and trip.to_level is not None:
        energy = round((trip.from_level - trip.to_level) / 100 * config.battery_kwh, 1)
    return TripRead(
        id=trip.id,
        left_after=trip.left_after,
        arrived_at=trip.arrived_at,
        distance_km=trip.distance_km,
        from_level=trip.from_level,
        to_level=trip.to_level,
        energy_kwh=energy,
        origin=_point(trip.from_latitude, trip.from_longitude),
        arrival=_point(trip.to_latitude, trip.to_longitude),
        at_home=history.is_home(trip.to_latitude, trip.to_longitude, config),
    )


def _point(latitude: float | None, longitude: float | None) -> tuple[float, float] | None:
    return None if latitude is None or longitude is None else (latitude, longitude)


# ----------------------------------------------------------------------
# Effacement
# ----------------------------------------------------------------------
def forget_trip(db: Session, trip: Trip, config: VehicleConfig) -> None:
    """Efface le trajet, et la position d'arrivée partout où elle est conservée."""
    _erase_positions(
        db,
        config,
        VehicleStatus.vehicle_id == trip.vehicle_id,
        VehicleStatus.timestamp > trip.left_after,
        VehicleStatus.timestamp < _next_arrival(db, trip),
    )
    # Le trajet suivant part de cet endroit : son point de départ le révélerait.
    for following in db.scalars(
        select(Trip).where(
            Trip.vehicle_id == trip.vehicle_id,
            Trip.arrived_at == _next_arrival(db, trip),
        )
    ):
        following.from_latitude = following.from_longitude = None
    parking.forget(
        db,
        trip.vehicle_id,
        ParkingSpot.parked_at > trip.left_after,
        ParkingSpot.parked_at < _next_arrival(db, trip),
    )
    db.delete(trip)
    db.commit()


def forget_all(db: Session, vehicle_id: int, config: VehicleConfig) -> None:
    _erase_positions(db, config, VehicleStatus.vehicle_id == vehicle_id)
    parking.forget(db, vehicle_id)
    db.execute(delete(Trip).where(Trip.vehicle_id == vehicle_id))
    db.commit()


def forget_old_positions(
    db: Session, vehicle_id: int, config: VehicleConfig, today: date
) -> None:
    """Applique la durée de conservation : les distances restent, pas les lieux."""
    if config.position_days is None:
        return
    limit = history.local_midnight(today - timedelta(days=config.position_days))
    _erase_positions(
        db, config, VehicleStatus.vehicle_id == vehicle_id, VehicleStatus.timestamp < limit
    )
    for trip in db.scalars(
        select(Trip).where(Trip.vehicle_id == vehicle_id, Trip.left_after < limit)
    ):
        trip.from_latitude = trip.from_longitude = None
        if trip.arrived_at < limit:
            trip.to_latitude = trip.to_longitude = None
    parking.forget(db, vehicle_id, ParkingSpot.parked_at < limit)
    db.commit()


def _next_arrival(db: Session, trip: Trip) -> datetime:
    following = db.scalars(
        select(Trip.arrived_at)
        .where(Trip.vehicle_id == trip.vehicle_id, Trip.arrived_at > trip.arrived_at)
        .order_by(Trip.arrived_at)
        .limit(1)
    ).first()
    return following or datetime.max


def _erase_positions(db: Session, config: VehicleConfig, *conditions) -> None:
    rows = db.scalars(
        select(VehicleStatus).where(VehicleStatus.position_erased.is_(False), *conditions)
    )
    for row in rows:
        # On garde seulement ce qui sert à calculer le coût des recharges.
        row.at_home = history.is_home(row.latitude, row.longitude, config)
        row.latitude = row.longitude = None
        row.raw_payload = None
        row.position_erased = True


# ----------------------------------------------------------------------
# Exportation
# ----------------------------------------------------------------------
def to_csv(trips: list[TripRead]) -> str:
    """Format attendu par Excel en français : point-virgule et virgule décimale."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(
        (
            "Arrivée",
            "Dernier relevé avant le départ",
            "Distance (km)",
            "Niveau au départ (%)",
            "Niveau à l'arrivée (%)",
            "Énergie estimée (kWh)",
            "Latitude",
            "Longitude",
        )
    )
    for trip in trips:
        latitude, longitude = trip.arrival or (None, None)
        writer.writerow(
            [
                _local(trip.arrived_at),
                _local(trip.left_after),
                *(
                    "" if value is None else str(value).replace(".", ",")
                    for value in (
                        trip.distance_km,
                        trip.from_level,
                        trip.to_level,
                        trip.energy_kwh,
                        latitude,
                        longitude,
                    )
                ),
            ]
        )
    return "\ufeff" + out.getvalue()


def _local(moment: datetime) -> str:
    return moment.astimezone(history.local_zone()).strftime("%Y-%m-%d %H:%M")
