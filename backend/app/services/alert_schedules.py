import asyncio
import copy
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import settings
from app.core.dynamic_config import DynamicConfig
from app.core.exceptions import BusinessValidationError, NotFoundError
from app.core.logger import logger
from app.repositories.user_repo import UserRepository

ALERTS_GLOBAL_CONFIG_KEY = "alerts_global_config"
MAX_CUSTOM_MESSAGE_CHARS = 1500
MAX_CUSTOM_HELP_UTF16 = 169  # Strictly < 170 (Telegram show_alert limit is 200)

_WEEKDAY_ABBR = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# Extensible Stage 1+ feature registry: future features plug in here without rewriting API/UI
FEATURE_REGISTRY: Dict[str, Dict[str, Any]] = {
    "london_open": {
        "key": "london_open",
        "title": "شروع سشن لندن",
        "base_time_label": "۰۸:۰۰ به وقت لندن (دوشنبه تا جمعه)",
        "timezone": "Europe/London",
        "base_hour": 8,
        "base_minute": 0,
        "day_of_week": "mon-fri",
        "default_lead_minutes": 10,
        "default_enabled": True,
        "default_vip_only": False,
        "default_message": (
            "🇬🇧 <b>{lead_minutes} دقیقه تا باز شدن سشن لندن (۰۸:۰۰ لندن)</b>\n\n"
            "• افزایش نقدینگی و نوسانات جفت‌ارزها و کریپتو هم‌زمان با شروع سشن اروپا\n"
            "• سطوح کلیدی و حد ضرر معاملات خود را بررسی کنید."
        ),
        "default_help": (
            "سشن لندن ساعت ۰۸:۰۰ به وقت لندن باز می‌شود و حجم معاملات کریپتو را بالا می‌برد. "
            "این هشدار پیش از شروع ارسال می‌شود تا سطوح و حد ضرر خود را چک کنید."
        ),
    },
    "ny_open": {
        "key": "ny_open",
        "title": "شروع بازار نیویورک",
        "base_time_label": "۰۹:۳۰ به وقت نیویورک (دوشنبه تا جمعه)",
        "timezone": "America/New_York",
        "base_hour": 9,
        "base_minute": 30,
        "day_of_week": "mon-fri",
        "default_lead_minutes": 10,
        "default_enabled": True,
        "default_vip_only": False,
        "default_message": (
            "🇺🇸 <b>{lead_minutes} دقیقه تا باز شدن بازار نیویورک (۰۹:۳۰ شرق آمریکا)</b>\n\n"
            "• اوج حجم معاملات و هم‌پوشانی نقدینگی سشن آمریکا\n"
            "• مراقب اسپایک‌های قیمتی و اخبار ابتدای سشن باشید."
        ),
        "default_help": (
            "بازار سهام آمریکا ساعت ۰۹:۳۰ به وقت نیویورک باز می‌شود و بیشترین نوسان روز را دارد. "
            "این یادآور پیش از شروع می‌رسد تا برای اسپایک‌های نقدینگی آماده باشید."
        ),
    },
    "daily_close": {
        "key": "daily_close",
        "title": "کلوز کندل روزانه",
        "base_time_label": "۰۰:۰۰ بامداد UTC (هر روز)",
        "timezone": "UTC",
        "base_hour": 0,
        "base_minute": 0,
        "day_of_week": "daily",
        "default_lead_minutes": 10,
        "default_enabled": True,
        "default_vip_only": False,
        "default_message": (
            "🕯 <b>{lead_minutes} دقیقه تا بسته شدن کندل روزانه (۰۰:۰۰ UTC)</b>\n\n"
            "• تایید نهایی کندل روزانه و بررسی تغییر روند یا سطوح حمایت و مقاومت."
        ),
        "default_help": (
            "کندل روزانه کریپتو ساعت ۰۰:۰۰ UTC بسته می‌شود و روند روز را تثبیت می‌کند. "
            "این پیام پیش از بسته‌شدن کندل می‌رسد تا آگاهانه تصمیم بگیرید."
        ),
    },
    "weekly_close": {
        "key": "weekly_close",
        "title": "کلوز کندل هفتگی",
        "base_time_label": "۰۰:۰۰ بامداد UTC دوشنبه",
        "timezone": "UTC",
        "base_hour": 0,
        "base_minute": 0,
        "day_of_week": "mon",
        "default_lead_minutes": 10,
        "default_enabled": True,
        "default_vip_only": False,
        "default_message": (
            "📅 <b>{lead_minutes} دقیقه تا بسته شدن کندل هفتگی (۰۰:۰۰ UTC دوشنبه)</b>\n\n"
            "• بسته شدن کندل هفتگی و تثبیت ساختار کلان بازار."
        ),
        "default_help": (
            "کندل هفتگی بامداد دوشنبه ۰۰:۰۰ UTC بسته می‌شود و جهت کلی هفته را مشخص می‌کند. "
            "پیش از کلوز اطلاع می‌دهیم تا معاملات باز و سطوح کلان را بررسی کنید."
        ),
    },
}

DEFAULT_SESSION_PREFS: Dict[str, bool] = {key: False for key in FEATURE_REGISTRY}
SESSION_PREF_KEYS = tuple(FEATURE_REGISTRY.keys())

_global_config_cache: Optional[Dict[str, Any]] = None
_global_config_lock = asyncio.Lock()
_active_scheduler: Any = None


def utf16_length(text: str) -> int:
    """Returns UTF-16 code unit count (used by Telegram Bot API limits)."""
    return len((text or "").encode("utf-16-le")) // 2


def is_user_active_vip(
    role: Optional[str],
    subscription_end_date: Optional[datetime],
    user_id: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> bool:
    """Evaluates active VIP/Admin entitlement consistently with UserRepository."""
    if user_id and int(user_id) in getattr(settings, "SUPER_ADMIN_IDS", []):
        return True
    norm_role = (role or "USER").upper()
    if norm_role == "ADMIN":
        return True
    if norm_role != "VIP":
        return False
    if subscription_end_date is None:
        return True
    end_dt = subscription_end_date
    if end_dt.tzinfo is None:
        end_dt = end_dt.replace(tzinfo=timezone.utc)
    ref_now = now_utc or datetime.now(timezone.utc)
    return end_dt > ref_now


def default_alerts_global_config() -> Dict[str, Any]:
    """Builds fresh default global config from FEATURE_REGISTRY."""
    return {
        "master_enabled": True,
        "features": {
            key: {
                "enabled": bool(meta["default_enabled"]),
                "vip_only": bool(meta["default_vip_only"]),
                "lead_minutes": int(meta["default_lead_minutes"]),
                "custom_message": None,
                "custom_help": None,
            }
            for key, meta in FEATURE_REGISTRY.items()
        },
    }


def normalize_alerts_global_config(raw: Any) -> Dict[str, Any]:
    """Safely merges partial/legacy global config JSON onto FEATURE_REGISTRY defaults."""
    base = default_alerts_global_config()
    if not isinstance(raw, dict):
        return base

    if isinstance(raw.get("master_enabled"), bool):
        base["master_enabled"] = raw["master_enabled"]

    raw_features = raw.get("features") if isinstance(raw.get("features"), dict) else {}
    for key in FEATURE_REGISTRY:
        feat_raw = raw_features.get(key)
        if not isinstance(feat_raw, dict):
            continue
        target = base["features"][key]
        if isinstance(feat_raw.get("enabled"), bool):
            target["enabled"] = feat_raw["enabled"]
        if isinstance(feat_raw.get("vip_only"), bool):
            target["vip_only"] = feat_raw["vip_only"]
        lead = feat_raw.get("lead_minutes")
        if isinstance(lead, int) and not isinstance(lead, bool) and 1 <= lead <= 60:
            target["lead_minutes"] = lead
        msg = feat_raw.get("custom_message")
        if isinstance(msg, str) and msg.strip():
            target["custom_message"] = msg.strip()[:MAX_CUSTOM_MESSAGE_CHARS]
        hlp = feat_raw.get("custom_help")
        if isinstance(hlp, str) and hlp.strip() and utf16_length(hlp.strip()) <= MAX_CUSTOM_HELP_UTF16:
            target["custom_help"] = hlp.strip()

    return base


def invalidate_alerts_global_config_cache() -> None:
    global _global_config_cache
    _global_config_cache = None


def get_cached_alerts_global_config() -> Dict[str, Any]:
    """Synchronous O(1) read from RAM cache or DynamicConfig cache."""
    global _global_config_cache
    if _global_config_cache is None:
        raw = DynamicConfig.get(ALERTS_GLOBAL_CONFIG_KEY, None)
        _global_config_cache = normalize_alerts_global_config(raw)
    return copy.deepcopy(_global_config_cache)


async def get_alerts_global_config(session: AsyncSession) -> Dict[str, Any]:
    """Reads global alerts config from RAM cache, falling back to SystemSetting DB."""
    global _global_config_cache
    if _global_config_cache is not None:
        return copy.deepcopy(_global_config_cache)

    async with _global_config_lock:
        if _global_config_cache is not None:
            return copy.deepcopy(_global_config_cache)
        raw = DynamicConfig.get(ALERTS_GLOBAL_CONFIG_KEY, None)
        if raw is None:
            from sqlalchemy import select
            from app.models.system import SystemSetting

            row = (
                await session.execute(
                    select(SystemSetting).where(SystemSetting.key == ALERTS_GLOBAL_CONFIG_KEY)
                )
            ).scalar_one_or_none()
            if row is not None:
                raw = row.value_json
                DynamicConfig._cache[ALERTS_GLOBAL_CONFIG_KEY] = raw
        _global_config_cache = normalize_alerts_global_config(raw)
        return copy.deepcopy(_global_config_cache)


def _shift_day_of_week(day_spec: str, day_delta: int) -> str:
    """Shifts weekday specification cleanly when subtracting lead_minutes crosses midnight."""
    if day_spec in ("*", "daily"):
        return "*"
    if day_delta == 0:
        return day_spec
    if day_spec == "mon-fri":
        indices = [(i + day_delta) % 7 for i in range(0, 5)]
        return ",".join(_WEEKDAY_ABBR[i] for i in indices)
    if day_spec in _WEEKDAY_ABBR:
        idx = (_WEEKDAY_ABBR.index(day_spec) + day_delta) % 7
        return _WEEKDAY_ABBR[idx]
    return day_spec


def compute_trigger_schedule_params(feature_key: str, lead_minutes: int) -> Dict[str, Any]:
    """Computes rollover-safe CronTrigger kwargs via datetime - timedelta(minutes=lead_minutes)."""
    if feature_key not in FEATURE_REGISTRY:
        raise BusinessValidationError(f"ویژگی یادآور '{feature_key}' ناشناخته است.")
    if not isinstance(lead_minutes, int) or isinstance(lead_minutes, bool) or not (1 <= lead_minutes <= 60):
        raise BusinessValidationError("زمان پیش‌اخطار (lead_minutes) باید بین ۱ تا ۶۰ دقیقه باشد.")

    meta = FEATURE_REGISTRY[feature_key]
    anchor_date = datetime(2024, 1, 1, meta["base_hour"], meta["base_minute"])
    fire_dt = anchor_date - timedelta(minutes=lead_minutes)
    day_delta = (fire_dt.date() - anchor_date.date()).days  # 0 or -1
    shifted_dow = _shift_day_of_week(meta["day_of_week"], day_delta)

    kwargs: Dict[str, Any] = {
        "hour": fire_dt.hour,
        "minute": fire_dt.minute,
        "timezone": ZoneInfo(meta["timezone"]),
    }
    if shifted_dow != "*":
        kwargs["day_of_week"] = shifted_dow
    return kwargs


def build_feature_cron_trigger(feature_key: str, lead_minutes: int) -> CronTrigger:
    """Builds a DST-aware APScheduler CronTrigger for a feature and dynamic lead_minutes."""
    return CronTrigger(**compute_trigger_schedule_params(feature_key, lead_minutes))


# Backward-compatible default triggers
LONDON_OPEN_TRIGGER = build_feature_cron_trigger("london_open", 10)
NY_OPEN_TRIGGER = build_feature_cron_trigger("ny_open", 10)
CANDLE_CLOSE_TRIGGER = build_feature_cron_trigger("daily_close", 10)
WEEKLY_CLOSE_HELPER_TRIGGER = build_feature_cron_trigger("weekly_close", 10)


def compute_next_runs(
    now: Optional[datetime] = None,
    global_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Computes stateless ISO-8601 UTC next fire timestamps using live lead_minutes."""
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    else:
        ref_now = ref_now.astimezone(timezone.utc)

    cfg = global_config if isinstance(global_config, dict) else get_cached_alerts_global_config()
    features_cfg = cfg.get("features", {}) if isinstance(cfg.get("features"), dict) else {}

    next_runs: Dict[str, str] = {}
    for key, meta in FEATURE_REGISTRY.items():
        feat_cfg = features_cfg.get(key, {})
        lead = feat_cfg.get("lead_minutes", meta["default_lead_minutes"])
        if not isinstance(lead, int) or not (1 <= lead <= 60):
            lead = meta["default_lead_minutes"]
        trigger = build_feature_cron_trigger(key, lead)
        fire_dt = trigger.get_next_fire_time(None, ref_now)
        if fire_dt is not None:
            next_runs[key] = fire_dt.astimezone(timezone.utc).isoformat()
    return next_runs


def register_alert_scheduler(scheduler: Any) -> None:
    global _active_scheduler
    _active_scheduler = scheduler


def reschedule_alert_jobs(
    scheduler: Any = None,
    global_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Synchronizes live APScheduler jobs with alerts_global_config without server restart."""
    sched = scheduler if scheduler is not None else _active_scheduler
    cfg = global_config if isinstance(global_config, dict) else get_cached_alerts_global_config()
    if sched is None:
        return compute_next_runs(global_config=cfg)

    from app.services.session_reminders import dispatch_feature_reminders

    # Clean up legacy static Stage 1 job id if present
    try:
        if sched.get_job("alert_candle_close") is not None:
            sched.remove_job("alert_candle_close")
    except Exception:
        pass

    master_enabled = bool(cfg.get("master_enabled", True))
    features = cfg.get("features", {})

    for key, meta in FEATURE_REGISTRY.items():
        job_id = f"alert_{key}"
        feat_cfg = features.get(key, {})
        is_active = master_enabled and bool(feat_cfg.get("enabled", True))
        if is_active:
            lead = int(feat_cfg.get("lead_minutes", meta["default_lead_minutes"]))
            trigger = build_feature_cron_trigger(key, lead)
            sched.add_job(
                dispatch_feature_reminders,
                trigger=trigger,
                args=[key],
                id=job_id,
                coalesce=True,
                misfire_grace_time=300,
                replace_existing=True,
            )
        else:
            try:
                if sched.get_job(job_id) is not None:
                    sched.remove_job(job_id)
            except Exception:
                pass

    return compute_next_runs(global_config=cfg)


async def update_alerts_global_config(
    session: AsyncSession,
    patch: Dict[str, Any],
    admin_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Validates patch, persists alerts_global_config to SystemSetting, invalidates RAM cache & reschedules jobs."""
    global _global_config_cache
    if not isinstance(patch, dict):
        raise BusinessValidationError("بدنه درخواست تنظیمات نامعتبر است.")

    async with _global_config_lock:
        raw_current = DynamicConfig.get(ALERTS_GLOBAL_CONFIG_KEY, None)
        if raw_current is None:
            from sqlalchemy import select
            from app.models.system import SystemSetting

            row = (
                await session.execute(
                    select(SystemSetting).where(SystemSetting.key == ALERTS_GLOBAL_CONFIG_KEY)
                )
            ).scalar_one_or_none()
            raw_current = row.value_json if row is not None else None
        current = normalize_alerts_global_config(raw_current)
        next_cfg = copy.deepcopy(current)

        if "master_enabled" in patch and patch["master_enabled"] is not None:
            if not isinstance(patch["master_enabled"], bool):
                raise BusinessValidationError("مقدار master_enabled باید boolean باشد.")
            next_cfg["master_enabled"] = patch["master_enabled"]

        features_patch = patch.get("features")
        if features_patch is not None:
            if not isinstance(features_patch, dict):
                raise BusinessValidationError("فیلد features باید دیکشنری معتبر باشد.")
            for feat_key, fpatch in features_patch.items():
                if feat_key not in FEATURE_REGISTRY:
                    raise BusinessValidationError(f"کلید یادآور '{feat_key}' معتبر نیست.")
                if not isinstance(fpatch, dict):
                    raise BusinessValidationError(f"تنظیمات '{feat_key}' نامعتبر است.")
                target = next_cfg["features"][feat_key]

                if "enabled" in fpatch and fpatch["enabled"] is not None:
                    if not isinstance(fpatch["enabled"], bool):
                        raise BusinessValidationError("مقدار enabled باید boolean باشد.")
                    target["enabled"] = fpatch["enabled"]

                if "vip_only" in fpatch and fpatch["vip_only"] is not None:
                    if not isinstance(fpatch["vip_only"], bool):
                        raise BusinessValidationError("مقدار vip_only باید boolean باشد.")
                    target["vip_only"] = fpatch["vip_only"]

                if "lead_minutes" in fpatch and fpatch["lead_minutes"] is not None:
                    lm = fpatch["lead_minutes"]
                    if not isinstance(lm, int) or isinstance(lm, bool) or not (1 <= lm <= 60):
                        raise BusinessValidationError("دقیقه یادآوری (lead_minutes) باید عدد صحیح بین ۱ تا ۶۰ باشد.")
                    target["lead_minutes"] = lm

                if "custom_message" in fpatch:
                    cm = fpatch["custom_message"]
                    if cm is None:
                        target["custom_message"] = None
                    elif isinstance(cm, str):
                        clean_cm = cm.strip()
                        if not clean_cm:
                            target["custom_message"] = None
                        elif len(clean_cm) > MAX_CUSTOM_MESSAGE_CHARS:
                            raise BusinessValidationError(
                                f"متن پیام سفارشی نباید بیشتر از {MAX_CUSTOM_MESSAGE_CHARS} کاراکتر باشد."
                            )
                        else:
                            target["custom_message"] = clean_cm
                    else:
                        raise BusinessValidationError("متن پیام سفارشی باید رشته باشد.")

                if "custom_help" in fpatch:
                    ch = fpatch["custom_help"]
                    if ch is None:
                        target["custom_help"] = None
                    elif isinstance(ch, str):
                        clean_ch = ch.strip()
                        if not clean_ch:
                            target["custom_help"] = None
                        elif utf16_length(clean_ch) > MAX_CUSTOM_HELP_UTF16:
                            raise BusinessValidationError(
                                "متن راهنمای پاپ‌آپ تلگرام باید کمتر از ۱۷۰ کاراکتر (UTF-16) باشد."
                            )
                        else:
                            target["custom_help"] = clean_ch
                    else:
                        raise BusinessValidationError("متن راهنما باید رشته باشد.")

        await DynamicConfig.set(
            session=session,
            key=ALERTS_GLOBAL_CONFIG_KEY,
            value=next_cfg,
            admin_id=admin_id,
            description="Dynamic Stage 1+ alerts global configuration",
        )
        invalidate_alerts_global_config_cache()
        _global_config_cache = copy.deepcopy(next_cfg)

    reschedule_alert_jobs(global_config=next_cfg)
    return copy.deepcopy(next_cfg)


def build_features_metadata(global_config: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Returns ordered registry metadata + live settings for Admin UI / Bot menus."""
    cfg = global_config if isinstance(global_config, dict) else get_cached_alerts_global_config()
    feats = cfg.get("features", {})
    out: List[Dict[str, Any]] = []
    for key, meta in FEATURE_REGISTRY.items():
        fcfg = feats.get(key, {})
        out.append({
            "key": key,
            "title": meta["title"],
            "base_time_label": meta["base_time_label"],
            "timezone": meta["timezone"],
            "enabled": bool(fcfg.get("enabled", meta["default_enabled"])),
            "vip_only": bool(fcfg.get("vip_only", meta["default_vip_only"])),
            "lead_minutes": int(fcfg.get("lead_minutes", meta["default_lead_minutes"])),
            "custom_message": fcfg.get("custom_message"),
            "custom_help": fcfg.get("custom_help"),
            "default_help": meta["default_help"],
        })
    return out


def get_effective_alert_prefs(user_or_raw: Any) -> Dict[str, bool]:
    """Safely merges None, JSON string, or partial dict with DEFAULT_SESSION_PREFS."""
    raw = (
        user_or_raw
        if isinstance(user_or_raw, dict) or user_or_raw is None or isinstance(user_or_raw, str)
        else getattr(user_or_raw, "alert_preferences", None)
    )
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    source = raw if isinstance(raw, dict) else {}
    return {
        key: bool(source[key]) if isinstance(source.get(key), bool) else default_val
        for key, default_val in DEFAULT_SESSION_PREFS.items()
    }


@dataclass
class _RefCountedLock:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    waiters: int = 0


_user_pref_locks: Dict[int, _RefCountedLock] = {}


@asynccontextmanager
async def user_alert_pref_lock(user_id: int) -> AsyncIterator[None]:
    """Auto-evicting per-user lock serializing concurrent preference writes without leaking RAM."""
    entry = _user_pref_locks.get(user_id)
    if entry is None:
        entry = _RefCountedLock()
        _user_pref_locks[user_id] = entry
    entry.waiters += 1
    try:
        async with entry.lock:
            yield
    finally:
        entry.waiters -= 1
        if entry.waiters <= 0 and _user_pref_locks.get(user_id) is entry:
            _user_pref_locks.pop(user_id, None)


async def apply_alert_preference_update(
    session: AsyncSession,
    user_id: int,
    key: str,
    value: bool,
) -> Tuple[bool, Dict[str, bool]]:
    """Atomically updates notifications_enabled or a single session flag under per-user lock + row lock."""
    if key != "notifications_enabled" and not (
        key.startswith("sessions.") and key.split(".", 1)[1] in SESSION_PREF_KEYS
    ):
        raise BusinessValidationError("کلید تنظیمات هشدار نامعتبر است.")

    async with user_alert_pref_lock(user_id):
        # End any earlier read-only snapshot (e.g. auth dependency) before row-locking so we read latest commits
        if session.in_transaction():
            await session.rollback()
        repo = UserRepository(session)
        db_user = await repo.get_by_id_for_update(user_id)
        if db_user is None:
            raise NotFoundError("کاربر یافت نشد.")

        if key == "notifications_enabled":
            db_user.notifications_enabled = bool(value)
        else:
            session_key = key.split(".", 1)[1]
            merged = dict(get_effective_alert_prefs(db_user))
            merged[session_key] = bool(value)
            # Assign a brand-new dict copy and explicitly notify SQLAlchemy JSON change tracking
            db_user.alert_preferences = merged
            flag_modified(db_user, "alert_preferences")

        await session.commit()
        await session.refresh(db_user)
        notif_val = (
            True
            if getattr(db_user, "notifications_enabled", None) is None
            else bool(db_user.notifications_enabled)
        )
        return notif_val, get_effective_alert_prefs(db_user)
