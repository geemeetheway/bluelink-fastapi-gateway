"""Administration : santé, activité, journal, appareils et conservation."""

from datetime import date, datetime
from typing import Annotated, get_args

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.v1.routes_vehicles import Db, ExistingVehicle, Provider
from app.db.models.family import FamilyAccess
from app.db.models.history import PushSubscription
from app.schemas.admin import (
    Activity,
    AdminVehicle,
    CarDay,
    Device,
    EntryKind,
    Health,
    JournalPage,
    Retention,
    VehicleUpdate,
)
from app.schemas.family import (
    FamilyAccessCreate,
    FamilyAccessCreated,
    FamilyAccessRead,
    FamilyAccessUpdate,
)
from app.services import admin, family, retention
from app.services.sync import loop_state

router = APIRouter(prefix="/admin")

Days = Annotated[int, Query(ge=7, le=366)]


@router.get("/health", response_model=Health, summary="Est-ce que tout fonctionne ?")
def health(db: Db, provider: Provider):
    return admin.health(db, provider, loop_state)


@router.get("/activity", response_model=Activity, summary="Lectures et commandes par jour")
def activity(db: Db, days: Days = 30):
    return admin.activity(db, days)


@router.get(
    "/vehicles/{vehicle_id}/days",
    response_model=list[CarDay],
    summary="Recharge, consommation et batterie 12 V par jour",
)
def car_days(vehicle: ExistingVehicle, db: Db, days: Days = 90):
    return admin.car_days(db, vehicle.id, days)


@router.get("/journal", response_model=JournalPage, summary="Journal complet, avec filtres")
def journal(
    db: Db,
    kind: Annotated[list[EntryKind] | None, Query(description="Vide : tout.")] = None,
    failed: Annotated[bool, Query(description="Seulement les échecs.")] = False,
    since: date | None = None,
    until: date | None = None,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    kinds = set(kind or get_args(EntryKind))
    return admin.journal(db, kinds, failed, since, until, before, limit)


# ----------------------------------------------------------------------
# Gestion
# ----------------------------------------------------------------------
@router.get("/vehicles", response_model=list[AdminVehicle], summary="Tous les véhicules")
def list_vehicles(db: Db):
    return admin.list_vehicles(db)


@router.patch(
    "/vehicles/{vehicle_id}",
    response_model=list[AdminVehicle],
    summary="Renommer, masquer ou réafficher un véhicule",
)
def update_vehicle(payload: VehicleUpdate, vehicle: ExistingVehicle, db: Db):
    changes = payload.model_dump(exclude_unset=True)
    if "nickname" in changes:
        vehicle.nickname = (changes["nickname"] or "").strip() or None
    if changes.get("is_active") is not None:
        vehicle.is_active = changes["is_active"]
    db.commit()
    return admin.list_vehicles(db)


@router.delete(
    "/vehicles/{vehicle_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un véhicule et toutes ses données",
)
def delete_vehicle(vehicle: ExistingVehicle, db: Db):
    db.delete(vehicle)
    db.commit()


@router.get(
    "/devices", response_model=list[Device], summary="Appareils qui reçoivent les alertes"
)
def list_devices(db: Db):
    return admin.list_devices(db)


@router.delete(
    "/devices/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Ne plus envoyer d'alertes à un appareil",
)
def delete_device(device_id: int, db: Db):
    device = db.get(PushSubscription, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appareil inconnu.")
    db.delete(device)
    db.commit()


def _existing_access(access_id: int, db: Db) -> FamilyAccess:
    access = db.get(FamilyAccess, access_id)
    if access is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Accès inconnu.")
    return access


ExistingAccess = Annotated[FamilyAccess, Depends(_existing_access)]


@router.get(
    "/family", response_model=list[FamilyAccessRead], summary="Accès donnés à la famille"
)
def list_family(db: Db):
    return family.list_all(db)


@router.post(
    "/family",
    response_model=FamilyAccessCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Donner un accès en lecture seule. La clé n'est montrée qu'ici",
)
def add_family(payload: FamilyAccessCreate, db: Db, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return family.create(db, payload)


@router.patch(
    "/family/{access_id}",
    response_model=FamilyAccessRead,
    summary="Renommer un accès, ou partager la position",
)
def update_family(payload: FamilyAccessUpdate, access: ExistingAccess, db: Db):
    for name, value in payload.model_dump(exclude_none=True).items():
        setattr(access, name, value)
    db.commit()
    return access


@router.delete(
    "/family/{access_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Retirer un accès, tout de suite",
)
def delete_family(access: ExistingAccess, db: Db):
    db.delete(access)
    db.commit()


@router.get("/retention", response_model=Retention, summary="Durées de conservation")
def get_retention(db: Db):
    return retention.get_retention(db)


@router.put(
    "/retention",
    response_model=Retention,
    summary="Changer les durées de conservation; appliquées une fois par jour",
)
def put_retention(payload: Retention, db: Db):
    return retention.save_retention(db, payload)


@router.get(
    "/export",
    summary="Télécharger toutes les données",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
)
def export(db: Db):
    return Response(
        admin.export(db),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="bluelink-donnees.zip"'},
    )
