"""010_add_user_alert_preferences

Revision ID: 010_user_alert_preferences
Revises: 009_premium_backtest_tokens
Create Date: 2026-12-19 06:40:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "010_user_alert_preferences"
down_revision: Union[str, None] = "009_premium_backtest_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("notifications_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_users_notifications_enabled", "users", ["notifications_enabled"], unique=False)
    op.add_column(
        "users",
        sa.Column("alert_preferences", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "alert_preferences")
    op.drop_index("ix_users_notifications_enabled", table_name="users")
    op.drop_column("users", "notifications_enabled")
