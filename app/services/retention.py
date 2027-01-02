# app/services/retention.py
"""Durées de conservation des données, appliquées une fois par jour."""

from __future__ import annotations

from datetime import UTC, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models.history import (
    AppSettings,
    DailyDriving,
    Event,
    Operation,
    Prediction,
    Trip,
)
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.admin import Retention
from app.services import vehicles
from app.services.operations import utcnow


def get_retention(db: Session) -> Retention:
    row = db.get(AppSettings, 1)
    return Retention.model_validate(row.config if row else {})


def save_retention(db: Session, retention: Retention) -> Retention:
    row = db.get(AppSettings, 1)
    if row is None:
        row = AppSettings(id=1)
        db.add(row)
    row.config = retention.model_dump()
    db.commit()
    return retention


def purge(db: Session) -> None:
    """Applique les durées de conservation. Le dernier relevé de chaque auto reste."""
    kept = get_retention(db)
    now = utcnow()
    if kept.operations_days:
        limit = now - timedelta(days=kept.operations_days)
        db.execute(delete(Operation).where(Operation.at < limit))
    if kept.events_days:
        limit = (now - timedelta(days=kept.events_days)).replace(tzinfo=UTC)
        db.execute(delete(Event).where(Event.at < limit))
    if kept.readings_days:
        limit = now - timedelta(days=kept.readings_days)
        for vehicle in db.scalars(select(Vehicle)):
            latest = vehicles.get_latest_status(db, vehicle.id)
            if latest is None:
                continue
            db.execute(
                delete(VehicleStatus).where(
                    VehicleStatus.vehicle_id == vehicle.id,
                    VehicleStatus.timestamp < limit,
                    VehicleStatus.id != latest.id,
                )
            )
            db.execute(
                delete(Trip).where(Trip.vehicle_id == vehicle.id, Trip.arrived_at < limit)
            )
            for daily in (DailyDriving, Prediction):
                db.execute(
                    delete(daily).where(
                        daily.vehicle_id == vehicle.id, daily.day < limit.date()
                    )
                )
    db.commit()
