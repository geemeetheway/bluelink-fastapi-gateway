"""horaire de recharge enregistré dans la voiture

Revision ID: b4e6a9c2d3f8
Revises: a3d5f8b1c2e7
Create Date: 2027-01-01 13:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b4e6a9c2d3f8"
down_revision: Union[str, Sequence[str], None] = "a3d5f8b1c2e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("vehicle_status", sa.Column("charge_schedule_on", sa.Boolean(), nullable=True))
    op.add_column("vehicle_status", sa.Column("charge_schedule_start", sa.Time(), nullable=True))
    op.add_column("vehicle_status", sa.Column("charge_schedule_end", sa.Time(), nullable=True))


def downgrade() -> None:
    op.drop_column("vehicle_status", "charge_schedule_end")
    op.drop_column("vehicle_status", "charge_schedule_start")
    op.drop_column("vehicle_status", "charge_schedule_on")
