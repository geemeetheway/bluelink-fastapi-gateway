# app/db/models/history.py
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db.base_class import Base

Json = JSON().with_variant(JSONB(), "postgresql")


def _vehicle_id(**kwargs) -> Column:
    return Column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, **kwargs
    )


class DailyDriving(Base):
    """Énergie et distance d'une journée, telles que Hyundai les fournit."""

    __tablename__ = "daily_driving"
    __table_args__ = (UniqueConstraint("vehicle_id", "day", name="uq_daily_driving_day"),)

    id = Column(Integer, primary_key=True)
    vehicle_id = _vehicle_id(index=True)
    day = Column(Date, nullable=False)
    distance_km = Column(Float, nullable=False)
    energy_kwh = Column(Float, nullable=False)
    climate_kwh = Column(Float, nullable=True)
    # Moyenne du jour, ajoutée si la météo est activée
    temperature_c = Column(Float, nullable=True)


class Trip(Base):
    """Distance parcourue entre deux relevés, et l'endroit où la voiture est arrivée."""

    __tablename__ = "trips"
    __table_args__ = (UniqueConstraint("vehicle_id", "arrived_at", name="uq_trips_arrival"),)

    id = Column(Integer, primary_key=True)
    vehicle_id = _vehicle_id()
    # Relevés avant et après, en UTC. L'heure exacte du départ est inconnue.
    left_after = Column(DateTime, nullable=False)
    arrived_at = Column(DateTime, nullable=False)
    distance_km = Column(Float, nullable=False)
    from_level = Column(Integer, nullable=True)
    to_level = Column(Integer, nullable=True)
    from_latitude = Column(Float, nullable=True)
    from_longitude = Column(Float, nullable=True)
    to_latitude = Column(Float, nullable=True)
    to_longitude = Column(Float, nullable=True)


class VehicleSettings(Base):
    """Réglages choisis par l'utilisateur, et mémoire des automatisations."""

    __tablename__ = "vehicle_settings"

    vehicle_id = _vehicle_id(primary_key=True, autoincrement=False)
    config = Column(Json, nullable=False, default=dict)
    state = Column(Json, nullable=False, default=dict)


class Event(Base):
    """Journal de ce que l'application a fait ou remarqué toute seule."""

    __tablename__ = "events"

    id = Column(Integer, primary_key=True)
    vehicle_id = _vehicle_id(index=True)
    at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    kind = Column(String(16), nullable=False)
    message = Column(String, nullable=False)


class PushSubscription(Base):
    """Un appareil qui reçoit les alertes."""

    __tablename__ = "push_subscriptions"

    id = Column(Integer, primary_key=True)
    endpoint = Column(String, nullable=False, unique=True)
    p256dh = Column(String, nullable=False)
    auth = Column(String, nullable=False)
