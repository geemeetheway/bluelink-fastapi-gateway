"""État minimal pour un widget. Ne demande rien à Hyundai et ne réveille pas la voiture."""

from fastapi import APIRouter, HTTPException, status

from app.api.v1.routes_vehicles import Db
from app.schemas.vehicle import WidgetRead
from app.services import vehicles as vehicle_service

router = APIRouter()


@router.get("/widget", response_model=WidgetRead, summary="Batterie, autonomie et portes")
def widget(db: Db, vehicle_id: int | None = None):
    linked = [
        vehicle
        for vehicle in vehicle_service.list_vehicles(db)
        if vehicle.external_id and vehicle_id in (None, vehicle.id)
    ]
    latest = vehicle_service.get_latest_status(db, linked[0].id) if linked else None
    if latest is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun relevé pour l'instant.")
    return WidgetRead(
        name=linked[0].nickname or "Ma voiture",
        battery_level=latest.battery_level,
        range_km=latest.total_range_km,
        doors_locked=latest.doors_locked,
        is_charging=latest.is_charging,
        read_at=latest.timestamp,
    )
