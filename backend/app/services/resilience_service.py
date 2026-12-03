from datetime import datetime, timezone
import asyncio
from typing import Any, Dict, List, Optional

from app.core.logger import logger
from app.services.market_service import MarketService
from app.services.pair_service import PairService, format_pair_price

STABLECOINS = {
    "USDT", "USDC", "DAI", "FDUSD", "TUSD", "USDD",
    "RLUSD", "RWUSD", "USD1", "U", "USDE", "PYUSD",
    "FRAX", "USDP", "EURT", "EURC",
}

MACRO_TIMEFRAMES: Dict[str, int] = {
    "1d": 1,
    "1w": 7,
    "1m": 30,
    "1y": 365,
}


class ResilienceService:
    """Computes macro-timeframe altcoin relative strength against BTC for background app.state snapshots."""

    SCAN_PAIR_LIMIT: int = 30
    PAIR_FETCH_POOL: int = 60
    MAX_CONCURRENT_FETCHES: int = 8
    DAILY_CANDLES_LIMIT: int = 370

    @staticmethod
    def extract_base_asset(symbol: str) -> str:
        norm = (symbol or "").strip().upper().replace(" / ", "").replace("/", "")
        if norm.endswith("USDT"):
            return norm[:-4]
        return norm

    @classmethod
    def is_excluded_stablecoin(cls, symbol_or_base: str) -> bool:
        """Excludes known stablecoins and any *USD pegged base asset before candle fetch/math."""
        base = cls.extract_base_asset(symbol_or_base)
        return not base or base in STABLECOINS or base.endswith("USD")

    @classmethod
    def empty_snapshot(cls) -> Dict[str, Any]:
        return {
            "updatedAt": None,
            "timeframes": {
                tf: {"timeframe": tf, "btc": None, "items": []}
                for tf in MACRO_TIMEFRAMES
            },
        }

    @staticmethod
    def _compute_period_metrics(ordered_daily: List[List[float]], lookback_days: int) -> Optional[Dict[str, Any]]:
        """Computes price, % change over lookback_days, and volume ratio from ascending daily OHLCV."""
        if len(ordered_daily) < 2:
            return None

        if lookback_days >= 365:
            # Allow coins listed >= 180 days on 1y while keeping exact 365d window when available
            if len(ordered_daily) >= 366:
                ref_idx = -366
            elif len(ordered_daily) >= 180:
                ref_idx = 0
            else:
                return None
        else:
            if len(ordered_daily) <= lookback_days:
                return None
            ref_idx = -(lookback_days + 1)

        last_close = float(ordered_daily[-1][4])
        ref_close = float(ordered_daily[ref_idx][4])
        if last_close <= 0 or ref_close <= 0:
            return None

        change_pct = ((last_close - ref_close) / ref_close) * 100.0

        volumes = [max(0.0, float(c[5])) for c in ordered_daily]
        if lookback_days == 1:
            if len(volumes) >= 8:
                recent_vol = max(volumes[-1], volumes[-2])
                baseline = volumes[-8:-2]
                avg_vol = sum(baseline) / len(baseline) if baseline else 0.0
                vol_ratio = (recent_vol / avg_vol) if avg_vol > 0 else 1.0
            else:
                vol_ratio = 1.0
        elif len(volumes) >= lookback_days * 2:
            recent_slice = volumes[-lookback_days:]
            prev_slice = volumes[-(lookback_days * 2) : -lookback_days]
            recent_avg = sum(recent_slice) / len(recent_slice)
            prev_avg = sum(prev_slice) / len(prev_slice)
            vol_ratio = (recent_avg / prev_avg) if prev_avg > 0 else 1.0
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
    async def _fetch_daily_candles(cls, symbol: str) -> Optional[List[List[float]]]:
        try:
            candles, _ = await MarketService._fetch_rest_klines_with_fallback(
                norm_symbol=symbol,
                tf_ccxt="1d",
                limit=cls.DAILY_CANDLES_LIMIT,
                end_time=None,
            )
            if not candles:
                return None
            return sorted(candles, key=lambda c: int(c[0]))
        except Exception as exc:
            logger.debug(f"Resilience daily klines fetch failed for {symbol}: {exc}")
            return None

    @classmethod
    async def build_global_resilience_snapshot(cls) -> Optional[Dict[str, Any]]:
        """
        Fetches filtered non-stablecoin altcoins once (daily candles up to 370d)
        and pre-computes RS rankings for all macro timeframes (1d, 1w, 1m, 1y).
        """
        active_pairs = await PairService.get_active_pairs(limit=cls.PAIR_FETCH_POOL)
        candidate_pairs: List[Dict[str, Any]] = []
        for p in active_pairs:
            sym = str(p.get("symbol") or "").strip().upper()
            if not sym or sym == "BTCUSDT":
                continue
            if cls.is_excluded_stablecoin(p.get("base") or sym):
                continue
            candidate_pairs.append(p)
            if len(candidate_pairs) >= cls.SCAN_PAIR_LIMIT:
                break

        dir_names = {item["symbol"]: item.get("name", "") for item in PairService.get_market_directory()}
        sem = asyncio.Semaphore(cls.MAX_CONCURRENT_FETCHES)

        async def _fetch_guarded(sym: str) -> tuple[str, Optional[List[List[float]]]]:
            async with sem:
                return sym, await cls._fetch_daily_candles(sym)

        symbols_to_fetch = ["BTCUSDT"] + [str(p["symbol"]).strip().upper() for p in candidate_pairs]
        results = await asyncio.gather(*(_fetch_guarded(s) for s in symbols_to_fetch))
        candles_by_symbol = {sym: rows for sym, rows in results if rows}

        btc_daily = candles_by_symbol.get("BTCUSDT")
        if not btc_daily:
            logger.warning("Global resilience snapshot skipped: BTCUSDT daily klines unavailable.")
            return None

        timeframes_payload: Dict[str, Any] = {}
        for tf_key, lookback_days in MACRO_TIMEFRAMES.items():
            btc_metrics = cls._compute_period_metrics(btc_daily, lookback_days)
            if not btc_metrics:
                timeframes_payload[tf_key] = {"timeframe": tf_key, "btc": None, "items": []}
                continue

            btc_change = btc_metrics["changePct"]
            items: List[Dict[str, Any]] = []
            for p in candidate_pairs:
                sym = str(p["symbol"]).strip().upper()
                daily_rows = candles_by_symbol.get(sym)
                if not daily_rows:
                    continue
                m = cls._compute_period_metrics(daily_rows, lookback_days)
                if not m:
                    continue
                base = cls.extract_base_asset(p.get("base") or sym)
                rs_score = round(m["changePct"] - btc_change, 2)
                items.append({
                    "symbol": sym,
                    "base": base,
                    "name": dir_names.get(sym) or base,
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
            timeframes_payload[tf_key] = {
                "timeframe": tf_key,
                "btc": {"symbol": "BTCUSDT", **btc_metrics},
                "items": items,
            }

        return {
            "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "timeframes": timeframes_payload,
        }
