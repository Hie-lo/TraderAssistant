from decimal import Decimal, ROUND_HALF_UP
from typing import List
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.exceptions import AuthorizationError, BusinessValidationError, NotFoundError
from app.core.security import AuthenticatedUser
from app.models.portfolio import PortfolioItem, PortfolioTracker
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel

router = APIRouter(prefix="/portfolios", tags=["Portfolios"])


class PortfolioItemCreateSchema(BaseModel):
    symbol: str = Field(..., min_length=2, max_length=32)
    allocationPercentage: float = Field(..., ge=0.0, le=100.0)
    entryPrice: float = Field(..., gt=0.0)

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, v: str) -> str:
        clean = v.strip().upper().replace(" / ", "").replace("/", "")
        if not clean or not clean.isalnum():
            raise ValueError("نماد انتخابی نامعتبر است.")
        return clean


class PortfolioCreateSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    totalCapital: float = Field(..., gt=0.0, le=1_000_000_000.0)
    items: List[PortfolioItemCreateSchema] = Field(..., min_length=1, max_length=50)


class PortfolioItemResponseSchema(CamelModel):
    id: int
    symbol: str
    allocation_percentage: float
    allocated_usdt: float
    token_amount: float
    entry_price: float


class PortfolioSummaryResponseSchema(CamelModel):
    id: int
    name: str
    total_capital: float
    items_count: int
    created_at: str


class PortfolioDetailResponseSchema(CamelModel):
    id: int
    name: str
    total_capital: float
    created_at: str
    items: List[PortfolioItemResponseSchema]


def _serialize_portfolio_detail(portfolio: PortfolioTracker) -> PortfolioDetailResponseSchema:
    return PortfolioDetailResponseSchema(
        id=portfolio.id,
        name=portfolio.name,
        total_capital=float(portfolio.total_capital),
        created_at=portfolio.created_at.strftime("%Y-%m-%d %H:%M") if portfolio.created_at else "",
        items=[
            PortfolioItemResponseSchema(
                id=it.id,
                symbol=it.symbol,
                allocation_percentage=float(it.allocation_percentage),
                allocated_usdt=float(it.allocated_usdt),
                token_amount=float(it.token_amount),
                entry_price=float(it.entry_price),
            )
            for it in (portfolio.items or [])
        ],
    )


@router.post("/", response_model=PortfolioDetailResponseSchema, status_code=201)
@router.post("", response_model=PortfolioDetailResponseSchema, status_code=201, include_in_schema=False)
async def create_portfolio(
    payload: PortfolioCreateSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates a persisted target-allocation portfolio with exact server-verified USDT & token quantities."""
    clean_name = payload.name.strip()
    if not clean_name:
        raise BusinessValidationError("نام سبد نمی‌تواند خالی باشد.")

    total_pct = sum(float(i.allocationPercentage) for i in payload.items)
    if abs(total_pct - 100.0) > 0.15:
        raise BusinessValidationError("مجموع درصد تخصیص دارایی‌ها باید دقیقاً ۱۰۰٪ باشد.")

    seen_symbols = set()
    for it in payload.items:
        if it.symbol in seen_symbols:
            raise BusinessValidationError(f"نماد {it.symbol} بیش از یک‌بار در سبد تکرار شده است.")
        seen_symbols.add(it.symbol)

    await UserRepository(db).get_or_create(
        telegram_id=current_user.id,
        first_name=current_user.first_name,
        username=current_user.username,
        role=current_user.role,
    )

    cap_dec = Decimal(str(payload.totalCapital)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    portfolio = PortfolioTracker(
        user_id=current_user.id,
        name=clean_name,
        total_capital=cap_dec,
    )
    for it in payload.items:
        pct_dec = Decimal(str(it.allocationPercentage)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        price_dec = Decimal(str(it.entryPrice)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        usdt_dec = (cap_dec * pct_dec / Decimal("100")).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        token_dec = (usdt_dec / price_dec).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        portfolio.items.append(
            PortfolioItem(
                symbol=it.symbol,
                allocation_percentage=pct_dec,
                allocated_usdt=usdt_dec,
                token_amount=token_dec,
                entry_price=price_dec,
            )
        )

    db.add(portfolio)
    await db.commit()
    await db.refresh(portfolio)
    return _serialize_portfolio_detail(portfolio)


@router.get("/", response_model=List[PortfolioSummaryResponseSchema])
@router.get("", response_model=List[PortfolioSummaryResponseSchema], include_in_schema=False)
async def list_user_portfolios(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists all saved portfolios belonging strictly to the authenticated user."""
    stmt = (
        select(PortfolioTracker)
        .where(PortfolioTracker.user_id == current_user.id)
        .order_by(PortfolioTracker.created_at.desc(), PortfolioTracker.id.desc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        PortfolioSummaryResponseSchema(
            id=p.id,
            name=p.name,
            total_capital=float(p.total_capital),
            items_count=len(p.items or []),
            created_at=p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else "",
        )
        for p in rows
    ]


@router.get("/{portfolio_id}", response_model=PortfolioDetailResponseSchema)
async def get_portfolio_detail(
    portfolio_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns full allocation items for a saved portfolio with strict IDOR ownership validation."""
    stmt = select(PortfolioTracker).where(PortfolioTracker.id == portfolio_id)
    portfolio = (await db.execute(stmt)).scalar_one_or_none()
    if not portfolio:
        raise NotFoundError("سبد سرمایه‌گذاری مورد نظر یافت نشد.")
    if portfolio.user_id != current_user.id:
        raise AuthorizationError("شما مجاز به مشاهده این سبد نیستید.")
    return _serialize_portfolio_detail(portfolio)
