# app/db/models/wash.py
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, false

from app.db.base_class import Base


class CarWash(Base):
    """
    Passage au lave-auto, en cours ou qui vient de finir : un seul par véhicule.
    Heures en UTC.
    """

    __tablename__ = "car_washes"

    vehicle_id = Column(
        Integer,
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    started_at = Column(DateTime, nullable=False)
    # Dernière vérification demandée, et dernier relevé connu à ce moment : ni l'un ni
    # l'autre ne dit ce qui a été ouvert depuis.
    checked_at = Column(DateTime, nullable=False)
    seen_at = Column(DateTime, nullable=True)
    # Les automatisations reprennent à ce moment.
    ends_at = Column(DateTime, nullable=False)
    reminded = Column(Boolean, nullable=False, default=False, server_default=false())
