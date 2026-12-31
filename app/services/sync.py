# app/services/sync.py
"""Tâche de fond : lecture périodique de l'état et automatisations."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from starlette.concurrency import run_in_threadpool

from app.db.session import SessionLocal
from app.services import history, trips, vehicle_settings
from app.services import vehicles as vehicle_service
from app.services.automations import Automations
from app.services.telematics.base import TelematicsError, TelematicsProvider

logger = logging.getLogger(__name__)

TICK_SECONDS = 60


def sync_once(provider: TelematicsProvider, session_factory=SessionLocal, now=None) -> None:
    """
    Lit le dernier état connu des serveurs de Hyundai, sans réveiller la voiture.
    Ne tente jamais de se connecter : sans session active, il n'y a rien à faire.
    """
    if not provider.connection().connected:
        return
    now = now or datetime.now(UTC)
    with session_factory() as db:
        for vehicle in vehicle_service.list_vehicles(db):
            if not vehicle.external_id:
                continue
            try:
                latest = vehicle_service.refresh_status(db, vehicle, provider)
            except TelematicsError as exc:
                logger.warning("Lecture automatique, véhicule %s : %s", vehicle.id, exc)
                continue
            Automations(db, vehicle, provider, now).after_reading(latest)
            config = vehicle_settings.get_config(db, vehicle.id)
            today = now.astimezone(history.local_zone()).date()
            trips.forget_old_positions(db, vehicle.id, config, today)
            place = history.last_place(latest, config)
            if config.weather_enabled and place:
                history.fill_temperatures(db, vehicle.id, *place, today)


def run_timed_rules(
    provider: TelematicsProvider, session_factory=SessionLocal, now=None
) -> None:
    now = now or datetime.now(UTC)
    with session_factory() as db:
        for vehicle in vehicle_service.list_vehicles(db):
            if vehicle.external_id:
                Automations(db, vehicle, provider, now).every_minute()


async def run_forever(provider: TelematicsProvider, sync_minutes: int) -> None:
    last_sync = datetime.now(UTC)
    while True:
        await asyncio.sleep(TICK_SECONDS)
        try:
            await run_in_threadpool(run_timed_rules, provider)
            now = datetime.now(UTC)
            if sync_minutes and now - last_sync >= timedelta(minutes=sync_minutes):
                last_sync = now
                await run_in_threadpool(sync_once, provider)
        except Exception:
            # Une panne passagère (base de données, par ex.) ne doit pas arrêter la boucle.
            logger.exception("Échec de la tâche de fond")
