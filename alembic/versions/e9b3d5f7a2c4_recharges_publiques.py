"""recharges publiques et reçus

Revision ID: e9b3d5f7a2c4
Revises: d8a2c4e6f1b3
Create Date: 2027-01-01 19:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e9b3d5f7a2c4"
down_revision: Union[str, Sequence[str], None] = "d8a2c4e6f1b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "public_charges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "vehicle_id",
            sa.Integer(),
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("cost", sa.Float(), nullable=False),
        sa.Column("energy_kwh", sa.Float(), nullable=True),
        sa.Column("network", sa.String(40), nullable=True),
        sa.Column("note", sa.String(200), nullable=True),
    )
    op.create_index("ix_public_charges_vehicle_id", "public_charges", ["vehicle_id"])
    op.create_table(
        "charge_receipts",
        sa.Column(
            "charge_id",
            sa.Integer(),
            sa.ForeignKey("public_charges.id", ondelete="CASCADE"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("content_type", sa.String(20), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("charge_receipts")
    op.drop_index("ix_public_charges_vehicle_id", table_name="public_charges")
    op.drop_table("public_charges")
