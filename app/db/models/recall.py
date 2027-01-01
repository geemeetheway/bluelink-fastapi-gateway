# app/db/models/recall.py
from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)

from app.db.base_class import Base
from app.db.models.history import Json


class Recall(Base):
    """Un rappel qui vise le modèle, et ce qu'on sait pour cette voiture."""

    __tablename__ = "recalls"
    __table_args__ = (UniqueConstraint("vehicle_id", "number", name="uq_recalls_number"),)

    id = Column(Integer, primary_key=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False)

    # Selon Transports Canada. Le numéro est sans tiret : « 2024701 ».
    number = Column(String(16), nullable=False)
    model = Column(String, nullable=False)
    model_year = Column(Integer, nullable=False)
    day = Column(Date, nullable=True)
    system = Column(String, nullable=True)
    issue = Column(String, nullable=True)
    note = Column(String, nullable=True)
    risk = Column(String, nullable=True)
    remedy = Column(String, nullable=True)
    replaces = Column(Json, nullable=False, default=list)
    replaced_by = Column(String(16), nullable=True)

    first_seen_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    # Écrit avant l'envoi : un même rappel ne donne qu'une alerte.
    announced_at = Column(DateTime(timezone=True), nullable=True)

    # Réponse de Hyundai pour ce numéro de série : "clear", "to_repair" ou "repaired".
    answer = Column(String(12), nullable=True)
    repaired_on = Column(Date, nullable=True)


class RecallCheck(Base):
    """
    Suivi des vérifications. À part de la mémoire des automatisations : un appel
    lent à Transports Canada ne doit jamais l'écraser.
    """

    __tablename__ = "recall_checks"

    vehicle_id = Column(
        Integer,
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    # Modèle et année cherchés; en changer repart à neuf.
    target = Column(String, nullable=True)
    tried_at = Column(DateTime(timezone=True), nullable=True)
    checked_at = Column(DateTime(timezone=True), nullable=True)
    failing_since = Column(DateTime(timezone=True), nullable=True)
    other_models = Column(Json, nullable=False, default=list)
    # Dernière réponse de Hyundai pour le numéro de série, notée à la main
    vin_checked_at = Column(DateTime(timezone=True), nullable=True)
    repair_told_at = Column(DateTime(timezone=True), nullable=True)
