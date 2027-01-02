"""répartition de l'énergie de chaque journée

Revision ID: a2d5f7b9c4e6
Revises: f1c4e6a8b3d5
Create Date: 2027-01-01 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a2d5f7b9c4e6"
down_revision: Union[str, Sequence[str], None] = "f1c4e6a8b3d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ("drivetrain_kwh", "accessories_kwh", "battery_care_kwh", "regen_kwh")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column("daily_driving", sa.Column(name, sa.Float(), nullable=True))


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("daily_driving", name)
