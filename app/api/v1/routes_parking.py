# app/api/v1/routes_parking.py
"""Place de stationnement, et rappel avant la fin."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.db.models.parking import ParkingSpot
from app.schemas.parking import (
    AlertAction,
    AlertAnswer,
    ParkingCreate,
    ParkingExtend,
    ParkingNote,
    ParkingRead,
    ParkingReminder,
)
from app.services import parking, vehicles

router = APIRouter(prefix="/vehicles/{vehicle_id}/parking")
# Sans clé d'API : le jeton de l'alerte ouvre seulement ce rappel, une seule fois.
alert_router = APIRouter()


def _existing_spot(vehicle: ExistingVehicle, db: Db) -> ParkingSpot:
    spot = parking.get(db, vehicle.id)
    if spot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucune place notée.")
    return spot


ExistingSpot = Annotated[ParkingSpot, Depends(_existing_spot)]


def _with_reminder(spot: ExistingSpot) -> ParkingSpot:
    if spot.ends_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aucun rappel en cours.")
    return spot


@router.get("", response_model=ParkingRead | None, summary="Place notée, s'il y en a une")
def read_parking(vehicle: ExistingVehicle, db: Db):
    latest = vehicles.get_latest_status(db, vehicle.id)
    return parking.read(db, parking.get(db, vehicle.id), latest)


@router.put("", response_model=ParkingRead, summary="Noter la place. Remplace la précédente")
def park(payload: ParkingCreate, vehicle: ExistingVehicle, db: Db):
    # Le rappel ne part que pour une voiture liée : mieux vaut refuser que promettre.
    vehicles.external_id_of(vehicle)
    latest = vehicles.get_latest_status(db, vehicle.id)
    return parking.read(db, parking.park(db, vehicle.id, payload, latest), latest)


@router.delete(
    "", status_code=status.HTTP_204_NO_CONTENT, summary="Effacer la place et son rappel"
)
def forget_parking(spot: ExistingSpot, db: Db):
    parking.leave(db, spot)


@router.put("/note", response_model=ParkingRead, summary="Étage, numéro ou repère")
def write_note(payload: ParkingNote, spot: ExistingSpot, db: Db):
    spot.note = payload.note or None
    db.commit()
    return _read(db, spot)


@router.put("/reminder", response_model=ParkingRead, summary="Régler la fin et l'alerte")
def set_reminder(payload: ParkingReminder, spot: ExistingSpot, db: Db):
    parking.set_reminder(db, spot, payload)
    return _read(db, spot)


@router.post("/reminder/extend", response_model=ParkingRead, summary="Prolonger le rappel")
def extend_reminder(
    payload: ParkingExtend, spot: Annotated[ParkingSpot, Depends(_with_reminder)], db: Db
):
    parking.extend(db, spot, payload.minutes)
    return _read(db, spot)


@router.delete(
    "/reminder", response_model=ParkingRead, summary="Annuler le rappel. La place reste"
)
def cancel_reminder(spot: ExistingSpot, db: Db):
    parking.cancel(db, spot)
    return _read(db, spot)


def _read(db: Db, spot: ParkingSpot) -> ParkingRead:
    return parking.read(db, spot, vehicles.get_latest_status(db, spot.vehicle_id))


def _spot_of_alert(
    db: Db, token: Annotated[str | None, Header(alias="X-Parking-Token")] = None
) -> ParkingSpot:
    spot = parking.find_by_token(db, token)
    if spot is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Cette alerte a déjà servi, ou le rappel a changé."
        )
    return spot


@alert_router.post(
    "/parking/alert",
    response_model=AlertAnswer,
    summary="Boutons de l'alerte : prolonger ou annuler ce rappel",
)
def answer_alert(
    payload: AlertAction, spot: Annotated[ParkingSpot, Depends(_spot_of_alert)], db: Db
):
    return parking.answer(db, spot, payload.action)
