import asyncio
import html
import json
import time
from typing import Dict, Optional, Set, Tuple
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect

from app.api.deps import get_current_user, require_vip_role, resolve_authoritative_role
from app.core.access_control import AccessControl
from app.core.config import settings
from app.core.dynamic_config import DynamicConfig
from app.core.exceptions import (
    AuthenticationError,
    BusinessValidationError,
    RateLimitExceeded,
    UserBannedError,
)
from app.core.logger import logger
from app.core.rate_limiter import RateLimiter
from app.core.security import (
    AuthenticatedUser,
    TokenRevocationStore,
    verify_access_token_with_claims,
    verify_telegram_init_data,
)
from app.database.session import AsyncSessionLocal
from app.services.market_service import MarketService
from app.services.pair_service import PairService
from app.services.resilience_service import ResilienceService

router = APIRouter(prefix="/market", tags=["Market"])

ALLOWED_TIMEFRAMES = {"1m", "5m", "15m", "30m", "1h", "4h", "1d"}
MAX_WS_PER_USER = 5
WS_AUTH_TIMEOUT_SEC = 5.0
WS_MAX_MESSAGE_BYTES = 2048
StreamKey = Tuple[str, str]


class ConnectionManager:
    """Manages authenticated VIP WebSocket clients per (symbol, timeframe) with per-user caps and revocation checks."""

    def __init__(self) -> None:
        self._rooms: Dict[StreamKey, Set[WebSocket]] = {}
        self._tasks: Dict[StreamKey, asyncio.Task] = {}
        self._latest_ticks: Dict[StreamKey, dict] = {}
        self._last_sent_sig: Dict[StreamKey, tuple] = {}
        self._last_broadcast_log: Dict[StreamKey, float] = {}
        self._user_sockets: Dict[int, Set[WebSocket]] = {}
        self._socket_meta: Dict[WebSocket, Tuple[int, Optional[str], float, Optional[int]]] = {}

    def user_connection_count(self, user_id: int) -> int:
        return len(self._user_sockets.get(int(user_id), ()))

    async def connect(
        self,
        websocket: WebSocket,
        symbol: str,
        timeframe: str,
        user_id: int = 0,
        jti: Optional[str] = None,
        iat: float = 0.0,
        exp: Optional[int] = None,
        accept_socket: bool = True,
    ) -> StreamKey:
        if accept_socket:
            await websocket.accept()
        key: StreamKey = (symbol, timeframe)
        self._rooms.setdefault(key, set()).add(websocket)
        self._user_sockets.setdefault(int(user_id), set()).add(websocket)
        self._socket_meta[websocket] = (int(user_id), jti, float(iat), exp)

        if key not in self._tasks or self._tasks[key].done():
            self._tasks[key] = asyncio.create_task(self._consume_exchange(key))

        # Send immediate initial candle frame if cached or via strict REST lookup
        cached = self._latest_ticks.get(key)
        if cached:
            await websocket.send_json(cached)
        else:
            try:
                bars = await MarketService.fetch_live_ohlcv_strict(symbol=symbol, timeframe=timeframe, limit=2)
                if bars:
                    latest = self._format_candle(bars[-1])
                    self._latest_ticks[key] = latest
                    await websocket.send_json(latest)
            except Exception as exc:
                logger.warning(f"Initial WS candle snapshot skipped ({symbol} {timeframe}): {exc}")

        return key

    async def disconnect(self, websocket: WebSocket, key: StreamKey) -> None:
        meta = self._socket_meta.pop(websocket, None)
        if meta is not None:
            uid = meta[0]
            sockets = self._user_sockets.get(uid)
            if sockets is not None:
                sockets.discard(websocket)
                if not sockets:
                    self._user_sockets.pop(uid, None)

        clients = self._rooms.get(key)
        if clients:
            clients.discard(websocket)
            if not clients:
                self._rooms.pop(key, None)
                self._last_sent_sig.pop(key, None)
                self._last_broadcast_log.pop(key, None)
                task = self._tasks.pop(key, None)
                if task and not task.done():
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass

    @staticmethod
    def _format_candle(raw: dict) -> dict:
        raw_ts = int(raw["timestamp"])
        ts_ms = raw_ts * 1000 if 0 < raw_ts < 1_000_000_000_000 else raw_ts
        return {
            "timestamp": ts_ms,
            "open": float(raw["open"]),
            "high": float(raw["high"]),
            "low": float(raw["low"]),
            "close": float(raw["close"]),
            "volume": float(raw["volume"]),
        }

    def _is_socket_session_valid(self, ws: WebSocket) -> bool:
        meta = self._socket_meta.get(ws)
        if meta is None:
            return True
        uid, jti, iat, exp = meta
        if exp is not None and time.time() >= exp:
            return False
        if TokenRevocationStore.is_revoked(jti=jti, user_id=uid, iat=iat):
            return False
        access_info = AccessControl.get_user_status(uid)
        if access_info and access_info.status in ("BANNED", "TEMP_BANNED"):
            return False
        return True

    async def broadcast(self, key: StreamKey, raw_candle: dict) -> None:
        candle = self._format_candle(raw_candle)
        sig = (
            candle["timestamp"],
            candle["open"],
            candle["high"],
            candle["low"],
            candle["close"],
            candle["volume"],
        )
        if sig == self._last_sent_sig.get(key):
            return
        self._last_sent_sig[key] = sig
        self._latest_ticks[key] = candle

        active_connections = list(self._rooms.get(key, ()))
        if not active_connections:
            return

        now = time.monotonic()
        if now - self._last_broadcast_log.get(key, 0.0) >= 5.0:
            self._last_broadcast_log[key] = now
            logger.info(f"Broadcasting to {len(active_connections)} clients ({key[0]} {key[1]})")

        dead_sockets = []
        for ws in active_connections:
            if not self._is_socket_session_valid(ws):
                try:
                    await ws.close(code=4403)
                except Exception:
                    pass
                dead_sockets.append(ws)
                continue
            try:
                await ws.send_json(candle)
            except Exception:
                dead_sockets.append(ws)

        for ws in dead_sockets:
            await self.disconnect(ws, key)

    async def _consume_exchange(self, key: StreamKey) -> None:
        symbol, timeframe = key
        try:
            await MarketService.stream_exchange_klines(
                symbol=symbol,
                timeframe=timeframe,
                on_tick=lambda tick: self.broadcast(key, tick),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(f"Exchange stream task exited unexpectedly ({symbol} {timeframe}): {exc}")

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        self._rooms.clear()
        self._user_sockets.clear()
        self._socket_meta.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass


connection_manager = ConnectionManager()


async def _notify_admin_exchange_error(error_details: str, symbol: str, timeframe: str) -> None:
    """Best-effort async Telegram notification to Admin on exchange API outages."""
    if not settings.BOT_TOKEN or "Placeholder" in settings.BOT_TOKEN:
        return

    target_chat = settings.ADMIN_LOG_CHANNEL_ID
    if not target_chat or str(target_chat) == "-1001234567890":
        target_chat = settings.SUPER_ADMIN_IDS[0] if settings.SUPER_ADMIN_IDS else None
    if not target_chat:
        return

    safe_err = html.escape(error_details[:400])
    text = f"🚨 <b>Exchange API Error:</b> <code>{safe_err}</code>\n({html.escape(symbol)} | {html.escape(timeframe)})"

    url = f"https://api.telegram.org/bot{settings.BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(url, json={"chat_id": target_chat, "text": text, "parse_mode": "HTML"})
    except Exception as notify_exc:
        logger.warning(f"Failed to deliver admin exchange error alert: {notify_exc}")


def _normalize_symbol_and_tf(symbol: str, timeframe: str) -> tuple[str, str]:
    norm_symbol = symbol.replace(" / ", "").replace("/", "").strip().upper()
    if not norm_symbol.isalnum():
        raise BusinessValidationError("نماد معاملاتی نامعتبر است.")

    tf = (timeframe or "15m").strip().lower()
    if tf not in ALLOWED_TIMEFRAMES:
        raise BusinessValidationError("تایم‌فریم نامعتبر است.")
    return norm_symbol, tf


@router.get("/symbols")
async def get_market_symbols(
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Returns the structured multi-market symbol directory for instant client-side caching & search."""
    return {"symbols": PairService.get_market_directory()}


@router.get("/resilience")
async def get_btc_resilience_scanner(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Returns pre-computed macro RS rankings (1d, 1w, 1m, 1y) from app.state in O(1) with zero math."""
    snapshot = getattr(request.app.state, "global_resilience_data", None)
    if snapshot is None:
        return ResilienceService.empty_snapshot()
    return snapshot


@router.get("/klines")
async def get_superchart_klines(
    symbol: str = Query("BTCUSDT", min_length=3, max_length=30),
    timeframe: str = Query("15m"),
    limit: int = Query(200, ge=1, le=500),
    before_timestamp: Optional[int] = Query(None, gt=0),
    current_user: AuthenticatedUser = Depends(require_vip_role),
):
    """Strict VIP-only live & paginated OHLCV endpoint for Superchart with fail-safe 503 + admin alert."""
    norm_symbol, tf = _normalize_symbol_and_tf(symbol, timeframe)

    try:
        bars = await MarketService.fetch_live_ohlcv_strict(
            symbol=norm_symbol,
            timeframe=tf,
            limit=limit,
            before_timestamp=before_timestamp,
        )
        return {
            "symbol": norm_symbol,
            "timeframe": tf,
            "bars": bars,
            "hasMore": len(bars) >= limit,
        }
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        logger.error(f"Superchart klines fetch failed ({norm_symbol} {tf}, user={current_user.id}): {err_msg}")
        asyncio.create_task(_notify_admin_exchange_error(err_msg, norm_symbol, tf))
        raise HTTPException(
            status_code=503,
            detail="Failed to fetch market data from exchange. Please try again shortly.",
        )


@router.websocket("/stream")
async def stream_superchart_klines(
    websocket: WebSocket,
    symbol: str = Query("BTCUSDT"),
    timeframe: str = Query("15m"),
    token: Optional[str] = Query(None),
    init_data: Optional[str] = Query(None),
):
    """VIP-gated Zero-Trust WebSocket endpoint: authenticates via JWT first-message or token param before streaming."""
    try:
        norm_symbol, tf = _normalize_symbol_and_tf(symbol, timeframe)
    except BusinessValidationError:
        await websocket.close(code=4400)
        return

    await websocket.accept()

    user: Optional[AuthenticatedUser] = None
    jti: Optional[str] = None
    iat: float = 0.0
    exp: Optional[int] = None

    try:
        if token:
            user, claims = verify_access_token_with_claims(token.strip())
            jti = str(claims.get("jti"))
            iat = float(claims.get("iat", 0.0))
            exp = int(claims.get("exp"))
        elif settings.ENV_MODE.lower() == "development" and init_data:
            user = verify_telegram_init_data(init_data)
        else:
            # Browser WebSockets cannot set Authorization headers -> require immediate first-message auth frame
            first_raw = await asyncio.wait_for(websocket.receive_text(), timeout=WS_AUTH_TIMEOUT_SEC)
            if len(first_raw) > WS_MAX_MESSAGE_BYTES:
                await websocket.close(code=4401)
                return
            auth_payload = json.loads(first_raw)
            if not isinstance(auth_payload, dict) or auth_payload.get("type") != "auth" or not auth_payload.get("token"):
                await websocket.close(code=4401)
                return
            user, claims = verify_access_token_with_claims(str(auth_payload["token"]).strip())
            jti = str(claims.get("jti"))
            iat = float(claims.get("iat", 0.0))
            exp = int(claims.get("exp"))
    except (AuthenticationError, asyncio.TimeoutError, ValueError, TypeError, WebSocketDisconnect):
        try:
            await websocket.close(code=4401)
        except Exception:
            pass
        return

    # Enforce Ban/Suspension & Connection Rate Limits before touching DB or Exchange Streams
    try:
        AccessControl.check_access(user.id, is_heavy_or_write=False)
        RateLimiter.check_action_limit(
            action="ws_connect",
            subject_id=user.id,
            limit=int(DynamicConfig.get("ws_connect_rate_limit_per_min", 60)),
            window_seconds=60.0,
        )
    except UserBannedError:
        await websocket.close(code=4403)
        return
    except RateLimitExceeded:
        await websocket.close(code=4429)
        return

    if connection_manager.user_connection_count(user.id) >= MAX_WS_PER_USER:
        await websocket.close(code=4429)
        return

    async with AsyncSessionLocal() as session:
        try:
            effective_role = await resolve_authoritative_role(user, session)
        except UserBannedError:
            await websocket.close(code=4403)
            return

    if effective_role not in ("VIP", "ADMIN"):
        await websocket.close(code=4403)
        return

    stream_key = await connection_manager.connect(
        websocket,
        norm_symbol,
        tf,
        user_id=user.id,
        jti=jti,
        iat=iat,
        exp=exp,
        accept_socket=False,
    )
    try:
        while True:
            raw_msg = await websocket.receive_text()
            if len(raw_msg) > WS_MAX_MESSAGE_BYTES:
                await websocket.close(code=4409)
                break
            try:
                RateLimiter.check_action_limit(
                    action="ws_msg",
                    subject_id=user.id,
                    limit=int(DynamicConfig.get("ws_msg_rate_limit_per_10s", 30)),
                    window_seconds=10.0,
                )
            except RateLimitExceeded:
                await websocket.close(code=4429)
                break
            if raw_msg.strip() == '{"type":"ping"}' or '"ping"' in raw_msg:
                try:
                    if json.loads(raw_msg).get("type") == "ping":
                        await websocket.send_json({"type": "pong"})
                except Exception:
                    pass
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    finally:
        await connection_manager.disconnect(websocket, stream_key)
