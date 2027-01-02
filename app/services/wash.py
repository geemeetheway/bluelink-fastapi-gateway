# app/services/wash.py
"""
Mode lave-auto. Il vérifie et rappelle; il ne ferme rien.

Une vitre restée ouverte coûte cher : un relevé trop vieux, fait avant la demande ou
incomplet ne donne jamais « tout est fermé ».
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.db.models.vehicle_status import VehicleStatus
from app.db.models.wash import CarWash
from app.db.session import get_or_create
from app.schemas.wash import WashPart, WashRead
from app.services.operations import utcnow

# Chaque vérification prolonge la pause des automatisations.
PAUSE = timedelta(minutes=30)
FRESH = timedelta(minutes=5)
# L'heure du relevé vient de la voiture : elle peut différer un peu de la nôtre.
CLOCK_GAP = timedelta(minutes=1)
# Ensuite, rappeler de déplier les rétroviseurs ne sert plus.
TOO_LATE = timedelta(hours=3)

SIDES = ("front_left", "front_right", "back_left", "back_right")


def get(db: Session, vehicle_id: int) -> CarWash | None:
    """En cours, ou fini depuis peu."""
    wash = db.get(CarWash, vehicle_id, populate_existing=True)
    return wash if wash and utcnow() < wash.ends_at + TOO_LATE else None


def is_running(db: Session, vehicle_id: int, now: datetime) -> bool:
    """`now` en UTC, sans fuseau."""
    wash = db.get(CarWash, vehicle_id, populate_existing=True)
    return wash is not None and now < wash.ends_at


def check(db: Session, vehicle_id: int, latest: VehicleStatus | None) -> CarWash:
    """Commence, ou vérifie de nouveau : seul un relevé fait à partir d'ici compte."""
    now = utcnow()
    new = {"started_at": now, "checked_at": now, "ends_at": now}
    wash = get_or_create(db, CarWash, vehicle_id, **new)
    if wash.ends_at <= now:
        wash.started_at = now
    wash.checked_at, wash.ends_at, wash.reminded = now, now + PAUSE, False
    wash.seen_at = latest.timestamp if latest else None
    db.commit()
    return wash


def finish(db: Session, wash: CarWash) -> None:
    """Fini à la main : l'écran montre quoi remettre, aucune alerte n'est nécessaire."""
    wash.ends_at, wash.reminded = min(wash.ends_at, utcnow()), True
    db.commit()


def forget(db: Session, vehicle_id: int) -> None:
    db.execute(delete(CarWash).where(CarWash.vehicle_id == vehicle_id))
    db.commit()


def claim_reminder(db: Session, vehicle_id: int, now: datetime) -> bool:
    """Vrai une seule fois, quand le délai est écoulé sans que personne ait dit « fini »."""
    claimed = db.execute(
        update(CarWash)
        .where(
            CarWash.vehicle_id == vehicle_id,
            CarWash.reminded.is_(False),
            CarWash.ends_at <= now,
            CarWash.ends_at > now - TOO_LATE,
        )
        .values(reminded=True)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return bool(claimed.rowcount)


def read(wash: CarWash | None, latest: VehicleStatus | None) -> WashRead | None:
    if wash is None:
        return None
    parts = _parts(latest) if latest and _is_fresh(wash, latest) else []
    states = {part.state for part in parts}
    if not parts:
        verdict = "stale"
    elif "open" in states:
        verdict = "open"
    else:
        verdict = "partial" if "unknown" in states else "closed"
    return WashRead(
        started_at=wash.started_at,
        ends_at=wash.ends_at,
        verdict=verdict,
        read_at=latest.timestamp if latest else None,
        valid_until=latest.timestamp + FRESH if parts else None,
        parts=parts,
    )


def _is_fresh(wash: CarWash, latest: VehicleStatus) -> bool:
    now = utcnow()
    return (
        (wash.seen_at is None or latest.timestamp > wash.seen_at)
        and wash.checked_at - CLOCK_GAP <= latest.timestamp <= now + CLOCK_GAP
        and now < latest.timestamp + FRESH
    )


def _parts(latest: VehicleStatus) -> list[WashPart]:
    known = latest.openings or {}
    locked = latest.doors_locked
    parts = [
        _group("doors", [known.get(f"{side}_door") for side in SIDES]),
        WashPart(name="locks", state=_state(None if locked is None else not locked)),
        _group("windows", [known.get(f"{side}_window") for side in SIDES]),
        WashPart(name="hood", state=_state(known.get("hood"))),
        WashPart(name="trunk", state=_state(known.get("trunk"))),
    ]
    # Bien des voitures n'ont pas de toit ouvrant : son absence n'est pas un oubli.
    if "sunroof" in known:
        parts.append(WashPart(name="sunroof", state=_state(known["sunroof"])))
    return parts


def _group(name: str, values: list[bool | None]) -> WashPart:
    left_open = [side for side, value in zip(SIDES, values, strict=True) if value]
    if left_open:
        return WashPart(name=name, state="open", open=left_open)
    return WashPart(name=name, state="unknown" if None in values else "closed")


def _state(is_open: bool | None) -> str:
    return "unknown" if is_open is None else "open" if is_open else "closed"
