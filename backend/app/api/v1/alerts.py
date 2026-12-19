from typing import Dict, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.security import AuthenticatedUser
from app.repositories.user_repo import UserRepository
from app.services.alert_schedules import (
    apply_alert_preference_update,
    compute_next_runs,
    get_effective_alert_prefs,
)

router = APIRouter(prefix="/alerts", tags=["Alerts & Reminders"])


class AlertPreferencesResponseSchema(BaseModel):
    """User alert preferences and stateless UTC next-run timestamps."""

    notifications_enabled: bool
    sessions: Dict[str, bool]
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


@router.get("/preferences", response_model=AlertPreferencesResponseSchema)
async def get_alert_preferences(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns notifications_enabled, merged session preferences, and stateless UTC next_runs."""
    repo = UserRepository(db)
    db_user = await repo.get_or_create(
        telegram_id=current_user.id,
        first_name=current_user.first_name,
        username=current_user.username,
        role=current_user.role,
    )
    raw_notif = getattr(db_user, "notifications_enabled", None)
    return AlertPreferencesResponseSchema(
        notifications_enabled=True if raw_notif is None else bool(raw_notif),
        sessions=get_effective_alert_prefs(db_user),
        next_runs=compute_next_runs(),
    )


@router.patch("/preferences", response_model=AlertPreferencesResponseSchema)
async def patch_alert_preference(
    payload: AlertPreferencePatchSchema,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Atomically toggles a single alert preference key without overwriting concurrent toggles."""
    repo = UserRepository(db)
    await repo.get_or_create(
        telegram_id=current_user.id,
        first_name=current_user.first_name,
        username=current_user.username,
        role=current_user.role,
    )
    notifications_enabled, sessions = await apply_alert_preference_update(
        session=db,
        user_id=current_user.id,
        key=payload.key,
        value=bool(payload.value),
    )
    return AlertPreferencesResponseSchema(
        notifications_enabled=notifications_enabled,
        sessions=sessions,
        next_runs=compute_next_runs(),
    )
