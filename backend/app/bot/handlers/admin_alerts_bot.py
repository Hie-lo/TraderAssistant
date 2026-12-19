import time
from datetime import datetime
from typing import Any, Dict
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.filters import is_db_admin
from app.bot.keyboards import get_admin_panel_keyboard
from app.bot.states import AdminAlertsFSM
from app.core.dynamic_config import DynamicConfig
from app.core.logger import logger
from app.database.session import AsyncSessionLocal
from app.services.alert_schedules import (
    FEATURE_REGISTRY,
    MAX_CUSTOM_HELP_UTF16,
    MAX_CUSTOM_MESSAGE_CHARS,
    compute_next_runs,
    get_alerts_global_config,
    update_alerts_global_config,
    utf16_length,
)
from app.services.notifier import notification_dispatcher
from app.services.session_reminders import (
    build_session_reminder_payload,
    count_feature_subscribers,
)

router = Router()

_TEHRAN_TZ = ZoneInfo("Asia/Tehran")
FSM_TIMEOUT_SECONDS = 300


def _format_next_run_dual(iso_utc: str | None) -> str:
    if not iso_utc:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_utc)
        tehran = dt.astimezone(_TEHRAN_TZ).strftime("%H:%M")
        utc = dt.strftime("%H:%M")
        return f"{tehran} تهران ({utc} UTC)"
    except Exception:
        return "—"


def build_admin_alerts_main_view(
    global_cfg: Dict[str, Any],
    subscribers: Dict[str, int],
    dispatcher_health: Dict[str, Any],
) -> tuple[str, InlineKeyboardMarkup]:
    master = bool(global_cfg.get("master_enabled", True))
    features = global_cfg.get("features", {})

    lines = [
        "🔔 <b>مدیریت هوشمند یادآورها و هشدارها</b>\n",
        f"• وضعیت کلی سیستم: <b>{'روشن ✅' if master else 'خاموش ⛔'}</b>",
        (
            f"• دیسپچر هم‌زمان: <b>{'فعال ✅' if dispatcher_health.get('running') else 'متوقف ⚠️'}</b> "
            f"(کارگرها: {dispatcher_health.get('workers_alive', 0)}/{dispatcher_health.get('worker_count', 6)} | "
            f"صف: {dispatcher_health.get('queue_size', 0)})"
        ),
        "\n📊 <b>وضعیت و مشترکین هر یادآور:</b>",
    ]

    rows = [
        [
            InlineKeyboardButton(
                text=f"{'🔴 خاموش کردن کل سیستم یادآورها' if master else '🟢 روشن کردن کل سیستم یادآورها'}",
                callback_data="admal_master",
            )
        ]
    ]

    for key, meta in FEATURE_REGISTRY.items():
        fcfg = features.get(key, {})
        en = bool(fcfg.get("enabled", True))
        vip = bool(fcfg.get("vip_only", False))
        lead = int(fcfg.get("lead_minutes", meta["default_lead_minutes"]))
        sub_cnt = int(subscribers.get(key, 0))
        icon = "✅" if en else "❌"
        vip_lbl = "🔒 VIP" if vip else "عمومی"
        lines.append(f"{icon} <b>{meta['title']}</b> | {lead}د قبل | {vip_lbl} | مشترکین: <code>{sub_cnt}</code>")
        rows.append([
            InlineKeyboardButton(
                text=f"{icon} {meta['title']} | {lead}دقیقه | {vip_lbl}",
                callback_data=f"admal_f:{key}",
            )
        ])

    rows.append([
        InlineKeyboardButton(text="🔄 بروزرسانی", callback_data="admal_main"),
        InlineKeyboardButton(text="🔙 بازگشت به پنل ادمین", callback_data="admal_back_root"),
    ])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


def build_admin_feature_detail_view(
    feature_key: str,
    global_cfg: Dict[str, Any],
    subscribers: Dict[str, int],
) -> tuple[str, InlineKeyboardMarkup]:
    meta = FEATURE_REGISTRY[feature_key]
    fcfg = global_cfg.get("features", {}).get(feature_key, {})
    en = bool(fcfg.get("enabled", True))
    vip = bool(fcfg.get("vip_only", False))
    lead = int(fcfg.get("lead_minutes", meta["default_lead_minutes"]))
    has_msg = bool(fcfg.get("custom_message"))
    has_hlp = bool(fcfg.get("custom_help"))
    next_runs = compute_next_runs(global_config=global_cfg)
    sub_cnt = int(subscribers.get(feature_key, 0))

    text = (
        f"⚙️ <b>تنظیمات یادآور: {meta['title']}</b>\n\n"
        f"• زمان پایه رویداد: <code>{meta['base_time_label']}</code>\n"
        f"• وضعیت سراسری: <b>{'روشن ✅' if en else 'خاموش ❌'}</b>\n"
        f"• دسترسی: <b>{'فقط VIP 🔒' if vip else 'همگانی 🌐'}</b>\n"
        f"• پیش‌اخطار: <b>{lead} دقیقه قبل</b>\n"
        f"• اجرای بعدی: <code>{_format_next_run_dual(next_runs.get(feature_key))}</code>\n"
        f"• مشترکین فعال: <code>{sub_cnt}</code>\n"
        f"• متن پیام: <b>{'سفارشی ✏️' if has_msg else 'پیش‌فرض سیستم'}</b>\n"
        f"• متن راهنما (❓): <b>{'سفارشی ✏️' if has_hlp else 'پیش‌فرض سیستم'}</b>"
    )

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{'🔴 خاموش سراسری' if en else '🟢 روشن سراسری'}",
                    callback_data=f"admal_tog_en:{feature_key}",
                ),
                InlineKeyboardButton(
                    text=f"{'🌐 تغییر به همگانی' if vip else '🔒 محدود به VIP'}",
                    callback_data=f"admal_tog_vip:{feature_key}",
                ),
            ],
            [
                InlineKeyboardButton(text="⏱️ -۵ دقیقه", callback_data=f"admal_lead:{feature_key}:-5"),
                InlineKeyboardButton(text=f"فعلی: {lead}د", callback_data="admal_noop"),
                InlineKeyboardButton(text="⏱️ +۵ دقیقه", callback_data=f"admal_lead:{feature_key}:5"),
            ],
            [
                InlineKeyboardButton(text="✏️ ویرایش متن پیام", callback_data=f"admal_ed_msg:{feature_key}"),
                InlineKeyboardButton(text="✏️ ویرایش متن راهنما", callback_data=f"admal_ed_hlp:{feature_key}"),
            ],
            [
                InlineKeyboardButton(text="♻️ بازگردانی به پیش‌فرض", callback_data=f"admal_reset:{feature_key}"),
                InlineKeyboardButton(text="🧪 ارسال تست به خودم", callback_data=f"admal_test:{feature_key}"),
            ],
            [
                InlineKeyboardButton(text="🔙 بازگشت", callback_data="admal_main"),
            ],
        ]
    )
    return text, keyboard


async def _edit_message_safely(query: CallbackQuery, text: str, markup: InlineKeyboardMarkup) -> None:
    if query.message is None or not hasattr(query.message, "edit_text"):
        return
    try:
        await query.message.edit_text(text=text, reply_markup=markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            logger.warning(f"Admin alerts edit_text warning: {exc}")


async def _render_main(query: CallbackQuery, answer_text: str | None = None) -> None:
    async with AsyncSessionLocal() as session:
        cfg = await get_alerts_global_config(session)
    subs = await count_feature_subscribers()
    text, markup = build_admin_alerts_main_view(cfg, subs, notification_dispatcher.get_health())
    await _edit_message_safely(query, text, markup)
    await query.answer(answer_text)


async def _render_feature(query: CallbackQuery, key: str, answer_text: str | None = None) -> None:
    async with AsyncSessionLocal() as session:
        cfg = await get_alerts_global_config(session)
    subs = await count_feature_subscribers()
    text, markup = build_admin_feature_detail_view(key, cfg, subs)
    await _edit_message_safely(query, text, markup)
    await query.answer(answer_text)


@router.callback_query(F.data == "adm_alerts_menu")
@router.callback_query(F.data == "admal_main")
async def open_admin_alerts_menu(query: CallbackQuery, state: FSMContext):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    await state.clear()
    await _render_main(query)


@router.callback_query(F.data == "admal_back_root")
async def back_to_admin_root(query: CallbackQuery, state: FSMContext):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    await state.clear()
    maint = bool(DynamicConfig.get("maintenance_mode", False))
    await _edit_message_safely(
        query,
        "🛡️ <b>پنل مدیریت سیستم:</b>",
        get_admin_panel_keyboard(maint),
    )
    await query.answer()


@router.callback_query(F.data == "admal_noop")
async def admin_alerts_noop(query: CallbackQuery):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    await query.answer()


@router.callback_query(F.data == "admal_master")
async def toggle_global_master(query: CallbackQuery):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return

    async with AsyncSessionLocal() as session:
        cfg = await get_alerts_global_config(session)
        next_master = not bool(cfg.get("master_enabled", True))
        await update_alerts_global_config(
            session=session,
            patch={"master_enabled": next_master},
            admin_id=query.from_user.id,
        )
    await _render_main(query, "کل سیستم یادآورها روشن شد ✅" if next_master else "کل سیستم یادآورها خاموش شد ⛔")


@router.callback_query(F.data.startswith("admal_f:"))
async def open_feature_detail(query: CallbackQuery, state: FSMContext):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    key = (query.data or "").split(":", 1)[1].strip()
    if key not in FEATURE_REGISTRY:
        await query.answer("یادآور نامعتبر است.", show_alert=True)
        return
    await state.clear()
    await _render_feature(query, key)


@router.callback_query(F.data.startswith("admal_tog_en:"))
async def toggle_feature_enabled(query: CallbackQuery):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    key = (query.data or "").split(":", 1)[1].strip()
    if key not in FEATURE_REGISTRY:
        await query.answer()
        return

    async with AsyncSessionLocal() as session:
        cfg = await get_alerts_global_config(session)
        cur = bool(cfg.get("features", {}).get(key, {}).get("enabled", True))
        await update_alerts_global_config(
            session=session,
            patch={"features": {key: {"enabled": not cur}}},
            admin_id=query.from_user.id,
        )
    await _render_feature(query, key, "یادآور فعال شد ✅" if not cur else "یادآور غیرفعال شد ❌")


@router.callback_query(F.data.startswith("admal_tog_vip:"))
async def toggle_feature_vip_only(query: CallbackQuery):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    key = (query.data or "").split(":", 1)[1].strip()
    if key not in FEATURE_REGISTRY:
        await query.answer()
        return

    async with AsyncSessionLocal() as session:
        cfg = await get_alerts_global_config(session)
        cur = bool(cfg.get("features", {}).get(key, {}).get("vip_only", False))
        await update_alerts_global_config(
            session=session,
            patch={"features": {key: {"vip_only": not cur}}},
            admin_id=query.from_user.id,
        )
    await _render_feature(query, key, "دسترسی فقط VIP شد 🔒" if not cur else "دسترسی همگانی شد 🌐")


@router.callback_query(F.data.startswith("admal_lead:"))
async def adjust_feature_lead_minutes(query: CallbackQuery):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    parts = (query.data or "").split(":")
    if len(parts) != 3:
        await query.answer()
        return
    key = parts[1].strip()
    try:
        delta = int(parts[2])
    except ValueError:
        await query.answer()
        return
    if key not in FEATURE_REGISTRY:
        await query.answer()
        return

    async with AsyncSessionLocal() as session:
        cfg = await get_alerts_global_config(session)
        cur = int(cfg.get("features", {}).get(key, {}).get("lead_minutes", 10))
        clamped = max(1, min(60, cur + delta))
        if clamped != cur:
            await update_alerts_global_config(
                session=session,
                patch={"features": {key: {"lead_minutes": clamped}}},
                admin_id=query.from_user.id,
            )
    await _render_feature(query, key, f"زمان پیش‌اخطار روی {clamped} دقیقه تنظیم شد ⏱️")


@router.callback_query(F.data.startswith("admal_reset:"))
async def reset_feature_custom_texts(query: CallbackQuery):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    key = (query.data or "").split(":", 1)[1].strip()
    if key not in FEATURE_REGISTRY:
        await query.answer()
        return

    async with AsyncSessionLocal() as session:
        await update_alerts_global_config(
            session=session,
            patch={"features": {key: {"custom_message": None, "custom_help": None}}},
            admin_id=query.from_user.id,
        )
    await _render_feature(query, key, "متن پیام و راهنما به پیش‌فرض بازگردانی شد ♻️")


@router.callback_query(F.data.startswith("admal_test:"))
async def send_feature_test_to_admin(query: CallbackQuery):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    key = (query.data or "").split(":", 1)[1].strip()
    if key not in FEATURE_REGISTRY:
        await query.answer()
        return

    async with AsyncSessionLocal() as session:
        cfg = await get_alerts_global_config(session)
    text, kb = build_session_reminder_payload(
        key, is_combined_sunday=False, global_config=cfg, is_admin_test=True
    )
    ok = notification_dispatcher.enqueue(query.from_user.id, text, reply_markup=kb, critical=True)
    if ok:
        await query.answer("🧪 پیام تست به صف ارسال اضافه شد.", show_alert=False)
    else:
        await query.answer("⚠️ دیسپچر فعال نیست یا صف پر است.", show_alert=True)


@router.callback_query(F.data.startswith("admal_ed_msg:"))
@router.callback_query(F.data.startswith("admal_ed_hlp:"))
async def start_editing_custom_text(query: CallbackQuery, state: FSMContext):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    prefix, key = (query.data or "").split(":", 1)
    key = key.strip()
    if key not in FEATURE_REGISTRY:
        await query.answer()
        return

    field_name = "custom_message" if prefix == "admal_ed_msg" else "custom_help"
    await state.set_state(AdminAlertsFSM.editing_custom_text)
    await state.update_data(
        feature_key=key,
        field_name=field_name,
        started_at=time.time(),
    )

    title = FEATURE_REGISTRY[key]["title"]
    if field_name == "custom_message":
        prompt = (
            f"✏️ <b>ویرایش متن پیام یادآور «{title}»</b>\n\n"
            f"متن جدید را ارسال کنید (حداکثر {MAX_CUSTOM_MESSAGE_CHARS} کاراکتر).\n"
            f"برای بازگشت به منو بدون تغییر، دکمه انصراف را بزنید."
        )
    else:
        prompt = (
            f"✏️ <b>ویرایش متن راهنمای پاپ‌آپ «{title}»</b>\n\n"
            f"متن جدید را ارسال کنید (الزام تلگرام: کمتر از ۱۷۰ کاراکتر، حداکثر {MAX_CUSTOM_HELP_UTF16} واحد UTF-16).\n"
            f"برای بازگشت به منو بدون تغییر، دکمه انصراف را بزنید."
        )

    cancel_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ انصراف", callback_data="admal_cancel_fsm")]]
    )
    if query.message is not None:
        await query.message.answer(prompt, reply_markup=cancel_kb)
    await query.answer()


@router.callback_query(F.data == "admal_cancel_fsm")
async def cancel_editing_custom_text(query: CallbackQuery, state: FSMContext):
    if not query.from_user or not await is_db_admin(query.from_user.id):
        await query.answer("⛔ دسترسی رد شد.", show_alert=True)
        return
    await state.clear()
    await query.answer("عملیات لغو شد.")
    if query.message is not None:
        await query.message.answer("❌ ویرایش متن لغو شد.")


@router.message(AdminAlertsFSM.editing_custom_text)
async def handle_custom_text_input(message: Message, state: FSMContext):
    if not message.from_user or not await is_db_admin(message.from_user.id):
        await state.clear()
        await message.answer("⛔ دسترسی رد شد.")
        return

    data = await state.get_data()
    started_at = float(data.get("started_at") or 0.0)
    if time.time() - started_at > FSM_TIMEOUT_SECONDS:
        await state.clear()
        await message.answer("⏳ مهلت ویرایش (۵ دقیقه) به پایان رسید. لطفاً مجدداً از پنل مدیریت اقدام کنید.")
        return

    feature_key = data.get("feature_key")
    field_name = data.get("field_name")
    if feature_key not in FEATURE_REGISTRY or field_name not in ("custom_message", "custom_help"):
        await state.clear()
        return

    raw_text = (message.text or "").strip()
    if raw_text.startswith("/"):
        await state.clear()
        await message.answer("❌ ویرایش متن به دلیل ارسال دستور متوقف شد.")
        return
    if not raw_text:
        await message.answer("⚠️ متن خالی مجاز نیست. لطفاً متن را ارسال کنید یا ❌ انصراف را بزنید.")
        return

    if field_name == "custom_message" and len(raw_text) > MAX_CUSTOM_MESSAGE_CHARS:
        await message.answer(
            f"⚠️ متن پیام ({len(raw_text)} کاراکتر) بیش از حد مجاز ({MAX_CUSTOM_MESSAGE_CHARS} کاراکتر) است. لطفاً کوتاه‌تر بفرستید."
        )
        return

    if field_name == "custom_help":
        units = utf16_length(raw_text)
        if units > MAX_CUSTOM_HELP_UTF16:
            await message.answer(
                f"⚠️ طول متن راهنما ({units} واحد UTF-16) باید کمتر از ۱۷۰ کاراکتر باشد. لطفاً متن کوتاه‌تری بفرستید."
            )
            return

    try:
        async with AsyncSessionLocal() as session:
            updated_cfg = await update_alerts_global_config(
                session=session,
                patch={"features": {feature_key: {field_name: raw_text}}},
                admin_id=message.from_user.id,
            )
        await state.clear()
        subs = await count_feature_subscribers()
        detail_text, detail_kb = build_admin_feature_detail_view(feature_key, updated_cfg, subs)
        await message.answer(
            f"✅ تغییرات با موفقیت ذخیره شد.\n\n{detail_text}",
            reply_markup=detail_kb,
        )
    except Exception as exc:
        logger.warning(f"Admin custom text update failed: {exc}")
        await state.clear()
        await message.answer(f"❌ خطا در ذخیره متن: {exc}")
