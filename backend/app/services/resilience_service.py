from collections import OrderedDict
from datetime import datetime, timezone
import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple

from app.core.exceptions import AppException, BusinessValidationError
from app.core.logger import logger
from app.services.market_service import MarketService
from app.services.pair_service import PairService, format_pair_price

ALLOWED_RESILIENCE_TIMEFRAMES = ("15m", "1h", "4h", "1d")


class ResilienceService:
    """Computes altcoin relative strength against BTC with bounded 60s in-memory TTL caching."""

    CACHE_TTL_SEC: int = 60
    MAX_CACHE_ENTRIES: int = 16
    SCAN_PAIR_LIMIT: int = 25
    MAX_CONCURRENT_FETCHES: int = 8

    _cache: "OrderedDict[str, Tuple[float, Dict[str, Any]]]" = OrderedDict()
    _locks: Dict[str, asyncio.Lock] = {}

    @classmethod
    def _get_lock(cls, key: str) -> asyncio.Lock:
        lock = cls._locks.get(key)
        if lock is None:
            # Guard lock map size so unexpected keys cannot accumulate
            if len(cls._locks) >= cls.MAX_CACHE_ENTRIES:
                cls._locks.clear()
            lock = asyncio.Lock()
            cls._locks[key] = lock
        return lock

    @classmethod
    def clear_cache(cls) -> None:
        cls._cache.clear()

    @classmethod
    def _get_cached(cls, timeframe: str) -> Optional[Dict[str, Any]]:
        now = time.monotonic()
        # Purge any expired entries eagerly to avoid retaining stale snapshots
        expired = [k for k, (ts, _) in cls._cache.items() if now - ts >= cls.CACHE_TTL_SEC]
        for k in expired:
            cls._cache.pop(k, None)

        entry = cls._cache.get(timeframe)
        if not entry:
            return None
        cls._cache.move_to_end(timeframe)
        _, payload = entry
        return {**payload, "cached": True}

    @classmethod
    def _set_cached(cls, timeframe: str, payload: Dict[str, Any]) -> None:
        now = time.monotonic()
        cls._cache[timeframe] = (now, payload)
        cls._cache.move_to_end(timeframe)
        while len(cls._cache) > cls.MAX_CACHE_ENTRIES:
            cls._cache.popitem(last=False)

    @staticmethod
    def _compute_metrics_from_candles(candles: List[List[float]]) -> Optional[Dict[str, Any]]:
        """Extracts price, timeframe % change, and volume trend ratio from ascending OHLCV rows."""
        if not candles:
            return None
        ordered = sorted(candles, key=lambda c: int(c[0]))
        last_close = float(ordered[-1][4])
        last_open = float(ordered[-1][1])
        if last_close <= 0:
            return None

        # Compare latest close against prior closed bar (fallback to bar open when < 2 bars)
        ref_price = float(ordered[-2][4]) if len(ordered) >= 2 and float(ordered[-2][4]) > 0 else last_open
        if ref_price <= 0:
            return None
        change_pct = ((last_close - ref_price) / ref_price) * 100.0

        # Volume trend: compare latest completed bar (or active bar if larger) vs prior bars average
        volumes = [max(0.0, float(c[5])) for c in ordered]
        if len(volumes) >= 4:
            recent_vol = max(volumes[-1], volumes[-2])
            baseline_vols = volumes[:-2]
            avg_vol = sum(baseline_vols) / len(baseline_vols) if baseline_vols else 0.0
            vol_ratio = (recent_vol / avg_vol) if avg_vol > 0 else 1.0
        else:
            vol_ratio = 1.0

        if vol_ratio >= 1.15:
            vol_trend = "GROWING"
        elif vol_ratio <= 0.8:
            vol_trend = "COOLING"
        else:
            vol_trend = "NEUTRAL"

        return {
            "price": last_close,
            "priceStr": format_pair_price(last_close),
            "changePct": round(change_pct, 2),
            "volumeRatio": round(vol_ratio, 2),
            "volumeTrend": vol_trend,
            "volumeGrowing": vol_ratio >= 1.15,
        }

    @classmethod
    async def _fetch_pair_candles(cls, symbol: str, timeframe: str) -> Optional[List[List[float]]]:
        try:
            candles, _ = await MarketService._fetch_rest_klines_with_fallback(
                norm_symbol=symbol,
                tf_ccxt=timeframe,
                limit=10,
                end_time=None,
            )
            return candles
        except Exception as exc:
            logger.debug(f"Resilience klines fetch failed for {symbol} ({timeframe}): {exc}")
            return None

    @classmethod
    async def get_resilience_ranking(cls, timeframe: str = "1h", force_refresh: bool = False) -> Dict[str, Any]:
        tf = (timeframe or "1h").strip().lower()
        if tf not in ALLOWED_RESILIENCE_TIMEFRAMES:
            raise BusinessValidationError("تایم‌فریم انتخابی معتبر نیست (فقط 15m، 1h، 4h یا 1d).")

        if not force_refresh:
            cached = cls._get_cached(tf)
            if cached is not None:
                return cached

        async with cls._get_lock(tf):
            if not force_refresh:
                cached = cls._get_cached(tf)
                if cached is not None:
                    return cached

            active_pairs = await PairService.get_active_pairs(limit=cls.SCAN_PAIR_LIMIT + 5)
            candidate_pairs = [p for p in active_pairs if p.get("symbol") != "BTCUSDT"][: cls.SCAN_PAIR_LIMIT]
            dir_names = {item["symbol"]: item.get("name", "") for item in PairService.get_market_directory()}

            sem = asyncio.Semaphore(cls.MAX_CONCURRENT_FETCHES)

            async def _fetch_guarded(sym: str) -> tuple[str, Optional[Dict[str, Any]]]:
                async with sem:
                    raw = await cls._fetch_pair_candles(sym, tf)
                    return sym, cls._compute_metrics_from_candles(raw or [])

            symbols_to_fetch = ["BTCUSDT"] + [p["symbol"] for p in candidate_pairs]
            results = await asyncio.gather(*(_fetch_guarded(s) for s in symbols_to_fetch))
            metrics_by_symbol = {sym: m for sym, m in results if m is not None}

            btc_metrics = metrics_by_symbol.get("BTCUSDT")
            if not btc_metrics:
                raise AppException("دریافت داده‌های شاخص BTC از صرافی با خطا مواجه شد. لطفاً لحظاتی دیگر تلاش کنید.", status_code=503)

            btc_change = btc_metrics["changePct"]
            items: List[Dict[str, Any]] = []
            for p in candidate_pairs:
                sym = p["symbol"]
                m = metrics_by_symbol.get(sym)
                if not m:
                    continue
                rs_score = round(m["changePct"] - btc_change, 2)
                items.append({
                    "symbol": sym,
                    "base": p.get("base") or sym.replace("USDT", ""),
                    "name": dir_names.get(sym) or p.get("base") or sym,
                    "price": m["price"],
                    "priceStr": m["priceStr"],
                    "changePct": m["changePct"],
                    "btcChangePct": btc_change,
                    "resilienceScore": rs_score,
                    "volumeRatio": m["volumeRatio"],
                    "volumeTrend": m["volumeTrend"],
                    "volumeGrowing": m["volumeGrowing"],
                })

            items.sort(key=lambda row: row["resilienceScore"], reverse=True)

            payload: Dict[str, Any] = {
                "timeframe": tf,
                "cached": False,
                "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "btc": {
                    "symbol": "BTCUSDT",
                    **btc_metrics,
                },
                "items": items,
            }
            cls._set_cached(tf, payload)
            return payload
