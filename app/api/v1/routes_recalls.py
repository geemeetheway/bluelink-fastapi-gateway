# app/api/v1/routes_recalls.py
"""Rappels de sécurité : le modèle selon Transports Canada, la voiture selon Hyundai."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.orm import Session

from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.db.models.history import Event
from app.db.models.vehicle import Vehicle
from app.schemas.recall import RecallAnswer, RecallOverview
from app.services import history, recalls, vehicle_settings

router = APIRouter(prefix="/vehicles/{vehicle_id}/recalls")


def _target(db: Session, vehicle: Vehicle) -> recalls.Target | None:
    return recalls.target_of(vehicle, vehicle_settings.get_config(db, vehicle.id).recalls)


@router.get("", response_model=RecallOverview, summary="Rappels qui visent ce modèle")
def read_recalls(vehicle: ExistingVehicle, db: Db):
    return recalls.overview(db, vehicle.id, _target(db, vehicle), datetime.now(UTC))


@router.post(
    "/check",
    response_model=RecallOverview,
    summary="Interroger Transports Canada maintenant (marque et année seulement)",
)
def check_now(vehicle: ExistingVehicle, db: Db):
    target, now = _target(db, vehicle), datetime.now(UTC)
    if target is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Le modèle ou l'année de la voiture est inconnu."
        )
    if recalls.may_check_now(db, vehicle.id, target, now):
        recalls.check(db, vehicle.id, target, now)
        # L'utilisateur regarde l'écran : une ligne au journal suffit.
        if message := recalls.announce(db, vehicle.id, target, now):
            db.add(Event(vehicle_id=vehicle.id, at=now, kind="alert", message=message))
            db.commit()
    return recalls.overview(db, vehicle.id, target, now)


@router.post(
    "/vin-check",
    response_model=RecallOverview,
    summary="Noter que le numéro de série a été vérifié chez Hyundai",
)
def confirm_vin_check(vehicle: ExistingVehicle, db: Db):
    target, now = _target(db, vehicle), datetime.now(UTC)
    if not recalls.confirm_vin_check(db, vehicle.id, target, now):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Note d'abord la réponse de Hyundai pour chaque rappel."
        )
    return recalls.overview(db, vehicle.id, target, now)


@router.put(
    "/{number}",
    response_model=RecallOverview,
    summary="Noter si cette voiture est touchée par un rappel",
)
def save_answer(number: str, payload: RecallAnswer, vehicle: ExistingVehicle, db: Db):
    target, now = _target(db, vehicle), datetime.now(UTC)
    if payload.repaired_on and payload.repaired_on > history.local_today():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "La date de réparation est dans le futur."
        )
    if not recalls.save_answer(db, vehicle.id, target, number, payload, now):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rappel inconnu.")
    return recalls.overview(db, vehicle.id, target, now)
