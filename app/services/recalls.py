# app/services/recalls.py
"""
Rappels de sécurité, en deux questions à ne jamais confondre :
- le modèle est-il visé? Transports Canada répond, chaque semaine;
- cette voiture est-elle touchée? Seul Hyundai répond, par numéro de série.
  L'utilisateur va voir lui-même et note la réponse : le numéro de série n'est
  envoyé nulle part, ni écrit dans le journal.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import Enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.recall import Recall, RecallCheck
from app.db.models.vehicle import Vehicle
from app.db.session import get_or_create
from app.schemas.history import RecallWatch
from app.schemas.recall import RecallAnswer, RecallOverview, RecallRead
from app.services import transport_canada
from app.services.transport_canada import Unavailable

CHECK_EVERY = timedelta(days=7)
RETRY_AFTER = timedelta(hours=6)
# Une vérification demandée à la main ne repart pas aussitôt.
MANUAL_GAP = timedelta(minutes=1)
FAILING_AFTER = timedelta(days=30)
VIN_CHECK_EVERY = timedelta(days=182)
REPAIR_REMINDER = timedelta(days=30)

# Une vérification à la fois : la tâche de fond et le bouton peuvent se croiser.
_lock = threading.Lock()


@dataclass(frozen=True)
class Target:
    """Le modèle cherché."""

    model: str
    year: int

    def __str__(self) -> str:
        return f"{self.model} {self.year}"


class Outcome(Enum):
    OK = "ok"
    FAILED = "failed"
    # Un mois sans réussite vient de passer : il faut le dire, une fois.
    FAILING = "failing"


def target_of(vehicle: Vehicle, rule: RecallWatch) -> Target | None:
    model, year = rule.model or vehicle.model, rule.year or vehicle.model_year
    return Target(model, year) if model and year else None


def _utc(value: datetime | None) -> datetime | None:
    """SQLite rend des heures sans fuseau."""
    return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value


def _tracking(db: Session, vehicle_id: int) -> RecallCheck:
    return get_or_create(db, RecallCheck, vehicle_id, other_models=[])


def _read_tracking(db: Session, vehicle_id: int) -> RecallCheck:
    """Lire ne crée rien."""
    return db.get(RecallCheck, vehicle_id) or RecallCheck(other_models=[])


def _for_target(db: Session, vehicle_id: int, target: Target | None) -> list[Recall]:
    if target is None:
        return []
    query = select(Recall).where(
        Recall.vehicle_id == vehicle_id, Recall.model_year == target.year
    )
    found = [
        recall
        for recall in db.scalars(query)
        if transport_canada.same_model(target.model, recall.model)
    ]
    return sorted(found, key=lambda r: (r.day or date.min, r.number), reverse=True)


def _replacement(recall: Recall, recalls: list[Recall]) -> str | None:
    """
    Le rappel qui remplace celui-ci, s'il vise aussi cette voiture. Sinon l'ancien
    reste à suivre.
    """
    for other in recalls:
        if other is not recall and (
            recall.number in other.replaces or other.number == recall.replaced_by
        ):
            return other.number
    return None


def _active(recalls: list[Recall]) -> list[Recall]:
    return [recall for recall in recalls if _replacement(recall, recalls) is None]


def _unanswered(recalls: list[Recall]) -> list[Recall]:
    return [recall for recall in _active(recalls) if recall.answer is None]


def with_dash(number: str) -> str:
    return f"{number[:4]}-{number[4:]}"


# ----------------------------------------------------------------------
# Le modèle : Transports Canada
# ----------------------------------------------------------------------
def is_due(db: Session, vehicle_id: int, target: Target, now: datetime) -> bool:
    row = _read_tracking(db, vehicle_id)
    if row.target != str(target) or row.tried_at is None:
        return True
    complete = row.checked_at == row.tried_at and all(
        recall.issue for recall in _for_target(db, vehicle_id, target)
    )
    return now - _utc(row.tried_at) >= (CHECK_EVERY if complete else RETRY_AFTER)


def may_check_now(db: Session, vehicle_id: int, target: Target, now: datetime) -> bool:
    row = _read_tracking(db, vehicle_id)
    return (
        row.target != str(target)
        or row.tried_at is None
        or now - _utc(row.tried_at) >= MANUAL_GAP
    )


def check(db: Session, vehicle_id: int, target: Target, now: datetime) -> Outcome:
    """Un échec ne change rien aux rappels déjà connus."""
    now = now.astimezone(UTC)
    with _lock:
        row = _tracking(db, vehicle_id)
        db.refresh(row)
        if row.target != str(target):
            row.target = str(target)
            row.checked_at = row.tried_at = row.failing_since = None
            row.other_models = []
        last_try, row.tried_at = _utc(row.tried_at) or now, now
        db.commit()
        try:
            listed = transport_canada.list_recalls(target.year)
            found = [r for r in listed if transport_canada.same_model(target.model, r.model)]
            if not found and _for_target(db, vehicle_id, target):
                # Un rappel publié ne disparaît pas : la réponse est incomplète.
                raise Unavailable
        except Unavailable:
            row.failing_since = _utc(row.failing_since) or now
            limit = row.failing_since + FAILING_AFTER
            db.commit()
            return Outcome.FAILING if last_try < limit <= now else Outcome.FAILED

        known = {
            recall.number: recall
            for recall in db.scalars(select(Recall).where(Recall.vehicle_id == vehicle_id))
        }
        # Un rappel peut viser « IONIQ 5 » et « IONIQ 5 N » : le nom le plus court gagne.
        for item in sorted(found, key=lambda r: len(r.model), reverse=True):
            recall = known.get(item.number)
            if recall is None:
                recall = Recall(vehicle_id=vehicle_id, number=item.number, replaces=[])
                known[item.number] = recall
                db.add(recall)
            recall.model, recall.model_year, recall.day = item.model, target.year, item.day
        row.checked_at, row.failing_since = now, None
        row.other_models = [] if found else sorted({item.model for item in listed})
        db.commit()
        _read_details(db, _for_target(db, vehicle_id, target))
    return Outcome.OK


def _read_details(db: Session, recalls: list[Recall]) -> None:
    """Relus à chaque fois : un ancien rappel change de texte quand il est remplacé."""
    failures = 0
    for recall in recalls:
        try:
            details = transport_canada.get_details(recall.number)
        except Unavailable:
            failures += 1
            if failures == 2:
                return
            continue
        recall.system = details.system
        for name in ("issue", "note", "risk", "remedy"):
            setattr(recall, name, details.sections.get(name))
        recall.replaces = details.replaces
        recall.replaced_by = details.replaced_by
        db.commit()


def announce(db: Session, vehicle_id: int, target: Target, now: datetime) -> str | None:
    """
    Le message pour les rappels jamais annoncés, notés comme annoncés avant l'envoi.
    Ceux déjà remplacés n'en méritent pas un.
    """
    recalls = _for_target(db, vehicle_id, target)
    new = [recall for recall in recalls if recall.announced_at is None]
    for recall in new:
        recall.announced_at = now.astimezone(UTC)
    db.commit()
    new = [recall for recall in new if recall in _active(recalls)]
    if not new:
        return None
    numbers = ", ".join(with_dash(recall.number) for recall in new)
    if len(new) > 1:
        return (
            f"{len(new)} rappels de sécurité visent le modèle {target} : {numbers}. "
            "Vérifie si ta voiture est touchée."
        )
    [recall] = new
    subject = f" ({recall.system})" if recall.system else ""
    again = ""
    if recall.replaces:
        older = " et ".join(with_dash(number) for number in recall.replaces)
        again = f" Il remplace le {older} : une réparation déjà faite peut être à refaire."
    return (
        f"Le rappel de sécurité {numbers}{subject} vise le modèle {target}.{again} "
        "Vérifie si ta voiture est touchée."
    )


# ----------------------------------------------------------------------
# Cette voiture : les réponses de Hyundai, notées à la main
# ----------------------------------------------------------------------
def save_answer(
    db: Session,
    vehicle_id: int,
    target: Target | None,
    number: str,
    payload: RecallAnswer,
    now: datetime,
) -> bool:
    """Retourne faux si ce rappel est inconnu."""
    recalls = _for_target(db, vehicle_id, target)
    recall = next((r for r in recalls if r.number == number.replace("-", "")), None)
    if recall is None:
        return False
    row = _tracking(db, vehicle_id)
    first_answer = recall.answer is None and payload.answer is not None
    if payload.answer == "to_repair" and recall.answer != "to_repair":
        if not any(r.answer == "to_repair" for r in _active(recalls)):
            row.repair_told_at = now.astimezone(UTC)
    recall.answer, recall.repaired_on = payload.answer, payload.repaired_on
    if first_answer and not _unanswered(recalls):
        row.vin_checked_at = now.astimezone(UTC)
    db.commit()
    return True


def confirm_vin_check(
    db: Session, vehicle_id: int, target: Target | None, now: datetime
) -> bool:
    """Refusé tant qu'un rappel est sans réponse : la vérification n'est pas finie."""
    if _unanswered(_for_target(db, vehicle_id, target)):
        return False
    _tracking(db, vehicle_id).vin_checked_at = now.astimezone(UTC)
    db.commit()
    return True


def remind_repairs(db: Session, vehicle_id: int, target: Target, now: datetime) -> str | None:
    """Une fois par mois tant qu'une réparation reste à faire."""
    todo = [r for r in _active(_for_target(db, vehicle_id, target)) if r.answer == "to_repair"]
    if not todo:
        return None
    row = _tracking(db, vehicle_id)
    told = _utc(row.repair_told_at)
    if told and now - told < REPAIR_REMINDER:
        return None
    row.repair_told_at = now.astimezone(UTC)
    db.commit()
    numbers = ", ".join(with_dash(recall.number) for recall in todo)
    plural = "s" if len(todo) > 1 else ""
    return (
        f"Ta voiture attend encore sa réparation : rappel{plural} {numbers}. "
        "Prends rendez-vous chez un concessionnaire Hyundai."
    )


def overview(
    db: Session, vehicle_id: int, target: Target | None, now: datetime
) -> RecallOverview:
    row = _read_tracking(db, vehicle_id)
    same = target is not None and row.target == str(target)
    recalls = _for_target(db, vehicle_id, target)
    vin_checked_at = _utc(row.vin_checked_at)
    if _unanswered(recalls):
        vin_check = "open"
    elif vin_checked_at is None:
        vin_check = "never"
    else:
        vin_check = "due" if now - vin_checked_at >= VIN_CHECK_EVERY else "ok"
    return RecallOverview(
        model=target.model if target else None,
        model_year=target.year if target else None,
        checked_at=row.checked_at if same else None,
        failed=same and row.tried_at is not None and row.checked_at != row.tried_at,
        other_models=row.other_models if same else [],
        vin_check=vin_check,
        vin_checked_at=vin_checked_at,
        recalls=[_read(recall, recalls) for recall in recalls],
    )


def _read(recall: Recall, recalls: list[Recall]) -> RecallRead:
    replacement = _replacement(recall, recalls)
    return RecallRead(
        number=with_dash(recall.number),
        model=recall.model,
        model_year=recall.model_year,
        day=recall.day,
        system=recall.system,
        issue=recall.issue,
        note=recall.note,
        risk=recall.risk,
        remedy=recall.remedy,
        url=transport_canada.page(recall.number),
        replaces=[with_dash(number) for number in recall.replaces],
        replaced_by=with_dash(replacement) if replacement else None,
        answer=recall.answer,
        repaired_on=recall.repaired_on,
    )
