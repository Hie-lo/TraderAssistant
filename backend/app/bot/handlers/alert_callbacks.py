from typing import Optional

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from app.core.logger import logger
from app.database.session import AsyncSessionLocal
from app.repositories.user_repo import UserRepository
from app.services.alert_schedules import apply_alert_preference_update

router = Router()

HELP_WHITELIST = frozenset({
    "london_open",
    "ny_open",
    "daily_close",
    "weekly_close",
    "candle_close_combined",
})

MUTE_WHITELIST = frozenset({
    "london_open",
    "ny_open",
    "daily_close",
    "weekly_close",
})

# HARD RULE: Every string MUST remain strictly < 170 characters (and UTF-16 code units < 170).
HELP_POPUP_TEXTS = {
    "london_open": (
        "سشن لندن ساعت ۰۸:۰۰ به وقت لندن باز می‌شود و حجم معاملات کریپتو را بالا می‌برد. "
        "این هشدار ۱۰ دقیقه قبل ارسال می‌شود تا سطوح و حد ضرر خود را چک کنید."
    ),
    "ny_open": (
        "بازار سهام آمریکا ساعت ۰۹:۳۰ به وقت نیویورک باز می‌شود و بیشترین نوسان روز را دارد. "
        "این یادآور ۱۰ دقیقه قبل می‌رسد تا برای اسپایک‌های نقدینگی آماده باشید."
    ),
    "daily_close": (
        "کندل روزانه کریپتو ساعت ۰۰:۰۰ UTC بسته می‌شود و روند روز را تثبیت می‌کند. "
        "این پیام ۱۰ دقیقه قبل می‌رسد تا پیش از بسته‌شدن کندل تصمیم بگیرید."
    ),
    "weekly_close": (
        "کندل هفتگی بامداد دوشنبه ۰۰:۰۰ UTC بسته می‌شود و جهت کلی هفته را مشخص می‌کند. "
        "۱۰ دقیقه قبل اطلاع می‌دهیم تا معاملات باز و سطوح کلان را بررسی کنید."
    ),
    "candle_close_combined": (
        "امشب هم‌زمان کندل روزانه و هفتگی ساعت ۰۰:۰۰ UTC بسته می‌شوند. "
        "این دو نقطه مهم جهت کلی بازار را تایید می‌کنند؛ ۱۰ دقیقه قبل یادآوری کردیم."
    ),
}


def remove_mute_button_from_markup(
    markup: Optional[InlineKeyboardMarkup],
    target_callback_data: str,
) -> Optional[InlineKeyboardMarkup]:
    """Removes ONLY the clicked mute button while preserving remaining mute/help buttons."""
    if not markup or not getattr(markup, "inline_keyboard", None):
        return None
    new_rows = []
    for row in markup.inline_keyboard:
        kept = [btn for btn in row if getattr(btn, "callback_data", None) != target_callback_data]
        if kept:
            new_rows.append(kept)
    if not new_rows:
        return None
    return InlineKeyboardMarkup(inline_keyboard=new_rows)


async def _is_user_restricted(user_id: int) -> bool:
    async with AsyncSessionLocal() as session:
        db_user = await UserRepository(session).get_by_id(user_id)
        return bool(db_user and getattr(db_user, "is_restricted", False))


@router.callback_query(F.data.startswith("alert_help:"))
async def handle_alert_help_callback(query: CallbackQuery):
    user = query.from_user
    if not user:
        await query.answer()
        return

    key = (query.data or "").split(":", 1)[1].strip()
    if key not in HELP_WHITELIST:
        await query.answer()
        return

    if await _is_user_restricted(user.id):
        await query.answer("حساب شما مسدود است.", show_alert=True)
        return

    await query.answer(text=HELP_POPUP_TEXTS[key], show_alert=True)


@router.callback_query(F.data.startswith("alert_mute:"))
async def handle_alert_mute_callback(query: CallbackQuery):
    user = query.from_user
    if not user:
        await query.answer()
        return

    callback_data = (query.data or "").strip()
    key = callback_data.split(":", 1)[1].strip()
    if key not in MUTE_WHITELIST:
        await query.answer()
        return

    if await _is_user_restricted(user.id):
        await query.answer("حساب شما مسدود است.", show_alert=True)
        return

    try:
        async with AsyncSessionLocal() as session:
            await apply_alert_preference_update(
                session=session,
                user_id=user.id,
                key=f"sessions.{key}",
                value=False,
            )
    except Exception as exc:
        logger.warning(f"Failed muting alert '{key}' for user {user.id}: {exc}")
        await query.answer("خطا در بروزرسانی تنظیمات. لطفاً دوباره تلاش کنید.", show_alert=True)
        return

    if query.message is not None and hasattr(query.message, "edit_reply_markup"):
        updated_markup = remove_mute_button_from_markup(
            getattr(query.message, "reply_markup", None),
            callback_data,
        )
        try:
            await query.message.edit_reply_markup(reply_markup=updated_markup)
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                logger.warning(f"edit_reply_markup warning for user {user.id}: {exc}")
        except Exception as exc:
            logger.warning(f"edit_reply_markup failed for user {user.id}: {exc}")

    labels = {
        "london_open": "سشن لندن",
        "ny_open": "بازار نیویورک",
        "daily_close": "کندل روزانه",
        "weekly_close": "کندل هفتگی",
    }
    await query.answer(f"🔕 یادآور {labels.get(key, '')} خاموش شد.", show_alert=False)
