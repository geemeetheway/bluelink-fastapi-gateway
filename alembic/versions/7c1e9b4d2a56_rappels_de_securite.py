"""rappels de sécurité, modèle et année des véhicules

Revision ID: 7c1e9b4d2a56
Revises: 5d9a7c3e1b42
Create Date: 2027-01-01 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "7c1e9b4d2a56"
down_revision: Union[str, Sequence[str], None] = "5d9a7c3e1b42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("vehicles", sa.Column("model", sa.String(), nullable=True))
    op.add_column("vehicles", sa.Column("model_year", sa.Integer(), nullable=True))
    op.create_table(
        "recalls",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(16), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("model_year", sa.Integer(), nullable=False),
        sa.Column("day", sa.Date(), nullable=True),
        sa.Column("system", sa.String(), nullable=True),
        sa.Column("issue", sa.String(), nullable=True),
        sa.Column("note", sa.String(), nullable=True),
        sa.Column("risk", sa.String(), nullable=True),
        sa.Column("remedy", sa.String(), nullable=True),
        sa.Column("replaces", postgresql.JSONB(), nullable=False),
        sa.Column("replaced_by", sa.String(16), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("announced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answer", sa.String(12), nullable=True),
        sa.Column("repaired_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("vehicle_id", "number", name="uq_recalls_number"),
    )
    op.create_table(
        "recall_checks",
        sa.Column("vehicle_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("target", sa.String(), nullable=True),
        sa.Column("tried_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failing_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("other_models", postgresql.JSONB(), nullable=False),
        sa.Column("vin_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("repair_told_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("recall_checks")
    op.drop_table("recalls")
    op.drop_column("vehicles", "model_year")
    op.drop_column("vehicles", "model")
