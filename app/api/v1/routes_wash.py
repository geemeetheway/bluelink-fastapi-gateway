# app/api/v1/routes_wash.py
"""Mode lave-auto : ce qui est resté ouvert, et pause des automatisations."""

from fastapi import APIRouter, HTTPException, status

from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.schemas.wash import WashRead
from app.services import vehicles, wash

router = APIRouter(prefix="/vehicles/{vehicle_id}/wash")


@router.get("", response_model=WashRead | None, summary="Lavage en cours, ou fini depuis peu")
def read_wash(vehicle: ExistingVehicle, db: Db):
    return wash.read(wash.get(db, vehicle.id), vehicles.get_latest_status(db, vehicle.id))


@router.put(
    "",
    response_model=WashRead,
    summary="Commencer, ou vérifier de nouveau. Suspend les automatisations",
    description="Le verdict demande ensuite un nouveau relevé : "
    "`POST /vehicles/{vehicle_id}/status/refresh?wake_car=true`.",
)
def check_car(vehicle: ExistingVehicle, db: Db):
    vehicles.external_id_of(vehicle)
    latest = vehicles.get_latest_status(db, vehicle.id)
    return wash.read(wash.check(db, vehicle.id, latest), latest)


@router.post(
    "/finish", response_model=WashRead, summary="Lavage fini : les automatisations reprennent"
)
def finish_wash(vehicle: ExistingVehicle, db: Db):
    found = wash.get(db, vehicle.id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun lavage en cours.")
    wash.finish(db, found)
    return wash.read(found, vehicles.get_latest_status(db, vehicle.id))


@router.delete(
    "", status_code=status.HTTP_204_NO_CONTENT, summary="Fermer : tout est remis en place"
)
def forget_wash(vehicle: ExistingVehicle, db: Db):
    wash.forget(db, vehicle.id)
