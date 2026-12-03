import hmac
import hashlib
import json
import time
from urllib.parse import urlencode
import pytest
from app.core.config import Settings, settings
from app.core.dynamic_config import DynamicConfig
from app.core.security import verify_telegram_init_data, AuthenticatedUser
from app.core.access_control import AccessControl
from app.core.rate_limiter import RateLimiter
from app.core.exceptions import AuthenticationError, RateLimitExceeded, UserBannedError


def test_dev_mode_mock_user():
    """In development mode, verify_telegram_init_data returns mock user for empty/DEV_MOCK_USER."""
    user = verify_telegram_init_data(None)
    assert user.id == 111111111
    assert user.first_name == "امیرحسین"
    assert user.is_mock is True

    user2 = verify_telegram_init_data("DEV_MOCK_USER")
    assert user2.id == 111111111


def test_access_control_banned_user():
    """Test that a banned user is rejected immediately in memory."""
    AccessControl.set_user_restriction(user_id=99999, status="BANNED", ban_reason="Test Ban")

    with pytest.raises(UserBannedError, match="Test Ban"):
        AccessControl.check_access(user_id=99999, is_heavy_or_write=False)

    # Clean up
    AccessControl.set_user_restriction(user_id=99999, status="ACTIVE")
    # Now allowed
    AccessControl.check_access(user_id=99999)


def test_rate_limiter_burst_auto_ban():
    """Test auto-shield triggers temp ban when burst exceeds threshold."""
    user_id = 88888
    # Clear any previous requests
    RateLimiter._general_requests.pop(user_id, None)

    with pytest.raises(RateLimitExceeded, match="ضد اسپم"):
        for _ in range(55):
            RateLimiter.check_rate_limit(user_id=user_id)

    # Check that user is placed in TEMP_BANNED in memory
    status = AccessControl.get_user_status(user_id)
    assert status is not None
    assert status.status == "TEMP_BANNED"

    # Clean up
    AccessControl.set_user_restriction(user_id, "ACTIVE")


def test_settings_strips_whitespace_and_crlf():
    """Config parsing must strip trailing spaces and CR/LF from DATABASE_URL and env strings."""
    cfg = Settings(
        DATABASE_URL=" postgresql+asyncpg://u:p@db:5432/trading_db\r\n ",
        BOT_TOKEN=" 7000000000:AAFakeToken\r ",
        MINI_APP_URL="https://nini.biscuitandpeanut.online\r\n",
    )
    assert cfg.DATABASE_URL == "postgresql+asyncpg://u:p@db:5432/trading_db"
    assert cfg.BOT_TOKEN == "7000000000:AAFakeToken"
    assert cfg.MINI_APP_URL == "https://nini.biscuitandpeanut.online"


def _build_signed_init_data(bot_token: str, auth_date: int, user_id: int = 777777) -> str:
    fields = {
        "auth_date": str(auth_date),
        "user": json.dumps({"id": user_id, "first_name": "Tester", "username": "tester"}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret_key, data_check.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_init_data_enforces_strict_one_hour_ttl(monkeypatch):
    """Telegram initData older than 3600s must fail even if dynamic TTL was set higher."""
    monkeypatch.setattr(settings, "ENV_MODE", "production")
    monkeypatch.setattr(DynamicConfig, "_cache", {**DynamicConfig._cache, "telegram_init_data_ttl_sec": 7200})

    now = int(time.time())
    fresh_init_data = _build_signed_init_data(settings.BOT_TOKEN, now - 60)
    verified = verify_telegram_init_data(fresh_init_data)
    assert verified.id == 777777

    expired_init_data = _build_signed_init_data(settings.BOT_TOKEN, now - 3605)
    with pytest.raises(AuthenticationError):
        verify_telegram_init_data(expired_init_data)

    future_init_data = _build_signed_init_data(settings.BOT_TOKEN, now + 300)
    with pytest.raises(AuthenticationError):
        verify_telegram_init_data(future_init_data)


@pytest.mark.asyncio
async def test_jwt_exchange_revocation_and_production_zero_trust(monkeypatch):
    """Verify HMAC initData -> short-lived JWT flow, alg=none rejection, logout/user revocation, and strict prod mode."""
    import base64
    from httpx import AsyncClient, ASGITransport
    from app.main import app
    from app.core.security import (
        TokenRevocationStore,
        create_access_token,
        verify_access_token,
    )
    from app.database.session import AsyncSessionLocal
    from app.models.user import User
    from sqlalchemy import delete

    TokenRevocationStore.clear()
    monkeypatch.setattr(settings, "ENV_MODE", "production")
    monkeypatch.setattr(settings, "BOT_TOKEN", "7999999999:AAHardenedTestBotTokenValue")
    monkeypatch.setattr(settings, "JWT_SECRET", "test-prod-jwt-signing-secret-32chars")

    uid = 777123
    signed_init = _build_signed_init_data(settings.BOT_TOKEN, int(time.time()) - 10, user_id=uid)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. Production mode rejects DEV_MOCK_USER and empty initData (with diagnostic warning log)
            from app.api.v1 import auth as auth_module

            warn_logs = []
            monkeypatch.setattr(auth_module.logger, "warning", lambda msg, *a, **kw: warn_logs.append(str(msg)))

            r_empty = await ac.post("/api/v1/auth/telegram", headers={"X-Forwarded-For": "203.0.113.42"})
            assert r_empty.status_code == 401
            assert any("Auth Attempt Failed: Client sent empty initData. Client IP: 203.0.113.42" in m for m in warn_logs)

            r_mock = await ac.post("/api/v1/auth/telegram", headers={"X-Telegram-Init-Data": "DEV_MOCK_USER"})
            assert r_mock.status_code == 401

            r_raw_bootstrap = await ac.get("/api/v1/bootstrap", headers={"X-Telegram-Init-Data": signed_init})
            assert r_raw_bootstrap.status_code == 401

            # 2. Valid HMAC initData (header or JSON body) exchanges cleanly for short-lived Bearer JWT
            r_auth = await ac.post("/api/v1/auth/telegram", json={"initData": signed_init})
            assert r_auth.status_code == 200
            token_data = r_auth.json()
            jwt_token = token_data["accessToken"]
            assert token_data["tokenType"] == "bearer"
            assert 60 <= token_data["expiresIn"] <= 3600

            r_boot = await ac.get("/api/v1/bootstrap", headers={"Authorization": f"Bearer {jwt_token}"})
            assert r_boot.status_code == 200
            assert r_boot.json()["user"]["id"] == uid

            # 3. Logout immediately revokes token by jti
            r_logout = await ac.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {jwt_token}"})
            assert r_logout.status_code == 200

            r_after_logout = await ac.get("/api/v1/bootstrap", headers={"Authorization": f"Bearer {jwt_token}"})
            assert r_after_logout.status_code == 401

        # 4. Reject forged alg=none JWT and user-wide revocation
        header_none = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
        payload_none = base64.urlsafe_b64encode(
            json.dumps({"sub": str(uid), "iat": int(time.time()), "exp": int(time.time()) + 300, "jti": "x"}).encode()
        ).rstrip(b"=").decode()
        with pytest.raises(AuthenticationError):
            verify_access_token(f"{header_none}.{payload_none}.")

        fresh_token, _ = create_access_token(AuthenticatedUser(id=uid, first_name="Tester", role="USER"))
        assert verify_access_token(fresh_token).id == uid
        TokenRevocationStore.revoke_user_tokens(uid)
        with pytest.raises(AuthenticationError):
            verify_access_token(fresh_token)
    finally:
        TokenRevocationStore.clear()
        async with AsyncSessionLocal() as session:
            await session.execute(delete(User).where(User.id == uid))
            await session.commit()


@pytest.mark.asyncio
async def test_ssti_sandbox_rate_limits_and_receipt_protection():
    """Verify Jinja2 SSTI blocking, trade/heavy rate limits, and private receipt protection."""
    from types import SimpleNamespace
    from httpx import AsyncClient, ASGITransport
    from app.main import app
    from app.api.deps import get_current_user
    from app.services.channel_service import ChannelService
    from app.core.exceptions import BusinessValidationError

    # 1. SandboxedEnvironment must block access to __class__ / __subclasses__
    dummy_trade = SimpleNamespace(
        id="t1",
        pair="BTC / USDT",
        symbol="BTCUSDT",
        base_asset="BTC",
        is_long=True,
        entry_price=60000,
        stop_loss=59000,
        take_profit=62000,
        position_size=0.1,
        required_margin=600,
        leverage=10,
        risk_amount=100,
        potential_profit=200,
        rr_ratio=2,
        status="OPEN",
        strategy_name="Price Action",
        entry_reason="",
        notes="",
        created_at=None,
        has_chart_snapshot=False,
        chart_timeframe="15m",
        chart_image_url=None,
        is_custom_chart=False,
        realized_pnl=0,
        telegram_message_id=None,
    )
    with pytest.raises(BusinessValidationError):
        ChannelService.render_caption(dummy_trade, template_str="{{ ''.__class__.__mro__[1].__subclasses__() }}")

    # 2. Trade creation rate limit (action bucket) triggers 429 cleanly
    RateLimiter._action_requests.clear()
    RateLimiter._general_requests.clear()
    uid_spam = 889900
    for _ in range(10):
        RateLimiter.check_action_limit("trade_create", uid_spam, limit=10, window_seconds=60.0)
    with pytest.raises(RateLimitExceeded):
        RateLimiter.check_action_limit("trade_create", uid_spam, limit=10, window_seconds=60.0)
    RateLimiter._action_requests.clear()

    # 3. Unmounted /static/receipts, RBAC on /admin/payments/{id}/receipt, and sanitized 500 handler
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=555333, first_name="Regular", role="USER")
    try:
        async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as ac:
            r_static = await ac.get("/static/receipts/secret.webp")
            assert r_static.status_code == 404
            r_receipt = await ac.get("/api/v1/admin/payments/1/receipt")
            assert r_receipt.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    # 4. Global 500 & SQLAlchemy error handlers never leak Python traceback, SQL strings, or English internal messages
    from starlette.requests import Request as StarletteRequest
    from sqlalchemy.exc import IntegrityError
    from app.main import global_exception_handler, sqlalchemy_exception_handler

    scope = {"type": "http", "method": "GET", "path": "/boom", "query_string": b"", "headers": []}
    resp = await global_exception_handler(StarletteRequest(scope), RuntimeError("DB_PASSWORD_LEAK_SECRET"))
    assert resp.status_code == 500
    body_text = resp.body.decode("utf-8")
    assert "خطای سرور: لطفاً چند دقیقه دیگر مجدداً تلاش کنید" in body_text
    assert "Internal Server Error" not in body_text
    assert "DB_PASSWORD_LEAK_SECRET" not in body_text
    assert "Traceback" not in body_text

    sql_resp = await sqlalchemy_exception_handler(
        StarletteRequest(scope),
        IntegrityError("INSERT INTO users", {}, Exception("duplicate key value violates unique constraint")),
    )
    assert sql_resp.status_code == 500
    sql_body = sql_resp.body.decode("utf-8")
    assert "خطای سرور: لطفاً چند دقیقه دیگر مجدداً تلاش کنید" in sql_body
    assert "IntegrityError" not in sql_body
    assert "duplicate key" not in sql_body


@pytest.mark.asyncio
async def test_ai_chart_validator_vip_gating_ratelimit_and_failsafe(monkeypatch):
    """Verify DB-backed AI quota (5/day USER), VIP bundled tokens (+50), real token pack checkout, and verbose fail-safe refund."""
    import io
    from datetime import datetime, timedelta, timezone
    from PIL import Image
    import httpx
    from httpx import AsyncClient, ASGITransport
    from app.main import app
    from app.api.deps import get_current_user
    from app.database.session import AsyncSessionLocal
    from app.models.payment import Payment, PAYMENT_TYPE_AI_TOKENS, PAYMENT_TYPE_VIP
    from app.models.user import User
    from app.repositories.user_repo import UserRepository
    from sqlalchemy import delete

    uid_free = 661100
    uid_vip = 662200
    async with AsyncSessionLocal() as session:
        await UserRepository(session).get_or_create(telegram_id=uid_free, first_name="FreeAI", role="USER")
        await UserRepository(session).get_or_create(telegram_id=uid_vip, first_name="VipAI", role="VIP")

    # Create valid in-memory PNG receipt for payment tests
    img_buf = io.BytesIO()
    Image.new("RGB", (40, 40), color=(30, 144, 255)).save(img_buf, format="PNG")
    receipt_bytes = img_buf.getvalue()

    AIService_clear = None
    from app.models.ai_history import AIAnalysisHistory
    from app.services.ai_service import AIService, MANDATORY_RISK_WARNING
    AIService.clear_cache()

    RateLimiter._action_requests.clear()
    RateLimiter._general_requests.clear()
    RateLimiter._heavy_requests.clear()

    valid_payload = {
        "symbol": "BTCUSDT",
        "timeframe": "15m",
        "candles": [
            {"timestamp": 1700000000000 + i * 900000, "open": 60000 + i * 20, "high": 60100 + i * 20, "low": 59950 + i * 20, "close": 60050 + i * 20, "volume": 12.5}
            for i in range(10)
        ],
        "shapes": [
            {
                "name": "segment",
                "color": "#3b82f6",
                "points": [
                    {"timestamp": 1700000000000, "value": 59900},
                    {"timestamp": 1700005400000, "value": 60250},
                ],
            }
        ],
        "indicators": [{"name": "VOL", "paneId": "pane_vol"}],
    }

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. Fake /api/v1/ai/buy-tokens endpoint must not exist
            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=uid_vip, first_name="VipAI", role="VIP")
            r_fake = await ac.post("/api/v1/ai/buy-tokens", json={"packageId": "pack_50"})
            assert r_fake.status_code in (404, 405)

            # 2. Unified AI Token System: every user starts with 3 daily_free_ai_tokens (non-stacking) -> consumes daily free first, then premium, else 403
            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=uid_free, first_name="FreeAI", role="USER")
            monkeypatch.setattr(settings, "LLM_API_KEY", "")

            for i in range(3):
                r_free_ok = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
                assert r_free_ok.status_code == 200
                body = r_free_ok.json()
                assert body["cached"] is False
                assert body["analysis"].endswith(MANDATORY_RISK_WARNING.strip())
                assert body["dailyFreeAiTokens"] == 2 - i
                assert body["premiumAiTokens"] == 0

            # 4th call with 0 daily free & 0 premium hits 403 Paywall error
            r_quota_exceeded = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_quota_exceeded.status_code == 403

            # 3. Yesterday reset date -> strictly resets daily_free_ai_tokens to 3 (non-stacking)
            async with AsyncSessionLocal() as session:
                u = await UserRepository(session).get_by_id(uid_free)
                u.last_free_token_reset = u.last_free_token_reset - timedelta(days=1)
                u.daily_free_ai_tokens = 1
                await session.commit()

            r_bal = await ac.get("/api/v1/ai/balance")
            assert r_bal.status_code == 200
            assert r_bal.json()["dailyFreeAiTokens"] == 3
            assert r_bal.json()["aiFreeRemainingToday"] == 3

            # 4. Free USER LLM timeout -> logs verbose error and refunds daily_free_ai_tokens back to 3
            monkeypatch.setattr(settings, "LLM_API_KEY", "sk-secret-do-not-leak-value")
            monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
            orig_async_post = httpx.AsyncClient.post

            async def timeout_post(self, url, *args, **kwargs):
                if "openai.com" in str(url):
                    raise httpx.ReadTimeout("upstream timeout sk-secret-do-not-leak-value")
                return await orig_async_post(self, url, *args, **kwargs)

            monkeypatch.setattr(httpx.AsyncClient, "post", timeout_post)
            r_free_timeout = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_free_timeout.status_code == 503
            assert "sk-secret-do-not-leak-value" not in r_free_timeout.text
            assert (await ac.get("/api/v1/ai/balance")).json()["dailyFreeAiTokens"] == 3

            # Normal user can also submit standalone AI token pack receipts under unified system
            r_free_pack = await ac.post(
                "/api/v1/payments",
                data={"payment_type": PAYMENT_TYPE_AI_TOKENS, "token_pack_id": "100"},
                files={"file": ("receipt.png", receipt_bytes, "image/png")},
            )
            assert r_free_pack.status_code == 201

            # 5. VIP with 0 daily_free and 0 premium tokens -> 403 Paywall; VIP approval gifts exact +30 premium_ai_tokens
            async with AsyncSessionLocal() as session:
                uv = await UserRepository(session).get_by_id(uid_vip)
                uv.daily_free_ai_tokens = 0
                uv.last_free_token_reset = datetime.now(timezone.utc).date()
                await session.commit()

            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=uid_vip, first_name="VipAI", role="VIP")
            r_no_tokens = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_no_tokens.status_code == 403

            r_vip_sub = await ac.post(
                "/api/v1/payments",
                data={"payment_type": PAYMENT_TYPE_VIP, "plan_duration": "1"},
                files={"file": ("vip_receipt.png", receipt_bytes, "image/png")},
            )
            assert r_vip_sub.status_code == 201
            vip_pay_id = r_vip_sub.json()["payment"]["id"]
            assert r_vip_sub.json()["payment"]["tokenAmount"] == 30

            # Standalone AI Token Pack (100 tokens) receipt
            r_pack_sub = await ac.post(
                "/api/v1/payments",
                data={"payment_type": PAYMENT_TYPE_AI_TOKENS, "token_pack_id": "100"},
                files={"file": ("tokens_receipt.png", receipt_bytes, "image/png")},
            )
            assert r_pack_sub.status_code == 201
            pack_pay_id = r_pack_sub.json()["payment"]["id"]
            assert r_pack_sub.json()["payment"]["paymentType"] == PAYMENT_TYPE_AI_TOKENS
            assert r_pack_sub.json()["payment"]["tokenAmount"] == 100

            # Admin approves both -> +30 (VIP gift) + +100 (Token Pack) = 130 premium_ai_tokens
            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=111111111, first_name="Admin", role="ADMIN")
            r_app_vip = await ac.post(f"/api/v1/admin/payments/{vip_pay_id}/approve")
            assert r_app_vip.status_code == 200
            assert r_app_vip.json()["creditedAiTokens"] == 30
            assert r_app_vip.json()["premiumAiTokens"] == 30

            r_app_pack = await ac.post(f"/api/v1/admin/payments/{pack_pay_id}/approve")
            assert r_app_pack.status_code == 200
            assert r_app_pack.json()["paymentType"] == PAYMENT_TYPE_AI_TOKENS
            assert r_app_pack.json()["creditedAiTokens"] == 100
            assert r_app_pack.json()["premiumAiTokens"] == 130

            # Admin manual VIP gift adds +30 tokens & POST /admin/users/{id}/tokens adds custom amount
            r_man_tokens = await ac.post(f"/api/v1/admin/users/{uid_vip}/tokens", json={"amount": 20})
            assert r_man_tokens.status_code == 200
            assert r_man_tokens.json()["premiumAiTokens"] == 150

            # Verify anonymous LLM identity directive in SYSTEM_PROMPT
            from app.services.ai_service import SYSTEM_PROMPT
            assert "anonymous, automated trading validator" in SYSTEM_PROMPT
            assert "UNDER NO CIRCUMSTANCES should you mention your identity" in SYSTEM_PROMPT

            # 6. HTTP 404 Model Not Found -> sanitized Persian HTTP 500 + refund (150 -> 150)
            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=uid_vip, first_name="VipAI", role="VIP")
            async def model_404_post(self, url, *args, **kwargs):
                if "openai.com" in str(url):
                    req = httpx.Request("POST", str(url))
                    return_resp = httpx.Response(404, request=req, json={"error": {"message": "Model Not Found"}})
                    return return_resp
                return await orig_async_post(self, url, *args, **kwargs)

            monkeypatch.setattr(httpx.AsyncClient, "post", model_404_post)
            r_404_model = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_404_model.status_code == 500
            assert "خطای سرور: لطفاً چند دقیقه دیگر مجدداً تلاش کنید" in r_404_model.json()["detail"]
            assert "Server Configuration Error" not in r_404_model.json()["detail"]
            assert (await ac.get("/api/v1/ai/balance")).json()["aiTokens"] == 150

            # 7. VIP LLM timeout refunds token (150 -> 149 -> 150), success keeps 149
            monkeypatch.setattr(httpx.AsyncClient, "post", timeout_post)
            r_vip_timeout = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_vip_timeout.status_code == 503
            assert (await ac.get("/api/v1/ai/balance")).json()["aiTokens"] == 150

            class FakeResp:
                def raise_for_status(self):
                    return None

                def json(self):
                    return {"choices": [{"message": {"content": "### AI Review\n- Valid support."}}]}

            async def ok_post(self, url, *args, **kwargs):
                if "openai.com" in str(url):
                    return FakeResp()
                return await orig_async_post(self, url, *args, **kwargs)

            monkeypatch.setattr(httpx.AsyncClient, "post", ok_post)
            r_ok = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_ok.status_code == 200
            assert r_ok.json()["isFallback"] is False
            assert r_ok.json()["aiTokens"] == 149

            # 8. Gemini SDK (genai.GenerativeModel(settings.LLM_MODEL)) path + Google NotFound 404 handling
            import google.generativeai as genai
            from google.api_core.exceptions import NotFound as GoogleNotFound

            seen_models = []

            class FakeGeminiModel:
                def __init__(self, model_name, system_instruction=None):
                    seen_models.append(model_name)

                async def generate_content_async(self, prompt, **kwargs):
                    if seen_models[-1] == "gemini-missing":
                        raise GoogleNotFound("404 models/gemini-missing is not found for API version v1beta")
                    return type("Resp", (), {"text": "### Gemini Review\n- Valid support."})()

            monkeypatch.setattr(genai, "configure", lambda **kwargs: None)
            monkeypatch.setattr(genai, "GenerativeModel", FakeGeminiModel)
            monkeypatch.setattr(settings, "LLM_API_KEY", "AIzaFakeGeminiTestKeyValue")
            monkeypatch.setattr(settings, "LLM_PROVIDER", "gemini")

            monkeypatch.setattr(settings, "LLM_MODEL", "gemini-missing")
            r_gem_404 = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_gem_404.status_code == 500
            assert "خطای سرور: لطفاً چند دقیقه دیگر مجدداً تلاش کنید" in r_gem_404.json()["detail"]
            assert "Server Configuration Error" not in r_gem_404.json()["detail"]
            assert (await ac.get("/api/v1/ai/balance")).json()["aiTokens"] == 149

            monkeypatch.setattr(settings, "LLM_MODEL", "gemini-1.5-flash")
            r_gem_ok = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_gem_ok.status_code == 200
            assert r_gem_ok.json()["provider"] == "gemini"
            assert r_gem_ok.json()["model"] == "gemini-1.5-flash"
            assert seen_models == ["gemini-missing", "gemini-1.5-flash"]
            assert r_gem_ok.json()["aiTokens"] == 148

            # 9. OpenRouter auto-detection (sk-or- key) and explicit openrouter provider
            or_calls = []

            async def openrouter_post(self, url, *args, **kwargs):
                if "openrouter.ai" in str(url):
                    or_calls.append((str(url), kwargs.get("json", {}).get("model"), kwargs.get("headers", {})))
                    return FakeResp()
                return await orig_async_post(self, url, *args, **kwargs)

            monkeypatch.setattr(httpx.AsyncClient, "post", openrouter_post)
            monkeypatch.setattr(settings, "LLM_API_KEY", "sk-or-v1-test-openrouter-key")
            monkeypatch.setattr(settings, "LLM_PROVIDER", "")
            monkeypatch.setattr(settings, "LLM_MODEL", "google/gemini-2.0-flash-001")
            r_or = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_or.status_code == 200
            assert r_or.json()["provider"] == "openrouter"
            assert r_or.json()["model"] == "google/gemini-2.0-flash-001"
            assert or_calls[0][0] == "https://openrouter.ai/api/v1/chat/completions"
            assert or_calls[0][1] == "google/gemini-2.0-flash-001"
            assert or_calls[0][2].get("X-Title") == "TradeAssistant"
            assert r_or.json()["aiTokens"] == 147

            # 10. OpenRouter null content with reasoning fallback & true empty null content handling
            class NullContentReasoningResp:
                def raise_for_status(self):
                    return None

                def json(self):
                    return {"choices": [{"message": {"content": None, "reasoning": "### Trend\n- Valid reasoning output."}}]}

            async def null_reasoning_post(self, url, *args, **kwargs):
                if "openrouter.ai" in str(url):
                    return NullContentReasoningResp()
                return await orig_async_post(self, url, *args, **kwargs)

            monkeypatch.setattr(httpx.AsyncClient, "post", null_reasoning_post)
            r_null_reasoning = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_null_reasoning.status_code == 200
            assert "Valid reasoning output." in r_null_reasoning.json()["analysis"]
            assert r_null_reasoning.json()["aiTokens"] == 146

            class EmptyNullResp:
                def raise_for_status(self):
                    return None

                def json(self):
                    return {"choices": [{"message": {"content": None}}]}

            async def empty_null_post(self, url, *args, **kwargs):
                if "openrouter.ai" in str(url):
                    return EmptyNullResp()
                return await orig_async_post(self, url, *args, **kwargs)

            monkeypatch.setattr(httpx.AsyncClient, "post", empty_null_post)
            r_empty_null = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_empty_null.status_code == 503
            assert (await ac.get("/api/v1/ai/balance")).json()["aiTokens"] == 146

            # 11. Conditional Smart Caching (len(shapes)==0 only) & AI History pagination
            bare_payload = {**valid_payload, "shapes": []}
            monkeypatch.setattr(settings, "LLM_API_KEY", "")
            AIService.clear_cache()

            r_bare_miss = await ac.post("/api/v1/ai/analyze-chart", json=bare_payload)
            assert r_bare_miss.status_code == 200
            assert r_bare_miss.json()["cached"] is False
            assert r_bare_miss.json()["aiTokens"] == 145

            r_bare_hit = await ac.post("/api/v1/ai/analyze-chart", json=bare_payload)
            assert r_bare_hit.status_code == 200
            assert r_bare_hit.json()["cached"] is True
            assert r_bare_hit.json()["aiTokens"] == 145  # Zero deduction on cache hit!

            # Drawn shapes payload bypasses cache
            r_drawn_no_cache = await ac.post("/api/v1/ai/analyze-chart", json=valid_payload)
            assert r_drawn_no_cache.status_code == 200
            assert r_drawn_no_cache.json()["cached"] is False
            assert r_drawn_no_cache.json()["aiTokens"] == 144

            # History endpoint pagination & user isolation
            r_hist_page1 = await ac.get("/api/v1/ai/history?limit=2&offset=0&symbol=BTCUSDT")
            assert r_hist_page1.status_code == 200
            assert len(r_hist_page1.json()["items"]) == 2
            assert r_hist_page1.json()["hasMore"] is True

            # 12. Admin Broadcast & TokenPlan Dynamic Pricing + Manual VIP +30 gift
            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=111111111, first_name="Admin", role="ADMIN")
            r_b_app = await ac.post("/api/v1/admin/broadcast/app", json={"message": "اطلاعیه مهم سیستم"})
            assert r_b_app.status_code == 200
            assert r_b_app.json()["broadcast"]["message"] == "اطلاعیه مهم سیستم"

            r_plans_put = await ac.put(
                "/api/v1/admin/token-plans",
                json={"plans": [{"id": "50", "tokens": 50, "price": 155000, "label": "بسته ۵۰ توکن", "isActive": True}]},
            )
            assert r_plans_put.status_code == 200
            assert r_plans_put.json()["aiTokenPacks"]["50"]["price"] == 155000

            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(id=uid_free, first_name="FreeAI", role="USER")
            r_boot = await ac.get("/api/v1/bootstrap")
            assert r_boot.status_code == 200
            assert r_boot.json()["appBroadcast"]["message"] == "اطلاعیه مهم سیستم"
            assert r_boot.json()["vipConfig"]["aiTokenPacks"]["50"]["price"] == 155000
            assert r_boot.json()["user"]["dailyFreeAiTokens"] == 3
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        RateLimiter._action_requests.clear()
        RateLimiter._heavy_requests.clear()
        AIService.clear_cache()
        async with AsyncSessionLocal() as session:
            await DynamicConfig.set(session, "app_broadcast", None, admin_id=111111111)
            await session.execute(delete(AIAnalysisHistory).where(AIAnalysisHistory.user_id.in_([uid_free, uid_vip])))
            await session.execute(delete(Payment).where(Payment.user_id.in_([uid_free, uid_vip])))
            await session.execute(delete(User).where(User.id.in_([uid_free, uid_vip])))
            await session.commit()


@pytest.mark.asyncio
async def test_tos_barrier_blocks_writes_until_accepted():
    """Verify Legal ToS gate returns 403 on POST/PUT/DELETE until POST /api/v1/users/accept-tos is called."""
    from httpx import AsyncClient, ASGITransport
    from app.main import app
    from app.core.security import create_access_token
    from app.database.session import AsyncSessionLocal
    from app.models.user import User
    from app.repositories.user_repo import UserRepository
    from sqlalchemy import delete

    uid_tos = 669900
    async with AsyncSessionLocal() as session:
        await UserRepository(session).get_or_create(telegram_id=uid_tos, first_name="TosTester", role="USER")

    token, _ = create_access_token(AuthenticatedUser(id=uid_tos, first_name="TosTester", role="USER"))
    headers = {"Authorization": f"Bearer {token}"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # GET bootstrap works & reports hasAcceptedTos=False
            r_boot1 = await ac.get("/api/v1/bootstrap", headers=headers)
            assert r_boot1.status_code == 200
            assert r_boot1.json()["user"]["hasAcceptedTos"] is False

            # Write operations blocked with 403 before accepting ToS
            r_blocked = await ac.post("/api/v1/strategies", json={"name": "BeforeTos"}, headers=headers)
            assert r_blocked.status_code == 403

            # Accept ToS succeeds
            r_acc = await ac.post("/api/v1/users/accept-tos", headers=headers)
            assert r_acc.status_code == 200
            assert r_acc.json()["hasAcceptedTos"] is True

            # Mutating endpoints now permitted
            r_ok = await ac.post("/api/v1/strategies", json={"name": "AfterTos"}, headers=headers)
            assert r_ok.status_code == 201
            r_del = await ac.delete("/api/v1/strategies/AfterTos", headers=headers)
            assert r_del.status_code == 200
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(delete(User).where(User.id == uid_tos))
            await session.commit()
