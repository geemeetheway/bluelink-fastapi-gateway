# app/db/models/vehicle.py
from datetime import UTC, datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, true
from sqlalchemy.orm import relationship

from app.db.base_class import Base


class Vehicle(Base):
    __tablename__ = "vehicles"

    id = Column(Integer, primary_key=True, index=True)

    # Identifiant chez Hyundai
    external_id = Column(String, index=True, nullable=True, unique=True)
    vin = Column(String(32), nullable=True, unique=True, index=True)

    # Surnom (ex. : "Ioniq 5 familiale")
    nickname = Column(String, nullable=True)

    # Fournis par Hyundai, pour chercher les rappels de sécurité
    model = Column(String, nullable=True)
    model_year = Column(Integer, nullable=True)

    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    statuses = relationship(
        "VehicleStatus",
        back_populates="vehicle",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
