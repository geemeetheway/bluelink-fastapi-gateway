# app/services/operations.py
"""
Registre de tout ce qui est demandé à Hyundai : heure, durée, résultat.

`RecordingProvider` enveloppe le vrai fournisseur. Le reste de l'application
n'a donc rien à noter elle-même, et rien ne peut être oublié.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.history import Operation
from app.db.models.vehicle import Vehicle
from app.db.session import SessionLocal
from app.services.telematics.base import (
    CodeMethod,
    Command,
    CommandState,
    Connection,
    RemoteVehicle,
    Snapshot,
    TelematicsError,
    TelematicsProvider,
)

logger = logging.getLogger(__name__)

_source: ContextVar[str] = ContextVar("source", default="manual")


@contextmanager
def sent_by(source: str) -> Iterator[None]:
    """« auto » : l'application elle-même. « home » : Home Assistant."""
    token = _source.set(source)
    try:
        yield
    finally:
        _source.reset(token)


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def was_sent(db: Session, vehicle_id: int, command: Command, since: datetime) -> bool:
    """Une commande partie d'ici, à la main ou non, depuis ce moment."""
    query = select(Operation.id).where(
        Operation.vehicle_id == vehicle_id,
        Operation.name == command.value,
        Operation.result != "failed",
        Operation.at >= since.astimezone(UTC).replace(tzinfo=None),
    )
    return db.scalars(query.limit(1)).first() is not None


class RecordingProvider(TelematicsProvider):
    def __init__(
        self,
        inner: TelematicsProvider,
        session_factory: Callable[[], Session] = SessionLocal,
    ) -> None:
        self._inner = inner
        self._session_factory = session_factory
        self.name = inner.name

    # ------------------------------------------------------------------
    # Registre
    # ------------------------------------------------------------------
    @contextmanager
    def _recorded(
        self, kind: str, external_id: str | None = None, name: str | None = None
    ) -> Iterator[Operation]:
        operation = Operation(
            at=utcnow(), kind=kind, name=name, source=_source.get(), result="success"
        )
        started = time.monotonic()
        try:
            yield operation
        except Exception as exc:
            operation.result = "failed"
            # Les messages de nos erreurs ne contiennent ni mot de passe, ni NIP.
            known = isinstance(exc, TelematicsError)
            operation.error = (
                str(exc) if known else "Erreur interne. Voir le journal du serveur."
            )
            raise
        finally:
            operation.duration_ms = round((time.monotonic() - started) * 1000)
            self._save(operation, external_id)

    def _save(self, operation: Operation, external_id: str | None) -> None:
        try:
            with self._session_factory() as db:
                if external_id:
                    operation.vehicle_id = db.scalar(
                        select(Vehicle.id).where(Vehicle.external_id == external_id)
                    )
                db.add(operation)
                db.commit()
        except Exception:
            # Une panne du registre ne doit jamais bloquer une commande.
            logger.exception("Opération non inscrite au registre")

    def _finish(self, action_id: str, state: CommandState) -> None:
        try:
            with self._session_factory() as db:
                operation = db.scalars(
                    select(Operation).where(
                        Operation.action_id == action_id, Operation.result == "pending"
                    )
                ).first()
                if operation is None:
                    return
                operation.result = state.value
                elapsed = utcnow() - operation.at
                operation.duration_ms = round(elapsed.total_seconds() * 1000)
                if state is CommandState.FAILED:
                    operation.error = "La voiture a refusé ou n'a pas pu exécuter la commande."
                db.commit()
        except Exception:
            logger.exception("Résultat non inscrit au registre")

    # ------------------------------------------------------------------
    # Fournisseur
    # ------------------------------------------------------------------
    def connection(self) -> Connection:
        return self._inner.connection()

    def login(self) -> Connection:
        with self._recorded("login"):
            return self._inner.login()

    def send_code(self, method: CodeMethod) -> None:
        with self._recorded("login", name="code_sent"):
            self._inner.send_code(method)

    def verify_code(self, code: str) -> Connection:
        with self._recorded("login", name="code_verified"):
            return self._inner.verify_code(code)

    def list_vehicles(self) -> list[RemoteVehicle]:
        return self._inner.list_vehicles()

    def fetch_status(self, external_id: str, *, wake_car: bool = False) -> Snapshot:
        with self._recorded("wake" if wake_car else "read", external_id):
            return self._inner.fetch_status(external_id, wake_car=wake_car)

    def send_command(self, external_id: str, command: Command, options: dict[str, Any]) -> str:
        with self._recorded("command", external_id, command.value) as operation:
            action_id = self._inner.send_command(external_id, command, options)
            operation.action_id, operation.result = action_id, "pending"
            return action_id

    def command_state(self, external_id: str, action_id: str) -> CommandState:
        state = self._inner.command_state(external_id, action_id)
        if state is not CommandState.PENDING:
            self._finish(action_id, state)
        return state
