from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_vip_role, resolve_authoritative_role
from app.core.logger import logger
from app.core.security import AuthenticatedUser
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel
from app.services.ai_service import AIService

router = APIRouter(prefix="/ai", tags=["AI Chart Validator"])

FREE_DAILY_AI_LIMIT = 5
TOKEN_PACKAGES: Dict[str, Dict[str, Any]] = {
    "pack_50": {"tokens": 50, "priceUsd": 5, "label": "50 Tokens ($5)"},
}


class CandleInputSchema(BaseModel):
    timestamp: Optional[int] = None
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = 0.0


class ShapePointInputSchema(BaseModel):
    timestamp: Optional[int] = None
    dataIndex: Optional[int] = None
    value: Optional[float] = None


class ShapeInputSchema(BaseModel):
    id: Optional[str] = None
    name: str = Field(default="trendline", max_length=64)
    color: Optional[str] = Field(default=None, max_length=32)
    points: List[ShapePointInputSchema] = Field(..., min_length=1, max_length=20)


class IndicatorInputSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=32)
    paneId: Optional[str] = Field(default=None, max_length=64)
    calcParams: Optional[List[Any]] = Field(default=None, max_length=10)


class AnalyzeChartRequestSchema(CamelModel):
    symbol: str = Field(..., min_length=2, max_length=24)
    timeframe: str = Field(..., min_length=1, max_length=8)
    candles: List[CandleInputSchema] = Field(..., min_length=1, max_length=60)
    shapes: List[ShapeInputSchema] = Field(..., min_length=1, max_length=50)
    indicators: List[IndicatorInputSchema] = Field(default_factory=list, max_length=20)


class AnalyzeChartResponseSchema(CamelModel):
    analysis: str
    provider: str
    model: str
    is_fallback: bool
    ai_free_uses_today: int
    ai_free_remaining_today: int
    ai_tokens: int


class AiBalanceResponseSchema(CamelModel):
    role: str
    ai_free_uses_today: int
    ai_free_remaining_today: int
    ai_tokens: int


class BuyAiTokensRequestSchema(CamelModel):
    package_id: str = Field(default="pack_50", max_length=32)


class BuyAiTokensResponseSchema(CamelModel):
    success: bool
    package_id: str
    added_tokens: int
    ai_tokens: int
    message: str


def _normalize_date(raw_date: Any) -> Optional[date]:
    if isinstance(raw_date, datetime):
        return raw_date.date()
    if isinstance(raw_date, date):
        return raw_date
    return None


async def _ensure_and_lock_user(db: AsyncSession, user: AuthenticatedUser):
    repo = UserRepository(db)
    db_user = await repo.get_by_id_for_update(user.id)
    if db_user is None:
        await repo.get_or_create(
            telegram_id=user.id,
            first_name=user.first_name,
            username=user.username,
            role=user.role,
        )
        db_user = await repo.get_by_id_for_update(user.id)
    return repo, db_user


@router.get("/balance", response_model=AiBalanceResponseSchema)
async def get_ai_quota_and_tokens(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns current user's DB-backed daily free AI uses and VIP token balance."""
    _, db_user = await _ensure_and_lock_user(db, current_user)
    effective_role = await resolve_authoritative_role(current_user, db)
    today = datetime.now(timezone.utc).date()
    last_reset = _normalize_date(db_user.ai_last_reset_date)

    used_today = int(db_user.ai_free_uses_today or 0)
    if last_reset is None or last_reset < today:
        db_user.ai_free_uses_today = 0
        db_user.ai_last_reset_date = today
        await db.commit()
        used_today = 0

    return AiBalanceResponseSchema(
        role=effective_role,
        ai_free_uses_today=used_today,
        ai_free_remaining_today=max(0, FREE_DAILY_AI_LIMIT - used_today),
        ai_tokens=int(db_user.ai_tokens or 0),
    )


@router.post("/analyze-chart", response_model=AnalyzeChartResponseSchema)
async def analyze_superchart_with_ai(
    payload: AnalyzeChartRequestSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    DB-backed AI Chart Validator allowing USER (5/day) and VIP/ADMIN (1 token/call)
    with transactional pre-flight deduction and fail-safe refund on LLM errors.
    """
    effective_role = await resolve_authoritative_role(current_user, db)
    repo, db_user = await _ensure_and_lock_user(db, current_user)

    today = datetime.now(timezone.utc).date()
    last_reset = _normalize_date(db_user.ai_last_reset_date)
    charge_mode = "free"

    # Pre-flight quota / token deduction committed before invoking external LLM
    if effective_role == "USER":
        if last_reset is None or last_reset < today:
            db_user.ai_free_uses_today = 0
            db_user.ai_last_reset_date = today
        if int(db_user.ai_free_uses_today or 0) >= FREE_DAILY_AI_LIMIT:
            await db.commit()
            raise HTTPException(
                status_code=403,
                detail="Quota Exceeded: سهمیه رایگان روزانه تحلیل هوشمند (۵ مورد در روز) به پایان رسیده است.",
            )
        db_user.ai_free_uses_today = int(db_user.ai_free_uses_today or 0) + 1
        charge_mode = "free"
    else:
        if int(db_user.ai_tokens or 0) <= 0:
            raise HTTPException(
                status_code=402,
                detail="Insufficient AI Tokens: توکن هوش مصنوعی شما کافی نیست. لطفاً بسته توکن تهیه کنید.",
            )
        db_user.ai_tokens = int(db_user.ai_tokens or 0) - 1
        charge_mode = "token"

    await db.commit()

    # Fail-safe LLM execution with transactional charge rollback on any failure or empty answer
    try:
        result = await AIService.analyze_chart(
            symbol=payload.symbol.strip().upper(),
            timeframe=payload.timeframe.strip(),
            candles=[c.model_dump() for c in payload.candles[-50:]],
            shapes=[s.model_dump() for s in payload.shapes],
            indicators=[i.model_dump() for i in payload.indicators],
        )
        if not result or not str(result.get("analysis") or "").strip():
            raise ValueError("Empty analysis payload")
    except Exception:
        try:
            refund_user = await repo.get_by_id_for_update(current_user.id)
            if refund_user is not None:
                if charge_mode == "free":
                    refund_user.ai_free_uses_today = max(0, int(refund_user.ai_free_uses_today or 0) - 1)
                else:
                    refund_user.ai_tokens = int(refund_user.ai_tokens or 0) + 1
                await db.commit()
        except Exception as refund_exc:
            logger.error(f"Critical: failed to refund AI charge for user {current_user.id}: {refund_exc}")
        raise

    used_today = int(db_user.ai_free_uses_today or 0)
    return AnalyzeChartResponseSchema(
        **result,
        ai_free_uses_today=used_today,
        ai_free_remaining_today=max(0, FREE_DAILY_AI_LIMIT - used_today),
        ai_tokens=int(db_user.ai_tokens or 0),
    )


@router.post("/buy-tokens", response_model=BuyAiTokensResponseSchema)
async def buy_ai_tokens(
    payload: BuyAiTokensRequestSchema = BuyAiTokensRequestSchema(),
    vip_user: AuthenticatedUser = Depends(require_vip_role),
    db: AsyncSession = Depends(get_db),
):
    """VIP-only endpoint crediting AI token packages (simulated checkout granting +50 tokens)."""
    package = TOKEN_PACKAGES.get(payload.package_id)
    if not package:
        raise HTTPException(status_code=400, detail="بسته توکن انتخابی نامعتبر است.")

    _, db_user = await _ensure_and_lock_user(db, vip_user)
    added = int(package["tokens"])
    db_user.ai_tokens = int(db_user.ai_tokens or 0) + added
    await db.commit()
    await db.refresh(db_user)

    logger.info(f"VIP user {vip_user.id} purchased package {payload.package_id} (+{added} tokens -> balance={db_user.ai_tokens})")
    return BuyAiTokensResponseSchema(
        success=True,
        package_id=payload.package_id,
        added_tokens=added,
        ai_tokens=int(db_user.ai_tokens),
        message=f"{added} توکن تحلیل هوش مصنوعی با موفقیت به حساب شما اضافه شد.",
    )
