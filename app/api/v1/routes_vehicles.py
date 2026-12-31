# app/api/v1/routes_vehicles.py
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.models.vehicle import Vehicle
from app.db.session import get_db
from app.schemas.vehicle import VehicleCreate, VehicleRead, VehicleStatusRead
from app.services import vehicles as vehicle_service
from app.services.telematics import get_provider
from app.services.telematics.base import TelematicsProvider

router = APIRouter()

Db = Annotated[Session, Depends(get_db)]
Provider = Annotated[TelematicsProvider, Depends(get_provider)]


def _existing_vehicle(vehicle_id: int, db: Db) -> Vehicle:
    vehicle = vehicle_service.get_vehicle(db, vehicle_id)
    if vehicle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Véhicule introuvable.")
    return vehicle


ExistingVehicle = Annotated[Vehicle, Depends(_existing_vehicle)]


@router.post(
    "/vehicles",
    response_model=VehicleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter un véhicule à la main",
)
def create_vehicle(payload: VehicleCreate, db: Db):
    try:
        return vehicle_service.create_vehicle(db, payload)
    except vehicle_service.DuplicateVehicle as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Un véhicule existe déjà avec ce numéro de série ou cet identifiant.",
        ) from exc


@router.get("/vehicles", response_model=list[VehicleRead], summary="Lister les véhicules")
def list_vehicles(db: Db):
    return vehicle_service.list_vehicles(db)


@router.get("/vehicles/{vehicle_id}", response_model=VehicleRead, summary="Lire un véhicule")
def get_vehicle(vehicle: ExistingVehicle):
    return vehicle


@router.get(
    "/vehicles/{vehicle_id}/status/latest",
    response_model=VehicleStatusRead,
    summary="Dernier état enregistré, sans appeler Hyundai",
)
def get_latest_status(vehicle: ExistingVehicle, db: Db):
    latest = vehicle_service.get_latest_status(db, vehicle.id)
    if latest is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun état enregistré.")
    return latest


@router.get(
    "/vehicles/{vehicle_id}/statuses",
    response_model=list[VehicleStatusRead],
    summary="Historique des états, du plus récent au plus ancien",
)
def list_statuses(
    vehicle: ExistingVehicle, db: Db, limit: Annotated[int, Query(ge=1, le=1000)] = 100
):
    return vehicle_service.list_statuses(db, vehicle.id, limit)


@router.post(
    "/vehicles/{vehicle_id}/status/refresh",
    response_model=VehicleStatusRead,
    summary="Lire l'état chez Hyundai et l'enregistrer",
)
def refresh_status(
    vehicle: ExistingVehicle,
    db: Db,
    provider: Provider,
    wake_car: Annotated[
        bool,
        Query(
            description="Interroger la voiture elle-même. Plus lent, et sollicite la "
            "batterie 12 V : à utiliser avec modération."
        ),
    ] = False,
):
    return vehicle_service.refresh_status(db, vehicle, provider, wake_car=wake_car)
