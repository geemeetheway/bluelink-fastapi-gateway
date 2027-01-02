"""factures du carnet d'entretien

Revision ID: c4f7b9d1e6a8
Revises: b3e6a8c0d5f7
Create Date: 2027-01-02 06:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4f7b9d1e6a8"
down_revision: Union[str, Sequence[str], None] = "b3e6a8c0d5f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "maintenance_receipts",
        sa.Column(
            "entry_id",
            sa.Integer(),
            sa.ForeignKey("maintenance_log.id", ondelete="CASCADE"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("content_type", sa.String(20), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("maintenance_receipts")
