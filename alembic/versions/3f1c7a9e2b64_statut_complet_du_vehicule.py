"""statut complet du véhicule (portes, climatisation, 12 V, limites de recharge)

Revision ID: 3f1c7a9e2b64
Revises: bc55d4dd8184
Create Date: 2026-12-31 07:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3f1c7a9e2b64"
down_revision: Union[str, Sequence[str], None] = "bc55d4dd8184"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_COLUMNS = (
    ("battery_12v_level", sa.Integer()),
    ("doors_locked", sa.Boolean()),
    ("climate_on", sa.Boolean()),
    ("charge_limit_ac", sa.Integer()),
    ("charge_limit_dc", sa.Integer()),
)


def upgrade() -> None:
    for name, type_ in NEW_COLUMNS:
        op.add_column("vehicle_status", sa.Column(name, type_, nullable=True))

    # NULL = « non fourni par Hyundai », distinct de « non »
    for name in ("is_charging", "is_plugged"):
        op.alter_column("vehicle_status", name, nullable=True, server_default=None)

    # Un même relevé n'est conservé qu'une fois : garder le plus récent des doublons
    op.execute(
        "DELETE FROM vehicle_status a USING vehicle_status b "
        "WHERE a.vehicle_id = b.vehicle_id AND a.timestamp = b.timestamp AND a.id < b.id"
    )
    op.create_unique_constraint(
        "uq_vehicle_status_reading", "vehicle_status", ["vehicle_id", "timestamp"]
    )

    op.alter_column(
        "vehicles", "vin", type_=sa.String(32), existing_type=sa.String(), nullable=True
    )
    op.execute("UPDATE vehicles SET is_active = TRUE WHERE is_active IS NULL")
    op.alter_column("vehicles", "is_active", server_default=sa.true(), nullable=False)
    op.alter_column("vehicles", "created_at", server_default=None)


def downgrade() -> None:
    op.alter_column("vehicles", "created_at", server_default=sa.text("now()"))
    op.alter_column("vehicles", "is_active", server_default=None)
    op.alter_column(
        "vehicles", "vin", type_=sa.String(), existing_type=sa.String(32), nullable=True
    )
    op.drop_constraint("uq_vehicle_status_reading", "vehicle_status")
    for name in ("is_charging", "is_plugged"):
        op.execute(f"UPDATE vehicle_status SET {name} = FALSE WHERE {name} IS NULL")
        op.alter_column("vehicle_status", name, nullable=False)
    op.alter_column("vehicle_status", "is_charging", server_default=sa.false())
    for name, _ in reversed(NEW_COLUMNS):
        op.drop_column("vehicle_status", name)
