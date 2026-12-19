from typing import Optional, List
from datetime import datetime, date, timezone
from decimal import Decimal
from sqlalchemy import BigInteger, Boolean, String, Numeric, Integer, Date, DateTime, JSON, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base


class User(Base):
    """User table holding identity, telegram ID, access role, and risk defaults."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    first_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(16), default="USER", nullable=False)  # 'USER', 'VIP', 'ADMIN'
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)  # 'ACTIVE', 'RESTRICTED', 'TEMP_BANNED', 'BANNED'
    is_restricted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    banned_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ban_reason: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    default_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("1000.00"), nullable=False)
    custom_drawdown_limit_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    subscription_end_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ai_free_uses_today: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    ai_last_reset_date: Mapped[date] = mapped_column(
        Date,
        default=lambda: datetime.now(timezone.utc).date(),
        server_default=func.current_date(),
        nullable=False,
    )
    ai_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    daily_free_ai_tokens: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    daily_free_backtests: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    premium_ai_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    premium_backtest_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    last_free_token_reset: Mapped[date] = mapped_column(
        Date,
        default=lambda: datetime.now(timezone.utc).date(),
        server_default=func.current_date(),
        nullable=False,
    )
    has_accepted_tos: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    tos_accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    alert_preferences: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    trades = relationship("Trade", back_populates="user", cascade="all, delete-orphan")
    strategies = relationship("UserStrategy", back_populates="user", cascade="all, delete-orphan")
    alerts = relationship("PriceAlert", back_populates="user", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="user", cascade="all, delete-orphan")
    ai_analyses = relationship("AIAnalysisHistory", back_populates="user", cascade="all, delete-orphan")
    portfolios = relationship("PortfolioTracker", back_populates="user", cascade="all, delete-orphan")
