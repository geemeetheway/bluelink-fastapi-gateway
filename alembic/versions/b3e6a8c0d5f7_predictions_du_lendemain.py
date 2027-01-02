"""prédictions du lendemain

Revision ID: b3e6a8c0d5f7
Revises: a2d5f7b9c4e6
Create Date: 2027-01-01 23:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b3e6a8c0d5f7"
down_revision: Union[str, Sequence[str], None] = "a2d5f7b9c4e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "predictions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("made_at", sa.DateTime(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("energy_kwh", sa.Float(), nullable=False),
        sa.Column("per_100_km", sa.Float(), nullable=False),
        sa.Column("morning_level", sa.Integer(), nullable=False),
        sa.Column("return_level", sa.Integer(), nullable=False),
        sa.UniqueConstraint("vehicle_id", "day", name="uq_predictions_day"),
    )


def downgrade() -> None:
    op.drop_table("predictions")
