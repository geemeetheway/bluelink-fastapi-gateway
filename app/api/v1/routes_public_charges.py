# app/api/v1/routes_public_charges.py
"""Coûts et reçus des recharges publiques."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.db.models.public_charge import ChargeReceipt, PublicCharge
from app.schemas.public_charge import PublicChargeRead, PublicChargeWrite
from app.services import public_charges

router = APIRouter(prefix="/vehicles/{vehicle_id}/public-charges")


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


@router.put("/{charge_id}", response_model=PublicChargeRead, summary="Corriger")
def change_charge(payload: Payload, charge: ExistingCharge, db: Db):
    return public_charges.read(db, public_charges.save(db, charge, payload))


@router.delete(
    "/{charge_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Effacer, avec le reçu"
)
def delete_charge(charge: ExistingCharge, db: Db):
    db.delete(charge)
    db.commit()


async def _receipt_data(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > public_charges.MAX_RECEIPT_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Le reçu dépasse 5 Mo.")
    return bytes(data)


@router.put(
    "/{charge_id}/receipt",
    response_model=PublicChargeRead,
    summary="Joindre le reçu : image JPEG, PNG ou WebP, ou PDF, dans le corps",
)
def write_receipt(
    charge: ExistingCharge, data: Annotated[bytes, Depends(_receipt_data)], db: Db
):
    content_type = public_charges.receipt_type(data)
    if content_type is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Le reçu doit être une image ou un PDF."
        )
    public_charges.save_receipt(db, charge, content_type, data)
    return public_charges.read(db, charge)


@router.get(
    "/{charge_id}/receipt",
    summary="Voir le reçu",
    response_class=Response,
    responses={200: {"content": {"image/*": {}, "application/pdf": {}}}},
)
def read_receipt(receipt: ExistingReceipt):
    extension = public_charges.EXTENSIONS[receipt.content_type]
    return Response(
        receipt.data,
        media_type=receipt.content_type,
        headers={
            "Content-Disposition": f'inline; filename="recu-{receipt.charge_id}.{extension}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/{charge_id}/receipt", status_code=status.HTTP_204_NO_CONTENT, summary="Retirer le reçu"
)
def delete_receipt(receipt: ExistingReceipt, db: Db):
    db.delete(receipt)
    db.commit()
