import enum
from datetime import datetime
from decimal import Decimal
from typing import Optional
from sqlalchemy import BigInteger, DateTime, Enum as SAEnum, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base


class PortfolioStatus(str, enum.Enum):
    PLANNED = "PLANNED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"


class PortfolioItemStatus(str, enum.Enum):
    PLANNED = "PLANNED"
    ACTIVE = "ACTIVE"


class PortfolioTracker(Base):
    """Saved target-allocation portfolio snapshot created in the Portfolio Builder."""

    __tablename__ = "portfolio_trackers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[PortfolioStatus] = mapped_column(
        SAEnum(PortfolioStatus, name="portfolio_status", native_enum=False, length=16),
        nullable=False,
        default=PortfolioStatus.PLANNED,
        server_default=PortfolioStatus.PLANNED.value,
    )
    total_capital: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    user = relationship("User", back_populates="portfolios")
    items = relationship(
        "PortfolioItem",
        back_populates="portfolio",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="PortfolioItem.allocation_percentage.desc()",
    )


class PortfolioItem(Base):
    """Individual coin allocation row inside a PortfolioTracker."""

    __tablename__ = "portfolio_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("portfolio_trackers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[PortfolioItemStatus] = mapped_column(
        SAEnum(PortfolioItemStatus, name="portfolio_item_status", native_enum=False, length=16),
        nullable=False,
        default=PortfolioItemStatus.PLANNED,
        server_default=PortfolioItemStatus.PLANNED.value,
    )
    allocation_percentage: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    allocated_usdt: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    token_amount: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    target_entry_price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    realized_entry_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 8), nullable=True, default=None)

    portfolio = relationship("PortfolioTracker", back_populates="items")
