# app/services/family.py
"""
Accès de la famille : une clé par personne, qui ne sert qu'à lire ce qui est déjà
enregistré. Rien ici n'appelle Hyundai, ne réveille ni ne commande la voiture.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.family import FamilyAccess
from app.schemas.family import (
    FamilyAccessCreate,
    FamilyAccessCreated,
    FamilyAccessRead,
    FamilyCar,
)
from app.services import vehicles
from app.services.operations import utcnow

# Pas d'écriture à chaque lecture de la page
USE_PRECISION = timedelta(minutes=1)


def _fingerprint(key: str) -> str:
    """
    Une empreinte simple suffit : la clé a 256 bits de hasard, elle ne se devine pas
    comme un mot de passe.
    """
    return hashlib.sha256(key.encode()).hexdigest()


def create(db: Session, payload: FamilyAccessCreate) -> FamilyAccessCreated:
    key = secrets.token_urlsafe(32)
    access = FamilyAccess(**payload.model_dump(), key_hash=_fingerprint(key))
    db.add(access)
    db.commit()
    return FamilyAccessCreated(**FamilyAccessRead.model_validate(access).model_dump(), key=key)


def list_all(db: Session) -> list[FamilyAccess]:
    return list(db.scalars(select(FamilyAccess).order_by(FamilyAccess.id)))


def identify(db: Session, key: str | None) -> FamilyAccess | None:
    """Relu à chaque demande : un accès retiré cesse de fonctionner tout de suite."""
    if not key:
        return None
    access = db.scalars(
        select(FamilyAccess).where(FamilyAccess.key_hash == _fingerprint(key))
    ).first()
    if access is None:
        return None
    now = utcnow()
    if access.last_used_at is None or now - access.last_used_at >= USE_PRECISION:
        access.last_used_at = now
        db.commit()
    return access


def cars(db: Session, access: FamilyAccess) -> list[FamilyCar]:
    """Les voitures liées à Hyundai et non masquées, selon leur dernier relevé."""
    found = []
    for vehicle in vehicles.list_vehicles(db):
        latest = vehicles.get_latest_status(db, vehicle.id) if vehicle.external_id else None
        if latest is None:
            continue
        found.append(
            FamilyCar(
                name=vehicle.nickname or "La voiture",
                battery_level=latest.battery_level,
                range_km=latest.total_range_km,
                charge_limit=latest.charge_limit_ac,
                is_charging=latest.is_charging,
                is_plugged=latest.is_plugged,
                remaining_charge_minutes=latest.remaining_charge_minutes,
                doors_locked=latest.doors_locked,
                read_at=latest.timestamp,
                latitude=latest.latitude if access.show_position else None,
                longitude=latest.longitude if access.show_position else None,
            )
        )
    return found
