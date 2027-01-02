"""importation des recharges publiques

Revision ID: d5a8c1e3f7b9
Revises: c4f7b9d1e6a8
Create Date: 2027-01-02 10:45:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5a8c1e3f7b9"
down_revision: Union[str, Sequence[str], None] = "c4f7b9d1e6a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("public_charges", sa.Column("import_key", sa.String(64), nullable=True))
    op.add_column("public_charges", sa.Column("import_batch", sa.Integer(), nullable=True))
    op.create_index(
        "ix_public_charges_import_key",
        "public_charges",
        ["vehicle_id", "import_key"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_public_charges_import_key", table_name="public_charges")
    op.drop_column("public_charges", "import_batch")
    op.drop_column("public_charges", "import_key")
