# app/services/vehicles.py
from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.vehicle import VehicleCreate
from app.services import history, trips
from app.services.telematics.base import InvalidRequest, TelematicsProvider


class DuplicateVehicle(Exception):
    """Un véhicule existe déjà avec ce VIN ou cet identifiant."""


def create_vehicle(db: Session, data: VehicleCreate) -> Vehicle:
    vehicle = Vehicle(**data.model_dump())
    db.add(vehicle)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateVehicle from exc
    return vehicle


def list_vehicles(db: Session) -> list[Vehicle]:
    query = select(Vehicle).where(Vehicle.is_active.is_(True)).order_by(Vehicle.id)
    return list(db.scalars(query))


def get_vehicle(db: Session, vehicle_id: int) -> Vehicle | None:
    return db.get(Vehicle, vehicle_id)


def get_latest_status(db: Session, vehicle_id: int) -> VehicleStatus | None:
    return db.scalars(_statuses(vehicle_id).limit(1)).first()


def list_statuses(db: Session, vehicle_id: int, limit: int) -> list[VehicleStatus]:
    """Historique, du plus récent au plus ancien."""
    return list(db.scalars(_statuses(vehicle_id).limit(limit)))


def _statuses(vehicle_id: int):
    return (
        select(VehicleStatus)
        .where(VehicleStatus.vehicle_id == vehicle_id)
        .order_by(VehicleStatus.timestamp.desc())
    )


def import_vehicles(db: Session, provider: TelematicsProvider) -> list[Vehicle]:
    """Ajoute les véhicules du compte Hyundai, ou met à jour ceux déjà connus."""
    imported = []
    for remote in provider.list_vehicles():
        vehicle = db.scalars(
            select(Vehicle)
            .where(
                or_(
                    Vehicle.external_id == remote.external_id,
                    (Vehicle.vin == remote.vin) if remote.vin else False,
                )
            )
            .order_by(Vehicle.id)
        ).first()
        if vehicle is None:
            vehicle = Vehicle(nickname=remote.nickname)
            db.add(vehicle)
        vehicle.external_id = remote.external_id
        vehicle.vin = remote.vin or vehicle.vin
        vehicle.nickname = vehicle.nickname or remote.nickname
        vehicle.is_active = True
        imported.append(vehicle)
    db.commit()
    return imported


def external_id_of(vehicle: Vehicle) -> str:
    if not vehicle.external_id:
        raise InvalidRequest("Ce véhicule n'est pas lié à un compte Hyundai.")
    return vehicle.external_id


def refresh_status(
    db: Session,
    vehicle: Vehicle,
    provider: TelematicsProvider,
    *,
    wake_car: bool = False,
) -> VehicleStatus:
    """
    Lit l'état chez le fournisseur et l'enregistre. Si la voiture n'a rien
    transmis de neuf depuis la dernière lecture, le relevé existant est mis à jour.
    """
    snapshot = provider.fetch_status(external_id_of(vehicle), wake_car=wake_car)
    history.save_daily(db, vehicle.id, snapshot.daily)
    values = asdict(snapshot)
    del values["daily"]
    values["raw_payload"] = values.pop("raw")
    read_at = values.pop("timestamp") or datetime.now(UTC)
    timestamp = read_at.astimezone(UTC).replace(tzinfo=None)

    status = db.scalars(
        select(VehicleStatus).where(
            VehicleStatus.vehicle_id == vehicle.id,
            VehicleStatus.timestamp == timestamp,
        )
    ).first()
    is_new = status is None
    if is_new:
        status = VehicleStatus(vehicle_id=vehicle.id, timestamp=timestamp)
        db.add(status)
    elif status.position_erased:
        for name in ("latitude", "longitude", "raw_payload"):
            del values[name]
    for name, value in values.items():
        setattr(status, name, value)
    db.commit()
    if is_new:
        trips.record(db, status)
    return status
