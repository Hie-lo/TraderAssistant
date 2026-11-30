import time
import asyncio
from datetime import datetime, timedelta, timezone
from collections import deque
from typing import Dict, Optional, Tuple
from app.core.dynamic_config import DynamicConfig
from app.core.access_control import AccessControl
from app.core.exceptions import RateLimitExceeded
from app.core.logger import logger, TelegramLogNotifier


class RateLimiter:
    """In-memory sliding window rate limiter with per-endpoint buckets and anti-spam auto-shield."""

    _general_requests: Dict[int, deque] = {}
    _heavy_requests: Dict[int, deque] = {}
    _action_requests: Dict[Tuple[str, int], deque] = {}

    @classmethod
    def _enforce_window(
        cls,
        bucket: Dict,
        key,
        limit: int,
        window_seconds: float,
        message: str,
        now: float,
    ) -> None:
        # Prevent unbounded dict growth under ID/IP flood
        if key not in bucket and len(bucket) > 5000:
            cutoff = now - window_seconds
            stale = [k for k, dq in bucket.items() if not dq or dq[-1] < cutoff]
            for k in stale[:1000]:
                bucket.pop(k, None)

        dq = bucket.setdefault(key, deque())
        cutoff = now - window_seconds
        while dq and dq[0] < cutoff:
            dq.popleft()

        if len(dq) >= limit:
            logger.warning(f"Rate limit exceeded for {key} ({len(dq)}/{limit} per {int(window_seconds)}s).")
            raise RateLimitExceeded(message=message, retry_after=max(1, int(window_seconds)))

        dq.append(now)

    @classmethod
    def check_rate_limit(cls, user_id: int, is_heavy: bool = False, username: Optional[str] = None) -> None:
        now = time.time()

        # 1. Initialize user deque if not present
        user_deque = cls._general_requests.setdefault(user_id, deque())

        # 2. Check Auto-Ban Shield (Burst threshold over 10 seconds)
        auto_ban_threshold = int(DynamicConfig.get("auto_ban_threshold_per_10s", 50))
        ten_seconds_ago = now - 10.0
        burst_count = sum(1 for t in user_deque if t >= ten_seconds_ago)

        if burst_count >= auto_ban_threshold:
            banned_until = datetime.now(timezone.utc) + timedelta(minutes=15)
            ban_reason = f"طوفان درخواست ({burst_count} درخواست در ۱۰ ثانیه) - مسدودی خودکار سپر امنیتی"
            AccessControl.set_user_restriction(
                user_id=user_id,
                status="TEMP_BANNED",
                banned_until=banned_until,
                ban_reason=ban_reason
            )
            logger.warning(f"User {user_id} auto-banned for 15 minutes due to request storm ({burst_count} req/10s).")

            try:
                loop = asyncio.get_running_loop()
                loop.create_task(
                    TelegramLogNotifier.notify_admin_channel(
                        trace_id="SHIELD",
                        section="RATE_LIMITER / AUTO_SHIELD",
                        exc=Exception(ban_reason),
                        user_info=f"{user_id} (@{username or 'N/A'})",
                        extra_info=f"محرومیت تا: {banned_until.strftime('%H:%M:%S UTC')}"
                    )
                )
            except RuntimeError:
                pass

            raise RateLimitExceeded(
                message="سیستم ضد اسپم فعال شد. حساب کاربری شما به مدت ۱۵ دقیقه مسدود گردید.",
                retry_after=900
            )

        # 3. Standard API Rate Limit (Requests per minute)
        limit_per_min = int(DynamicConfig.get("api_rate_limit_per_min", 60))
        cls._enforce_window(
            cls._general_requests,
            user_id,
            limit_per_min,
            60.0,
            f"سقف مجاز درخواست در دقیقه ({limit_per_min}) به اتمام رسید. لطفاً کمی صبر فرمایید.",
            now,
        )

        # 4. Heavy Operation Rate Limit (Chart generation, upload, payment upload)
        if is_heavy:
            heavy_limit = int(DynamicConfig.get("heavy_rate_limit_per_min", 6))
            cls._enforce_window(
                cls._heavy_requests,
                user_id,
                heavy_limit,
                60.0,
                f"سقف مجاز عملیات سنگین (تولید یا آپلود چارت: {heavy_limit} بار در دقیقه) تکمیل شد.",
                now,
            )

    @classmethod
    def check_action_limit(
        cls,
        action: str,
        subject_id: int,
        limit: int,
        window_seconds: float = 60.0,
        message: Optional[str] = None,
    ) -> None:
        """Enforces dedicated per-endpoint rate limits (trade creation, auth exchange, WS connect/frames)."""
        now = time.time()
        cls._enforce_window(
            cls._action_requests,
            (action, int(subject_id)),
            max(1, int(limit)),
            window_seconds,
            message or f"سقف مجاز درخواست برای عملیات {action} تکمیل شد. لطفاً کمی صبر کنید.",
            now,
        )
