from typing import Any, Dict, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.exceptions import AuthorizationError, BusinessValidationError
from app.core.security import AuthenticatedUser
from app.repositories.user_repo import UserRepository
from app.services.alert_schedules import (
    FEATURE_REGISTRY,
    apply_alert_preference_update,
    compute_next_runs,
    get_alerts_global_config,
    get_effective_alert_prefs,
    is_user_active_vip,
)

router = APIRouter(prefix="/alerts", tags=["Alerts & Reminders"])


class AlertFeatureAvailabilitySchema(BaseModel):
    key: str
    title: str
    enabled: bool
    vip_only: bool
    lead_minutes: int
    is_locked: bool


class AlertPreferencesResponseSchema(BaseModel):
    """User alert preferences, per-feature availability, and stateless UTC next-run timestamps."""

    notifications_enabled: bool
    master_enabled: bool = True
    sessions: Dict[str, bool]
    features: Dict[str, AlertFeatureAvailabilitySchema] = {}
    next_runs: Dict[str, str]


class AlertPreferencePatchSchema(BaseModel):
    """Strict atomic single-key update schema preventing JSON clobbering."""

    model_config = ConfigDict(extra="forbid")

    key: Literal[
        "notifications_enabled",
        "sessions.london_open",
        "sessions.ny_open",
        "sessions.daily_close",
        "sessions.weekly_close",
    ]
    value: StrictBool


def _build_preferences_response(
    db_user: Any,
    global_config: Dict[str, Any],
    is_vip: bool,
) -> AlertPreferencesResponseSchema:
    raw_notif = getattr(db_user, "notifications_enabled", None)
    master_enabled = bool(global_config.get("master_enabled", True))
    feats_cfg = global_config.get("features", {})

    features_map: Dict[str, AlertFeatureAvailabilitySchema] = {}
    for key, meta in FEATURE_REGISTRY.items():
        fcfg = feats_cfg.get(key, {})
        feat_enabled = bool(fcfg.get("enabled", True))
        vip_only = bool(fcfg.get("vip_only", False))
        lead = int(fcfg.get("lead_minutes", meta["default_lead_minutes"]))
        features_map[key] = AlertFeatureAvailabilitySchema(
            key=key,
            title=meta["title"],
            enabled=feat_enabled,
            vip_only=vip_only,
            lead_minutes=lead,
            is_locked=bool(vip_only and not is_vip),
        )

    return AlertPreferencesResponseSchema(
        notifications_enabled=True if raw_notif is None else bool(raw_notif),
        master_enabled=master_enabled,
        sessions=get_effective_alert_prefs(db_user),
        features=features_map,
        next_runs=compute_next_runs(global_config=global_config),
    )


@router.get("/preferences", response_model=AlertPreferencesResponseSchema)
async def get_alert_preferences(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns notifications_enabled, merged session preferences, availability, and live UTC next_runs."""
    repo = UserRepository(db)
    db_user = await repo.get_or_create(
        telegram_id=current_user.id,
        first_name=current_user.first_name,
        username=current_user.username,
        role=current_user.role,
    )
    global_config = await get_alerts_global_config(db)
    is_vip = is_user_active_vip(db_user.role, db_user.subscription_end_date, db_user.id)
    return _build_preferences_response(db_user, global_config, is_vip)


@router.patch("/preferences", response_model=AlertPreferencesResponseSchema)
async def patch_alert_preference(
    payload: AlertPreferencePatchSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Atomically toggles a single alert preference key with VIP & global availability enforcement."""
    repo = UserRepository(db)
    db_user = await repo.get_or_create(
        telegram_id=current_user.id,
        first_name=current_user.first_name,
        username=current_user.username,
        role=current_user.role,
    )
    global_config = await get_alerts_global_config(db)
    is_vip = is_user_active_vip(db_user.role, db_user.subscription_end_date, db_user.id)

    if payload.key.startswith("sessions.") and bool(payload.value):
        feat_key = payload.key.split(".", 1)[1]
        if not global_config.get("master_enabled", True):
            raise BusinessValidationError("سیستم یادآورها موقتاً توسط مدیریت غیرفعال شده است.")
        feat_cfg = global_config.get("features", {}).get(feat_key, {})
        if not feat_cfg.get("enabled", True):
            raise BusinessValidationError("این یادآور در حال حاضر توسط مدیریت غیرفعال است.")
        if feat_cfg.get("vip_only", False) and not is_vip:
            raise AuthorizationError("این یادآور ویژه کاربران VIP است. لطفاً ابتدا اشتراک VIP تهیه کنید.")

    await apply_alert_preference_update(
        session=db,
        user_id=current_user.id,
        key=payload.key,
        value=bool(payload.value),
    )
    db_user = await repo.get_by_id(current_user.id)
    return _build_preferences_response(db_user, global_config, is_vip)
