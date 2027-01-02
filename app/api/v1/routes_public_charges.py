# app/api/v1/routes_public_charges.py
"""Coûts et reçus des recharges publiques."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.exc import IntegrityError

from app.api.v1 import receipt_files
from app.api.v1.receipt_files import ReceivedReceipt
from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.db.models.public_charge import ChargeReceipt, PublicCharge
from app.schemas.charge_import import ImportChoice, ImportReport
from app.schemas.public_charge import PublicChargeRead, PublicChargeWrite
from app.services import charge_import, public_charges
from app.services.transaction_file import Unreadable

router = APIRouter(prefix="/vehicles/{vehicle_id}/public-charges")

MAX_FILE_BYTES = 2_000_000


def _existing_charge(charge_id: int, vehicle: ExistingVehicle, db: Db) -> PublicCharge:
    charge = db.get(PublicCharge, charge_id)
    if charge is None or charge.vehicle_id != vehicle.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recharge publique introuvable.")
    return charge


ExistingCharge = Annotated[PublicCharge, Depends(_existing_charge)]


def _existing_receipt(charge: ExistingCharge, db: Db) -> ChargeReceipt:
    receipt = db.get(ChargeReceipt, charge.id)
    if receipt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun reçu.")
    return receipt


ExistingReceipt = Annotated[ChargeReceipt, Depends(_existing_receipt)]


def _past(payload: PublicChargeWrite) -> PublicChargeWrite:
    # Cinq minutes d'écart admises entre les deux horloges
    if payload.at > datetime.now(UTC) + timedelta(minutes=5):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Cette recharge est dans le futur."
        )
    return payload


Payload = Annotated[PublicChargeWrite, Depends(_past)]


@router.post(
    "",
    response_model=PublicChargeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Inscrire ce qu'une recharge publique a coûté",
)
def add_charge(payload: Payload, vehicle: ExistingVehicle, db: Db):
    charge = public_charges.save(db, PublicCharge(vehicle_id=vehicle.id), payload)
    return public_charges.read(db, charge)


async def _received_file(request: Request) -> bytes:
    return await receipt_files.read_body(
        request, MAX_FILE_BYTES, "Ce fichier dépasse 2 Mo. Choisis une période plus courte."
    )


@router.post(
    "/import",
    response_model=ImportReport,
    summary="Montrer ou ajouter les transactions d'un fichier CSV, envoyé dans le corps",
)
def import_file(
    choice: Annotated[ImportChoice, Query()],
    data: Annotated[bytes, Depends(_received_file)],
    vehicle: ExistingVehicle,
    db: Db,
):
    try:
        return charge_import.run(db, vehicle.id, data, choice)
    except (Unreadable, charge_import.NotReady) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    except IntegrityError:
        # Deux envois en même temps : l'autre a déjà tout ajouté.
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ce fichier vient d'être ajouté."
        ) from None


@router.delete(
    "/import/{batch}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Annuler une importation : ses paiements et leurs reçus",
)
def undo_import(batch: int, vehicle: ExistingVehicle, db: Db):
    if not charge_import.undo(db, vehicle.id, batch):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Importation introuvable.")


@router.put("/{charge_id}", response_model=PublicChargeRead, summary="Corriger")
def change_charge(payload: Payload, charge: ExistingCharge, db: Db):
    return public_charges.read(db, public_charges.save(db, charge, payload))


@router.delete(
    "/{charge_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Effacer, avec le reçu"
)
def delete_charge(charge: ExistingCharge, db: Db):
    db.delete(charge)
    db.commit()


@router.put(
    "/{charge_id}/receipt",
    response_model=PublicChargeRead,
    summary="Joindre le reçu : image JPEG, PNG ou WebP, ou PDF, dans le corps",
)
def write_receipt(charge: ExistingCharge, received: ReceivedReceipt, db: Db):
    public_charges.save_receipt(db, charge, *received)
    return public_charges.read(db, charge)


@router.get(
    "/{charge_id}/receipt",
    summary="Voir le reçu",
    response_class=Response,
    responses=receipt_files.RESPONSES,
)
def read_receipt(receipt: ExistingReceipt):
    return receipt_files.show(receipt.content_type, receipt.data, f"recu-{receipt.charge_id}")


@router.delete(
    "/{charge_id}/receipt", status_code=status.HTTP_204_NO_CONTENT, summary="Retirer le reçu"
)
def delete_receipt(receipt: ExistingReceipt, db: Db):
    db.delete(receipt)
    db.commit()
