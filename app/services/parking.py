# app/services/parking.py
"""
Place de stationnement et rappel avant la fin.

Une contravention est en jeu. Le principe est donc l'inverse de celui des commandes :
dans le doute, le rappel reste et l'alerte part, quitte à être inutile.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.db.models.history import PushSubscription
from app.db.models.parking import ParkingSpot
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.parking import AlertAnswer, ParkingCreate, ParkingRead, ParkingReminder
from app.services import charge_plan, history
from app.services.operations import utcnow
from app.services.wording import clock_text

# Plus près que ça, la voiture est encore là : précision des deux positions réunies.
NEAR_KM = 0.2
MIN_DRIVE_KM = 0.5
MAX_SPEED_KMH = 120
# Au bouton de l'alerte
EXTEND_MINUTES = 30
# Ordinateur éteint à l'heure prévue : plus tard que ça, l'alerte ne sert plus.
TOO_LATE = timedelta(hours=2)


def get(db: Session, vehicle_id: int) -> ParkingSpot | None:
    """Relu en base : une alerte ou un autre appareil a pu changer la place."""
    return db.get(ParkingSpot, vehicle_id, populate_existing=True)


def read(
    db: Session, spot: ParkingSpot | None, latest: VehicleStatus | None
) -> ParkingRead | None:
    """Sans position du téléphone, celle de la voiture, avec l'heure de son relevé."""
    if spot is None:
        return None
    source, place, at = None, (None, None), None
    if spot.latitude is not None:
        source, place, at = "phone", (spot.latitude, spot.longitude), spot.parked_at
    elif latest is not None and latest.latitude is not None:
        source, place, at = "car", (latest.latitude, latest.longitude), latest.timestamp
    return ParkingRead(
        parked_at=spot.parked_at,
        note=spot.note,
        latitude=place[0],
        longitude=place[1],
        accuracy_m=spot.accuracy_m if source == "phone" else None,
        position_source=source,
        position_at=at,
        ends_at=spot.ends_at,
        alert_at=spot.alert_at,
        alerted=spot.alert_at is not None and not spot.is_waiting,
        devices=db.scalar(select(func.count()).select_from(PushSubscription)),
    )


# ----------------------------------------------------------------------
# Noter, régler, effacer
# ----------------------------------------------------------------------
def park(
    db: Session, vehicle_id: int, place: ParkingCreate, latest: VehicleStatus | None
) -> ParkingSpot:
    """Remplace la place précédente et son rappel."""
    db.execute(delete(ParkingSpot).where(ParkingSpot.vehicle_id == vehicle_id))
    spot = ParkingSpot(
        vehicle_id=vehicle_id,
        parked_at=utcnow(),
        latitude=place.latitude,
        longitude=place.longitude,
        accuracy_m=None if place.accuracy_m is None else round(place.accuracy_m),
    )
    if latest is not None and latest.odometer_km is not None:
        spot.odometer_km, spot.odometer_at = latest.odometer_km, latest.timestamp
    db.add(spot)
    db.commit()
    return spot


def set_reminder(db: Session, spot: ParkingSpot, reminder: ParkingReminder) -> None:
    now = datetime.now(UTC)
    if reminder.minutes is not None:
        end = now + timedelta(minutes=reminder.minutes)
    else:
        end = charge_plan.next_time(reminder.until, now.astimezone(history.local_zone()))
    _schedule(spot, _naive(end), reminder.lead_minutes, _naive(now))
    db.commit()


def extend(db: Session, spot: ParkingSpot, minutes: int) -> None:
    """À partir de la fin prévue, ou de maintenant si elle est passée."""
    now = utcnow()
    end = max(spot.ends_at, now) + timedelta(minutes=minutes)
    _schedule(spot, end, spot.lead_minutes, now)
    db.commit()


def cancel(db: Session, spot: ParkingSpot) -> None:
    """Annule le rappel; la place reste notée."""
    spot.ends_at = spot.alert_at = spot.lead_minutes = spot.action_hash = None
    db.commit()


def _schedule(spot: ParkingSpot, end: datetime, lead: int, now: datetime) -> None:
    spot.ends_at, spot.lead_minutes = end, lead
    # Stationnement plus court que le délai : à mi-chemin, pas tout de suite.
    spot.alert_at = max(end - timedelta(minutes=lead), now + (end - now) / 2)
    spot.action_hash = None


def forget(db: Session, vehicle_id: int, *conditions) -> None:
    """Efface le lieu. Un rappel en cours continue, sans lui."""
    for spot in db.scalars(
        select(ParkingSpot).where(ParkingSpot.vehicle_id == vehicle_id, *conditions)
    ):
        if spot.ends_at is None or spot.ends_at < utcnow():
            db.delete(spot)
        else:
            spot.latitude = spot.longitude = spot.accuracy_m = spot.note = None
    db.commit()


# ----------------------------------------------------------------------
# Départ de la voiture
# ----------------------------------------------------------------------
def has_left(spot: ParkingSpot, latest: VehicleStatus | None) -> bool:
    """
    La voiture a-t-elle roulé depuis qu'elle est stationnée ?

    Le repère date souvent d'avant l'arrivée : la distance qu'elle a pu faire entre
    ce relevé et le stationnement ne prouve pas un départ.
    """
    if (
        latest is None
        or latest.odometer_km is None
        or spot.odometer_km is None
        or latest.timestamp <= spot.parked_at
    ):
        return False
    before = max(spot.parked_at - spot.odometer_at, timedelta())
    explained = before.total_seconds() / 3600 * MAX_SPEED_KMH
    driven = latest.odometer_km - spot.odometer_km
    return driven >= max(MIN_DRIVE_KM, explained) and not _is_near(spot, latest)


def follow(db: Session, spot: ParkingSpot, latest: VehicleStatus | None) -> None:
    """Un relevé plus récent, toujours sur place, fait un meilleur repère."""
    if (
        latest is not None
        and latest.odometer_km is not None
        and (spot.odometer_at is None or latest.timestamp > spot.odometer_at)
    ):
        db.execute(
            update(ParkingSpot)
            .where(
                ParkingSpot.vehicle_id == spot.vehicle_id,
                ParkingSpot.parked_at == spot.parked_at,
            )
            .values(odometer_km=latest.odometer_km, odometer_at=latest.timestamp)
            .execution_options(synchronize_session=False)
        )
        db.commit()


def leave(db: Session, spot: ParkingSpot) -> None:
    """Sauf si une nouvelle place vient d'être notée."""
    db.execute(
        delete(ParkingSpot).where(
            ParkingSpot.vehicle_id == spot.vehicle_id,
            ParkingSpot.parked_at == spot.parked_at,
        )
    )
    db.commit()


def _is_near(spot: ParkingSpot, latest: VehicleStatus) -> bool:
    if None in (spot.latitude, latest.latitude, latest.longitude):
        return False
    return (
        history.distance_km(spot.latitude, spot.longitude, latest.latitude, latest.longitude)
        <= NEAR_KM
    )


# ----------------------------------------------------------------------
# Alerte
# ----------------------------------------------------------------------
def claim_alert(db: Session, spot: ParkingSpot) -> str | None:
    """
    Réserve l'envoi et retourne le jeton des boutons. Nul si le rappel vient d'être
    prolongé ou annulé : la nouvelle heure compte.
    """
    token = secrets.token_urlsafe(32)
    claimed = db.execute(
        update(ParkingSpot)
        .where(
            ParkingSpot.vehicle_id == spot.vehicle_id,
            ParkingSpot.parked_at == spot.parked_at,
            ParkingSpot.alert_at == spot.alert_at,
            or_(
                ParkingSpot.alerted_for.is_(None),
                ParkingSpot.alerted_for != ParkingSpot.alert_at,
            ),
        )
        .values(alerted_for=spot.alert_at, action_hash=_fingerprint(token))
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return token if claimed.rowcount else None


def release_alert(db: Session, token: str) -> None:
    """Aucun appareil joint : à réessayer à la prochaine minute."""
    db.execute(
        update(ParkingSpot)
        .where(ParkingSpot.action_hash == _fingerprint(token))
        .values(alerted_for=None, action_hash=None)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def alert_text(spot: ParkingSpot, now: datetime) -> str:
    """L'heure plutôt que les minutes restantes : l'alerte peut arriver en retard."""
    end = local_clock(spot.ends_at)
    if _naive(now) >= spot.ends_at:
        return f"Ton stationnement est fini depuis {end}."
    return f"Ton stationnement finit à {end}."


def find_by_token(db: Session, token: str | None) -> ParkingSpot | None:
    if not token:
        return None
    return db.scalars(
        select(ParkingSpot).where(ParkingSpot.action_hash == _fingerprint(token))
    ).first()


def answer(db: Session, spot: ParkingSpot, action: str) -> AlertAnswer:
    """Bouton touché dans l'alerte."""
    if action == "cancel":
        cancel(db, spot)
        return AlertAnswer(title="Rappel annulé", body="Ta place reste notée.")
    extend(db, spot, EXTEND_MINUTES)
    return AlertAnswer(
        title=f"Rappel repoussé à {local_clock(spot.ends_at)}",
        body=f"Prochaine alerte à {local_clock(spot.alert_at)}. Le parcomètre, lui, "
        "se prolonge à part.",
    )


def local_clock(moment: datetime) -> str:
    local = moment.replace(tzinfo=UTC).astimezone(history.local_zone())
    return clock_text(local.time())


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None)


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
