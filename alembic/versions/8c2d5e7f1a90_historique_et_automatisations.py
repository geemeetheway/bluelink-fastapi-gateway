"""historique, réglages, journal et alertes

Revision ID: 8c2d5e7f1a90
Revises: 3f1c7a9e2b64
Create Date: 2026-12-31 08:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "8c2d5e7f1a90"
down_revision: Union[str, Sequence[str], None] = "3f1c7a9e2b64"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _vehicle_fk() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="CASCADE")


def upgrade() -> None:
    op.create_table(
        "daily_driving",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("energy_kwh", sa.Float(), nullable=False),
        sa.Column("climate_kwh", sa.Float(), nullable=True),
        sa.Column("temperature_c", sa.Float(), nullable=True),
        _vehicle_fk(),
        sa.UniqueConstraint("vehicle_id", "day", name="uq_daily_driving_day"),
    )
    op.create_index("ix_daily_driving_vehicle_id", "daily_driving", ["vehicle_id"])
    op.create_table(
        "vehicle_settings",
        sa.Column("vehicle_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("state", postgresql.JSONB(), nullable=False),
        _vehicle_fk(),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        _vehicle_fk(),
    )
    op.create_index("ix_events_vehicle_id", "events", ["vehicle_id"])
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("endpoint", sa.String(), nullable=False, unique=True),
        sa.Column("p256dh", sa.String(), nullable=False),
        sa.Column("auth", sa.String(), nullable=False),
    )


def downgrade() -> None:
    for table in ("push_subscriptions", "events", "vehicle_settings", "daily_driving"):
        op.drop_table(table)
