# app/db/models/parking.py
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String

from app.db.base_class import Base


class ParkingSpot(Base):
    """
    Où la voiture est stationnée en ce moment : une seule place par véhicule, effacée
    quand la voiture repart. Heures en UTC.
    """

    __tablename__ = "parking_spots"

    vehicle_id = Column(
        Integer,
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    parked_at = Column(DateTime, nullable=False)
    # Position du téléphone. Nulle si elle n'était pas disponible.
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    accuracy_m = Column(Integer, nullable=True)
    note = Column(String(120), nullable=True)

    # Repère pour reconnaître un départ : l'odomètre, et l'heure de ce relevé
    odometer_km = Column(Float, nullable=True)
    odometer_at = Column(DateTime, nullable=True)

    ends_at = Column(DateTime, nullable=True)
    alert_at = Column(DateTime, nullable=True)
    lead_minutes = Column(Integer, nullable=True)
    # L'heure d'alerte déjà honorée. Une nouvelle heure est donc due d'elle-même, même
    # si elle est choisie à l'instant où l'alerte précédente part.
    alerted_for = Column(DateTime, nullable=True)
    # Empreinte du jeton placé dans l'alerte, valable une fois
    action_hash = Column(String(64), nullable=True, unique=True)

    @property
    def is_waiting(self) -> bool:
        """Une alerte est prévue et n'est pas encore partie."""
        return self.alert_at is not None and self.alerted_for != self.alert_at
