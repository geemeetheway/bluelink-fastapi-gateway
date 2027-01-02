# app/api/v1/routes_planner.py
"""
Planificateur de voyage. Les endroits voyagent dans le corps des demandes, jamais dans
l'adresse : ils n'apparaissent donc pas dans les journaux du serveur.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.core.config import settings
from app.schemas.planner import (
    MapRead,
    Place,
    PlaceSearch,
    PlannerRead,
    StationsRead,
    TripPlan,
    TripRequest,
)
from app.services import charging_stations, places, routing, trip_planner

router = APIRouter(prefix="/planner")
trip_router = APIRouter()


def _state() -> PlannerRead:
    found = routing.store.state()
    listing = charging_stations.store.known()
    return PlannerRead(
        map=MapRead(
            name=found.name,
            built_at=found.built_at,
            stage=found.stage,
            percent=found.percent,
            error=found.error,
        ),
        stations=StationsRead(
            configured=charging_stations.store.configured,
            fetched_at=listing.fetched_at if listing else None,
            count=len(listing.stations) if listing else 0,
        ),
        search=bool(settings.GEOCODER_URL),
    )


@router.get("", response_model=PlannerRead, summary="Carte et liste des bornes : où en est-on")
def read_planner():
    return _state()


@router.post(
    "/map",
    response_model=PlannerRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Télécharger et préparer la carte, ou la mettre à jour",
)
def prepare_map():
    routing.store.start()
    return _state()


@router.delete(
    "/map", response_model=PlannerRead, summary="Arrêter la préparation, ou effacer la carte"
)
def remove_map():
    if routing.store.state().stage:
        routing.store.cancel()
        routing.store.wait(30)
    else:
        routing.store.remove()
    return _state()


@router.post(
    "/places",
    response_model=list[Place],
    summary="Chercher un endroit par son nom : seul ce texte sort d'ici",
)
def search_places(payload: PlaceSearch):
    try:
        return places.search(payload.text)
    except places.Unavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@trip_router.post(
    "/vehicles/{vehicle_id}/trip-plan",
    response_model=TripPlan,
    summary="Planifier un voyage avec recharges. Rien n'est enregistré",
)
def plan_trip(payload: TripRequest, vehicle: ExistingVehicle, db: Db):
    try:
        return trip_planner.plan(db, vehicle.id, payload, datetime.now(UTC))
    except (trip_planner.Refused, routing.OffMap) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except (routing.Unavailable, charging_stations.Unavailable) as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
