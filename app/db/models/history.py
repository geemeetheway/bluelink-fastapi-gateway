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
    # Répartition, selon Hyundai. L'énergie récupérée au freinage est à part.
    drivetrain_kwh = Column(Float, nullable=True)
    climate_kwh = Column(Float, nullable=True)
    accessories_kwh = Column(Float, nullable=True)
    battery_care_kwh = Column(Float, nullable=True)
    regen_kwh = Column(Float, nullable=True)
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


class Prediction(Base):
    """Ce qui a été prévu le soir pour le lendemain, à comparer au résultat."""

    __tablename__ = "predictions"
    __table_args__ = (UniqueConstraint("vehicle_id", "day", name="uq_predictions_day"),)

    id = Column(Integer, primary_key=True)
    vehicle_id = _vehicle_id()
    day = Column(Date, nullable=False)
    # En UTC
    made_at = Column(DateTime, nullable=False)
    distance_km = Column(Float, nullable=False)
    # Telle qu'annoncée, correction comprise
    energy_kwh = Column(Float, nullable=False)
    # Avant la correction : c'est elle que le résultat corrige.
    per_100_km = Column(Float, nullable=False)
    morning_level = Column(Integer, nullable=False)
    return_level = Column(Integer, nullable=False)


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


class Operation(Base):
    """Une demande faite à Hyundai : lecture, réveil, commande ou connexion."""

    __tablename__ = "operations"

    id = Column(Integer, primary_key=True)
    vehicle_id = Column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # En UTC
    at = Column(DateTime, nullable=False, index=True)
    kind = Column(String(16), nullable=False)
    name = Column(String(32), nullable=True)
    # "manual", "auto" ou "home" (Home Assistant)
    source = Column(String(8), nullable=False)
    # "success", "failed", "pending" ou "unknown"
    result = Column(String(8), nullable=False)
    duration_ms = Column(Integer, nullable=True)
    error = Column(String, nullable=True)
    # Suivi d'une commande en attente
    action_id = Column(String, nullable=True, index=True)


class AppSettings(Base):
    """Réglages de l'administration. Une seule ligne, id = 1."""

    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True, autoincrement=False)
    config = Column(Json, nullable=False, default=dict)


class PushSubscription(Base):
    """Un appareil qui reçoit les alertes."""

    __tablename__ = "push_subscriptions"

    id = Column(Integer, primary_key=True)
    endpoint = Column(String, nullable=False, unique=True)
    p256dh = Column(String, nullable=False)
    auth = Column(String, nullable=False)
    # Pour reconnaître l'appareil dans l'administration
    label = Column(String(60), nullable=True)
    created_at = Column(DateTime, nullable=True)
    last_sent_at = Column(DateTime, nullable=True)
