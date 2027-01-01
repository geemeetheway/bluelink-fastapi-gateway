# app/services/sync.py
"""Tâche de fond : lecture périodique de l'état et automatisations."""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from starlette.concurrency import run_in_threadpool

from app.db.session import SessionLocal
from app.services import history, retention, trips, vehicle_settings
from app.services import vehicles as vehicle_service
from app.services.automations import Automations
from app.services.operations import automatic, utcnow
from app.services.telematics.base import TelematicsError, TelematicsProvider

logger = logging.getLogger(__name__)

TICK_SECONDS = 60


@dataclass
class LoopState:
    """Pouls de la tâche de fond, affiché dans l'administration. Heures en UTC."""

    started_at: datetime = field(default_factory=utcnow)
    last_tick: datetime | None = None
    last_sync: datetime | None = None
    sync_minutes: int = 0

    @property
    def next_sync(self) -> datetime | None:
        if not self.sync_minutes or self.last_sync is None:
            return None
        return self.last_sync + timedelta(minutes=self.sync_minutes)


loop_state = LoopState()


def sync_once(provider: TelematicsProvider, session_factory=SessionLocal, now=None) -> None:
    """
    Lit le dernier état connu des serveurs de Hyundai, sans réveiller la voiture.
    Ne tente jamais de se connecter : sans session active, il n'y a rien à faire.
    """
    if not provider.connection().connected:
        return
    now = now or datetime.now(UTC)
    with automatic(), session_factory() as db:
        try:
            vehicle_service.complete_vehicles(db, provider)
        except TelematicsError as exc:
            logger.warning("Modèle du véhicule : %s", exc)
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
    with automatic(), session_factory() as db:
        for vehicle in vehicle_service.list_vehicles(db):
            if vehicle.external_id:
                Automations(db, vehicle, provider, now).every_minute()


def clean_up(session_factory=SessionLocal) -> None:
    with session_factory() as db:
        retention.purge(db)


async def run_forever(provider: TelematicsProvider, sync_minutes: int) -> None:
    state = loop_state
    state.started_at = state.last_tick = state.last_sync = utcnow()
    state.sync_minutes = sync_minutes
    cleaned_on: date | None = None
    while True:
        await asyncio.sleep(TICK_SECONDS)
        state.last_tick = utcnow()
        try:
            await run_in_threadpool(run_timed_rules, provider)
            if state.next_sync and utcnow() >= state.next_sync:
                state.last_sync = utcnow()
                await run_in_threadpool(sync_once, provider)
            if cleaned_on != history.local_today():
                await run_in_threadpool(clean_up)
                cleaned_on = history.local_today()
        except Exception:
            # Une panne passagère (base de données, par ex.) ne doit pas arrêter la boucle.
            logger.exception("Échec de la tâche de fond")
