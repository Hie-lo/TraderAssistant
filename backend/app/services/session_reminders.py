import html
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select

from app.core.logger import logger
from app.database.session import AsyncSessionLocal
from app.models.user import User
from app.services.alert_schedules import (
    FEATURE_REGISTRY,
    get_alerts_global_config,
    get_cached_alerts_global_config,
    get_effective_alert_prefs,
    is_user_active_vip,
)
from app.services.notifier import notification_dispatcher

_BATCH_SIZE = 500


def build_session_reminder_payload(
    session_key: str,
    is_combined_sunday: bool = False,
    global_config: Optional[Dict[str, Any]] = None,
    is_admin_test: bool = False,
) -> tuple[str, InlineKeyboardMarkup]:
    """Builds the Persian reminder body (with optional custom message) and inline keyboard."""
    cfg = global_config if isinstance(global_config, dict) else get_cached_alerts_global_config()
    features_cfg = cfg.get("features", {}) if isinstance(cfg.get("features"), dict) else {}

    if is_combined_sunday:
        daily_cfg = features_cfg.get("daily_close", {})
        weekly_cfg = features_cfg.get("weekly_close", {})
        lead_min = int(daily_cfg.get("lead_minutes", FEATURE_REGISTRY["daily_close"]["default_lead_minutes"]))
        custom_daily = daily_cfg.get("custom_message")
        custom_weekly = weekly_cfg.get("custom_message")
        custom_parts = []
        if isinstance(custom_daily, str) and custom_daily.strip():
            custom_parts.append(html.escape(custom_daily.strip()))
        if isinstance(custom_weekly, str) and custom_weekly.strip():
            custom_parts.append(html.escape(custom_weekly.strip()))
        if custom_parts:
            text = (
                "🕯 <b>[یادآور ترکیبی روزانه و هفتگی]</b>\n\n"
                + "\n\n".join(custom_parts)
            )
        else:
            text = (
                f"🕯 <b>{lead_min} دقیقه تا بسته شدن کندل روزانه و هفتگی (UTC)</b>\n\n"
                "• بسته شدن کندل روزانه و هفتگی بیت‌کوین و بازار کریپتو ساعت ۰۰:۰۰ بامداد UTC\n"
                "• فرصت بررسی ساختار هفتگی، سطوح کلیدی و مدیریت ریسک پوزیشن‌های باز"
            )
        if is_admin_test:
            text = f"🧪 <b>[تست ادمین]</b>\n\n{text}"
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="❓ این چیه؟",
                        callback_data="alert_help:candle_close_combined",
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="🔕 خاموش روزانه",
                        callback_data="alert_mute:daily_close",
                    ),
                    InlineKeyboardButton(
                        text="🔕 خاموش هفتگی",
                        callback_data="alert_mute:weekly_close",
                    ),
                ],
            ]
        )
        return text, keyboard

    meta = FEATURE_REGISTRY[session_key]
    feat_cfg = features_cfg.get(session_key, {})
    lead_min = int(feat_cfg.get("lead_minutes", meta["default_lead_minutes"]))
    custom_msg = feat_cfg.get("custom_message")
    if isinstance(custom_msg, str) and custom_msg.strip():
        text = html.escape(custom_msg.strip())
    else:
        text = meta["default_message"].format(lead_minutes=lead_min)

    if is_admin_test:
        text = f"🧪 <b>[تست ادمین]</b>\n\n{text}"

    mute_labels = {
        "london_open": "🔕 خاموش",
        "ny_open": "🔕 خاموش",
        "daily_close": "🔕 خاموش روزانه",
        "weekly_close": "🔕 خاموش هفتگی",
    }
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❓ این چیه؟",
                    callback_data=f"alert_help:{session_key}",
                ),
                InlineKeyboardButton(
                    text=mute_labels.get(session_key, "🔕 خاموش"),
                    callback_data=f"alert_mute:{session_key}",
                ),
            ]
        ]
    )
    return text, keyboard


async def count_feature_subscribers() -> Dict[str, int]:
    """Counts opted-in, unrestricted active subscribers per alert feature via keyset batches."""
    counts = {key: 0 for key in FEATURE_REGISTRY}
    last_id = 0
    while True:
        async with AsyncSessionLocal() as session:
            stmt = (
                select(User.id, User.alert_preferences)
                .where(
                    User.id > last_id,
                    User.notifications_enabled.is_(True),
                    User.is_restricted.is_(False),
                )
                .order_by(User.id.asc())
                .limit(_BATCH_SIZE)
            )
            rows = (await session.execute(stmt)).all()
        if not rows:
            break
        last_id = rows[-1][0]
        for _, raw_prefs in rows:
            prefs = get_effective_alert_prefs(raw_prefs)
            for key in FEATURE_REGISTRY:
                if prefs.get(key):
                    counts[key] += 1
    return counts


async def dispatch_feature_reminders(
    feature_key: str,
    now_utc: Optional[datetime] = None,
) -> int:
    """Runtime-enforced, keyset-paginated job respecting master_enabled, vip_only, and Sunday dedup."""
    if feature_key not in FEATURE_REGISTRY:
        logger.warning(f"Ignoring unknown reminder feature_key='{feature_key}'.")
        return 0

    async with AsyncSessionLocal() as session:
        global_cfg = await get_alerts_global_config(session)

    if not global_cfg.get("master_enabled", True):
        logger.info(f"Reminder '{feature_key}' skipped: alerts master_enabled is False.")
        return 0

    features_cfg = global_cfg.get("features", {})
    feat_cfg = features_cfg.get(feature_key, {})
    if not feat_cfg.get("enabled", True):
        logger.info(f"Reminder '{feature_key}' skipped: feature is globally disabled.")
        return 0

    ref_now = now_utc or datetime.now(timezone.utc)
    is_sunday = ref_now.weekday() == 6

    daily_cfg = features_cfg.get("daily_close", {})
    weekly_cfg = features_cfg.get("weekly_close", {})
    same_sunday_lead = (
        is_sunday
        and bool(daily_cfg.get("enabled", True))
        and bool(weekly_cfg.get("enabled", True))
        and int(daily_cfg.get("lead_minutes", 10)) == int(weekly_cfg.get("lead_minutes", 10))
    )

    primary_payload = build_session_reminder_payload(
        feature_key, is_combined_sunday=False, global_config=global_cfg
    )
    combined_payload = (
        build_session_reminder_payload("daily_close", is_combined_sunday=True, global_config=global_cfg)
        if feature_key == "daily_close" and same_sunday_lead
        else None
    )

    last_id = 0
    enqueued = 0
    feat_vip_only = bool(feat_cfg.get("vip_only", False))
    weekly_vip_only = bool(weekly_cfg.get("vip_only", False))
    daily_vip_only = bool(daily_cfg.get("vip_only", False))

    while True:
        async with AsyncSessionLocal() as session:
            stmt = (
                select(User.id, User.role, User.subscription_end_date, User.alert_preferences)
                .where(
                    User.id > last_id,
                    User.notifications_enabled.is_(True),
                    User.is_restricted.is_(False),
                )
                .order_by(User.id.asc())
                .limit(_BATCH_SIZE)
            )
            rows = (await session.execute(stmt)).all()

        if not rows:
            break

        last_id = rows[-1][0]
        for uid, role, sub_end, raw_prefs in rows:
            prefs = get_effective_alert_prefs(raw_prefs)
            if not prefs.get(feature_key):
                continue

            is_vip = is_user_active_vip(role, sub_end, user_id=uid, now_utc=ref_now)
            if feat_vip_only and not is_vip:
                continue

            if feature_key == "daily_close" and same_sunday_lead and combined_payload is not None:
                eligible_for_weekly = bool(prefs.get("weekly_close")) and (not weekly_vip_only or is_vip)
                if eligible_for_weekly:
                    text, kb = combined_payload
                else:
                    text, kb = primary_payload
                if notification_dispatcher.enqueue(uid, text, reply_markup=kb):
                    enqueued += 1
            elif feature_key == "weekly_close" and same_sunday_lead:
                eligible_for_daily = bool(prefs.get("daily_close")) and (not daily_vip_only or is_vip)
                if eligible_for_daily:
                    # Already sent inside the single combined Sunday message by daily_close
                    continue
                text, kb = primary_payload
                if notification_dispatcher.enqueue(uid, text, reply_markup=kb):
                    enqueued += 1
            else:
                text, kb = primary_payload
                if notification_dispatcher.enqueue(uid, text, reply_markup=kb):
                    enqueued += 1

    logger.info(f"Reminder job '{feature_key}' (sunday={is_sunday}) enqueued {enqueued} notifications.")
    return enqueued


async def dispatch_session_open_reminders(session_key: str) -> int:
    """Backward-compatible wrapper delegating to dispatch_feature_reminders."""
    return await dispatch_feature_reminders(session_key)


async def dispatch_candle_close_reminders(now_utc: Optional[datetime] = None) -> int:
    """Backward-compatible helper running daily_close + weekly_close check cleanly."""
    ref_now = now_utc or datetime.now(timezone.utc)
    count = await dispatch_feature_reminders("daily_close", now_utc=ref_now)
    if ref_now.weekday() == 6:
        count += await dispatch_feature_reminders("weekly_close", now_utc=ref_now)
    return count
