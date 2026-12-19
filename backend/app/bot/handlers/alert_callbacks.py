from datetime import datetime
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

from app.core.logger import logger
from app.database.session import AsyncSessionLocal
from app.repositories.user_repo import UserRepository
from app.services.alert_schedules import (
    FEATURE_REGISTRY,
    apply_alert_preference_update,
    compute_next_runs,
    get_alerts_global_config,
    get_cached_alerts_global_config,
    get_effective_alert_prefs,
    is_user_active_vip,
    utf16_length,
)

router = Router()

_TEHRAN_TZ = ZoneInfo("Asia/Tehran")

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
    "london_open": FEATURE_REGISTRY["london_open"]["default_help"],
    "ny_open": FEATURE_REGISTRY["ny_open"]["default_help"],
    "daily_close": FEATURE_REGISTRY["daily_close"]["default_help"],
    "weekly_close": FEATURE_REGISTRY["weekly_close"]["default_help"],
    "candle_close_combined": (
        "امشب هم‌زمان کندل روزانه و هفتگی ساعت ۰۰:۰۰ UTC بسته می‌شوند. "
        "این دو نقطه مهم جهت کلی بازار را تایید می‌کنند؛ پیش از کلوز یادآوری کردیم."
    ),
}


def get_alert_help_text(key: str) -> str:
    """Returns admin-customized help text (<170 UTF-16) when configured, else default."""
    if key in FEATURE_REGISTRY:
        cfg = get_cached_alerts_global_config()
        custom = cfg.get("features", {}).get(key, {}).get("custom_help")
        if isinstance(custom, str) and custom.strip() and utf16_length(custom.strip()) < 170:
            return custom.strip()
    return HELP_POPUP_TEXTS[key]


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


def _format_tehran_clock(iso_utc: Optional[str]) -> str:
    if not iso_utc:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_utc)
        tehran_dt = dt.astimezone(_TEHRAN_TZ)
        return tehran_dt.strftime("%H:%M")
    except Exception:
        return "—"


def build_user_alerts_dashboard(
    db_user: Any,
    global_cfg: Dict[str, Any],
    is_vip: bool,
) -> tuple[str, InlineKeyboardMarkup]:
    """Builds the dynamic user session/candle alerts inline dashboard for Telegram Bot."""
    master_global = bool(global_cfg.get("master_enabled", True))
    user_notif_raw = getattr(db_user, "notifications_enabled", None)
    user_master = True if user_notif_raw is None else bool(user_notif_raw)
    prefs = get_effective_alert_prefs(db_user)
    next_runs = compute_next_runs(global_config=global_cfg)
    features_cfg = global_cfg.get("features", {})

    lines = ["🔔 <b>مدیریت یادآورها و هشدارهای سشن</b>\n"]
    if not master_global:
        lines.append("⚠️ <i>سیستم یادآورها موقتاً توسط مدیریت متوقف شده است.</i>\n")
    else:
        lines.append(
            f"• وضعیت دریافت اعلان شما: <b>{'روشن ✅' if user_master else 'خاموش ❌'}</b>"
        )
        lines.append("برای فعال یا غیرفعال کردن هر یادآور روی آن بزنید (راهنما با ❓):\n")

    rows = [
        [
            InlineKeyboardButton(
                text=f"{'✅ اعلان‌های من: روشن' if user_master else '❌ اعلان‌های من: خاموش'}",
                callback_data="ual_toggle_master",
            )
        ]
    ]

    enabled_count = 0
    for key, meta in FEATURE_REGISTRY.items():
        fcfg = features_cfg.get(key, {})
        if not master_global or not bool(fcfg.get("enabled", True)):
            continue
        enabled_count += 1
        vip_only = bool(fcfg.get("vip_only", False))
        locked = vip_only and not is_vip
        lead_min = int(fcfg.get("lead_minutes", meta["default_lead_minutes"]))
        tehran_time = _format_tehran_clock(next_runs.get(key))
        is_on = bool(prefs.get(key))

        status_icon = "🔒" if locked else ("✅" if is_on else "⬜")
        vip_suffix = " (VIP)" if vip_only else ""
        lines.append(
            f"{status_icon} <b>{meta['title']}</b>{vip_suffix} — {lead_min} دقیقه قبل | بعدی: <code>{tehran_time} تهران</code>"
        )
        rows.append([
            InlineKeyboardButton(
                text=f"{status_icon} {meta['title']} ({lead_min}د){' 🔒' if locked else ''}",
                callback_data=f"ual_tog:{key}",
            ),
            InlineKeyboardButton(
                text="❓",
                callback_data=f"alert_help:{key}",
            ),
        ])

    if master_global and enabled_count == 0:
        lines.append("<i>در حال حاضر هیچ یادآوری توسط مدیریت فعال نیست.</i>")

    rows.append([InlineKeyboardButton(text="🔄 بروزرسانی", callback_data="ual_refresh")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def _load_user_context(telegram_id: int, first_name: str, username: Optional[str]):
    async with AsyncSessionLocal() as session:
        repo = UserRepository(session)
        db_user = await repo.get_or_create(
            telegram_id=telegram_id,
            first_name=first_name or "کاربر",
            username=username,
        )
        global_cfg = await get_alerts_global_config(session)
        is_vip = is_user_active_vip(db_user.role, db_user.subscription_end_date, db_user.id)
        return db_user, global_cfg, is_vip


async def _is_user_restricted(user_id: int) -> bool:
    async with AsyncSessionLocal() as session:
        db_user = await UserRepository(session).get_by_id(user_id)
        return bool(db_user and getattr(db_user, "is_restricted", False))


async def _edit_dashboard_safely(query: CallbackQuery, text: str, markup: InlineKeyboardMarkup) -> None:
    if query.message is None or not hasattr(query.message, "edit_text"):
        return
    try:
        await query.message.edit_text(text=text, reply_markup=markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            logger.warning(f"Failed updating user alerts dashboard: {exc}")


@router.callback_query(F.data == "btn_session_alerts")
async def handle_open_user_alerts(query: CallbackQuery):
    user = query.from_user
    if not user:
        await query.answer()
        return

    db_user, global_cfg, is_vip = await _load_user_context(user.id, user.first_name or "کاربر", user.username)
    if getattr(db_user, "is_restricted", False):
        await query.answer("حساب شما مسدود است.", show_alert=True)
        return

    text, markup = build_user_alerts_dashboard(db_user, global_cfg, is_vip)
    if query.message is not None:
        await query.message.answer(text, reply_markup=markup)
    await query.answer()


@router.callback_query(F.data == "ual_refresh")
async def handle_refresh_user_alerts(query: CallbackQuery):
    user = query.from_user
    if not user:
        await query.answer()
        return

    db_user, global_cfg, is_vip = await _load_user_context(user.id, user.first_name or "کاربر", user.username)
    if getattr(db_user, "is_restricted", False):
        await query.answer("حساب شما مسدود است.", show_alert=True)
        return

    text, markup = build_user_alerts_dashboard(db_user, global_cfg, is_vip)
    await _edit_dashboard_safely(query, text, markup)
    await query.answer("بروزرسانی شد.")


@router.callback_query(F.data == "ual_toggle_master")
async def handle_toggle_user_master_alerts(query: CallbackQuery):
    user = query.from_user
    if not user:
        await query.answer()
        return

    db_user, global_cfg, is_vip = await _load_user_context(user.id, user.first_name or "کاربر", user.username)
    if getattr(db_user, "is_restricted", False):
        await query.answer("حساب شما مسدود است.", show_alert=True)
        return

    current_master = True if getattr(db_user, "notifications_enabled", None) is None else bool(db_user.notifications_enabled)
    next_master = not current_master

    async with AsyncSessionLocal() as session:
        await apply_alert_preference_update(
            session=session,
            user_id=user.id,
            key="notifications_enabled",
            value=next_master,
        )
        updated_user = await UserRepository(session).get_by_id(user.id)

    text, markup = build_user_alerts_dashboard(updated_user or db_user, global_cfg, is_vip)
    await _edit_dashboard_safely(query, text, markup)
    await query.answer("اعلان‌ها روشن شد ✅" if next_master else "اعلان‌ها خاموش شد 🔕")


@router.callback_query(F.data.startswith("ual_tog:"))
async def handle_toggle_user_feature_alert(query: CallbackQuery):
    user = query.from_user
    if not user:
        await query.answer()
        return

    key = (query.data or "").split(":", 1)[1].strip()
    if key not in MUTE_WHITELIST:
        await query.answer()
        return

    db_user, global_cfg, is_vip = await _load_user_context(user.id, user.first_name or "کاربر", user.username)
    if getattr(db_user, "is_restricted", False):
        await query.answer("حساب شما مسدود است.", show_alert=True)
        return

    if not global_cfg.get("master_enabled", True):
        await query.answer("⚠️ سیستم یادآورها موقتاً توسط مدیریت متوقف شده است.", show_alert=True)
        return

    feat_cfg = global_cfg.get("features", {}).get(key, {})
    if not feat_cfg.get("enabled", True):
        text, markup = build_user_alerts_dashboard(db_user, global_cfg, is_vip)
        await _edit_dashboard_safely(query, text, markup)
        await query.answer("⚠️ این یادآور توسط مدیریت غیرفعال شده است.", show_alert=True)
        return

    current_val = bool(get_effective_alert_prefs(db_user).get(key))
    next_val = not current_val

    if next_val and feat_cfg.get("vip_only", False) and not is_vip:
        await query.answer(
            "🔒 این یادآور ویژه کاربران VIP است. برای فعال‌سازی اشتراک VIP تهیه کنید.",
            show_alert=True,
        )
        return

    async with AsyncSessionLocal() as session:
        await apply_alert_preference_update(
            session=session,
            user_id=user.id,
            key=f"sessions.{key}",
            value=next_val,
        )
        updated_user = await UserRepository(session).get_by_id(user.id)

    text, markup = build_user_alerts_dashboard(updated_user or db_user, global_cfg, is_vip)
    await _edit_dashboard_safely(query, text, markup)
    title = FEATURE_REGISTRY[key]["title"]
    await query.answer(f"{'✅ فعال شد:' if next_val else '🔕 خاموش شد:'} {title}")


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

    await query.answer(text=get_alert_help_text(key), show_alert=True)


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
