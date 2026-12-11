from datetime import datetime
from sqlalchemy import BigInteger, Integer, String, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base


PAYMENT_TYPE_VIP = "VIP_SUBSCRIPTION"
PAYMENT_TYPE_AI_TOKENS = "PAYMENT_TYPE_AI_TOKENS"
PAYMENT_TYPE_BACKTEST_TOKENS = "PAYMENT_TYPE_BACKTEST_TOKENS"


class Payment(Base):
    """VIP subscription & standalone AI token pack payment receipts submitted by users."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_type: Mapped[str] = mapped_column(String(32), default=PAYMENT_TYPE_VIP, server_default=PAYMENT_TYPE_VIP, nullable=False, index=True)
    plan_duration: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 1, 3, or 6 months for VIP; 0 for standalone AI packs
    token_amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)  # Bundled or purchased AI tokens
    receipt_image_url: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False, index=True)  # PENDING, APPROVED, REJECTED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    # Relationships
    user = relationship("User", back_populates="payments")
