"""005_add_payment_type_and_ai_tokens

Revision ID: 005_payment_ai_tokens
Revises: 004_ai_quota_tokens
Create Date: 2026-11-30 21:55:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "005_payment_ai_tokens"
down_revision: Union[str, None] = "004_ai_quota_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "payments",
        sa.Column("payment_type", sa.String(length=32), nullable=False, server_default="VIP_SUBSCRIPTION"),
    )
    op.add_column(
        "payments",
        sa.Column("token_amount", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(op.f("ix_payments_payment_type"), "payments", ["payment_type"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_payments_payment_type"), table_name="payments")
    op.drop_column("payments", "token_amount")
    op.drop_column("payments", "payment_type")
