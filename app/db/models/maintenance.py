# app/db/models/maintenance.py
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    false,
)

from app.db.base_class import Base


def _vehicle_id() -> Column:
    return Column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True
    )


class MaintenanceItem(Base):
    """Un entretien qui revient, par distance, par durée, ou au premier des deux."""

    __tablename__ = "maintenance_items"

    id = Column(Integer, primary_key=True)
    vehicle_id = _vehicle_id()
    name = Column(String(80), nullable=False)
    every_km = Column(Integer, nullable=True)
    every_months = Column(Integer, nullable=True)
    # Point de départ, tant que le carnet n'a rien pour cet entretien
    since_on = Column(Date, nullable=False)
    since_km = Column(Integer, nullable=False)
    note = Column(String(500), nullable=True)


class TireSet(Base):
    __tablename__ = "tire_sets"

    id = Column(Integer, primary_key=True)
    vehicle_id = _vehicle_id()
    name = Column(String(40), nullable=False)
    # "winter", "summer" ou "all_year"
    season = Column(String(8), nullable=False)
    # Distance déjà faite avant d'être suivi ici
    start_km = Column(Integer, nullable=False, default=0)
    retired = Column(Boolean, nullable=False, default=False, server_default=false())


class MaintenanceEntry(Base):
    """
    Une ligne du carnet. Avec un jeu de pneus, c'est une pose : elle met fin à la
    précédente, et les kilomètres de chaque jeu s'en déduisent.
    """

    __tablename__ = "maintenance_log"

    id = Column(Integer, primary_key=True)
    vehicle_id = _vehicle_id()
    # Le travail reste au carnet si l'entretien est retiré.
    item_id = Column(
        Integer, ForeignKey("maintenance_items.id", ondelete="SET NULL"), nullable=True
    )
    tire_set_id = Column(
        Integer, ForeignKey("tire_sets.id", ondelete="CASCADE"), nullable=True
    )
    title = Column(String(120), nullable=False)
    done_on = Column(Date, nullable=False)
    odometer_km = Column(Integer, nullable=False)
    cost = Column(Float, nullable=True)
    note = Column(String(500), nullable=True)


class MaintenanceReceipt(Base):
    """Facture ou rapport, à part pour ne pas le charger avec le carnet."""

    __tablename__ = "maintenance_receipts"

    entry_id = Column(
        Integer,
        ForeignKey("maintenance_log.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    content_type = Column(String(20), nullable=False)
    data = Column(LargeBinary, nullable=False)
