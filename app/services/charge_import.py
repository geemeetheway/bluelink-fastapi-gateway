# app/services/charge_import.py
"""
Les transactions d'un réseau de bornes deviennent des paiements, sans doublon.

Le même calcul sert à montrer et à enregistrer. Le fichier n'est pas conservé : il ne
reste que les paiements, et l'empreinte de chaque ligne, pour la reconnaître si elle
revient dans un autre fichier.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models.public_charge import PublicCharge
from app.schemas.charge_import import ImportChoice, ImportLine, ImportReport
from app.schemas.history import ChargeSession
from app.schemas.public_charge import PublicChargeWrite
from app.services import history, public_charges, vehicle_settings
from app.services.transaction_file import (
    Columns,
    Moment,
    Table,
    day_comes_first,
    guess_columns,
    parse_date,
    parse_number,
    parse_time,
    read_table,
    says_utc,
)

# Un paiement inscrit à la main porte l'heure de la fin; le fichier, celle du début.
SAME_BY_HAND = timedelta(hours=12)
SAME_MINUTE = timedelta(minutes=1)


class NotReady(Exception):
    """Il manque une réponse de la personne avant d'enregistrer."""


def run(db: Session, vehicle_id: int, data: bytes, choice: ImportChoice) -> ImportReport:
    """Ce que le fichier contient. Enregistré seulement si `choice.save`."""
    table = read_table(data)
    if choice.start is None and choice.cost is None:
        columns = guess_columns(table)
        utc = columns.start is not None and says_utc(table.header[columns.start])
    else:
        names = ("start", "time", "cost", "energy", "place")
        columns = Columns(**choice.model_dump(include=set(names)))
        utc = choice.utc
        if any(i is not None and i >= len(table.header) for i in asdict(columns).values()):
            raise NotReady("Cette colonne n'existe pas dans ce fichier.")

    report = ImportReport(
        header=table.header,
        example=table.rows[0][1],
        **asdict(columns),
        utc=utc,
        day_first=None,
        unsure_date=None,
        lines=[],
        batch=None,
    )
    if columns.start is None or columns.cost is None:
        if choice.save:
            raise NotReady("Choisis la colonne de la date et celle du montant.")
        return report
    report.day_first, report.unsure_date = day_comes_first(
        table.column(columns.start), history.local_today()
    )
    if choice.day_first is not None:
        report.day_first = choice.day_first
    if report.day_first is None and choice.save:
        raise NotReady("Choisis l'ordre du jour et du mois.")

    day_first = report.day_first is not False
    lines, keys = _read_lines(table, columns, day_first, utc)
    _compare(db, vehicle_id, lines, keys)
    report.lines = lines
    if choice.save:
        report.batch = _save(db, vehicle_id, lines, keys, choice.network)
    return report


def undo(db: Session, vehicle_id: int, batch: int) -> int:
    found = db.execute(
        delete(PublicCharge).where(
            PublicCharge.vehicle_id == vehicle_id, PublicCharge.import_batch == batch
        )
    )
    db.commit()
    return found.rowcount


# ----------------------------------------------------------------------
# Lire chaque ligne
# ----------------------------------------------------------------------
def _read_lines(
    table: Table, columns: Columns, day_first: bool, utc: bool
) -> tuple[list[ImportLine], list[str]]:
    costs = [parse_number(text) for text in table.column(columns.cost)]
    # Un réseau peut écrire ses débits en négatif. Mêlés, les négatifs sont des crédits.
    amounts = [cost for cost in costs if cost]
    sign = -1 if amounts and max(amounts) < 0 else 1
    in_wh = columns.energy is not None and _is_wh(table, columns.energy)
    lines, keys = [], []
    for (number, cells), cost in zip(table.rows, costs, strict=True):
        line = ImportLine(line=number, state="skipped")
        lines.append(line)
        keys.append(hashlib.sha256("\x1f".join(cells).encode()).hexdigest())

        moment = parse_date(cells[columns.start], day_first)
        if moment is None:
            line.reason = "Date illisible."
            continue
        clock = moment.time
        if columns.time is not None:
            clock = parse_time(cells[columns.time]) or clock
        line.at, line.has_time = _in_utc(moment, clock, utc), clock is not None
        if columns.place is not None:
            line.place = cells[columns.place][:200] or None
        if columns.energy is not None:
            energy = parse_number(cells[columns.energy])
            if energy:
                line.energy_kwh = round(energy / 1000 if in_wh else energy, 3)
        if cost is None:
            line.reason = "Montant illisible."
            continue
        line.cost = round(cost * sign, 2) + 0.0
        line.reason = _problem(line, has_energy=columns.energy is not None)
        if line.reason is None:
            line.state = "new"
    return lines, keys


def _is_wh(table: Table, index: int) -> bool:
    texts = [table.header[index], *table.column(index)[:20]]
    joined = " ".join(texts).lower()
    return "wh" in joined and "kwh" not in joined


def _in_utc(moment: Moment, clock, utc: bool) -> datetime:
    at = datetime.combine(moment.day, clock or datetime.min.time().replace(hour=12))
    zone = moment.zone or (UTC if utc else history.local_zone())
    return at.replace(tzinfo=zone).astimezone(UTC)


def _problem(line: ImportLine, has_energy: bool) -> str | None:
    """Pourquoi cette ligne n'est pas une recharge payée."""
    if line.at > datetime.now(UTC) + timedelta(hours=1):
        return "Date dans le futur."
    if line.cost < 0:
        return "Remboursement ou crédit."
    if has_energy and not line.energy_kwh:
        return "Montant sans énergie." if line.cost else "Ni énergie, ni montant."
    try:
        PublicChargeWrite(at=line.at, cost=line.cost, energy_kwh=line.energy_kwh)
    except ValidationError:
        return "Montant ou énergie impossible."
    return None


# ----------------------------------------------------------------------
# Comparer avec ce qui est déjà connu
# ----------------------------------------------------------------------
def _compare(db: Session, vehicle_id: int, lines: list[ImportLine], keys: list[str]) -> None:
    fresh = [(line, key) for line, key in zip(lines, keys, strict=True) if line.state == "new"]
    if not fresh:
        return
    payments = db.scalars(select(PublicCharge).where(PublicCharge.vehicle_id == vehicle_id))
    left = {payment.id: payment for payment in payments}
    by_key = {p.import_key: p.id for p in left.values() if p.import_key}
    config = vehicle_settings.get_config(db, vehicle_id)
    oldest = min(line.at for line, _ in fresh) - timedelta(days=1)
    sessions = history.charge_sessions(
        db, vehicle_id, config, oldest.astimezone(history.local_zone()).date()
    )

    # D'abord les lignes reconnues à coup sûr, pour que leur paiement ne serve qu'à elles
    seen = set()
    for line, key in fresh:
        if key in by_key:
            line.state = "known"
            left.pop(by_key[key], None)
        elif key in seen:
            line.state, line.reason = "known", "En double dans le fichier."
        seen.add(key)

    for line, _ in fresh:
        if line.state != "new":
            continue
        if not line.has_time:
            _borrow_time(line, sessions)
        if twin := _same_payment(line, left.values()):
            line.state = "known"
            del left[twin.id]
        elif _at_home(line, sessions):
            line.state = "home"
        elif (session := public_charges.find(sessions, line.at)) is not None:
            by_hand = [
                c for c in session.charges if c.id in left and not left[c.id].import_key
            ]
            line.detected = session.from_level is not None
            if by_hand:
                line.state, line.by_hand = "conflict", by_hand[0].cost


def _same_payment(line: ImportLine, payments) -> PublicCharge | None:
    """Même montant, au même moment. L'empreinte a pu changer : autre colonne, autre langue."""
    at = line.at.replace(tzinfo=None)
    close = [
        (abs(payment.at - at), payment.id, payment)
        for payment in payments
        if abs(payment.cost - line.cost) < 0.005
        and abs(payment.at - at) <= (SAME_MINUTE if payment.import_key else SAME_BY_HAND)
    ]
    return min(close)[2] if close else None


def _at_home(line: ImportLine, sessions: list[ChargeSession]) -> bool:
    return any(s.at_home and s.started_at <= line.at <= s.ended_at for s in sessions)


def _borrow_time(line: ImportLine, sessions: list[ChargeSession]) -> None:
    """Sans heure dans le fichier : celle de la recharge publique de ce jour, s'il y en a."""
    zone = history.local_zone()
    day = line.at.astimezone(zone).date()
    that_day = [
        session
        for session in sessions
        if session.at_home is not True
        and session.from_level is not None
        and session.started_at.astimezone(zone).date() <= day
        and session.ended_at.astimezone(zone).date() >= day
    ]
    if that_day:
        energy = line.energy_kwh or 0
        line.at = min(that_day, key=lambda s: abs(s.energy_kwh - energy)).ended_at


# ----------------------------------------------------------------------
# Enregistrer
# ----------------------------------------------------------------------
def _save(
    db: Session, vehicle_id: int, lines: list[ImportLine], keys: list[str], network: str
) -> int | None:
    added = [(line, key) for line, key in zip(lines, keys, strict=True) if line.state == "new"]
    if not added:
        return None
    last = db.scalar(
        select(func.max(PublicCharge.import_batch)).where(
            PublicCharge.vehicle_id == vehicle_id
        )
    )
    batch = (last or 0) + 1
    for line, key in added:
        db.add(
            PublicCharge(
                vehicle_id=vehicle_id,
                at=line.at.replace(tzinfo=None),
                cost=line.cost,
                energy_kwh=line.energy_kwh,
                network=network,
                note=line.place,
                import_key=key,
                import_batch=batch,
            )
        )
    db.commit()
    return batch
