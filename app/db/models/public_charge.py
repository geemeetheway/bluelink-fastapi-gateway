# app/db/models/public_charge.py
from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
)

from app.db.base_class import Base


class PublicCharge(Base):
    """
    Ce qui a été payé à une borne. La recharge elle-même se déduit des relevés : rien
    ne la désigne ici, seulement l'heure.
    """

    __tablename__ = "public_charges"
    __table_args__ = (
        Index("ix_public_charges_import_key", "vehicle_id", "import_key", unique=True),
    )

    id = Column(Integer, primary_key=True)
    vehicle_id = Column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # En UTC
    at = Column(DateTime, nullable=False)
    # En dollars, taxes comprises. 0 : gratuite
    cost = Column(Float, nullable=False)
    # Facturée par la borne. Nulle : on garde l'estimation.
    energy_kwh = Column(Float, nullable=True)
    network = Column(String(40), nullable=True)
    note = Column(String(200), nullable=True)
    # Empreinte de la ligne du fichier importé. Nulle : inscrit à la main.
    import_key = Column(String(64), nullable=True)
    import_batch = Column(Integer, nullable=True)


class ChargeReceipt(Base):
    """Photo ou PDF du reçu, à part pour ne pas le charger avec les listes."""

    __tablename__ = "charge_receipts"

    charge_id = Column(
        Integer,
        ForeignKey("public_charges.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    content_type = Column(String(20), nullable=False)
    data = Column(LargeBinary, nullable=False)
