from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional
from fastapi import APIRouter, Depends
from pydantic import AliasChoices, BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db
from app.core.exceptions import AuthorizationError, BusinessValidationError, NotFoundError
from app.core.security import AuthenticatedUser
from app.models.portfolio import (
    PortfolioItem,
    PortfolioItemStatus,
    PortfolioStatus,
    PortfolioTracker,
)
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel

router = APIRouter(prefix="/portfolios", tags=["Portfolios"])


class PortfolioItemCreateSchema(BaseModel):
    symbol: str = Field(..., min_length=2, max_length=32)
    allocationPercentage: float = Field(..., ge=0.0, le=100.0)
    targetEntryPrice: float = Field(
        ...,
        validation_alias=AliasChoices("targetEntryPrice", "entryPrice"),
        gt=0.0,
    )
    status: Optional[PortfolioItemStatus] = None
    realizedEntryPrice: Optional[float] = Field(default=None, gt=0.0)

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


class PortfolioItemActivateSchema(BaseModel):
    realizedEntryPrice: float = Field(
        ...,
        validation_alias=AliasChoices("realizedEntryPrice", "realized_entry_price"),
        gt=0.0,
    )


class PortfolioItemResponseSchema(CamelModel):
    id: int
    symbol: str
    status: PortfolioItemStatus
    allocation_percentage: float
    allocated_usdt: float
    token_amount: float
    target_entry_price: float
    realized_entry_price: Optional[float] = None


class PortfolioSummaryResponseSchema(CamelModel):
    id: int
    name: str
    status: PortfolioStatus
    total_capital: float
    items_count: int
    active_items_count: int
    created_at: str


class PortfolioDetailResponseSchema(CamelModel):
    id: int
    name: str
    status: PortfolioStatus
    total_capital: float
    created_at: str
    items: List[PortfolioItemResponseSchema]


def _derive_portfolio_status(items: List[PortfolioItem]) -> PortfolioStatus:
    if not items:
        return PortfolioStatus.PLANNED
    active_count = sum(1 for it in items if it.status == PortfolioItemStatus.ACTIVE)
    if active_count == 0:
        return PortfolioStatus.PLANNED
    if active_count == len(items):
        return PortfolioStatus.COMPLETED
    return PortfolioStatus.ACTIVE


def _build_portfolio_items(cap_dec: Decimal, payload_items: List[PortfolioItemCreateSchema], allow_active: bool) -> List[PortfolioItem]:
    total_pct = sum(float(i.allocationPercentage) for i in payload_items)
    if abs(total_pct - 100.0) > 0.15:
        raise BusinessValidationError("مجموع درصد تخصیص دارایی‌ها باید دقیقاً ۱۰۰٪ باشد.")

    seen_symbols = set()
    built: List[PortfolioItem] = []
    for it in payload_items:
        if it.symbol in seen_symbols:
            raise BusinessValidationError(f"نماد {it.symbol} بیش از یک‌بار در سبد تکرار شده است.")
        seen_symbols.add(it.symbol)

        pct_dec = Decimal(str(it.allocationPercentage)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        target_dec = Decimal(str(it.targetEntryPrice)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        usdt_dec = (cap_dec * pct_dec / Decimal("100")).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

        is_active = allow_active and it.status == PortfolioItemStatus.ACTIVE and it.realizedEntryPrice
        if is_active:
            realized_dec: Optional[Decimal] = Decimal(str(it.realizedEntryPrice)).quantize(
                Decimal("0.00000001"), rounding=ROUND_HALF_UP
            )
            effective_price = realized_dec
            item_status = PortfolioItemStatus.ACTIVE
        else:
            realized_dec = None
            effective_price = target_dec
            item_status = PortfolioItemStatus.PLANNED

        token_dec = (usdt_dec / effective_price).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
        built.append(
            PortfolioItem(
                symbol=it.symbol,
                status=item_status,
                allocation_percentage=pct_dec,
                allocated_usdt=usdt_dec,
                token_amount=token_dec,
                target_entry_price=target_dec,
                realized_entry_price=realized_dec,
            )
        )
    return built


def _serialize_portfolio_detail(portfolio: PortfolioTracker) -> PortfolioDetailResponseSchema:
    return PortfolioDetailResponseSchema(
        id=portfolio.id,
        name=portfolio.name,
        status=portfolio.status,
        total_capital=float(portfolio.total_capital),
        created_at=portfolio.created_at.strftime("%Y-%m-%d %H:%M") if portfolio.created_at else "",
        items=[
            PortfolioItemResponseSchema(
                id=it.id,
                symbol=it.symbol,
                status=it.status,
                allocation_percentage=float(it.allocation_percentage),
                allocated_usdt=float(it.allocated_usdt),
                token_amount=float(it.token_amount),
                target_entry_price=float(it.target_entry_price),
                realized_entry_price=float(it.realized_entry_price) if it.realized_entry_price is not None else None,
            )
            for it in (portfolio.items or [])
        ],
    )


async def _get_owned_portfolio(db: AsyncSession, portfolio_id: int, user_id: int) -> PortfolioTracker:
    stmt = (
        select(PortfolioTracker)
        .options(selectinload(PortfolioTracker.items))
        .where(PortfolioTracker.id == portfolio_id)
    )
    portfolio = (await db.execute(stmt)).scalar_one_or_none()
    if not portfolio:
        raise NotFoundError("سبد سرمایه‌گذاری مورد نظر یافت نشد.")
    if portfolio.user_id != user_id:
        raise AuthorizationError("شما مجاز به مشاهده یا ویرایش این سبد نیستید.")
    return portfolio


@router.post("/", response_model=PortfolioDetailResponseSchema, status_code=201)
@router.post("", response_model=PortfolioDetailResponseSchema, status_code=201, include_in_schema=False)
async def create_portfolio(
    payload: PortfolioCreateSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates a persisted PLANNED target-allocation portfolio with server-verified USDT & token quantities."""
    clean_name = payload.name.strip()
    if not clean_name:
        raise BusinessValidationError("نام سبد نمی‌تواند خالی باشد.")

    cap_dec = Decimal(str(payload.totalCapital)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    built_items = _build_portfolio_items(cap_dec, payload.items, allow_active=False)

    await UserRepository(db).get_or_create(
        telegram_id=current_user.id,
        first_name=current_user.first_name,
        username=current_user.username,
        role=current_user.role,
    )

    portfolio = PortfolioTracker(
        user_id=current_user.id,
        name=clean_name,
        status=PortfolioStatus.PLANNED,
        total_capital=cap_dec,
        items=built_items,
    )

    db.add(portfolio)
    await db.commit()
    await db.refresh(portfolio)
    return _serialize_portfolio_detail(portfolio)


@router.put("/{portfolio_id}", response_model=PortfolioDetailResponseSchema)
async def update_portfolio(
    portfolio_id: int,
    payload: PortfolioCreateSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Updates an existing portfolio's capital, allocations, and custom target entry prices (rehydration save)."""
    clean_name = payload.name.strip()
    if not clean_name:
        raise BusinessValidationError("نام سبد نمی‌تواند خالی باشد.")

    portfolio = await _get_owned_portfolio(db, portfolio_id, current_user.id)
    cap_dec = Decimal(str(payload.totalCapital)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    built_items = _build_portfolio_items(cap_dec, payload.items, allow_active=True)

    portfolio.name = clean_name
    portfolio.total_capital = cap_dec
    portfolio.items.clear()
    portfolio.items.extend(built_items)
    portfolio.status = _derive_portfolio_status(portfolio.items)

    await db.commit()
    fresh = await _get_owned_portfolio(db, portfolio.id, current_user.id)
    return _serialize_portfolio_detail(fresh)


@router.patch("/items/{item_id}/activate", response_model=PortfolioDetailResponseSchema)
async def activate_portfolio_item(
    item_id: int,
    payload: PortfolioItemActivateSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Marks a PLANNED portfolio item as ACTIVE with its realized execution price and syncs portfolio status."""
    stmt = (
        select(PortfolioItem)
        .options(selectinload(PortfolioItem.portfolio).selectinload(PortfolioTracker.items))
        .where(PortfolioItem.id == item_id)
    )
    item = (await db.execute(stmt)).scalar_one_or_none()
    if not item or not item.portfolio:
        raise NotFoundError("آیتم مورد نظر در سبد یافت نشد.")
    portfolio = item.portfolio
    if portfolio.user_id != current_user.id:
        raise AuthorizationError("شما مجاز به تایید خرید در این سبد نیستید.")

    realized_dec = Decimal(str(payload.realizedEntryPrice)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
    item.realized_entry_price = realized_dec
    item.status = PortfolioItemStatus.ACTIVE
    item.token_amount = (item.allocated_usdt / realized_dec).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
    portfolio.status = _derive_portfolio_status(portfolio.items)

    await db.commit()
    fresh = await _get_owned_portfolio(db, portfolio.id, current_user.id)
    return _serialize_portfolio_detail(fresh)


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
            status=p.status,
            total_capital=float(p.total_capital),
            items_count=len(p.items or []),
            active_items_count=sum(1 for it in (p.items or []) if it.status == PortfolioItemStatus.ACTIVE),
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
    portfolio = await _get_owned_portfolio(db, portfolio_id, current_user.id)
    return _serialize_portfolio_detail(portfolio)
