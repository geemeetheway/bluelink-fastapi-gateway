# app/services/public_charges.py
"""
Paiements aux bornes publiques et leurs reçus.

Les recharges se déduisent des relevés. Un paiement est rattaché à celle qui a eu
lieu à la même heure; sans elle, il compte quand même et il est montré à part.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.public_charge import ChargeReceipt, PublicCharge
from app.schemas.history import ChargeSession
from app.schemas.public_charge import PublicChargeRead, PublicChargeWrite

# Un reçu est daté du début ou de la fin; les relevés, eux, sont espacés.
MARGIN = timedelta(hours=1)
MAX_RECEIPT_BYTES = 5 * 1024 * 1024

# Le contenu fait foi, pas ce qu'annonce le navigateur.
SIGNATURES = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"%PDF-", "application/pdf"),
)
EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
}


# ----------------------------------------------------------------------
# Paiements
# ----------------------------------------------------------------------
def list_since(db: Session, vehicle_id: int, since: datetime) -> list[PublicChargeRead]:
    rows = db.execute(
        select(PublicCharge, ChargeReceipt.content_type)
        .outerjoin(ChargeReceipt)
        .where(PublicCharge.vehicle_id == vehicle_id, PublicCharge.at >= since)
        .order_by(PublicCharge.at)
    )
    return [_read(charge, receipt) for charge, receipt in rows]


def read(db: Session, charge: PublicCharge) -> PublicChargeRead:
    receipt = db.scalar(
        select(ChargeReceipt.content_type).where(ChargeReceipt.charge_id == charge.id)
    )
    return _read(charge, receipt)


def _read(charge: PublicCharge, receipt: str | None) -> PublicChargeRead:
    return PublicChargeRead(
        id=charge.id,
        at=charge.at,
        cost=charge.cost,
        energy_kwh=charge.energy_kwh,
        network=charge.network,
        note=charge.note,
        receipt=receipt,
    )


def save(db: Session, charge: PublicCharge, payload: PublicChargeWrite) -> PublicCharge:
    for name, value in payload.model_dump().items():
        setattr(charge, name, value)
    charge.at = payload.at.astimezone(UTC).replace(tzinfo=None)
    db.add(charge)
    db.commit()
    return charge


# ----------------------------------------------------------------------
# Rattachement aux recharges détectées
# ----------------------------------------------------------------------
def attach(
    sessions: list[ChargeSession], charges: list[PublicChargeRead]
) -> list[ChargeSession]:
    """Les mêmes recharges avec leur coût, plus les paiements restés seuls."""
    found: dict[int, list[PublicChargeRead]] = defaultdict(list)
    alone = []
    for charge in charges:
        index = _find(sessions, charge.at)
        if index is None:
            alone.append(_undetected(charge))
        else:
            found[index].append(charge)
    return [
        _paid(session, found[index]) if index in found else session
        for index, session in enumerate(sessions)
    ] + alone


def _find(sessions: list[ChargeSession], at: datetime) -> int | None:
    """La recharge la plus proche. Jamais une recharge faite à la maison."""
    gaps = [
        (max(session.started_at - at, at - session.ended_at, timedelta()), index)
        for index, session in enumerate(sessions)
        if session.at_home is not True
    ]
    gap, index = min(gaps, default=(MARGIN, None))
    return index if gap <= MARGIN else None


def _paid(session: ChargeSession, charges: list[PublicChargeRead]) -> ChargeSession:
    energy = session.energy_kwh
    # L'énergie facturée est mesurée : elle remplace l'estimation, si elle est complète.
    if all(charge.energy_kwh is not None for charge in charges):
        energy = sum(charge.energy_kwh for charge in charges)
    return session.model_copy(
        update={
            "at_home": False,
            "energy_kwh": round(energy, 1),
            "cost": round(sum(charge.cost for charge in charges), 2),
            "charges": charges,
        }
    )


def _undetected(charge: PublicChargeRead) -> ChargeSession:
    return ChargeSession(
        started_at=charge.at,
        ended_at=charge.at,
        from_level=None,
        to_level=None,
        energy_kwh=round(charge.energy_kwh or 0, 1),
        at_home=False,
        cost=charge.cost,
        charges=[charge],
    )


# ----------------------------------------------------------------------
# Reçus
# ----------------------------------------------------------------------
def receipt_type(data: bytes) -> str | None:
    for signature, content_type in SIGNATURES:
        if data.startswith(signature):
            return content_type
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def save_receipt(db: Session, charge: PublicCharge, content_type: str, data: bytes) -> None:
    receipt = db.get(ChargeReceipt, charge.id) or ChargeReceipt(charge_id=charge.id)
    receipt.content_type, receipt.data = content_type, data
    db.add(receipt)
    db.commit()
