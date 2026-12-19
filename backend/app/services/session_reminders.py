from datetime import datetime, timezone
from typing import Optional

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select

from app.core.logger import logger
from app.database.session import AsyncSessionLocal
from app.models.user import User
from app.services.alert_schedules import get_effective_alert_prefs
from app.services.notifier import notification_dispatcher

_BATCH_SIZE = 500


def build_session_reminder_payload(
    session_key: str,
    is_combined_sunday: bool = False,
) -> tuple[str, InlineKeyboardMarkup]:
    """Builds the Persian reminder body and inline keyboard for session/candle reminders."""
    if is_combined_sunday:
        text = (
            "🕯 <b>۱۰ دقیقه تا بسته شدن کندل روزانه و هفتگی (UTC)</b>\n\n"
            "• بسته شدن کندل روزانه و هفتگی بیت‌کوین و بازار کریپتو ساعت ۰۰:۰۰ بامداد UTC\n"
            "• فرصت بررسی ساختار هفتگی، سطوح کلیدی و مدیریت ریسک پوزیشن‌های باز"
        )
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

    templates = {
        "london_open": (
            "🇬🇧 <b>۱۰ دقیقه تا باز شدن سشن لندن (۰۸:۰۰ لندن)</b>\n\n"
            "• افزایش نقدینگی و نوسانات جفت‌ارزها و کریپتو هم‌زمان با شروع سشن اروپا\n"
            "• سطوح کلیدی و حد ضرر معاملات خود را بررسی کنید."
        ),
        "ny_open": (
            "🇺🇸 <b>۱۰ دقیقه تا باز شدن بازار نیویورک (۰۹:۳۰ شرق آمریکا)</b>\n\n"
            "• اوج حجم معاملات و هم‌پوشانی نقدینگی سشن آمریکا\n"
            "• مراقب اسپایک‌های قیمتی و اخبار ابتدای سشن باشید."
        ),
        "daily_close": (
            "🕯 <b>۱۰ دقیقه تا بسته شدن کندل روزانه (۰۰:۰۰ UTC)</b>\n\n"
            "• تایید نهایی کندل روزانه و بررسی تغییر روند یا سطوح حمایت و مقاومت."
        ),
        "weekly_close": (
            "📅 <b>۱۰ دقیقه تا بسته شدن کندل هفتگی (۰۰:۰۰ UTC دوشنبه)</b>\n\n"
            "• بسته شدن کندل هفتگی و تثبیت ساختار کلان بازار."
        ),
    }
    mute_labels = {
        "london_open": "🔕 خاموش",
        "ny_open": "🔕 خاموش",
        "daily_close": "🔕 خاموش روزانه",
        "weekly_close": "🔕 خاموش هفتگی",
    }
    text = templates[session_key]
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


async def dispatch_session_open_reminders(session_key: str) -> int:
    """Keyset-paginated job enqueueing London or NY open reminders for opted-in users."""
    last_id = 0
    enqueued = 0
    text, keyboard = build_session_reminder_payload(session_key)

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
        for uid, raw_prefs in rows:
            prefs = get_effective_alert_prefs(raw_prefs)
            if prefs.get(session_key):
                if notification_dispatcher.enqueue(uid, text, reply_markup=keyboard):
                    enqueued += 1

    logger.info(f"Session reminder job '{session_key}' enqueued {enqueued} notifications.")
    return enqueued


async def dispatch_candle_close_reminders(now_utc: Optional[datetime] = None) -> int:
    """Keyset-paginated 23:50 UTC job deduplicating Sunday daily+weekly close into one message."""
    ref_now = now_utc or datetime.now(timezone.utc)
    is_sunday = ref_now.weekday() == 6

    combined_payload = build_session_reminder_payload("daily_close", is_combined_sunday=True)
    daily_payload = build_session_reminder_payload("daily_close", is_combined_sunday=False)
    weekly_payload = build_session_reminder_payload("weekly_close", is_combined_sunday=False)

    last_id = 0
    enqueued = 0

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
        for uid, raw_prefs in rows:
            prefs = get_effective_alert_prefs(raw_prefs)
            want_daily = bool(prefs.get("daily_close"))
            want_weekly = bool(is_sunday and prefs.get("weekly_close"))

            if want_daily and want_weekly:
                text, kb = combined_payload
                if notification_dispatcher.enqueue(uid, text, reply_markup=kb):
                    enqueued += 1
            elif want_daily:
                text, kb = daily_payload
                if notification_dispatcher.enqueue(uid, text, reply_markup=kb):
                    enqueued += 1
            elif want_weekly:
                text, kb = weekly_payload
                if notification_dispatcher.enqueue(uid, text, reply_markup=kb):
                    enqueued += 1

    logger.info(
        f"Candle close reminder job (sunday={is_sunday}) enqueued {enqueued} notifications."
    )
    return enqueued
