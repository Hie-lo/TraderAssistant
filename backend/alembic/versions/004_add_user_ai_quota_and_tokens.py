"""004_add_user_ai_quota_and_tokens

Revision ID: 004_ai_quota_tokens
Revises: 003_vip_payments
Create Date: 2026-11-30 21:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "004_ai_quota_tokens"
down_revision: Union[str, None] = "003_vip_payments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("ai_free_uses_today", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "users",
        sa.Column("ai_last_reset_date", sa.Date(), nullable=False, server_default=sa.func.current_date()),
    )
    op.add_column(
        "users",
        sa.Column("ai_tokens", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("users", "ai_tokens")
    op.drop_column("users", "ai_last_reset_date")
    op.drop_column("users", "ai_free_uses_today")
