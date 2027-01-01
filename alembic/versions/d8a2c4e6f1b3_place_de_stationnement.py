"""place de stationnement et rappel

Revision ID: d8a2c4e6f1b3
Revises: c5f7b1d3e9a2
Create Date: 2027-01-01 15:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d8a2c4e6f1b3"
down_revision: Union[str, Sequence[str], None] = "c5f7b1d3e9a2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "parking_spots",
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("parked_at", sa.DateTime(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("accuracy_m", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(120), nullable=True),
        sa.Column("odometer_km", sa.Float(), nullable=True),
        sa.Column("odometer_at", sa.DateTime(), nullable=True),
        sa.Column("ends_at", sa.DateTime(), nullable=True),
        sa.Column("alert_at", sa.DateTime(), nullable=True),
        sa.Column("lead_minutes", sa.Integer(), nullable=True),
        sa.Column("alerted_for", sa.DateTime(), nullable=True),
        sa.Column("action_hash", sa.String(64), nullable=True, unique=True),
    )


def downgrade() -> None:
    op.drop_table("parking_spots")
