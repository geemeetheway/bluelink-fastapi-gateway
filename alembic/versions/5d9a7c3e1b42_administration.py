"""administration : registre des opérations, appareils et conservation

Revision ID: 5d9a7c3e1b42
Revises: 2b6e4d8c0f13
Create Date: 2026-12-31 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "5d9a7c3e1b42"
down_revision: Union[str, Sequence[str], None] = "2b6e4d8c0f13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "operations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(32), nullable=True),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("result", sa.String(8), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("action_id", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="CASCADE"),
    )
    for column in ("vehicle_id", "at", "action_id"):
        op.create_index(f"ix_operations_{column}", "operations", [column])
    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
    )
    op.add_column("push_subscriptions", sa.Column("label", sa.String(60), nullable=True))
    op.add_column("push_subscriptions", sa.Column("created_at", sa.DateTime(), nullable=True))
    op.add_column("push_subscriptions", sa.Column("last_sent_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    for column in ("last_sent_at", "created_at", "label"):
        op.drop_column("push_subscriptions", column)
    op.drop_table("app_settings")
    op.drop_table("operations")
