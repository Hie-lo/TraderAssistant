"""007_add_daily_free_backtests

Revision ID: 007_daily_free_backtests
Revises: 006_tos_ai_history
Create Date: 2026-12-10 04:48:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "007_daily_free_backtests"
down_revision: Union[str, None] = "006_tos_ai_history"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("daily_free_backtests", sa.Integer(), nullable=False, server_default="3"),
    )


def downgrade() -> None:
    op.drop_column("users", "daily_free_backtests")
