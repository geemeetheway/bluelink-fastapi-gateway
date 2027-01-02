# app/api/v1/routes_resale.py
"""Dossier de revente en PDF."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.schemas.resale import ResaleChoice
from app.services import resale, resale_pdf, vehicle_settings

router = APIRouter()


@router.get(
    "/vehicles/{vehicle_id}/resale",
    summary="Dossier de revente, sans position, trajet ni adresse",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def read_resale(choice: Annotated[ResaleChoice, Query()], vehicle: ExistingVehicle, db: Db):
    config = vehicle_settings.get_config(db, vehicle.id)
    found = resale.collect(db, vehicle, config, choice, datetime.now(UTC))
    return Response(
        resale_pdf.render(found),
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="dossier-de-revente.pdf"',
            "Cache-Control": "private, no-store",
        },
    )
