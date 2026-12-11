"""009_add_premium_backtest_tokens

Revision ID: 009_premium_backtest_tokens
Revises: 008_user_is_restricted
Create Date: 2026-12-12 02:50:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "009_premium_backtest_tokens"
down_revision: Union[str, None] = "008_user_is_restricted"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("premium_backtest_tokens", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("users", "premium_backtest_tokens")
