import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, Optional, Tuple
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.exceptions import BusinessValidationError, NotFoundError
from app.repositories.user_repo import UserRepository

DEFAULT_SESSION_PREFS: Dict[str, bool] = {
    "london_open": False,
    "ny_open": False,
    "daily_close": False,
    "weekly_close": False,
}

SESSION_PREF_KEYS = ("london_open", "ny_open", "daily_close", "weekly_close")

# Shared stateless DST-aware / UTC APScheduler CronTriggers
LONDON_OPEN_TRIGGER = CronTrigger(
    day_of_week="mon-fri",
    hour=7,
    minute=50,
    timezone=ZoneInfo("Europe/London"),
)
NY_OPEN_TRIGGER = CronTrigger(
    day_of_week="mon-fri",
    hour=9,
    minute=20,
    timezone=ZoneInfo("America/New_York"),
)
CANDLE_CLOSE_TRIGGER = CronTrigger(
    hour=23,
    minute=50,
    timezone=ZoneInfo("UTC"),
)
# Helper trigger strictly used for stateless next_runs["weekly_close"] computation
WEEKLY_CLOSE_HELPER_TRIGGER = CronTrigger(
    day_of_week="sun",
    hour=23,
    minute=50,
    timezone=ZoneInfo("UTC"),
)

_SCHEDULE_TRIGGERS: Dict[str, CronTrigger] = {
    "london_open": LONDON_OPEN_TRIGGER,
    "ny_open": NY_OPEN_TRIGGER,
    "daily_close": CANDLE_CLOSE_TRIGGER,
    "weekly_close": WEEKLY_CLOSE_HELPER_TRIGGER,
}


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


def compute_next_runs(now: Optional[datetime] = None) -> Dict[str, str]:
    """Computes stateless ISO-8601 UTC next fire timestamps for all Stage 1 schedules."""
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    else:
        ref_now = ref_now.astimezone(timezone.utc)

    next_runs: Dict[str, str] = {}
    for key, trigger in _SCHEDULE_TRIGGERS.items():
        fire_dt = trigger.get_next_fire_time(None, ref_now)
        if fire_dt is not None:
            next_runs[key] = fire_dt.astimezone(timezone.utc).isoformat()
    return next_runs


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
