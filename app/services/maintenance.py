# app/services/maintenance.py
"""
Entretien et pneus. Rien n'est enregistré en double : la prochaine échéance se
déduit du carnet, et les kilomètres de chaque jeu de pneus se déduisent des poses
et de l'odomètre. Corriger une ligne du carnet corrige donc tout le reste.
"""

from __future__ import annotations

import csv
import io
from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.maintenance import (
    MaintenanceEntry,
    MaintenanceItem,
    MaintenanceReceipt,
    TireSet,
)
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import MaintenanceWatch
from app.schemas.maintenance import (
    EntryRead,
    EntryWrite,
    ItemRead,
    ItemWrite,
    MaintenanceOverview,
    Suggestion,
    TireChange,
    TireSetRead,
    TireSetWrite,
)
from app.services import history, transport_canada
from app.services.reports import MONTHS, whole

SOON_KM = 1000
SOON = timedelta(days=30)

# Au Québec : pneus d'hiver du 1er décembre au 15 mars inclusivement.
# https://www.quebec.ca/transports/circulation-securite-routiere/periode-hivernale/pneus-hiver
WINTER_LAW_START = (12, 1)
WINTER_LAW_END = (3, 15)
LAW_IS_NEAR = timedelta(days=7)

# Odomètre : écart admis avec les relevés, et de quoi repérer un chiffre de trop.
TOLERANCE_KM = 2
MAX_KM_PER_DAY = 2000

# Manuel de l'Ioniq 5 2024, édition américaine : le seul tableau complet accessible.
# L'édition canadienne peut différer, ce que l'écran précise.
# https://ownersmanual.hyundai.com/full_webhelp/NE1/2024/en_US/id638b3ce41d6.html
SUGGESTIONS = (
    Suggestion(name="Permutation des pneus", every_km=13_000, every_months=12),
    Suggestion(name="Inspection annuelle", every_km=13_000, every_months=12),
    Suggestion(name="Filtre à air de l'habitacle", every_km=26_000, every_months=24),
    Suggestion(
        name="Liquide de refroidissement à faible conductivité",
        every_km=60_000,
        every_months=36,
    ),
    Suggestion(name="Liquide de frein", every_km=78_000, every_months=48),
    Suggestion(
        name="Liquide de refroidissement standard",
        every_km=200_000,
        every_months=120,
        note="Premier remplacement. Ensuite : tous les 40 000 km ou 24 mois.",
    ),
)


class Refused(Exception):
    """Une valeur qui contredit les relevés ou le carnet."""


# ----------------------------------------------------------------------
# Lecture
# ----------------------------------------------------------------------
def _all(db: Session, model, vehicle_id: int) -> list:
    return list(
        db.scalars(select(model).where(model.vehicle_id == vehicle_id).order_by(model.id))
    )


def _entries(db: Session, vehicle_id: int) -> list[MaintenanceEntry]:
    """Du plus ancien au plus récent."""
    rows = _all(db, MaintenanceEntry, vehicle_id)
    return sorted(rows, key=_when)


def _when(entry: MaintenanceEntry) -> tuple:
    return entry.done_on, entry.odometer_km, entry.id or 0


def _readings(vehicle_id: int):
    return select(VehicleStatus.timestamp, VehicleStatus.odometer_km).where(
        VehicleStatus.vehicle_id == vehicle_id, VehicleStatus.odometer_km.is_not(None)
    )


def _odometer(db: Session, vehicle_id: int, entries: list[MaintenanceEntry]) -> int | None:
    """Le dernier relevé, ou une ligne du carnet plus récente que lui."""
    latest = db.execute(
        _readings(vehicle_id).order_by(VehicleStatus.timestamp.desc()).limit(1)
    ).first()
    known = [entry.odometer_km for entry in entries]
    if latest:
        known.append(round(latest.odometer_km))
    return max(known, default=None)


def overview(
    db: Session, vehicle: Vehicle, rule: MaintenanceWatch, today: date
) -> MaintenanceOverview:
    entries = _entries(db, vehicle.id)
    odometer = _odometer(db, vehicle.id, entries)
    items = [
        _read_item(item, entries, odometer, today)
        for item in _all(db, MaintenanceItem, vehicle.id)
    ]
    tires = _read_tires(_all(db, TireSet, vehicle.id), entries, odometer)
    return MaintenanceOverview(
        odometer_km=odometer,
        items=sorted(items, key=lambda item: -item.used),
        tires=tires,
        tire_change=_tire_change(tires, rule, today),
        log=_read_log(db, vehicle.id, entries),
        suggestions=_suggestions(vehicle, items),
    )


def _read_log(
    db: Session, vehicle_id: int, entries: list[MaintenanceEntry]
) -> list[EntryRead]:
    receipts = dict(
        db.execute(
            select(MaintenanceReceipt.entry_id, MaintenanceReceipt.content_type)
            .join(MaintenanceEntry)
            .where(MaintenanceEntry.vehicle_id == vehicle_id)
        ).all()
    )
    return [
        EntryRead.model_validate(entry).model_copy(update={"receipt": receipts.get(entry.id)})
        for entry in reversed(entries)
    ]


def _suggestions(vehicle: Vehicle, items: list[ItemRead]) -> list[Suggestion]:
    model = vehicle.model or ""
    if (
        vehicle.model_year != 2024
        or not transport_canada.same_model("IONIQ 5", model)
        or "N" in model.upper().split()
    ):
        return []
    known = {item.name.casefold() for item in items}
    return [s for s in SUGGESTIONS if s.name.casefold() not in known]


def add_months(day: date, months: int) -> date:
    """Le 31 janvier plus un mois donne le dernier jour de février."""
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def _read_item(
    item: MaintenanceItem,
    entries: list[MaintenanceEntry],
    odometer: int | None,
    today: date,
) -> ItemRead:
    done = [entry for entry in entries if entry.item_id == item.id]
    last_on, last_km = (
        (done[-1].done_on, done[-1].odometer_km) if done else (item.since_on, item.since_km)
    )
    due_km = remaining = due_on = None
    used = [0.0]
    late = soon = False
    if item.every_km:
        due_km = last_km + item.every_km
        if odometer is not None:
            remaining = due_km - odometer
            used.append(1 - remaining / item.every_km)
            late, soon = remaining <= 0, remaining <= SOON_KM
    if item.every_months:
        due_on = add_months(last_on, item.every_months)
        used.append((today - last_on) / (due_on - last_on))
        late, soon = late or due_on <= today, soon or due_on - today <= SOON
    return ItemRead(
        id=item.id,
        name=item.name,
        every_km=item.every_km,
        every_months=item.every_months,
        since_on=item.since_on,
        since_km=item.since_km,
        note=item.note,
        last_on=last_on,
        last_km=last_km,
        due_on=due_on,
        due_km=due_km,
        remaining_km=remaining,
        state="late" if late else "soon" if soon else "ok",
        used=round(min(1.0, max(used)), 3),
    )


# ----------------------------------------------------------------------
# Pneus
# ----------------------------------------------------------------------
def _mounts(entries: list[MaintenanceEntry]) -> list[MaintenanceEntry]:
    return [entry for entry in entries if entry.tire_set_id is not None]


def _read_tires(
    sets: list[TireSet], entries: list[MaintenanceEntry], odometer: int | None
) -> list[TireSetRead]:
    """Chaque jeu roule de sa pose jusqu'à la pose suivante, ou jusqu'à maintenant."""
    mounts = _mounts(entries)
    km = {tires.id: tires.start_km for tires in sets}
    ends = [*(mount.odometer_km for mount in mounts[1:]), odometer]
    for mount, end in zip(mounts, ends, strict=False):
        km[mount.tire_set_id] += max(0, end - mount.odometer_km)
    last = {mount.tire_set_id: mount.done_on for mount in mounts}
    current = mounts[-1].tire_set_id if mounts else None
    return sorted(
        (
            TireSetRead(
                id=tires.id,
                name=tires.name,
                season=tires.season,
                start_km=tires.start_km,
                retired=tires.retired,
                km=km[tires.id],
                mounted=tires.id == current,
                mounted_on=last.get(tires.id),
            )
            for tires in sets
        ),
        key=lambda tires: (not tires.mounted, tires.retired, tires.id),
    )


def _tire_change(
    tires: list[TireSetRead], rule: MaintenanceWatch, today: date
) -> TireChange | None:
    mounted = next((t for t in tires if t.mounted), None)
    if mounted is None or mounted.season == "all_year":
        return None

    def on(month_day: str) -> date:
        return date.fromisoformat(f"{today.year}-{month_day}")

    law_start = date(today.year, *WINTER_LAW_START)
    law_ends = date(today.year, *WINTER_LAW_END)
    if mounted.season == "summer" and (today >= on(rule.winter_on) or today <= law_ends):
        late = today <= law_ends or today >= law_start - LAW_IS_NEAR
        return TireChange(to="winter", state="late" if late else "soon")
    if mounted.season == "winter" and on(rule.summer_on) <= today < on(rule.winter_on):
        return TireChange(to="summer", state="soon")
    return None


# ----------------------------------------------------------------------
# Écriture
# ----------------------------------------------------------------------
def save_item(
    db: Session, vehicle_id: int, item: MaintenanceItem | None, payload: ItemWrite
) -> None:
    _check_reading(db, vehicle_id, payload.since_on, payload.since_km)
    item = item or MaintenanceItem(vehicle_id=vehicle_id)
    _write(db, item, payload.model_dump())


def save_tires(
    db: Session, vehicle_id: int, tires: TireSet | None, payload: TireSetWrite
) -> None:
    if tires and payload.retired:
        mounts = _mounts(_entries(db, vehicle_id))
        if mounts and mounts[-1].tire_set_id == tires.id:
            raise Refused("Ces pneus sont sur la voiture : pose d'abord un autre jeu.")
    _write(db, tires or TireSet(vehicle_id=vehicle_id), payload.model_dump())


def delete_tires(db: Session, tires: TireSet) -> None:
    if any(m.tire_set_id == tires.id for m in _mounts(_entries(db, tires.vehicle_id))):
        raise Refused("Ce jeu est au carnet : retire-le plutôt que de l'effacer.")
    db.delete(tires)
    db.commit()


def save_entry(
    db: Session, vehicle_id: int, entry: MaintenanceEntry | None, payload: EntryWrite
) -> None:
    title = payload.title
    if payload.item_id is not None:
        title = _owned(db, MaintenanceItem, payload.item_id, vehicle_id).name
    _check_reading(db, vehicle_id, payload.done_on, payload.odometer_km)
    if payload.tire_set_id is not None:
        tires = _owned(db, TireSet, payload.tire_set_id, vehicle_id)
        title = f"Pose : {tires.name}"
        if tires.retired and not (entry and entry.tire_set_id == tires.id):
            raise Refused("Ce jeu est retiré.")
        others = [m for m in _mounts(_entries(db, vehicle_id)) if m is not entry]
        _check_mount(others, payload)
    entry = entry or MaintenanceEntry(vehicle_id=vehicle_id)
    _write(db, entry, {**payload.model_dump(), "title": title})


def save_receipt(db: Session, entry: MaintenanceEntry, content_type: str, data: bytes) -> None:
    receipt = db.get(MaintenanceReceipt, entry.id) or MaintenanceReceipt(entry_id=entry.id)
    _write(db, receipt, {"content_type": content_type, "data": data})


def _owned(db: Session, model, key: int, vehicle_id: int):
    row = db.get(model, key)
    if row is None or row.vehicle_id != vehicle_id:
        raise Refused("Cet entretien ou ce jeu de pneus n'existe plus.")
    return row


def _write(db: Session, row, values: dict) -> None:
    for name, value in values.items():
        setattr(row, name, value)
    db.add(row)
    db.commit()


def _check_reading(db: Session, vehicle_id: int, day: date, km: int) -> None:
    """
    Les relevés d'avant et d'après encadrent l'odomètre de ce jour-là : une faute
    de frappe fausserait les échéances et les pneus.
    """
    if day > history.local_today():
        raise Refused("La date est dans le futur.")
    readings = _readings(vehicle_id)
    moment = VehicleStatus.timestamp
    start = history.local_midnight(day)
    end = history.local_midnight(day + timedelta(days=1))
    before = db.execute(
        readings.where(moment < start).order_by(moment.desc()).limit(1)
    ).first()
    after = db.execute(readings.where(moment >= end).order_by(moment).limit(1)).first()
    if before and km < before.odometer_km - TOLERANCE_KM:
        raise Refused(f"Ce jour-là, l'odomètre était déjà à {whole(before.odometer_km)} km.")
    if after and km > after.odometer_km + TOLERANCE_KM:
        raise Refused(
            f"L'odomètre n'était pas encore à {whole(km)} km : il indiquait "
            f"{whole(after.odometer_km)} km plus tard."
        )
    latest = db.execute(readings.order_by(moment.desc()).limit(1)).first()
    if latest and not after:
        days = max(0, (end - latest.timestamp).days) + 1
        if km > latest.odometer_km + days * MAX_KM_PER_DAY:
            raise Refused(
                f"Vérifie l'odomètre : le dernier relevé est à {whole(latest.odometer_km)} km."
            )


def _check_mount(others: list[MaintenanceEntry], new: EntryWrite) -> None:
    before = [
        m for m in others if (m.done_on, m.odometer_km) <= (new.done_on, new.odometer_km)
    ]
    after = others[len(before) :]
    if any(m.odometer_km > new.odometer_km for m in before) or any(
        m.odometer_km < new.odometer_km for m in after
    ):
        raise Refused("La date et l'odomètre contredisent une autre pose de pneus.")
    neighbours = [*before[-1:], *after[:1]]
    if any(m.tire_set_id == new.tire_set_id for m in neighbours):
        raise Refused("Ce jeu était déjà posé à ce moment-là.")


# ----------------------------------------------------------------------
# Alertes et export
# ----------------------------------------------------------------------
def reminders(
    db: Session, vehicle: Vehicle, rule: MaintenanceWatch, today: date
) -> dict[str, tuple[str, str]]:
    """
    Ce qui mérite une alerte : clé, signature, texte. La signature change quand
    l'échéance approche, puis quand elle est atteinte, et à chaque nouveau cycle.
    """
    found = overview(db, vehicle, rule, today)
    result = {}
    for item in found.items:
        if item.state != "ok":
            signature = "|".join(
                str(part)
                for part in (
                    item.last_on,
                    item.last_km,
                    item.every_km,
                    item.every_months,
                    item.state,
                )
            )
            result[f"item:{item.id}"] = signature, f"{item.name} : {_when_due(item, today)}."
    if found.tire_change:
        to, state = found.tire_change.to, found.tire_change.state
        # L'hiver commencé en décembre garde son année jusqu'en mars.
        season = today.year - (to == "winter" and today.month <= WINTER_LAW_END[0])
        result["tires"] = f"{to}|{season}|{state}", _TIRE_TEXTS[to, state]
    return result


_TIRE_TEXTS = {
    ("winter", "soon"): "C'est le temps de prévoir la pose des pneus d'hiver, obligatoires "
    "au Québec dès le 1er décembre.",
    ("winter", "late"): "Les pneus d'hiver ne sont pas posés. Ils sont obligatoires au "
    "Québec du 1er décembre au 15 mars.",
    ("summer", "soon"): "C'est le temps de remettre les pneus d'été.",
}


def _when_due(item: ItemRead, today: date) -> str:
    parts = []
    if item.state == "late":
        if item.remaining_km is not None and item.remaining_km <= 0:
            over = -item.remaining_km
            parts.append(f"dépassé de {whole(over)} km" if over else "à faire maintenant")
        if item.due_on and item.due_on <= today:
            parts.append(f"à faire depuis le {long_date(item.due_on)}")
        return ", ".join(parts)
    if item.remaining_km is not None:
        parts.append(f"dans {whole(item.remaining_km)} km")
    if item.due_on:
        parts.append(f"d'ici le {long_date(item.due_on)}")
    return " ou ".join(parts)


def long_date(day: date) -> str:
    return f"{'1er' if day.day == 1 else day.day} {MONTHS[day.month - 1]} {day.year}"


def to_csv(db: Session, vehicle_id: int) -> str:
    """Format attendu par Excel en français : point-virgule et virgule décimale."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(("Date", "Odomètre (km)", "Travail", "Coût ($)", "Note"))
    for entry in reversed(_entries(db, vehicle_id)):
        cost = "" if entry.cost is None else f"{entry.cost:.2f}".replace(".", ",")
        writer.writerow(
            (
                entry.done_on.isoformat(),
                entry.odometer_km,
                _plain(entry.title),
                cost,
                _plain(entry.note or ""),
            )
        )
    return "\ufeff" + out.getvalue()


def _plain(text: str) -> str:
    """Un texte qui commence ainsi serait lu par Excel comme une formule."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text
