from typing import Optional
from fastapi import APIRouter, Body, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, resolve_authoritative_role
from app.core.access_control import AccessControl
from app.core.config import settings
from app.core.dynamic_config import DynamicConfig
from app.core.exceptions import AuthenticationError, MaintenanceModeActive
from app.core.logger import logger
from app.core.rate_limiter import RateLimiter
from app.core.security import (
    create_access_token,
    verify_access_token_with_claims,
    verify_telegram_init_data,
    TokenRevocationStore,
)
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel

router = APIRouter(prefix="/auth", tags=["Authentication"])


class TelegramAuthRequestSchema(BaseModel):
    init_data: Optional[str] = Field(default=None, alias="initData")


class AuthTokenResponseSchema(CamelModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: int
    role: str


@router.post("/telegram", response_model=AuthTokenResponseSchema)
async def exchange_telegram_init_data(
    request: Request,
    payload: Optional[TelegramAuthRequestSchema] = Body(default=None),
    x_telegram_init_data: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
    db: AsyncSession = Depends(get_db),
):
    """Validates Telegram Mini App initData via HMAC-SHA256 and issues a short-lived HS256 JWT."""
    raw_init_data = (x_telegram_init_data or (payload.init_data if payload else "") or "").strip()
    if not raw_init_data and settings.ENV_MODE.lower() != "development":
        forwarded_for = request.headers.get("X-Forwarded-For")
        client_ip = (
            forwarded_for.split(",")[0].strip()
            if forwarded_for
            else (request.client.host if request.client else "Unknown")
        )
        logger.warning(f"Auth Attempt Failed: Client sent empty initData. Client IP: {client_ip}")
        raise AuthenticationError("داده‌های احراز هویت تلگرام ارسال نشده است.")

    verified = verify_telegram_init_data(raw_init_data)

    RateLimiter.check_action_limit(
        action="auth",
        subject_id=verified.id,
        limit=int(DynamicConfig.get("auth_rate_limit_per_min", 20)),
        window_seconds=60.0,
        message="تعداد تلاش‌های ورود بیش از حد مجاز است. لطفاً کمی صبر کنید.",
    )
    AccessControl.check_access(verified.id, is_heavy_or_write=False)

    user_repo = UserRepository(db)
    await user_repo.get_or_create(
        telegram_id=verified.id,
        first_name=verified.first_name,
        username=verified.username,
        role=verified.role,
    )
    effective_role = await resolve_authoritative_role(verified, db)
    if DynamicConfig.get("maintenance_mode", False) and effective_role != "ADMIN":
        raise MaintenanceModeActive()

    verified.role = effective_role
    token, expires_in = create_access_token(verified)
    return AuthTokenResponseSchema(
        access_token=token,
        expires_in=expires_in,
        user_id=verified.id,
        role=effective_role,
    )


@router.post("/logout")
async def revoke_current_session(
    authorization: Optional[str] = Header(None, alias="Authorization"),
):
    """Immediately revokes the caller's current JWT by jti."""
    if not authorization:
        raise AuthenticationError("توکن احراز هویت ارسال نشده است.")
    scheme, _, token = authorization.strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError("فرمت هدر Authorization نامعتبر است.")

    _, claims = verify_access_token_with_claims(token.strip())
    TokenRevocationStore.revoke_token(jti=str(claims["jti"]), exp=int(claims["exp"]))
    return {"success": True, "message": "نشست کاربری با موفقیت لغو شد."}
