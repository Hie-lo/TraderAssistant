from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, resolve_authoritative_role
from app.core.dynamic_config import DynamicConfig
from app.core.logger import logger
from app.core.security import AuthenticatedUser
from app.models.ai_history import AIAnalysisHistory
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel
from app.services.ai_service import AIService
from app.services.resilience_service import ResilienceService

router = APIRouter(prefix="/ai", tags=["AI Chart Validator"])


def _get_daily_free_limit() -> int:
    return max(0, int(DynamicConfig.get("ai_daily_free_limit", 5)))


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
    shapes: List[ShapeInputSchema] = Field(default_factory=list, max_length=50)
    indicators: List[IndicatorInputSchema] = Field(default_factory=list, max_length=20)


class AnalyzeChartResponseSchema(CamelModel):
    analysis: str
    provider: str
    model: str
    is_fallback: bool
    cached: bool = False
    ai_free_uses_today: int
    ai_daily_free_limit: int
    ai_free_remaining_today: int
    ai_tokens: int


class AnalyzeResilienceResponseSchema(CamelModel):
    analysis: str
    selected_symbols: List[str] = Field(default_factory=list)
    candidates_count: int = 0
    provider: str
    model: str
    is_fallback: bool
    ai_free_uses_today: int
    ai_daily_free_limit: int
    ai_free_remaining_today: int
    ai_tokens: int


class AiBalanceResponseSchema(CamelModel):
    role: str
    ai_free_uses_today: int
    ai_daily_free_limit: int
    ai_free_remaining_today: int
    ai_tokens: int


class AiHistoryItemSchema(CamelModel):
    id: int
    symbol: str
    timeframe: str
    user_shapes_json: List[Any]
    response_content: str
    created_at: str


class AiHistoryPageSchema(CamelModel):
    items: List[AiHistoryItemSchema]
    total: int
    has_more: bool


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


async def _charge_ai_quota(
    db: AsyncSession,
    repo: UserRepository,
    db_user: Any,
    effective_role: str,
    daily_limit: int,
) -> str:
    """Charges either 1 free daily AI use (USER) or 1 AI token (VIP/ADMIN) and commits atomically."""
    if effective_role == "USER":
        if int(db_user.ai_free_uses_today or 0) >= daily_limit:
            raise HTTPException(
                status_code=403,
                detail=f"سهمیه رایگان روزانه تحلیل هوشمند ({daily_limit} مورد در روز) به پایان رسیده است.",
            )
        db_user.ai_free_uses_today = int(db_user.ai_free_uses_today or 0) + 1
        charge_mode = "free"
    else:
        if int(db_user.ai_tokens or 0) <= 0:
            raise HTTPException(
                status_code=402,
                detail="توکن هوش مصنوعی شما کافی نیست. لطفاً بسته توکن تهیه کنید.",
            )
        db_user.ai_tokens = int(db_user.ai_tokens or 0) - 1
        charge_mode = "token"

    await db.commit()
    return charge_mode


async def _refund_ai_quota(
    db: AsyncSession,
    repo: UserRepository,
    user_id: int,
    charge_mode: str,
) -> None:
    try:
        refund_user = await repo.get_by_id_for_update(user_id)
        if refund_user is not None:
            if charge_mode == "free":
                refund_user.ai_free_uses_today = max(0, int(refund_user.ai_free_uses_today or 0) - 1)
            else:
                refund_user.ai_tokens = int(refund_user.ai_tokens or 0) + 1
            await db.commit()
    except Exception as refund_exc:
        logger.error(f"Critical: failed to refund AI charge for user {user_id}: {refund_exc}")


@router.get("/balance", response_model=AiBalanceResponseSchema)
async def get_ai_quota_and_tokens(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns current user's DB-backed daily free AI uses (with dynamic limit) and VIP token balance."""
    _, db_user = await _ensure_and_lock_user(db, current_user)
    effective_role = await resolve_authoritative_role(current_user, db)
    today = datetime.now(timezone.utc).date()
    last_reset = _normalize_date(db_user.ai_last_reset_date)
    daily_limit = _get_daily_free_limit()

    used_today = int(db_user.ai_free_uses_today or 0)
    if last_reset is None or last_reset < today:
        db_user.ai_free_uses_today = 0
        db_user.ai_last_reset_date = today
        await db.commit()
        used_today = 0

    return AiBalanceResponseSchema(
        role=effective_role,
        ai_free_uses_today=used_today,
        ai_daily_free_limit=daily_limit,
        ai_free_remaining_today=max(0, daily_limit - used_today),
        ai_tokens=int(db_user.ai_tokens or 0),
    )


@router.get("/history", response_model=AiHistoryPageSchema)
async def list_ai_analysis_history(
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
    symbol: Optional[str] = Query(None, max_length=24),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns paginated AI Chart Validator history strictly scoped to the authenticated user."""
    base_filter = [AIAnalysisHistory.user_id == current_user.id]
    if symbol and symbol.strip():
        base_filter.append(AIAnalysisHistory.symbol == symbol.strip().upper())

    total = int(
        (await db.execute(select(func.count(AIAnalysisHistory.id)).where(*base_filter))).scalar_one() or 0
    )
    stmt = (
        select(AIAnalysisHistory)
        .where(*base_filter)
        .order_by(AIAnalysisHistory.created_at.desc(), AIAnalysisHistory.id.desc())
        .offset(offset)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    items = [
        AiHistoryItemSchema(
            id=r.id,
            symbol=r.symbol,
            timeframe=r.timeframe,
            user_shapes_json=r.user_shapes_json if isinstance(r.user_shapes_json, list) else [],
            response_content=r.response_content,
            created_at=r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
        )
        for r in rows
    ]
    return AiHistoryPageSchema(items=items, total=total, has_more=(offset + len(items)) < total)


@router.post("/analyze-chart", response_model=AnalyzeChartResponseSchema)
async def analyze_superchart_with_ai(
    payload: AnalyzeChartRequestSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    DB-backed AI Chart Validator with conditional bare-chart caching (120s TTL, zero charge on hit),
    dynamic admin quota limits, fail-safe refund, and persistent analysis history.
    """
    norm_symbol = payload.symbol.strip().upper()
    norm_tf = payload.timeframe.strip()
    shapes_list = [s.model_dump() for s in payload.shapes]
    daily_limit = _get_daily_free_limit()

    effective_role = await resolve_authoritative_role(current_user, db)
    repo, db_user = await _ensure_and_lock_user(db, current_user)

    today = datetime.now(timezone.utc).date()
    last_reset = _normalize_date(db_user.ai_last_reset_date)

    # Reset daily counter on new day even before cache check so displayed remaining quota is accurate
    if effective_role == "USER" and (last_reset is None or last_reset < today):
        db_user.ai_free_uses_today = 0
        db_user.ai_last_reset_date = today
        await db.commit()

    # Conditional Smart Cache: ONLY bare charts (len(shapes) == 0) are cached; cache hits consume 0 quota/tokens
    if not shapes_list:
        cached_result = AIService.get_cached_bare_analysis(norm_symbol, norm_tf)
        if cached_result:
            db.add(
                AIAnalysisHistory(
                    user_id=current_user.id,
                    symbol=norm_symbol,
                    timeframe=norm_tf,
                    user_shapes_json=[],
                    response_content=cached_result["analysis"],
                )
            )
            await db.commit()
            used_today = int(db_user.ai_free_uses_today or 0)
            return AnalyzeChartResponseSchema(
                **cached_result,
                ai_free_uses_today=used_today,
                ai_daily_free_limit=daily_limit,
                ai_free_remaining_today=max(0, daily_limit - used_today),
                ai_tokens=int(db_user.ai_tokens or 0),
            )

    charge_mode = await _charge_ai_quota(db, repo, db_user, effective_role, daily_limit)

    try:
        result = await AIService.analyze_chart(
            symbol=norm_symbol,
            timeframe=norm_tf,
            candles=[c.model_dump() for c in payload.candles[-50:]],
            shapes=shapes_list,
            indicators=[i.model_dump() for i in payload.indicators],
        )
        if not result or not str(result.get("analysis") or "").strip():
            raise ValueError("Empty analysis payload")
    except Exception as e:
        logger.error(f"LLM API Call Failed: {str(e)}", exc_info=True)
        await _refund_ai_quota(db, repo, current_user.id, charge_mode)
        raise

    db.add(
        AIAnalysisHistory(
            user_id=current_user.id,
            symbol=norm_symbol,
            timeframe=norm_tf,
            user_shapes_json=shapes_list,
            response_content=result["analysis"],
        )
    )
    await db.commit()

    used_today = int(db_user.ai_free_uses_today or 0)
    return AnalyzeChartResponseSchema(
        **result,
        ai_free_uses_today=used_today,
        ai_daily_free_limit=daily_limit,
        ai_free_remaining_today=max(0, daily_limit - used_today),
        ai_tokens=int(db_user.ai_tokens or 0),
    )


@router.post("/analyze-resilience", response_model=AnalyzeResilienceResponseSchema)
async def analyze_resilience_with_ai(
    request: Request,
    timeframe: str = Query("1w"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Feeds pre-computed Top 15 RS candidates for the chosen macro timeframe to LLM for Top 3 picks."""
    tf = (timeframe or "1w").strip().lower()
    if tf not in ("1d", "1w", "1m", "1y"):
        raise HTTPException(
            status_code=400,
            detail="بازه زمانی انتخابی معتبر نیست (فقط 1d، 1w، 1m یا 1y).",
        )

    daily_limit = _get_daily_free_limit()
    effective_role = await resolve_authoritative_role(current_user, db)
    repo, db_user = await _ensure_and_lock_user(db, current_user)

    today = datetime.now(timezone.utc).date()
    last_reset = _normalize_date(db_user.ai_last_reset_date)
    if effective_role == "USER" and (last_reset is None or last_reset < today):
        db_user.ai_free_uses_today = 0
        db_user.ai_last_reset_date = today
        await db.commit()

    snapshot = getattr(request.app.state, "global_resilience_data", None)
    if not snapshot or not snapshot.get("updatedAt"):
        warmed = await ResilienceService.build_global_resilience_snapshot()
        if warmed:
            request.app.state.global_resilience_data = warmed
            snapshot = warmed

    charge_mode = await _charge_ai_quota(db, repo, db_user, effective_role, daily_limit)

    try:
        result = await AIService.analyze_resilience(snapshot, timeframe=tf)
        if not result or not str(result.get("analysis") or "").strip():
            raise ValueError("Empty AI resilience analysis payload")
    except Exception as e:
        logger.error(f"AI Resilience Advisor Failed ({tf}): {str(e)}", exc_info=True)
        await _refund_ai_quota(db, repo, current_user.id, charge_mode)
        raise

    db.add(
        AIAnalysisHistory(
            user_id=current_user.id,
            symbol="BTC_RS",
            timeframe=tf,
            user_shapes_json=[],
            response_content=result["analysis"],
        )
    )
    await db.commit()

    used_today = int(db_user.ai_free_uses_today or 0)
    return AnalyzeResilienceResponseSchema(
        **result,
        ai_free_uses_today=used_today,
        ai_daily_free_limit=daily_limit,
        ai_free_remaining_today=max(0, daily_limit - used_today),
        ai_tokens=int(db_user.ai_tokens or 0),
    )
