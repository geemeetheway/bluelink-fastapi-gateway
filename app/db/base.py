# app/db/base.py
"""
Centralisation des modèles SQLAlchemy pour qu'Alembic puisse les détecter.
"""

from app.db.base_class import Base  # noqa: F401
from app.db.models.family import FamilyAccess  # noqa: F401
from app.db.models.history import (  # noqa: F401
    AppSettings,
    DailyDriving,
    Event,
    Operation,
    Prediction,
    PushSubscription,
    Trip,
    VehicleSettings,
)
from app.db.models.maintenance import (  # noqa: F401
    MaintenanceEntry,
    MaintenanceItem,
    MaintenanceReceipt,
    TireSet,
)
from app.db.models.parking import ParkingSpot  # noqa: F401
from app.db.models.public_charge import ChargeReceipt, PublicCharge  # noqa: F401
from app.db.models.recall import Recall, RecallCheck  # noqa: F401

# Imports "pour effets de bord" : ils enregistrent les modèles auprès de Base
from app.db.models.vehicle import Vehicle  # noqa: F401
from app.db.models.vehicle_status import VehicleStatus  # noqa: F401
from app.db.models.wash import CarWash  # noqa: F401
