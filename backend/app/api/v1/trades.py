import asyncio
from typing import Optional
from decimal import Decimal
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.api.deps import (
    get_db,
    get_current_user,
    check_heavy_limit,
    check_trade_create_limit,
    require_admin,
    require_vip_role,
    resolve_authoritative_role,
)
from app.core.security import AuthenticatedUser
from app.core.dynamic_config import DynamicConfig
from app.database.session import AsyncSessionLocal
from app.models.trade import Trade
from app.repositories.trade_repo import TradeRepository
from app.repositories.user_repo import UserRepository
from app.schemas.trade_schema import (
    BacktestRequestSchema,
    BacktestResponseSchema,
    TradeCreateSchema,
    TradeResponseSchema,
    TradeUpdateSchema,
)
from app.schemas.common import ApiResponse
from app.services.trade_service import TradeService
from app.services.chart_service import ChartService
from app.services.channel_service import ChannelService
from app.services.market_service import MarketService
from app.services.risk_guard_service import RiskGuardService
from app.core.exceptions import AppException, NotFoundError, BusinessValidationError
from app.core.logger import logger

router = APIRouter(prefix="/trades", tags=["Trades"])
backtest_router = APIRouter(prefix="/trade", tags=["Backtest"])
# Concurrency guard for CPU-heavy backtests on 1-vCPU / 2GB RAM host
_backtest_semaphore = asyncio.Semaphore(2)


_MOCK_STRATEGY_PROFILES = {
    "RSI Oversold": {"trades": 48, "win_rate": 62.5, "base_roi_pct": 18.4, "dd_pct": 6.2, "pf": 1.85},
    "MACD Crossover": {"trades": 36, "win_rate": 58.3, "base_roi_pct": 14.8, "dd_pct": 7.9, "pf": 1.64},
    "EMA Golden Cross": {"trades": 24, "win_rate": 54.2, "base_roi_pct": 12.1, "dd_pct": 5.4, "pf": 1.52},
    "Breakout + Volume": {"trades": 41, "win_rate": 65.9, "base_roi_pct": 22.6, "dd_pct": 8.1, "pf": 2.12},
}


async def fetch_and_generate_trade_chart(
    db: AsyncSession,
    trade: Trade,
    timeframe: str = "15m",
) -> Trade:
    """Unified flow for both initial trade creation and chart regeneration: fetches real OHLCV and saves mplfinance PNG."""
    tf = (timeframe or "15m").strip()
    df = await MarketService.fetch_ohlcv_dataframe(
        symbol=trade.symbol,
        timeframe=tf,
        limit=80,
        center_price=float(trade.entry_price),
    )
    chart_url = await ChartService.generate_trade_chart(
        trade_id=str(trade.id),
        symbol=trade.symbol,
        timeframe=tf,
        entry=float(trade.entry_price),
        sl=float(trade.stop_loss) if trade.stop_loss else None,
        tp=float(trade.take_profit) if trade.take_profit else None,
        df=df,
    )
    if trade.chart_image_url and trade.chart_image_url != chart_url:
        ChartService.remove_chart_file(trade.chart_image_url)

    return await TradeRepository(db).update_fields(
        trade,
        {
            "chart_timeframe": tf,
            "chart_image_url": chart_url,
            "has_chart_snapshot": True,
            "is_custom_chart": False,
        },
    )


@router.post("", response_model=TradeResponseSchema, status_code=201)
async def create_new_trade(
    trade_in: TradeCreateSchema,
    current_user: AuthenticatedUser = Depends(check_trade_create_limit),
    db: AsyncSession = Depends(get_db)
):
    """Creates a new trade journal entry after checking Freemium/VIP limits."""
    # Check Freemium / VIP trade limit (DB user.role + expiration check)
    user_repo = UserRepository(db)
    # Lock user row during quota check + insert to prevent concurrent free-tier limit bypass
    db_user = await user_repo.get_by_id_for_update(current_user.id)
    effective_role = "ADMIN" if current_user.role == "ADMIN" else await user_repo.resolve_effective_role(db_user)
    if effective_role == "USER":
        free_max_trades = int(DynamicConfig.get("free_max_trades", 15))
        total_trades = await TradeRepository(db).count_by_user(current_user.id)
        if total_trades >= free_max_trades:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"سقف مجاز ثبت معامله برای کاربران رایگان ({free_max_trades} معامله) به پایان رسیده است. "
                    f"برای ثبت نامحد معاملات، حساب خود را به VIP ارتقا دهید."
                )
            )

    trade, _ = await TradeService.create_trade(db, current_user.id, trade_in)

    try:
        trade = await fetch_and_generate_trade_chart(
            db=db,
            trade=trade,
            timeframe=trade.chart_timeframe or "15m",
        )
    except Exception as e:
        logger.warning(f"Initial chart generation failed for trade {trade.id}: {e}")

    return TradeService.trade_to_response(trade)


@router.patch("/{trade_id}", response_model=TradeResponseSchema)
@router.put("/{trade_id}", response_model=TradeResponseSchema)
async def update_trade_dirty_state(
    trade_id: str,
    patch_in: TradeUpdateSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Persists dirty state modifications and auto-edits live Telegram channel post if published."""
    if patch_in.chart_timeframe and patch_in.chart_timeframe != "15m":
        eff_role = await resolve_authoritative_role(current_user, db)
        if eff_role == "USER":
            raise HTTPException(
                status_code=403,
                detail="تغییر تایم‌فریم چارت و تولید مجدد تصویر مخصوص کاربران VIP است."
            )

    trade, needs_sl_check = await TradeService.update_trade_dirty_state(
        session=db,
        user_id=current_user.id,
        trade_id=trade_id,
        patch_data=patch_in
    )

    # Auto-edit live Telegram channel caption if this trade was already published
    if trade.telegram_message_id:
        await ChannelService.sync_published_trade_caption(trade)

    # If status transitioned to SL, verify weekly drawdown
    if needs_sl_check:
        asyncio.create_task(RiskGuardService.check_weekly_drawdown(db, current_user.id))

    return TradeService.trade_to_response(trade)


@router.post("/{trade_id}/publish", response_model=TradeResponseSchema)
async def publish_trade_to_channel(
    trade_id: str,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Admin-only endpoint to publish a trade with chart snapshot & Jinja2 caption to Telegram channel."""
    try:
        res = await db.execute(select(Trade).where(Trade.id == str(trade_id)))
        trade = res.scalar_one_or_none()
        if not trade:
            logger.error(f"Publish aborted: Trade id='{trade_id}' not found in database (admin={admin_user.id}).")
            raise NotFoundError("معامله مورد نظر در پایگاه داده یافت نشد.")

        published_trade = await ChannelService.publish_trade(db, trade)
        return TradeService.trade_to_response(published_trade)
    except NotFoundError:
        raise
    except AppException as exc:
        logger.error(f"Publish failed for trade id='{trade_id}': {exc.message}")
        raise
    except Exception as exc:
        logger.exception(f"Unexpected error publishing trade id='{trade_id}': {exc}")
        raise AppException("خطا در انتشار معامله در کانال رخ داد.", status_code=500)


@router.post("/{trade_id}/regenerate-chart", response_model=TradeResponseSchema)
async def regenerate_trade_chart(
    trade_id: str,
    payload: dict = Body(...),
    current_user: AuthenticatedUser = Depends(require_vip_role),
    _heavy_guard: AuthenticatedUser = Depends(check_heavy_limit),
    db: AsyncSession = Depends(get_db)
):
    """VIP/ADMIN-only endpoint to change chart timeframe and regenerate mplfinance snapshot."""
    timeframe = str(payload.get("timeframe") or "15m").strip()
    if timeframe not in ("5m", "15m", "1H", "4H"):
        raise BusinessValidationError("تایم‌فریم نامعتبر است. مقادیر مجاز: 5m, 15m, 1H, 4H")

    repo = TradeRepository(db)
    trade = await repo.get_by_id_and_user(trade_id, current_user.id)
    if not trade and current_user.role == "ADMIN":
        trade = await repo.get_by_id(trade_id)
    if not trade:
        raise NotFoundError("معامله مورد نظر یافت نشد.")

    updated = await fetch_and_generate_trade_chart(db=db, trade=trade, timeframe=timeframe)
    return TradeService.trade_to_response(updated)


@router.post("/{trade_id}/chart-upload")
async def upload_custom_chart(
    trade_id: str,
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(check_heavy_limit),
    db: AsyncSession = Depends(get_db)
):
    """Securely uploads, sanitizes, and attaches a custom user chart image to the trade."""
    res = await db.execute(select(Trade).where(Trade.id == trade_id, Trade.user_id == current_user.id))
    trade = res.scalar_one_or_none()
    if not trade:
        raise NotFoundError("معامله مورد نظر یافت نشد.")

    file_bytes = await file.read()
    if not file_bytes:
        raise BusinessValidationError("فایل ارسالی خالی است.")

    new_chart_url = await ChartService.process_custom_chart_upload(
        file_bytes=file_bytes,
        previous_image_url=trade.chart_image_url if trade.is_custom_chart else None
    )

    trade.chart_image_url = new_chart_url
    trade.is_custom_chart = True
    trade.has_chart_snapshot = True
    await db.commit()

    return {"success": True, "customChartUrl": new_chart_url}


@router.delete("/{trade_id}", response_model=ApiResponse)
async def delete_trade_entry(
    trade_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Permanently deletes a trade entry from user's journal."""
    repo = TradeRepository(db)
    deleted = await repo.delete_by_id_and_user(trade_id, current_user.id)
    if not deleted:
        raise NotFoundError(f"معامله با شناسه {trade_id} یافت نشد.")
    return ApiResponse(success=True, message="معامله با موفقیت حذف شد.")


@backtest_router.post("/backtest", response_model=BacktestResponseSchema)
async def run_strategy_backtest(
    payload: BacktestRequestSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Deducts from daily_free_backtests (403 if 0) and queues execution behind an asyncio.Semaphore(2)."""
    from app.api.v1.ai import _ensure_and_lock_user, sync_user_daily_tokens

    repo, db_user = await _ensure_and_lock_user(db, current_user)
    await sync_user_daily_tokens(db, db_user)

    remaining = int(getattr(db_user, "daily_free_backtests", 0) or 0)
    if remaining <= 0:
        raise HTTPException(
            status_code=403,
            detail="سهمیه رایگان روزانه بک‌تست شما به پایان رسیده است.",
        )

    db_user.daily_free_backtests = remaining - 1
    await db.commit()
    updated_remaining = int(db_user.daily_free_backtests)

    try:
        async with _backtest_semaphore:
            # shortcut: mocked backtest metrics; replace with historical OHLCV simulation when engine is built
            await asyncio.sleep(0.05)
            profile = _MOCK_STRATEGY_PROFILES.get(
                payload.strategy,
                {"trades": 32, "win_rate": 56.3, "base_roi_pct": 11.5, "dd_pct": 6.8, "pf": 1.48},
            )
            lev_factor = 1.0 + (payload.leverage - 1) * 0.12
            net_profit_pct = round(profile["base_roi_pct"] * lev_factor, 2)
            net_profit = round(payload.initial_capital * (net_profit_pct / 100.0), 2)
            max_drawdown_pct = round(min(75.0, profile["dd_pct"] * (1.0 + (payload.leverage - 1) * 0.08)), 2)
    except Exception:
        refund_user = await repo.get_by_id_for_update(current_user.id)
        if refund_user is not None:
            refund_user.daily_free_backtests = int(getattr(refund_user, "daily_free_backtests", 0) or 0) + 1
            await db.commit()
        raise

    return BacktestResponseSchema(
        symbol=payload.symbol.strip().upper(),
        timeframe=payload.timeframe.strip(),
        strategy=payload.strategy.strip(),
        initial_capital=round(payload.initial_capital, 2),
        leverage=payload.leverage,
        total_trades=profile["trades"],
        win_rate=profile["win_rate"],
        net_profit=net_profit,
        net_profit_pct=net_profit_pct,
        max_drawdown_pct=max_drawdown_pct,
        profit_factor=profile["pf"],
        daily_free_backtests=updated_remaining,
        is_mock=True,
    )
