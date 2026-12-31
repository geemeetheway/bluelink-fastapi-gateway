"""journal des trajets et effacement des positions

Revision ID: 2b6e4d8c0f13
Revises: 8c2d5e7f1a90
Create Date: 2026-12-31 09:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2b6e4d8c0f13"
down_revision: Union[str, Sequence[str], None] = "8c2d5e7f1a90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "trips",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("left_after", sa.DateTime(), nullable=False),
        sa.Column("arrived_at", sa.DateTime(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("from_level", sa.Integer(), nullable=True),
        sa.Column("to_level", sa.Integer(), nullable=True),
        sa.Column("from_latitude", sa.Float(), nullable=True),
        sa.Column("from_longitude", sa.Float(), nullable=True),
        sa.Column("to_latitude", sa.Float(), nullable=True),
        sa.Column("to_longitude", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("vehicle_id", "arrived_at", name="uq_trips_arrival"),
    )
    op.add_column(
        "vehicle_status",
        sa.Column("position_erased", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("vehicle_status", sa.Column("at_home", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("vehicle_status", "at_home")
    op.drop_column("vehicle_status", "position_erased")
    op.drop_table("trips")
