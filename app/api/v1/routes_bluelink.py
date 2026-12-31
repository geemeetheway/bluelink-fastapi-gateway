# app/api/v1/routes_bluelink.py
"""Connexion au compte Hyundai et commandes envoyées à la voiture."""

import logging

from fastapi import APIRouter, status

from app.api.v1.routes_vehicles import Db, ExistingVehicle, Provider
from app.schemas.bluelink import (
    ChargeLimitsRequest,
    ClimateStartRequest,
    CommandRead,
    ConnectionRead,
    SendCodeRequest,
    VerifyCodeRequest,
)
from app.schemas.vehicle import VehicleRead
from app.services import demo_history
from app.services import vehicles as vehicle_service
from app.services.telematics.base import Command, CommandState, Connection

router = APIRouter()
logger = logging.getLogger(__name__)


# ----------------------------------------------------------------------
# Connexion
# ----------------------------------------------------------------------
def _read(provider: Provider, connection: Connection) -> ConnectionRead:
    return ConnectionRead(
        mode=provider.name,
        connected=connection.connected,
        code_required=connection.code_required,
        code_methods=list(connection.code_methods),
    )


@router.get("/bluelink", response_model=ConnectionRead, summary="État de la connexion")
def get_connection(provider: Provider):
    return _read(provider, provider.connection())


@router.post(
    "/bluelink/login",
    response_model=ConnectionRead,
    summary="Se connecter avec les identifiants du fichier .env",
)
def login(provider: Provider):
    return _read(provider, provider.login())


@router.post(
    "/bluelink/code/send",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Demander l'envoi du code de vérification",
)
def send_code(payload: SendCodeRequest, provider: Provider):
    provider.send_code(payload.method)


@router.post(
    "/bluelink/code/verify",
    response_model=ConnectionRead,
    summary="Terminer la connexion avec le code reçu",
)
def verify_code(payload: VerifyCodeRequest, provider: Provider):
    return _read(provider, provider.verify_code(payload.code))


@router.post(
    "/bluelink/vehicles/import",
    response_model=list[VehicleRead],
    summary="Importer les véhicules du compte Hyundai",
)
def import_vehicles(db: Db, provider: Provider):
    imported = vehicle_service.import_vehicles(db, provider)
    if provider.name == "mock":
        for vehicle in imported:
            demo_history.seed(db, vehicle)
    return imported


# ----------------------------------------------------------------------
# Commandes : acceptées tout de suite (202), exécutées ensuite par la voiture
# ----------------------------------------------------------------------
def _send(vehicle, provider, command: Command, options: dict | None = None) -> CommandRead:
    external_id = vehicle_service.external_id_of(vehicle)
    action_id = provider.send_command(external_id, command, options or {})
    logger.info("Commande %s envoyée au véhicule %s", command.value, vehicle.id)
    return CommandRead(action_id=action_id, command=command, state=CommandState.PENDING)


def _command_route(path: str, summary: str):
    return router.post(
        f"/vehicles/{{vehicle_id}}/commands/{path}",
        response_model=CommandRead,
        status_code=status.HTTP_202_ACCEPTED,
        summary=summary,
    )


@_command_route("lock", "Verrouiller les portes")
def lock(vehicle: ExistingVehicle, provider: Provider):
    return _send(vehicle, provider, Command.LOCK)


@_command_route("unlock", "Déverrouiller les portes")
def unlock(vehicle: ExistingVehicle, provider: Provider):
    return _send(vehicle, provider, Command.UNLOCK)


@_command_route("climate/start", "Démarrer la climatisation")
def climate_start(payload: ClimateStartRequest, vehicle: ExistingVehicle, provider: Provider):
    return _send(vehicle, provider, Command.CLIMATE_START, payload.model_dump())


@_command_route("climate/stop", "Arrêter la climatisation")
def climate_stop(vehicle: ExistingVehicle, provider: Provider):
    return _send(vehicle, provider, Command.CLIMATE_STOP)


@_command_route("charge/start", "Démarrer la recharge")
def charge_start(vehicle: ExistingVehicle, provider: Provider):
    return _send(vehicle, provider, Command.CHARGE_START)


@_command_route("charge/stop", "Arrêter la recharge")
def charge_stop(vehicle: ExistingVehicle, provider: Provider):
    return _send(vehicle, provider, Command.CHARGE_STOP)


@_command_route("charge/limits", "Régler les limites de recharge")
def charge_limits(payload: ChargeLimitsRequest, vehicle: ExistingVehicle, provider: Provider):
    return _send(vehicle, provider, Command.CHARGE_LIMITS, payload.model_dump())


@router.get(
    "/vehicles/{vehicle_id}/commands/{action_id}",
    response_model=CommandRead,
    summary="Suivre une commande",
)
def command_state(action_id: str, vehicle: ExistingVehicle, provider: Provider):
    state = provider.command_state(vehicle_service.external_id_of(vehicle), action_id)
    return CommandRead(action_id=action_id, state=state)
