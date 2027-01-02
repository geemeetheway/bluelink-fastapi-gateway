# app/api/v1/routes_maintenance.py
"""Entretien, pneus et carnet. Chaque écriture retourne l'état complet, recalculé."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.v1 import receipt_files
from app.api.v1.receipt_files import ReceivedReceipt
from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.db.models.maintenance import (
    MaintenanceEntry,
    MaintenanceItem,
    MaintenanceReceipt,
    TireSet,
)
from app.db.models.vehicle import Vehicle
from app.schemas.maintenance import (
    EntryWrite,
    ItemWrite,
    MaintenanceOverview,
    TireSetWrite,
)
from app.services import history, maintenance, vehicle_settings

router = APIRouter(prefix="/vehicles/{vehicle_id}/maintenance")


def _overview(db: Session, vehicle: Vehicle) -> MaintenanceOverview:
    rule = vehicle_settings.get_config(db, vehicle.id).maintenance
    return maintenance.overview(db, vehicle, rule, history.local_today())


def _save(db: Session, vehicle: Vehicle, action, *args) -> MaintenanceOverview:
    try:
        action(db, *args)
    except maintenance.Refused as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _overview(db, vehicle)


def _existing(model, name: str):
    """La ligne demandée, si elle appartient à ce véhicule."""

    def find(vehicle: ExistingVehicle, db: Db, row_id: int):
        row = db.get(model, row_id)
        if row is None or row.vehicle_id != vehicle.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{name} introuvable.")
        return row

    return Depends(find)


Item = Annotated[MaintenanceItem, _existing(MaintenanceItem, "Entretien")]
Tires = Annotated[TireSet, _existing(TireSet, "Jeu de pneus")]
Entry = Annotated[MaintenanceEntry, _existing(MaintenanceEntry, "Ligne du carnet")]


def _delete(db: Session, row) -> None:
    db.delete(row)
    db.commit()


@router.get("", response_model=MaintenanceOverview, summary="Échéances, pneus et carnet")
def read_maintenance(vehicle: ExistingVehicle, db: Db):
    return _overview(db, vehicle)


@router.get(
    "/export",
    summary="Carnet en format CSV",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_log(vehicle: ExistingVehicle, db: Db):
    return Response(
        maintenance.to_csv(db, vehicle.id),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="entretien.csv"'},
    )


@router.post("/items", response_model=MaintenanceOverview, summary="Suivre un entretien")
def add_item(payload: ItemWrite, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.save_item, vehicle.id, None, payload)


@router.put("/items/{row_id}", response_model=MaintenanceOverview, summary="Modifier un suivi")
def change_item(payload: ItemWrite, item: Item, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.save_item, vehicle.id, item, payload)


@router.delete(
    "/items/{row_id}",
    response_model=MaintenanceOverview,
    summary="Ne plus suivre cet entretien. Le carnet reste intact",
)
def delete_item(item: Item, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, _delete, item)


@router.post("/tires", response_model=MaintenanceOverview, summary="Ajouter un jeu de pneus")
def add_tires(payload: TireSetWrite, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.save_tires, vehicle.id, None, payload)


@router.put(
    "/tires/{row_id}", response_model=MaintenanceOverview, summary="Modifier ou retirer un jeu"
)
def change_tires(payload: TireSetWrite, tires: Tires, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.save_tires, vehicle.id, tires, payload)


@router.delete(
    "/tires/{row_id}",
    response_model=MaintenanceOverview,
    summary="Effacer un jeu qui n'a jamais été posé",
)
def delete_tires(tires: Tires, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.delete_tires, tires)


@router.post(
    "/log",
    response_model=MaintenanceOverview,
    summary="Noter un travail, ou la pose d'un jeu de pneus",
)
def add_entry(payload: EntryWrite, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.save_entry, vehicle.id, None, payload)


@router.put("/log/{row_id}", response_model=MaintenanceOverview, summary="Corriger une ligne")
def change_entry(payload: EntryWrite, entry: Entry, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.save_entry, vehicle.id, entry, payload)


@router.delete(
    "/log/{row_id}", response_model=MaintenanceOverview, summary="Effacer une ligne"
)
def delete_entry(entry: Entry, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, _delete, entry)


def _existing_receipt(entry: Entry, db: Db) -> MaintenanceReceipt:
    receipt = db.get(MaintenanceReceipt, entry.id)
    if receipt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun document.")
    return receipt


ExistingReceipt = Annotated[MaintenanceReceipt, Depends(_existing_receipt)]


@router.put(
    "/log/{row_id}/receipt",
    response_model=MaintenanceOverview,
    summary="Joindre la facture : image JPEG, PNG ou WebP, ou PDF, dans le corps",
)
def write_receipt(entry: Entry, received: ReceivedReceipt, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, maintenance.save_receipt, entry, *received)


@router.get(
    "/log/{row_id}/receipt",
    summary="Voir la facture",
    response_class=Response,
    responses=receipt_files.RESPONSES,
)
def read_receipt(receipt: ExistingReceipt):
    return receipt_files.show(
        receipt.content_type, receipt.data, f"entretien-{receipt.entry_id}"
    )


@router.delete(
    "/log/{row_id}/receipt",
    response_model=MaintenanceOverview,
    summary="Retirer la facture. La ligne reste au carnet",
)
def delete_receipt(receipt: ExistingReceipt, vehicle: ExistingVehicle, db: Db):
    return _save(db, vehicle, _delete, receipt)
