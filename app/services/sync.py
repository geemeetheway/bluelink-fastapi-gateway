# app/services/sync.py
"""Tâche de fond : lecture périodique de l'état et automatisations."""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.db.models.history import Event
from app.db.session import SessionLocal
from app.services import history, pace, retention, trips, vehicle_settings
from app.services import vehicles as vehicle_service
from app.services.automations import Automations
from app.services.operations import sent_by, utcnow
from app.services.telematics.base import TelematicsError, TelematicsProvider
from app.services.wording import clock_text

logger = logging.getLogger(__name__)

TICK_SECONDS = 60


@dataclass
class LoopState:
    """Pouls de la tâche de fond, affiché dans l'administration. Heures en UTC."""

    started_at: datetime = field(default_factory=utcnow)
    last_tick: datetime | None = None
    # Intervalle habituel. Chaque voiture peut être lue plus souvent : voir pace.py
    sync_minutes: int = 0
    # Par véhicule
    last_reads: dict[int, datetime] = field(default_factory=dict)
    next_reads: dict[int, datetime] = field(default_factory=dict)
    slowed_until: dict[int, datetime] = field(default_factory=dict)

    @property
    def next_sync(self) -> datetime | None:
        if not self.sync_minutes:
            return None
        first = self.started_at + timedelta(minutes=self.sync_minutes)
        return min(self.next_reads.values(), default=first)


loop_state = LoopState()


def sync_due(
    provider: TelematicsProvider,
    state: LoopState,
    session_factory=SessionLocal,
    now: datetime | None = None,
) -> None:
    """Lit les voitures dont c'est le tour, chacune à son rythme."""
    now = now or datetime.now(UTC)
    moment = now.astimezone(UTC).replace(tzinfo=None)

    def plan() -> dict[int, datetime]:
        with session_factory() as db:
            return {
                vehicle.id: state.last_reads.get(vehicle.id, state.started_at)
                + timedelta(minutes=find_pace(db, vehicle.id, state, now).minutes)
                for vehicle in vehicle_service.list_vehicles(db)
                if vehicle.external_id
            }

    if not (state.sync_minutes and provider.connection().connected):
        return
    state.next_reads = plan()
    due = {vehicle_id for vehicle_id, at in state.next_reads.items() if at <= moment}
    if not due:
        return
    # Noté avant : une lecture qui échoue attend son prochain tour.
    state.last_reads |= dict.fromkeys(due, moment)
    errors = sync_once(provider, session_factory, now, only=due)
    for vehicle_id, error in errors.items():
        _slow_down(vehicle_id, error, state, session_factory, now)
    state.next_reads = plan()


def find_pace(db: Session, vehicle_id: int, state: LoopState, now: datetime) -> pace.Pace:
    return pace.current(
        vehicle_settings.get_config(db, vehicle_id),
        vehicle_service.get_latest_status(db, vehicle_id),
        now,
        state.sync_minutes,
        state.slowed_until.get(vehicle_id),
    )


def _slow_down(
    vehicle_id: int,
    error: TelematicsError,
    state: LoopState,
    session_factory,
    now: datetime,
) -> None:
    """Après un échec, on n'insiste pas : retour au rythme habituel."""
    with session_factory() as db:
        was_fast = find_pace(db, vehicle_id, state, now).state == "fast"
        until = pace.slow_down_until(error, now)
        state.slowed_until[vehicle_id] = max(until, state.slowed_until.get(vehicle_id, until))
        if was_fast:
            clock = clock_text(until.astimezone(history.local_zone()).time())
            message = (
                f"Lecture refusée ou impossible : retour à une lecture toutes les "
                f"{state.sync_minutes} minutes jusqu'à {clock}."
            )
            db.add(Event(vehicle_id=vehicle_id, at=now, kind="error", message=message))
            db.commit()


def sync_once(
    provider: TelematicsProvider,
    session_factory=SessionLocal,
    now: datetime | None = None,
    only: set[int] | None = None,
) -> dict[int, TelematicsError]:
    """
    Lit le dernier état connu des serveurs de Hyundai, sans réveiller la voiture.
    Ne tente jamais de se connecter : sans session active, il n'y a rien à faire.
    Retourne les échecs, par véhicule.
    """
    errors: dict[int, TelematicsError] = {}
    if not provider.connection().connected:
        return errors
    now = now or datetime.now(UTC)
    with sent_by("auto"), session_factory() as db:
        try:
            vehicle_service.complete_vehicles(db, provider)
        except TelematicsError as exc:
            logger.warning("Modèle du véhicule : %s", exc)
        for vehicle in vehicle_service.list_vehicles(db):
            if not vehicle.external_id or (only is not None and vehicle.id not in only):
                continue
            try:
                latest = vehicle_service.refresh_status(db, vehicle, provider)
            except TelematicsError as exc:
                logger.warning("Lecture automatique, véhicule %s : %s", vehicle.id, exc)
                errors[vehicle.id] = exc
                continue
            Automations(db, vehicle, provider, now).after_reading(latest)
            config = vehicle_settings.get_config(db, vehicle.id)
            today = now.astimezone(history.local_zone()).date()
            trips.forget_old_positions(db, vehicle.id, config, today)
            place = history.last_place(latest, config)
            if config.weather_enabled and place:
                history.fill_temperatures(db, vehicle.id, *place, today)
    return errors


def run_timed_rules(
    provider: TelematicsProvider, session_factory=SessionLocal, now=None
) -> None:
    now = now or datetime.now(UTC)
    with sent_by("auto"), session_factory() as db:
        for vehicle in vehicle_service.list_vehicles(db):
            if vehicle.external_id:
                Automations(db, vehicle, provider, now).every_minute()


def clean_up(session_factory=SessionLocal) -> None:
    with session_factory() as db:
        retention.purge(db)


async def run_forever(provider: TelematicsProvider, sync_minutes: int) -> None:
    state = loop_state
    state.started_at = state.last_tick = utcnow()
    state.sync_minutes = sync_minutes
    cleaned_on: date | None = None
    while True:
        await asyncio.sleep(TICK_SECONDS)
        state.last_tick = utcnow()
        try:
            await run_in_threadpool(run_timed_rules, provider)
            await run_in_threadpool(sync_due, provider, state)
            if cleaned_on != history.local_today():
                await run_in_threadpool(clean_up)
                cleaned_on = history.local_today()
        except Exception:
            # Une panne passagère (base de données, par ex.) ne doit pas arrêter la boucle.
            logger.exception("Échec de la tâche de fond")
