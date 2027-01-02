# app/services/resale.py
"""
Dossier de revente : ce que l'acheteur peut savoir de la voiture.

Seules les données choisies ici sont remises à la mise en page. Les positions, les
trajets, les bornes, les coûts et les notes n'y passent pas.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.maintenance import MaintenanceReceipt
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import BatteryHealth, ChargeSession, VehicleConfig
from app.schemas.maintenance import EntryRead, MaintenanceOverview
from app.schemas.recall import RecallOverview
from app.schemas.resale import ResaleChoice
from app.services import battery_health, history, maintenance, recalls

# Une auto stationnée peut rester quelques jours sans rien envoyer.
GAP = timedelta(days=7)
LEVELS = (80, 90, 100)


@dataclass(frozen=True)
class Gap:
    """Entre deux relevés trop éloignés. `km` : distance faite pendant ce temps."""

    first: date
    last: date
    km: int | None


@dataclass(frozen=True)
class Place:
    sessions: int
    energy_kwh: float


@dataclass(frozen=True)
class Charging:
    home: Place
    public: Place
    unknown: Place
    # Nombre de recharges arrêtées au plus à chaque niveau de LEVELS
    levels: tuple[int, ...]

    @property
    def sessions(self) -> int:
        return self.home.sessions + self.public.sessions + self.unknown.sessions


@dataclass(frozen=True)
class Document:
    entry: EntryRead
    content_type: str
    data: bytes


@dataclass(frozen=True)
class Resale:
    """Une partie nulle n'a pas été demandée."""

    model: str | None
    model_year: int | None
    vin: str | None
    prepared_on: date
    # Premier et dernier relevés. Nul : aucun.
    period: tuple[date, date] | None
    gaps: list[Gap]
    odometer: int | None
    kilometres: list[tuple[date, float]] | None
    battery: BatteryHealth | None
    charging: Charging | None
    maintenance: MaintenanceOverview | None
    recalls: RecallOverview | None
    documents: list[Document]


def collect(
    db: Session, vehicle: Vehicle, config: VehicleConfig, choice: ResaleChoice, now: datetime
) -> Resale:
    today = now.astimezone(history.local_zone()).date()
    days = _last_of_each_day(db, vehicle.id)
    period = (days[0][0], days[-1][0]) if days else None
    upkeep = _without_details(maintenance.overview(db, vehicle, config.maintenance, today))
    target = recalls.target_of(vehicle, config.recalls)
    wanted = set(choice.section)
    since = period[0] if period else today
    return Resale(
        model=vehicle.model,
        model_year=vehicle.model_year,
        vin=vehicle.vin if choice.vin else None,
        prepared_on=today,
        period=period,
        gaps=find_gaps(days, today),
        odometer=upkeep.odometer_km,
        kilometres=[(day, km) for day, km in days if km is not None]
        if "kilometres" in wanted
        else None,
        battery=battery_health.battery_health(db, vehicle.id, config, (today - since).days + 1)
        if "battery" in wanted
        else None,
        charging=summarize(history.charge_sessions(db, vehicle.id, config, since))
        if "charging" in wanted
        else None,
        maintenance=upkeep if "maintenance" in wanted else None,
        recalls=recalls.overview(db, vehicle.id, target, now) if "recalls" in wanted else None,
        documents=list(_documents(db, upkeep.log))
        if choice.receipts and "maintenance" in wanted
        else [],
    )


def _without_details(upkeep: MaintenanceOverview) -> MaintenanceOverview:
    """Ni coût ni note : il y écrit ce qu'il veut, comme le nom ou l'adresse du garage."""
    log = [entry.model_copy(update={"cost": None, "note": None}) for entry in upkeep.log]
    return upkeep.model_copy(update={"log": log, "items": []})


def _last_of_each_day(db: Session, vehicle_id: int) -> list[tuple[date, float | None]]:
    """Chaque journée qui a un relevé, et le dernier odomètre connu ce jour-là."""
    zone = history.local_zone()
    days: dict[date, float | None] = {}
    for at, km in db.execute(
        select(VehicleStatus.timestamp, VehicleStatus.odometer_km)
        .where(VehicleStatus.vehicle_id == vehicle_id)
        .order_by(VehicleStatus.timestamp)
    ):
        day = at.replace(tzinfo=UTC).astimezone(zone).date()
        days[day] = days.get(day) if km is None else km
    return list(days.items())


def find_gaps(days: list[tuple[date, float | None]], today: date) -> list[Gap]:
    """Les périodes de plus de sept jours sans relevé, jusqu'à aujourd'hui compris."""
    gaps = []
    known: float | None = None
    for (day, km), (following, next_km) in pairwise([*days, (today, None)]):
        known = known if km is None else km
        if following - day > GAP:
            driven = None if None in (known, next_km) else round(next_km - known)
            gaps.append(Gap(day, following, driven))
    return gaps


def summarize(sessions: list[ChargeSession]) -> Charging:
    def at(home: bool | None) -> Place:
        found = [s for s in sessions if s.at_home is home]
        return Place(len(found), sum(s.energy_kwh for s in found))

    ends = Counter(
        next(level for level in LEVELS if s.to_level <= level)
        for s in sessions
        if s.to_level is not None
    )
    return Charging(at(True), at(False), at(None), tuple(ends[level] for level in LEVELS))


def _documents(db: Session, log: list[EntryRead]) -> Iterator[Document]:
    for entry in log:
        if entry.receipt:
            receipt = db.get(MaintenanceReceipt, entry.id)
            yield Document(entry, receipt.content_type, receipt.data)
