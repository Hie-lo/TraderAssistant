import base64
import hmac
import hashlib
import json
import secrets
import time
from urllib.parse import parse_qsl
from typing import Optional, Dict, Any, Tuple
from pydantic import BaseModel
from app.core.config import settings
from app.core.dynamic_config import DynamicConfig
from app.core.exceptions import AuthenticationError
from app.core.logger import logger


class TelegramUser(BaseModel):
    id: int
    first_name: str
    last_name: Optional[str] = None
    username: Optional[str] = None
    photo_url: Optional[str] = None
    language_code: Optional[str] = None
    is_premium: Optional[bool] = False


class AuthenticatedUser(BaseModel):
    id: int
    first_name: str
    username: Optional[str] = None
    photo_url: Optional[str] = None
    role: str = "USER"
    is_mock: bool = False


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode((segment + padding).encode("ascii"))


def _get_jwt_signing_key() -> bytes:
    if settings.JWT_SECRET:
        return hashlib.sha256(settings.JWT_SECRET.encode("utf-8")).digest()
    if settings.ENV_MODE.lower() != "development" and "Placeholder" in settings.BOT_TOKEN:
        raise AuthenticationError("پیکربندی کلید امضای توکن سرور نامعتبر است.")
    # Derive dedicated domain-separated signing key from BOT_TOKEN when JWT_SECRET is omitted
    return hmac.new(b"TradeAssistantJWT_v1", settings.BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()


class TokenRevocationStore:
    """In-memory JWT revocation list supporting single-token logout (jti) and per-user session invalidation."""

    _revoked_jtis: Dict[str, int] = {}
    _user_revoked_at: Dict[int, float] = {}

    @classmethod
    def _prune_expired(cls, now: int) -> None:
        if len(cls._revoked_jtis) > 1000:
            cls._revoked_jtis = {j: exp for j, exp in cls._revoked_jtis.items() if exp > now}

    @classmethod
    def revoke_token(cls, jti: str, exp: int) -> None:
        if not jti:
            return
        now = int(time.time())
        cls._prune_expired(now)
        cls._revoked_jtis[jti] = int(exp)

    @classmethod
    def revoke_user_tokens(cls, user_id: int) -> None:
        """Invalidates all JWTs issued for a user prior to now (ban, demotion, VIP revocation)."""
        cls._user_revoked_at[int(user_id)] = time.time()

    @classmethod
    def is_revoked(cls, jti: Optional[str], user_id: int, iat: float) -> bool:
        now = int(time.time())
        if jti and jti in cls._revoked_jtis:
            if cls._revoked_jtis[jti] > now:
                return True
            cls._revoked_jtis.pop(jti, None)
        revoked_at = cls._user_revoked_at.get(int(user_id))
        if revoked_at is not None and iat <= revoked_at:
            return True
        return False

    @classmethod
    def clear(cls) -> None:
        cls._revoked_jtis.clear()
        cls._user_revoked_at.clear()


def create_access_token(user: AuthenticatedUser, ttl_seconds: Optional[int] = None) -> Tuple[str, int]:
    """Issues a short-lived HMAC-SHA256 JWT for an already-authenticated user."""
    raw_ttl = int(ttl_seconds if ttl_seconds is not None else settings.JWT_TTL_SECONDS)
    ttl = max(60, min(raw_ttl, 3600))
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user.id),
        "name": user.first_name,
        "username": user.username,
        "role": user.role,
        "mock": bool(user.is_mock),
        "iat": now,
        "exp": now + ttl,
        "jti": secrets.token_hex(16),
    }
    signing_input = ".".join([
        _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")),
        _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")),
    ])
    sig = hmac.new(_get_jwt_signing_key(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(sig)}", ttl


def verify_access_token_with_claims(token: str) -> Tuple[AuthenticatedUser, Dict[str, Any]]:
    """Verifies HS256 JWT signature, expiration, clock sanity, and revocation state."""
    if not token or not isinstance(token, str):
        raise AuthenticationError("توکن احراز هویت ارسال نشده است.")
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise AuthenticationError("قالب توکن نشست نامعتبر است.")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        provided_sig = _b64url_decode(sig_b64)
    except Exception:
        raise AuthenticationError("امضا یا ساختار توکن قابل رمزگشایی نیست.")

    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise AuthenticationError("الگوریتم یا نوع توکن مجاز نیست.")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(_get_jwt_signing_key(), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(expected_sig, provided_sig):
        raise AuthenticationError("امضای دیجیتال توکن نامعتبر است.")

    now = time.time()
    exp = payload.get("exp")
    iat = payload.get("iat")
    if not isinstance(exp, (int, float)) or not isinstance(iat, (int, float)):
        raise AuthenticationError("زمان‌بندی توکن نامعتبر است.")
    if exp <= now:
        raise AuthenticationError("اعتبار توکن نشست منقضی شده است.")
    if iat > now + 60:
        raise AuthenticationError("زمان صدور توکن نامعتبر است.")

    sub = payload.get("sub")
    if not sub or not str(sub).isdigit() or int(sub) <= 0:
        raise AuthenticationError("شناسه کاربر در توکن نامعتبر است.")

    user_id = int(sub)
    jti = payload.get("jti")
    if not isinstance(jti, str) or not jti:
        raise AuthenticationError("شناسه یکتای توکن نامعتبر است.")

    if TokenRevocationStore.is_revoked(jti=jti, user_id=user_id, iat=float(iat)):
        raise AuthenticationError("نشست کاربری لغو یا باطل شده است.")

    is_mock = bool(payload.get("mock", False))
    if is_mock and settings.ENV_MODE.lower() != "development":
        raise AuthenticationError("توکن آزمایشی در محیط عملیاتی مجاز نیست.")

    role = "ADMIN" if user_id in settings.SUPER_ADMIN_IDS else str(payload.get("role") or "USER")
    user = AuthenticatedUser(
        id=user_id,
        first_name=str(payload.get("name") or f"User {user_id}"),
        username=payload.get("username"),
        role=role,
        is_mock=is_mock,
    )
    return user, payload


def verify_access_token(token: str) -> AuthenticatedUser:
    user, _ = verify_access_token_with_claims(token)
    return user


def verify_telegram_init_data(init_data_raw: Optional[str]) -> AuthenticatedUser:
    """
    Validates Telegram WebApp initData HMAC-SHA256 signature and checks auth_date expiration.
    In development mode (ENV_MODE=development), allows DEV_MOCK_USER or empty headers.
    """
    # 1. Development Mode Mocking (strictly disabled outside development)
    is_dev = settings.ENV_MODE.lower() == "development"
    if is_dev and (not init_data_raw or init_data_raw in ("DEV_MOCK_USER", "test", "null", "undefined")):
        return AuthenticatedUser(
            id=111111111,
            first_name="امیرحسین",
            username="amir_trader",
            role="ADMIN",
            is_mock=True
        )

    if not init_data_raw:
        raise AuthenticationError("داده‌های احراز هویت تلگرام ارسال نشده است.")

    try:
        parsed_data = dict(parse_qsl(init_data_raw, keep_blank_values=True))
    except Exception:
        raise AuthenticationError("قالب initData نامعتبر است.")

    received_hash = parsed_data.pop("hash", None)
    if not received_hash:
        raise AuthenticationError("فیلد hash در داده‌های تلگرام یافت نشد.")

    # 2. Replay Attack & Clock Skew Check
    auth_date_raw = parsed_data.get("auth_date")
    if not auth_date_raw or not auth_date_raw.isdigit():
        raise AuthenticationError("فیلد auth_date نامعتبر است.")

    auth_date = int(auth_date_raw)
    # Enforce strict 1-hour maximum initData replay window regardless of higher config overrides
    ttl = min(int(DynamicConfig.get("telegram_init_data_ttl_sec", 3600)), 3600)
    current_time = int(time.time())
    if auth_date > current_time + 60:
        raise AuthenticationError("زمان احراز هویت تلگرام نامعتبر است.")
    if current_time - auth_date > ttl:
        raise AuthenticationError("اعتبار داده‌های تلگرام منقضی شده است (Replay Check).")

    # 3. Construct data_check_string (alphabetically sorted by key, joined with \n)
    sorted_items = sorted(parsed_data.items(), key=lambda x: x[0])
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted_items)

    # 4. Generate Secret Key & Verification HMAC
    secret_key = hmac.new(b"WebAppData", settings.BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        logger.warning(f"HMAC validation failed for initData. Received: {received_hash[:8]}..., Computed: {computed_hash[:8]}...")
        raise AuthenticationError("امضای دیجیتال تلگرام نامعتبر است.")

    # 5. Extract User Payload (parse_qsl already decoded URL-encoding once)
    user_json = parsed_data.get("user")
    if not user_json:
        raise AuthenticationError("اطلاعات کاربر در initData موجود نیست.")

    try:
        user_dict = json.loads(user_json)
        telegram_user = TelegramUser(**user_dict)
    except Exception:
        raise AuthenticationError("خطا در خواندن اطلاعات کاربر تلگرام.")

    if telegram_user.id <= 0:
        raise AuthenticationError("شناسه کاربری تلگرام نامعتبر است.")

    role = "ADMIN" if telegram_user.id in settings.SUPER_ADMIN_IDS else "USER"

    return AuthenticatedUser(
        id=telegram_user.id,
        first_name=telegram_user.first_name,
        username=telegram_user.username,
        photo_url=telegram_user.photo_url,
        role=role,
        is_mock=False
    )


def authenticate_request_credentials(
    authorization: Optional[str],
    x_telegram_init_data: Optional[str] = None,
) -> AuthenticatedUser:
    """
    Authenticates HTTP requests using Bearer JWT (preferred & mandatory in production).
    In ENV_MODE=development only, falls back to signed initData/dev mock when Authorization header is absent.
    """
    if authorization is not None and authorization.strip():
        scheme, _, token = authorization.strip().partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise AuthenticationError("فرمت هدر Authorization باید Bearer <token> باشد.")
        return verify_access_token(token.strip())

    if settings.ENV_MODE.lower() == "development":
        return verify_telegram_init_data(x_telegram_init_data)

    raise AuthenticationError("توکن نشست (Authorization: Bearer) الزامی است.")
