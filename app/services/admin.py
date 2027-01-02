# app/services/admin.py
"""État de santé, statistiques et entretien, pour la page d'administration."""

from __future__ import annotations

import io
import json
import zipfile
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import fmean
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base_class import Base
from app.db.models.family import FamilyAccess
from app.db.models.history import (
    DailyDriving,
    Event,
    Operation,
    Prediction,
    PushSubscription,
    Trip,
    VehicleSettings,
)
from app.db.models.maintenance import (
    MaintenanceEntry,
    MaintenanceItem,
    MaintenanceReceipt,
    TireSet,
)
from app.db.models.parking import ParkingSpot
from app.db.models.public_charge import ChargeReceipt, PublicCharge
from app.db.models.recall import Recall, RecallCheck
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.db.models.wash import CarWash
from app.schemas.admin import (
    Activity,
    ActivityDay,
    AdminVehicle,
    CarDay,
    Device,
    Health,
    JournalEntry,
    JournalPage,
)
from app.services import history, receipts, vehicle_settings
from app.services.mqtt_bridge import bridge
from app.services.operations import utcnow
from app.services.sync import LoopState
from app.services.telematics.base import TelematicsProvider

READS = ("read", "wake")
OPERATION_KINDS = ("read", "wake", "command", "login")
# Une boucle qui n'a pas battu depuis ce délai est arrêtée ou bloquée.
STALLED = timedelta(minutes=10)
RECENT_ERRORS = 5


# ----------------------------------------------------------------------
# Santé
# ----------------------------------------------------------------------
def health(db: Session, provider: TelematicsProvider, loop: LoopState) -> Health:
    now = utcnow()
    connected = provider.connection().connected
    last_success = db.scalar(
        select(func.max(Operation.at)).where(
            Operation.kind.in_(READS), Operation.result == "success"
        )
    )
    reported = db.scalar(select(func.max(VehicleStatus.timestamp)))
    failed = select(Operation).where(Operation.result == "failed")
    errors_24h = db.scalar(
        select(func.count()).select_from(
            failed.where(Operation.at >= now - timedelta(days=1)).subquery()
        )
    )
    recent = db.scalars(failed.order_by(Operation.at.desc()).limit(RECENT_ERRORS))

    severe, minor = [], []
    if loop.last_tick is None or now - loop.last_tick > STALLED:
        severe.append("La tâche de fond est arrêtée. Redémarre l'application.")
    if not connected:
        severe.append("La session Hyundai est fermée. Reconnecte-toi dans l'écran Voiture.")
    elif not loop.sync_minutes:
        minor.append("La lecture automatique est désactivée dans .env.")
    else:
        # Deux lectures manquées, en laissant sa chance à un serveur qui démarre
        late = timedelta(minutes=2 * loop.sync_minutes + 5)
        if now - max(last_success or loop.started_at, loop.started_at) > late:
            minor.append("Les lectures automatiques échouent. Regarde les erreurs ci-dessous.")
    if bridge.configured and not bridge.connected:
        minor.append(f"Home Assistant : {bridge.problem}")
    if not db.scalar(select(func.count()).select_from(Vehicle)):
        minor.append("Aucun véhicule. Importe-le depuis l'écran Voiture.")

    return Health(
        verdict="down" if severe else "warn" if minor else "ok",
        problems=severe + minor,
        mode=provider.name,
        connected=connected,
        last_success_at=last_success,
        car_reported_at=reported,
        next_read_at=loop.next_sync if connected else None,
        sync_minutes=loop.sync_minutes,
        started_at=loop.started_at,
        errors_24h=errors_24h,
        recent_errors=[_from_operation(row) for row in recent],
    )


# ----------------------------------------------------------------------
# Tableaux de bord
# ----------------------------------------------------------------------
def _local_day(moment: datetime) -> date:
    return moment.replace(tzinfo=UTC).astimezone(history.local_zone()).date()


def activity(db: Session, days: int) -> Activity:
    today = history.local_today()
    first = today - timedelta(days=days - 1)
    rows = db.execute(
        select(Operation.at, Operation.kind, Operation.result, Operation.duration_ms).where(
            Operation.at >= history.local_midnight(first), Operation.kind != "login"
        )
    ).all()
    by_day = {first + timedelta(days=i): defaultdict(int) for i in range(days)}
    durations: dict[str, list[int]] = defaultdict(list)
    fields = {"read": "reads", "wake": "wakes", "command": "commands"}
    for at, kind, result, duration in rows:
        counts = by_day.get(_local_day(at))
        if counts is None:
            continue
        counts[fields[kind]] += 1
        if result == "failed":
            counts[f"{fields[kind]}_failed"] += 1
        elif result == "success" and duration is not None:
            durations[kind].append(duration)
    return Activity(
        days=[ActivityDay(day=day, **counts) for day, counts in by_day.items()],
        average_wake_ms=_mean(durations["wake"]),
        average_command_ms=_mean(durations["command"]),
    )


def _mean(values: list[int]) -> int | None:
    return round(fmean(values)) if values else None


def car_days(db: Session, vehicle_id: int, days: int) -> list[CarDay]:
    first = history.local_today() - timedelta(days=days - 1)
    result = {day: CarDay(day=day) for day in (first + timedelta(days=i) for i in range(days))}
    levels = db.execute(
        select(VehicleStatus.timestamp, VehicleStatus.battery_12v_level).where(
            VehicleStatus.vehicle_id == vehicle_id,
            VehicleStatus.timestamp >= history.local_midnight(first),
            VehicleStatus.battery_12v_level.is_not(None),
        )
    )
    for timestamp, level in levels:
        item = result.get(_local_day(timestamp))
        if item and (item.battery_12v is None or level < item.battery_12v):
            item.battery_12v = level
    for row in history.driving_days(db, vehicle_id, first):
        if item := result.get(row.day):
            item.distance_km = round(row.distance_km, 1)
            if row.distance_km >= history.MIN_DISTANCE_KM:
                item.per_100_km = history.per_100_km([row])
    config = vehicle_settings.get_config(db, vehicle_id)
    for session in history.charge_sessions(db, vehicle_id, config, first):
        if item := result.get(_local_day(session.ended_at.replace(tzinfo=None))):
            item.charged_kwh = round(item.charged_kwh + session.energy_kwh, 1)
            item.cost = round(item.cost + (session.cost or 0), 2)
    return list(result.values())


# ----------------------------------------------------------------------
# Journal complet
# ----------------------------------------------------------------------
def journal(
    db: Session,
    kinds: set[str],
    failed_only: bool,
    since: date | None,
    until: date | None,
    before: datetime | None,
    limit: int,
) -> JournalPage:
    """Fusionne les opérations et les événements, du plus récent au plus ancien."""
    lower = history.local_midnight(since) if since else None
    upper = history.local_midnight(until + timedelta(days=1)) if until else None
    if before:
        if before.tzinfo:
            before = before.astimezone(UTC).replace(tzinfo=None)
        upper = min(upper, before) if upper else before

    entries: list[JournalEntry] = []
    wanted_operations = kinds & set(OPERATION_KINDS)
    if wanted_operations:
        query = select(Operation).where(Operation.kind.in_(wanted_operations))
        if failed_only:
            query = query.where(Operation.result == "failed")
        query = _between(query, Operation.at, lower, upper)
        rows = db.scalars(query.order_by(Operation.at.desc()).limit(limit + 1))
        entries += [_from_operation(row) for row in rows]
    wanted_events = kinds - set(OPERATION_KINDS)
    if failed_only:
        wanted_events &= {"error"}
    if wanted_events:
        query = select(Event).where(Event.kind.in_(wanted_events))
        query = _between(
            query,
            Event.at,
            lower and lower.replace(tzinfo=UTC),
            upper and upper.replace(tzinfo=UTC),
        )
        rows = db.scalars(query.order_by(Event.at.desc()).limit(limit + 1))
        entries += [
            JournalEntry(
                id=f"e{row.id}",
                at=row.at,
                kind=row.kind,
                vehicle_id=row.vehicle_id,
                message=row.message,
                source="auto",
            )
            for row in rows
        ]
    entries.sort(key=lambda entry: entry.at, reverse=True)
    more = len(entries) > limit
    entries = entries[:limit]
    return JournalPage(entries=entries, next_before=entries[-1].at if more else None)


def _between(query, column, lower: datetime | None, upper: datetime | None):
    if lower:
        query = query.where(column >= lower)
    if upper:
        query = query.where(column < upper)
    return query


def _from_operation(row: Operation) -> JournalEntry:
    return JournalEntry(
        id=f"o{row.id}",
        at=row.at,
        kind=row.kind,
        vehicle_id=row.vehicle_id,
        name=row.name,
        message=row.error,
        source=row.source,
        result=row.result,
        duration_ms=row.duration_ms,
    )


# ----------------------------------------------------------------------
# Véhicules et appareils
# ----------------------------------------------------------------------
def list_vehicles(db: Session) -> list[AdminVehicle]:
    readings = {
        vehicle_id: (count, first)
        for vehicle_id, count, first in db.execute(
            select(
                VehicleStatus.vehicle_id, func.count(), func.min(VehicleStatus.timestamp)
            ).group_by(VehicleStatus.vehicle_id)
        )
    }
    result = []
    for row in db.scalars(select(Vehicle).order_by(Vehicle.id)):
        count, first = readings.get(row.id, (0, None))
        result.append(
            AdminVehicle(
                id=row.id,
                nickname=row.nickname,
                vin_end=row.vin[-4:] if row.vin else None,
                linked=row.external_id is not None,
                is_active=row.is_active,
                readings=count,
                first_reading_at=first,
            )
        )
    return result


def list_devices(db: Session) -> list[Device]:
    """Sans l'adresse complète : elle suffirait à identifier l'appareil chez Google."""
    return [
        Device(
            id=row.id,
            label=row.label or "Appareil",
            service=urlsplit(row.endpoint).hostname or "",
            created_at=row.created_at,
            last_sent_at=row.last_sent_at,
        )
        for row in db.scalars(select(PushSubscription).order_by(PushSubscription.id))
    ]


# ----------------------------------------------------------------------
# Exportation
# ----------------------------------------------------------------------
EXPORTED: tuple[tuple[type[Base], set[str]], ...] = (
    (Vehicle, set()),
    # La réponse brute de Hyundai répète ces données, en beaucoup plus lourd.
    (VehicleStatus, {"raw_payload"}),
    (DailyDriving, set()),
    (Trip, set()),
    (Prediction, set()),
    (VehicleSettings, {"state"}),
    (Event, set()),
    (Operation, {"action_id"}),
    (Recall, set()),
    (RecallCheck, set()),
    (MaintenanceItem, set()),
    (TireSet, set()),
    (MaintenanceEntry, set()),
    (FamilyAccess, {"key_hash"}),
    (ParkingSpot, {"action_hash"}),
    (CarWash, set()),
    (PublicCharge, set()),
    # Les fichiers sont à part, dans leur dossier.
    (ChargeReceipt, {"data"}),
    (MaintenanceReceipt, {"data"}),
)
RECEIPTS = (("recus", ChargeReceipt), ("factures", MaintenanceReceipt))


def export(db: Session) -> bytes:
    """Archive ZIP, un fichier JSON par table. Sans clé ni abonnement aux alertes."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for model, hidden in EXPORTED:
            columns = [c for c in model.__table__.columns if c.name not in hidden]
            rows = db.execute(select(*columns).order_by(*model.__table__.primary_key.columns))
            content = [dict(row._mapping) for row in rows]
            archive.writestr(
                f"{model.__tablename__}.json",
                json.dumps(content, default=str, ensure_ascii=False, indent=1),
            )
        for folder, model in RECEIPTS:
            [key] = model.__table__.primary_key.columns
            # Un fichier à la fois en mémoire
            for row_id in db.scalars(select(key)).all():
                kind, data = db.execute(
                    select(model.content_type, model.data).where(key == row_id)
                ).one()
                archive.writestr(f"{folder}/{row_id}.{receipts.EXTENSIONS[kind]}", data)
    return out.getvalue()
