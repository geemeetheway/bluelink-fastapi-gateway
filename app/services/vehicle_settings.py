# app/services/vehicle_settings.py
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models.history import VehicleSettings
from app.db.session import get_or_create
from app.schemas.history import VehicleConfig


def get_row(db: Session, vehicle_id: int) -> VehicleSettings:
    return get_or_create(db, VehicleSettings, vehicle_id, config={}, state={})


def get_config(db: Session, vehicle_id: int) -> VehicleConfig:
    return VehicleConfig.model_validate(get_row(db, vehicle_id).config)


def save_config(db: Session, vehicle_id: int, config: VehicleConfig) -> VehicleConfig:
    get_row(db, vehicle_id).config = config.model_dump(mode="json")
    db.commit()
    return config


def update_state(db: Session, vehicle_id: int, **changes) -> None:
    row = get_row(db, vehicle_id)
    row.state = {**row.state, **changes}
    db.commit()


def is_paused_12v(db: Session, vehicle_id: int) -> bool:
    """Batterie 12 V trop basse : on ne réveille plus la voiture sans demande."""
    return bool(get_row(db, vehicle_id).state.get("low_12v"))
