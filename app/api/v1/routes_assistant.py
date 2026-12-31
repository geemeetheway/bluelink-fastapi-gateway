"""Commandes en langage courant, pour le micro de la page et les raccourcis du téléphone."""

from fastapi import APIRouter, HTTPException, status

from app.api.v1.routes_vehicles import Db, Provider
from app.schemas.assistant import SayRequest, Spoken
from app.services import assistant
from app.services import vehicles as vehicle_service

router = APIRouter()


@router.post(
    "/assistant/say",
    response_model=Spoken,
    summary="Comprendre une phrase, agir, et répondre une fois la voiture prête",
)
def say(payload: SayRequest, db: Db, provider: Provider):
    linked = [v for v in vehicle_service.list_vehicles(db) if v.external_id]
    if payload.vehicle_id is not None:
        linked = [v for v in linked if v.id == payload.vehicle_id]
    if not linked:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun véhicule lié à Hyundai.")
    return assistant.answer(db, linked[0], provider, payload.text)
