from typing import AsyncGenerator, Optional
from fastapi import Header, Request, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import AsyncSessionLocal
from app.core.security import authenticate_request_credentials, AuthenticatedUser
from app.core.access_control import AccessControl
from app.core.rate_limiter import RateLimiter
from app.core.exceptions import AccountRestrictedError, AuthorizationError, MaintenanceModeActive, UserBannedError
from app.core.dynamic_config import DynamicConfig
from app.core.config import settings


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency supplying an async SQLAlchemy session per HTTP request."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def resolve_authoritative_role(user: AuthenticatedUser, db: AsyncSession) -> str:
    """Shared DB-authoritative role, ban, and VIP subscription expiration resolver (Zero Trust)."""
    from app.repositories.user_repo import UserRepository

    user_repo = UserRepository(db)
    db_user = await user_repo.get_by_id(user.id)

    if db_user is not None:
        if bool(getattr(db_user, "is_restricted", False)):
            AccessControl.set_user_restriction(
                user_id=db_user.id,
                status=db_user.status,
                banned_until=db_user.banned_until,
                ban_reason=db_user.ban_reason,
                role=db_user.role,
                is_restricted=True,
            )
            raise AccountRestrictedError()
        if db_user.status in ("BANNED", "TEMP_BANNED"):
            AccessControl.set_user_restriction(
                user_id=db_user.id,
                status=db_user.status,
                banned_until=db_user.banned_until,
                ban_reason=db_user.ban_reason,
                role=db_user.role,
            )
            AccessControl.check_access(db_user.id, is_heavy_or_write=True)
        if user.id in settings.SUPER_ADMIN_IDS:
            return "ADMIN"
        return await user_repo.resolve_effective_role(db_user)

    if user.id in settings.SUPER_ADMIN_IDS:
        return "ADMIN"
    if settings.ENV_MODE.lower() == "development" and user.is_mock and user.role == "ADMIN":
        return "ADMIN"
    return "USER"


async def get_current_user(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_telegram_init_data: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUser:
    """
    Validates short-lived Bearer JWT (or signed dev initData in development only),
    applies maintenance mode, enforces ToS acceptance on mutating routes,
    checks ban status, and enforces API rate limits.
    """
    user = authenticate_request_credentials(authorization, x_telegram_init_data)

    is_admin = user.role == "ADMIN" or user.id in settings.SUPER_ADMIN_IDS
    if DynamicConfig.get("maintenance_mode", False) and not is_admin:
        raise MaintenanceModeActive()

    from app.repositories.user_repo import UserRepository

    db_user = await UserRepository(db).get_by_id(user.id)
    if db_user is not None and bool(getattr(db_user, "is_restricted", False)):
        AccessControl.set_user_restriction(
            user_id=db_user.id,
            status=db_user.status,
            banned_until=db_user.banned_until,
            ban_reason=db_user.ban_reason,
            role=db_user.role,
            is_restricted=True,
        )
        raise AccountRestrictedError()

    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path not in (
        "/api/v1/users/accept-tos",
        "/api/users/accept-tos",
    ):
        if db_user is None or not bool(db_user.has_accepted_tos):
            raise AuthorizationError("لطفاً ابتدا قوانین و سلب مسئولیت را مطالعه و تأیید کنید.")

    is_write = request.method not in ("GET", "HEAD", "OPTIONS")
    AccessControl.check_access(user.id, is_heavy_or_write=is_write)
    RateLimiter.check_rate_limit(user.id, is_heavy=False, username=user.username)
    return user


async def require_admin(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUser:
    """Enforces administrative privileges strictly against SUPER_ADMIN_IDS or DB role."""
    effective_role = await resolve_authoritative_role(user, db)
    if effective_role == "ADMIN":
        user.role = "ADMIN"
        return user
    raise AuthorizationError("دسترسی به بخش مدیریت فقط برای ادمین‌های سیستم مجاز است.")


async def require_vip_role(
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUser:
    """Enforces active VIP or ADMIN status against the DB (including subscription expiration)."""
    effective_role = await resolve_authoritative_role(user, db)
    if effective_role not in ("VIP", "ADMIN"):
        raise AuthorizationError("اشتراک VIP شما فعال نیست یا منقضی شده است.")

    user.role = effective_role
    return user


def check_heavy_limit(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Enforces strict rate limits on heavy CPU/IO endpoints (chart generation & upload)."""
    RateLimiter.check_rate_limit(user.id, is_heavy=True, username=user.username)
    return user


def check_trade_create_limit(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Enforces strict per-minute trade creation limit to prevent DB and chart rendering spam."""
    limit = int(DynamicConfig.get("trade_create_rate_limit_per_min", 10))
    RateLimiter.check_action_limit(
        action="trade_create",
        subject_id=user.id,
        limit=limit,
        window_seconds=60.0,
        message=f"سقف مجاز ثبت معامله در دقیقه ({limit}) تکمیل شد. لطفاً کمی صبر کنید.",
    )
    return user
