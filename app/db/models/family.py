# app/db/models/family.py
from datetime import UTC, datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, false

from app.db.base_class import Base


class FamilyAccess(Base):
    """Un proche qui peut voir l'état de la voiture, sans rien commander."""

    __tablename__ = "family_access"

    id = Column(Integer, primary_key=True)
    name = Column(String(40), nullable=False)
    # Empreinte SHA-256 : la clé elle-même n'est gardée nulle part.
    key_hash = Column(String(64), nullable=False, unique=True)
    show_position = Column(Boolean, nullable=False, server_default=false())
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )
    last_used_at = Column(DateTime, nullable=True)
