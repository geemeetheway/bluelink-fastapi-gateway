# app/services/sync.py
"""Lecture automatique et périodique de l'état des véhicules."""

import asyncio
import logging

from starlette.concurrency import run_in_threadpool

from app.db.session import SessionLocal
from app.services import vehicles as vehicle_service
from app.services.telematics.base import TelematicsError, TelematicsProvider

logger = logging.getLogger(__name__)


def sync_once(provider: TelematicsProvider, session_factory=SessionLocal) -> None:
    """
    Lit le dernier état connu des serveurs de Hyundai, sans réveiller la voiture.
    Ne tente jamais de se connecter : sans session active, il n'y a rien à faire.
    """
    if not provider.connection().connected:
        return
    with session_factory() as db:
        for vehicle in vehicle_service.list_vehicles(db):
            if not vehicle.external_id:
                continue
            try:
                vehicle_service.refresh_status(db, vehicle, provider)
            except TelematicsError as exc:
                logger.warning("Lecture automatique, véhicule %s : %s", vehicle.id, exc)


async def sync_forever(provider: TelematicsProvider, minutes: int) -> None:
    while True:
        await asyncio.sleep(minutes * 60)
        try:
            await run_in_threadpool(sync_once, provider)
        except Exception:
            # Une panne passagère (base de données, par ex.) ne doit pas arrêter la boucle.
            logger.exception("Échec de la lecture automatique")
