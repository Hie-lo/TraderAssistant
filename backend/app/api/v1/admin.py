import os
import time
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import httpx
from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_admin
from app.core.security import AuthenticatedUser
from app.core.config import settings
from app.core.dynamic_config import DynamicConfig
from app.core.exceptions import BusinessValidationError, NotFoundError
from app.database.seed import DEFAULT_SETTINGS
from app.models.system import TokenPlan
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.repositories.payment_repo import PaymentRepository
from app.repositories.system_repo import SystemRepository
from app.services.admin_service import AdminService
from app.services.alert_schedules import (
    build_features_metadata,
    compute_next_runs,
    get_alerts_global_config,
    update_alerts_global_config,
)
from app.services.channel_service import ChannelService
from app.services.chart_service import RECEIPTS_DIR
from app.services.notifier import notification_dispatcher
from app.services.session_reminders import (
    build_session_reminder_payload,
    count_feature_subscribers,
)
from app.services.subscription_service import SubscriptionService
from app.schemas.admin_schema import (
    UpdateUserStatusSchema,
    UpdateConfigSchema,
    AdminUserItemSchema,
    ChannelTemplateSchema,
    ManualVipEditSchema,
    VipSettingsUpdateSchema,
    AiEconomySettingsSchema,
    AdminAddTokensSchema,
    AdminAlertsConfigPatchSchema,
    AdminAlertTestSchema,
    BroadcastMessageSchema,
    TokenPlansUpdateSchema,
)

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/users", response_model=List[AdminUserItemSchema])
async def list_users(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Lists registered users along with trade counts and ban statuses."""
    user_repo = UserRepository(db)
    rows = await user_repo.list_users_with_trade_count(limit=limit, offset=offset)

    return [
        AdminUserItemSchema(
            id=u.id,
            username=u.username,
            first_name=u.first_name,
            role=u.role,
            status=u.status,
            banned_until=u.banned_until.isoformat() if u.banned_until else None,
            ban_reason=u.ban_reason,
            default_balance=f"{u.default_balance:.2f}",
            trades_count=count,
            daily_free_ai_tokens=int(getattr(u, "daily_free_ai_tokens", 3) or 0),
            daily_free_backtests=int(getattr(u, "daily_free_backtests", 3) or 0),
            premium_ai_tokens=int(getattr(u, "premium_ai_tokens", 0) or 0),
            premium_backtest_tokens=int(getattr(u, "premium_backtest_tokens", 0) or 0),
            subscription_end_date=u.subscription_end_date.isoformat() if u.subscription_end_date else None,
            created_at=u.created_at.strftime("%Y-%m-%d %H:%M"),
            last_active_at=u.last_active_at.strftime("%Y-%m-%d %H:%M")
        )
        for u, count in rows
    ]


@router.post("/users/{target_user_id}/status")
async def update_user_status(
    target_user_id: int,
    payload: UpdateUserStatusSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Bans, unbans, or restricts a user."""
    updated = await AdminService.change_user_status(
        session=db,
        admin_id=admin_user.id,
        target_user_id=target_user_id,
        new_status=payload.status,
        ban_reason=payload.ban_reason,
        duration_minutes=payload.duration_minutes
    )
    return {
        "success": True,
        "message": f"وضعیت کاربر {target_user_id} به {updated.status} تغییر یافت."
    }


@router.get("/config")
async def get_dynamic_config(
    admin_user: AuthenticatedUser = Depends(require_admin)
):
    """Returns all current dynamic runtime settings from RAM cache."""
    return DynamicConfig.get_all()


@router.put("/config")
async def update_dynamic_config(
    payload: UpdateConfigSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Updates a dynamic setting in both PostgreSQL and RAM."""
    await AdminService.update_dynamic_config(
        session=db,
        admin_id=admin_user.id,
        key=payload.key,
        value=payload.value,
        description=payload.description
    )
    return {
        "success": True,
        "message": f"تنظیم '{payload.key}' با موفقیت به‌روزرسانی شد."
    }


@router.get("/audit-logs")
async def list_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Returns recent administrative and security audit actions."""
    system_repo = SystemRepository(db)
    logs = await system_repo.list_recent_audit_logs(limit=limit)
    return [
        {
            "id": l.id,
            "admin_id": l.admin_id,
            "action": l.action,
            "target_id": l.target_id,
            "details": l.details_json,
            "created_at": l.created_at.strftime("%Y-%m-%d %H:%M:%S")
        }
        for l in logs
    ]


@router.get("/template", response_model=ChannelTemplateSchema)
async def get_channel_template(
    admin_user: AuthenticatedUser = Depends(require_admin)
):
    """Returns the current Jinja2 channel post template and configured target channel ID."""
    template_str = DynamicConfig.get(
        "channel_post_template",
        DEFAULT_SETTINGS["channel_post_template"]
    )
    channel_id = DynamicConfig.get("channel_id") or str(settings.CHANNEL_ID or "")
    return ChannelTemplateSchema(template=template_str, channel_id=channel_id)


@router.put("/template")
async def update_channel_template(
    payload: ChannelTemplateSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Validates and updates the Jinja2 channel post template (and optional channel_id)."""
    ChannelService.validate_template(payload.template)

    await AdminService.update_dynamic_config(
        session=db,
        admin_id=admin_user.id,
        key="channel_post_template",
        value=payload.template,
        description="Jinja2 template for Telegram channel trade posts"
    )
    if payload.channel_id is not None:
        await AdminService.update_dynamic_config(
            session=db,
            admin_id=admin_user.id,
            key="channel_id",
            value=payload.channel_id.strip(),
            description="Target Telegram channel ID/username for trade publishing"
        )

    return {
        "success": True,
        "template": payload.template,
        "channelId": DynamicConfig.get("channel_id") or str(settings.CHANNEL_ID or "")
    }


@router.get("/payments")
async def list_payments_for_admin(
    status: Optional[str] = "PENDING",
    limit: int = Query(100, ge=1, le=200),
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Lists payment receipts for admin verification (PENDING by default, or ALL)."""
    filter_val = None if (status and status.upper() == "ALL") else status
    rows = await PaymentRepository(db).list_with_users(status_filter=filter_val, limit=limit)
    items = []
    for p, u in rows:
        item = SubscriptionService.serialize_payment(p, u)
        item["receiptImageUrl"] = f"/api/v1/admin/payments/{p.id}/receipt"
        items.append(item)
    return items


@router.get("/payments/{payment_id}/receipt")
async def get_payment_receipt_image(
    payment_id: int,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin-only protected endpoint serving uploaded VIP receipt images (never publicly mounted)."""
    payment = await PaymentRepository(db).get_by_id(payment_id)
    if not payment or not payment.receipt_image_url:
        raise NotFoundError("تصویر فیش یافت نشد.")

    filename = os.path.basename(payment.receipt_image_url)
    filepath = os.path.abspath(os.path.join(RECEIPTS_DIR, filename))
    receipts_root = os.path.abspath(RECEIPTS_DIR)
    if not filepath.startswith(receipts_root + os.sep) or not os.path.exists(filepath):
        raise NotFoundError("فایل فیش در سرور موجود نیست.")

    return FileResponse(filepath, media_type="image/webp")


@router.post("/payments/{payment_id}/approve")
async def approve_vip_payment(
    payment_id: int,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Approves a payment receipt and activates/extends user VIP subscription."""
    result = await SubscriptionService.approve_payment(db, admin_user.id, payment_id)
    return {"success": True, **result}


@router.post("/payments/{payment_id}/reject")
async def reject_vip_payment(
    payment_id: int,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Rejects a payment receipt."""
    payment = await SubscriptionService.reject_payment(db, admin_user.id, payment_id)
    return {"success": True, "payment": payment}


@router.post("/users/{target_user_id}/vip")
async def manual_edit_user_vip(
    target_user_id: int,
    payload: ManualVipEditSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Allows admin to manually add/subtract VIP days, set exact expiration date, or change role."""
    updated = await SubscriptionService.manual_update_vip(
        session=db,
        admin_id=admin_user.id,
        target_user_id=target_user_id,
        action=payload.action,
        days=payload.days,
        exact_date=payload.exact_date,
        role=payload.role,
    )
    return {
        "success": True,
        "role": updated.role,
        "premiumAiTokens": int(getattr(updated, "premium_ai_tokens", 0) or 0),
        "dailyFreeAiTokens": int(getattr(updated, "daily_free_ai_tokens", 3) or 0),
        "premiumBacktestTokens": int(getattr(updated, "premium_backtest_tokens", 0) or 0),
        "dailyFreeBacktests": int(getattr(updated, "daily_free_backtests", 3) or 0),
        "subscriptionEndDate": updated.subscription_end_date.isoformat() if updated.subscription_end_date else None,
    }


@router.post("/users/{target_user_id}/tokens")
async def add_user_premium_tokens(
    target_user_id: int,
    payload: AdminAddTokensSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Manually credits premium AI/backtest tokens and/or sets daily_free_backtests separately for a user."""
    updated = await SubscriptionService.add_manual_tokens(
        session=db,
        admin_id=admin_user.id,
        target_user_id=target_user_id,
        amount=payload.amount,
        daily_free_backtests=payload.daily_free_backtests,
        premium_backtest_tokens=payload.premium_backtest_tokens,
    )
    return {
        "success": True,
        "userId": updated.id,
        "premiumAiTokens": int(updated.premium_ai_tokens or 0),
        "dailyFreeAiTokens": int(updated.daily_free_ai_tokens or 0),
        "dailyFreeBacktests": int(getattr(updated, "daily_free_backtests", 3) or 0),
        "premiumBacktestTokens": int(getattr(updated, "premium_backtest_tokens", 0) or 0),
    }


@router.post("/broadcast/app")
async def publish_app_broadcast(
    payload: BroadcastMessageSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Stores or clears a global in-app alert banner returned by GET /api/v1/bootstrap."""
    clean_msg = payload.message.strip()
    value = (
        {
            "id": str(int(time.time() * 1000)),
            "message": clean_msg,
            "active": True,
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }
        if clean_msg
        else None
    )
    await AdminService.update_dynamic_config(
        session=db,
        admin_id=admin_user.id,
        key="app_broadcast",
        value=value,
        description="Global in-app broadcast alert banner",
    )
    await SystemRepository(db).add_audit_log(
        admin_id=admin_user.id,
        action="BROADCAST_APP",
        target_id="global",
        details={"active": bool(value), "message": clean_msg[:200]},
    )
    return {"success": True, "broadcast": value}


@router.post("/broadcast/bot")
async def send_bot_broadcast(
    payload: BroadcastMessageSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Sends a direct Telegram Bot API message to all registered non-banned users."""
    clean_msg = payload.message.strip()
    if not clean_msg:
        raise BusinessValidationError("متن پیام همگانی نمی‌تواند خالی باشد.")

    user_ids = (await db.execute(select(User.id).where(User.status != "BANNED"))).scalars().all()
    sent = 0
    failed = 0

    bot_token = settings.BOT_TOKEN or ""
    if bot_token and "Placeholder" not in bot_token and user_ids:
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        async with httpx.AsyncClient(timeout=10.0) as client:
            for uid in user_ids:
                try:
                    resp = await client.post(url, json={"chat_id": int(uid), "text": clean_msg})
                    if resp.status_code == 200:
                        sent += 1
                    else:
                        failed += 1
                except Exception:
                    failed += 1

    await SystemRepository(db).add_audit_log(
        admin_id=admin_user.id,
        action="BROADCAST_BOT",
        target_id="all_users",
        details={"total": len(user_ids), "sent": sent, "failed": failed, "preview": clean_msg[:150]},
    )
    return {"success": True, "total": len(user_ids), "sent": sent, "failed": failed}


@router.get("/token-plans")
async def list_token_plans_admin(
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Returns all editable AI token package plans from the TokenPlan table."""
    rows = (await db.execute(select(TokenPlan).order_by(TokenPlan.tokens.asc()))).scalars().all()
    return [
        {
            "id": p.id,
            "tokens": int(p.tokens),
            "price": int(p.price),
            "label": p.label,
            "isActive": bool(p.is_active),
        }
        for p in rows
    ]


@router.put("/token-plans")
async def update_token_plans_admin(
    payload: TokenPlansUpdateSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Updates dynamic TokenPlan prices/labels in PostgreSQL/SQLite and syncs runtime cache."""
    existing = {
        p.id: p
        for p in (await db.execute(select(TokenPlan))).scalars().all()
    }
    for item in payload.plans:
        pid = item.id.strip()
        row = existing.get(pid)
        if row:
            row.tokens = int(item.tokens)
            row.price = int(item.price)
            row.label = item.label.strip()
            row.is_active = bool(item.is_active)
        else:
            db.add(
                TokenPlan(
                    id=pid,
                    tokens=int(item.tokens),
                    price=int(item.price),
                    label=item.label.strip(),
                    is_active=bool(item.is_active),
                )
            )
    await db.commit()

    all_rows = (await db.execute(select(TokenPlan).order_by(TokenPlan.tokens.asc()))).scalars().all()
    packs_map = {
        p.id: {"id": p.id, "tokens": int(p.tokens), "price": int(p.price), "label": p.label, "isActive": bool(p.is_active)}
        for p in all_rows
        if p.is_active
    }
    await AdminService.update_dynamic_config(
        session=db,
        admin_id=admin_user.id,
        key="ai_token_packs",
        value=packs_map,
        description="Synced from TokenPlan table",
    )
    return {
        "success": True,
        "plans": [
            {
                "id": p.id,
                "tokens": int(p.tokens),
                "price": int(p.price),
                "label": p.label,
                "isActive": bool(p.is_active),
            }
            for p in all_rows
        ],
        "aiTokenPacks": packs_map,
    }


@router.put("/vip-settings")
async def update_vip_settings(
    payload: VipSettingsUpdateSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db)
):
    """Updates bank card info and 1/3/6-month VIP pricing in DynamicConfig."""
    await AdminService.update_dynamic_config(db, admin_user.id, "admin_card_number", payload.admin_card_number.strip())
    await AdminService.update_dynamic_config(db, admin_user.id, "admin_card_name", payload.admin_card_name.strip())
    await AdminService.update_dynamic_config(db, admin_user.id, "vip_prices", payload.vip_prices)
    return {"success": True, **SubscriptionService.get_vip_public_config()}


@router.get("/ai-settings", response_model=AiEconomySettingsSchema)
async def get_ai_economy_settings(
    admin_user: AuthenticatedUser = Depends(require_admin),
):
    """Returns dynamic AI & backtest economy settings."""
    return AiEconomySettingsSchema(
        ai_daily_free_limit=int(DynamicConfig.get("ai_daily_free_limit", 5)),
        vip_bundle_tokens=int(DynamicConfig.get("vip_bundle_tokens", 50)),
        backtest_token_unit_price=SubscriptionService.get_backtest_token_unit_price(),
        vip_backtest_tokens_bonus=SubscriptionService.get_vip_backtest_tokens_bonus(),
    )


@router.put("/ai-settings")
async def update_ai_economy_settings(
    payload: AiEconomySettingsSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Dynamically updates AI/backtest economy settings in PostgreSQL & RAM."""
    await AdminService.update_dynamic_config(
        db, admin_user.id, "ai_daily_free_limit", int(payload.ai_daily_free_limit)
    )
    await AdminService.update_dynamic_config(
        db, admin_user.id, "vip_bundle_tokens", int(payload.vip_bundle_tokens)
    )
    if payload.backtest_token_unit_price is not None:
        await AdminService.update_dynamic_config(
            db, admin_user.id, "backtest_token_unit_price", int(payload.backtest_token_unit_price)
        )
    if payload.vip_backtest_tokens_bonus is not None:
        await AdminService.update_dynamic_config(
            db, admin_user.id, "vip_backtest_tokens_bonus", int(payload.vip_backtest_tokens_bonus)
        )
    current_bundled = dict(
        DynamicConfig.get("vip_bundled_ai_tokens", SubscriptionService.DEFAULT_BUNDLED_TOKENS)
    )
    current_bundled["1"] = int(payload.vip_bundle_tokens)
    await AdminService.update_dynamic_config(db, admin_user.id, "vip_bundled_ai_tokens", current_bundled)
    return {
        "success": True,
        "aiDailyFreeLimit": int(payload.ai_daily_free_limit),
        "vipBundleTokens": int(payload.vip_bundle_tokens),
        "backtestTokenUnitPrice": SubscriptionService.get_backtest_token_unit_price(),
        "vipBacktestTokensBonus": SubscriptionService.get_vip_backtest_tokens_bonus(),
    }


async def _serialize_admin_alerts_state(db: AsyncSession, cfg: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "master_enabled": bool(cfg.get("master_enabled", True)),
        "features": cfg.get("features", {}),
        "feature_metadata": build_features_metadata(cfg),
        "next_runs": compute_next_runs(global_config=cfg),
        "subscribers": await count_feature_subscribers(),
        "dispatcher": notification_dispatcher.get_health(),
    }


@router.get("/alerts/config")
async def get_admin_alerts_config(
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Returns full dynamic global alerts config, feature metadata, next runs, subscriber counts, and dispatcher health."""
    cfg = await get_alerts_global_config(db)
    return await _serialize_admin_alerts_state(db, cfg)


@router.patch("/alerts/config")
async def patch_admin_alerts_config(
    payload: AdminAlertsConfigPatchSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Validates and saves global alert overrides, invalidates cache, and reschedules APScheduler jobs live."""
    patch_dict = payload.model_dump(exclude_unset=True)
    updated_cfg = await update_alerts_global_config(
        session=db,
        patch=patch_dict,
        admin_id=admin_user.id,
    )
    return await _serialize_admin_alerts_state(db, updated_cfg)


@router.post("/alerts/test")
async def send_admin_test_alert(
    payload: AdminAlertTestSchema,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Enqueues a real [تست ادمین] alert through notification_dispatcher to the requesting admin's Telegram ID."""
    cfg = await get_alerts_global_config(db)
    is_combined = payload.feature_key == "candle_close_combined"
    base_key = "daily_close" if is_combined else payload.feature_key
    text, kb = build_session_reminder_payload(
        base_key,
        is_combined_sunday=is_combined,
        global_config=cfg,
        is_admin_test=True,
    )
    enqueued = notification_dispatcher.enqueue(
        admin_user.id,
        text,
        reply_markup=kb,
        critical=True,
    )
    return {
        "success": True,
        "feature_key": payload.feature_key,
        "enqueued": bool(enqueued),
        "dispatcher": notification_dispatcher.get_health(),
    }
