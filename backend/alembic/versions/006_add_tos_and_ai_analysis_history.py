"""006_add_tos_and_ai_analysis_history

Revision ID: 006_tos_ai_history
Revises: 005_payment_ai_tokens
Create Date: 2026-12-01 00:45:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "006_tos_ai_history"
down_revision: Union[str, None] = "005_payment_ai_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("has_accepted_tos", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users",
        sa.Column("tos_accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "ai_analysis_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("symbol", sa.String(length=24), nullable=False),
        sa.Column("timeframe", sa.String(length=8), nullable=False),
        sa.Column("user_shapes_json", sa.JSON(), nullable=False),
        sa.Column("response_content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f("ix_ai_analysis_history_user_id"), "ai_analysis_history", ["user_id"], unique=False)
    op.create_index(op.f("ix_ai_analysis_history_symbol"), "ai_analysis_history", ["symbol"], unique=False)
    op.create_index(op.f("ix_ai_analysis_history_created_at"), "ai_analysis_history", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("ai_analysis_history")
    op.drop_column("users", "tos_accepted_at")
    op.drop_column("users", "has_accepted_tos")
