"""entretien, pneus et carnet

Revision ID: a3d5f8b1c2e7
Revises: 7c1e9b4d2a56
Create Date: 2027-01-01 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a3d5f8b1c2e7"
down_revision: Union[str, Sequence[str], None] = "7c1e9b4d2a56"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _vehicle_id(table: str) -> tuple:
    return (
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="CASCADE"),
        sa.Index(f"ix_{table}_vehicle_id", "vehicle_id"),
    )


def upgrade() -> None:
    op.create_table(
        "maintenance_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        *_vehicle_id("maintenance_items"),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("every_km", sa.Integer(), nullable=True),
        sa.Column("every_months", sa.Integer(), nullable=True),
        sa.Column("since_on", sa.Date(), nullable=False),
        sa.Column("since_km", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
    )
    op.create_table(
        "tire_sets",
        sa.Column("id", sa.Integer(), primary_key=True),
        *_vehicle_id("tire_sets"),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("season", sa.String(8), nullable=False),
        sa.Column("start_km", sa.Integer(), nullable=False),
        sa.Column("retired", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "maintenance_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        *_vehicle_id("maintenance_log"),
        sa.Column("item_id", sa.Integer(), nullable=True),
        sa.Column("tire_set_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("done_on", sa.Date(), nullable=False),
        sa.Column("odometer_km", sa.Integer(), nullable=False),
        sa.Column("cost", sa.Float(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.ForeignKeyConstraint(["item_id"], ["maintenance_items.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tire_set_id"], ["tire_sets.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("maintenance_log")
    op.drop_table("tire_sets")
    op.drop_table("maintenance_items")
