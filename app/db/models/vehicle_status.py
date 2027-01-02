# app/db/models/vehicle_status.py
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Time,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.base_class import Base


class VehicleStatus(Base):
    """
    État d'un véhicule à un moment donné. Une valeur NULL signifie « non fournie
    par Hyundai », à ne pas confondre avec « non ».
    """

    __tablename__ = "vehicle_status"
    __table_args__ = (
        # Un même relevé de la voiture n'est conservé qu'une fois.
        UniqueConstraint("vehicle_id", "timestamp", name="uq_vehicle_status_reading"),
    )

    id = Column(Integer, primary_key=True, index=True)
    vehicle_id = Column(
        Integer,
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Moment du relevé, en UTC
    timestamp = Column(DateTime, nullable=False)

    battery_level = Column(Integer, nullable=True)
    battery_12v_level = Column(Integer, nullable=True)
    odometer_km = Column(Float, nullable=True)
    doors_locked = Column(Boolean, nullable=True)
    climate_on = Column(Boolean, nullable=True)
    # Portes, vitres, capot, coffre et toit : vrai si ouvert. Absent = non fourni.
    openings = Column(JSON(none_as_null=True), nullable=True)

    is_charging = Column(Boolean, nullable=True)
    is_plugged = Column(Boolean, nullable=True)
    total_range_km = Column(Float, nullable=True)
    remaining_charge_minutes = Column(Integer, nullable=True)
    charge_limit_ac = Column(Integer, nullable=True)
    charge_limit_dc = Column(Integer, nullable=True)
    # Horaire de recharge enregistré dans la voiture, à l'heure locale
    charge_schedule_on = Column(Boolean, nullable=True)
    charge_schedule_start = Column(Time, nullable=True)
    charge_schedule_end = Column(Time, nullable=True)

    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    # Position effacée à la demande de l'utilisateur : une nouvelle lecture du même
    # relevé ne doit pas la remettre.
    position_erased = Column(Boolean, nullable=False, default=False, server_default=false())
    # Rempli seulement à l'effacement, pour le coût des recharges
    at_home = Column(Boolean, nullable=True)

    # Réponse complète de Hyundai, pour diagnostic
    raw_payload = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=True)

    vehicle = relationship("Vehicle", back_populates="statuses")
