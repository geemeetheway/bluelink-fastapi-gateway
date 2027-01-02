"""mode lave-auto et ce qui est ouvert dans la voiture

Revision ID: f1c4e6a8b3d5
Revises: e9b3d5f7a2c4
Create Date: 2027-01-01 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f1c4e6a8b3d5"
down_revision: Union[str, Sequence[str], None] = "e9b3d5f7a2c4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("vehicle_status", sa.Column("openings", sa.JSON(), nullable=True))
    op.create_table(
        "car_washes",
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("checked_at", sa.DateTime(), nullable=False),
        sa.Column("seen_at", sa.DateTime(), nullable=True),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("reminded", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_table("car_washes")
    op.drop_column("vehicle_status", "openings")
