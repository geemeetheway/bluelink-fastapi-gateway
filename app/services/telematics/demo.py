# app/services/telematics/demo.py
"""Voiture simulée : permet d'essayer toute l'application sans compte Hyundai."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from app.services.telematics.base import (
    OPENINGS,
    CodeMethod,
    Command,
    CommandState,
    Connection,
    InvalidRequest,
    LoginRequired,
    RemoteVehicle,
    Snapshot,
    TelematicsProvider,
)

DEMO_CODE = "123456"
DEMO_ID = "demo-ioniq-5"


class DemoProvider(TelematicsProvider):
    name = "mock"

    def __init__(self) -> None:
        self._connected = False
        self._code_required = False
        self._pending: dict[str, tuple[Command, dict[str, Any]]] = {}
        self._car = Snapshot(
            timestamp=datetime.now(UTC),
            battery_level=72,
            battery_12v_level=91,
            odometer_km=24310.0,
            doors_locked=True,
            climate_on=False,
            openings=dict.fromkeys(OPENINGS, False),
            is_charging=False,
            is_plugged=True,
            total_range_km=318.0,
            charge_limit_ac=80,
            charge_limit_dc=80,
            latitude=46.8139,
            longitude=-71.2080,
            raw={"source": "demo"},
        )

    def connection(self) -> Connection:
        methods = tuple(CodeMethod) if self._code_required else ()
        return Connection(self._connected, self._code_required, methods)

    def login(self) -> Connection:
        if not self._connected:
            self._code_required = True
        return self.connection()

    def send_code(self, method: CodeMethod) -> None:
        if not self._code_required:
            raise LoginRequired("Lancer d'abord la connexion.")

    def verify_code(self, code: str) -> Connection:
        if not self._code_required:
            raise LoginRequired("Lancer d'abord la connexion.")
        if code != DEMO_CODE:
            raise InvalidRequest(f"Code refusé. En mode simulé, le code est {DEMO_CODE}.")
        self._connected, self._code_required = True, False
        return self.connection()

    def _require_connection(self) -> None:
        if not self._connected:
            raise LoginRequired("Non connecté.")

    def list_vehicles(self) -> list[RemoteVehicle]:
        self._require_connection()
        return [
            RemoteVehicle(DEMO_ID, "DEMO0000000000001", "Ioniq 5 (simulée)", "IONIQ 5", 2024)
        ]

    def fetch_status(self, external_id: str, *, wake_car: bool = False) -> Snapshot:
        self._require_connection()
        if wake_car:
            self._car = replace(self._car, timestamp=datetime.now(UTC))
        return self._car

    def send_command(self, external_id: str, command: Command, options: dict[str, Any]) -> str:
        self._require_connection()
        action_id = uuid.uuid4().hex
        self._pending[action_id] = (command, options)
        return action_id

    def command_state(self, external_id: str, action_id: str) -> CommandState:
        self._require_connection()
        if action_id not in self._pending:
            return CommandState.UNKNOWN
        command, options = self._pending.pop(action_id)
        changes: dict[str, Any] = {
            Command.LOCK: {"doors_locked": True},
            Command.UNLOCK: {"doors_locked": False},
            Command.CLIMATE_START: {"climate_on": True},
            Command.CLIMATE_STOP: {"climate_on": False},
            Command.CHARGE_START: {"is_charging": True, "remaining_charge_minutes": 95},
            Command.CHARGE_STOP: {"is_charging": False, "remaining_charge_minutes": None},
            Command.CHARGE_SCHEDULE: {
                "charge_schedule_on": options.get("enabled"),
                "charge_schedule_start": options.get("start"),
                "charge_schedule_end": options.get("end"),
            },
            Command.CHARGE_LIMITS: {
                "charge_limit_ac": options.get("ac"),
                "charge_limit_dc": options.get("dc"),
            },
        }[command]
        self._car = replace(self._car, timestamp=datetime.now(UTC), **changes)
        return CommandState.SUCCESS
