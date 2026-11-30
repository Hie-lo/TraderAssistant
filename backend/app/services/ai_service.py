from typing import Any, Dict, List
import httpx

from app.core.config import settings
from app.core.exceptions import AppException, BusinessValidationError
from app.core.logger import logger

SYSTEM_PROMPT = (
    "You are an expert crypto technical analyst. Review the provided OHLCV price action, "
    "active indicators, and user-drawn lines/levels. Provide a concise, actionable critique "
    "in Markdown (clear headings and bullet points in Persian with standard English trading terms) covering:\n"
    "1. ساختار و روند بازار (Trend & Market Structure)\n"
    "2. ارزیابی خطوط و سطوح رسم‌شده (Critique of Drawn Trendlines / S&R)\n"
    "3. سناریوهای کلیدی و مدیریت ریسک (Invalidation & Risk Notes)\n"
    "Keep the analysis under 280 words and avoid guaranteeing profits."
)


class AIService:
    """Analyzes chart OHLCV + user-drawn shapes via OpenAI/Gemini with strict timeout and offline fallback."""

    @staticmethod
    def _resolve_provider_and_model() -> tuple[str, str]:
        provider = (settings.LLM_PROVIDER or "").strip().lower()
        key = settings.LLM_API_KEY.strip()
        if not provider:
            provider = "gemini" if key.startswith("AIza") else "openai"
        model = (settings.LLM_MODEL or "").strip()
        if not model:
            model = "gemini-2.0-flash" if provider == "gemini" else "gpt-4o-mini"
        return provider, model

    @staticmethod
    def _summarize_market_context(
        symbol: str,
        timeframe: str,
        candles: List[Dict[str, Any]],
        shapes: List[Dict[str, Any]],
        indicators: List[Dict[str, Any]],
    ) -> str:
        recent = candles[-50:]
        highs = [float(c["high"]) for c in recent]
        lows = [float(c["low"]) for c in recent]
        first_close = float(recent[0]["close"])
        last_close = float(recent[-1]["close"])
        change_pct = ((last_close - first_close) / first_close * 100.0) if first_close else 0.0

        candle_tail = [
            f"O:{c['open']} H:{c['high']} L:{c['low']} C:{c['close']} V:{c.get('volume', 0)}"
            for c in recent[-20:]
        ]
        shape_lines = []
        for idx, sh in enumerate(shapes[:30], start=1):
            pts = [f"{p.get('value')}" for p in sh.get("points", []) if p.get("value") is not None]
            shape_lines.append(f"{idx}. {sh.get('name', 'shape')} levels=[{', '.join(pts)}]")

        ind_names = [str(i.get("name", "")) for i in indicators if i.get("name")]

        return (
            f"Symbol: {symbol} | Timeframe: {timeframe} | Candles analyzed: {len(recent)}\n"
            f"Window High: {max(highs):.6g} | Window Low: {min(lows):.6g} | Last Close: {last_close:.6g} ({change_pct:+.2f}%)\n"
            f"Active Indicators: {', '.join(ind_names) if ind_names else 'None'}\n"
            f"User Drawn Shapes ({len(shapes)}):\n" + "\n".join(shape_lines) + "\n"
            f"Last 20 Candles (oldest->newest):\n" + "\n".join(candle_tail)
        )

    @classmethod
    def _build_offline_fallback(
        cls,
        symbol: str,
        timeframe: str,
        candles: List[Dict[str, Any]],
        shapes: List[Dict[str, Any]],
        indicators: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        # shortcut: deterministic heuristic critique when LLM_API_KEY is unset; upgrade when live key is configured
        recent = candles[-50:]
        first_close = float(recent[0]["close"])
        last_close = float(recent[-1]["close"])
        win_high = max(float(c["high"]) for c in recent)
        win_low = min(float(c["low"]) for c in recent)
        pct = ((last_close - first_close) / first_close * 100.0) if first_close else 0.0
        trend_label = "صعودی (Bullish)" if pct > 0.6 else "نزولی (Bearish)" if pct < -0.6 else "خنثی / رنج (Range)"

        drawn_prices = [
            float(p["value"])
            for sh in shapes
            for p in sh.get("points", [])
            if p.get("value") is not None
        ]
        near_levels = sorted(set(round(v, 4) for v in drawn_prices))[:6]
        ind_str = ", ".join(str(i.get("name")) for i in indicators if i.get("name")) or "بدون اندیکاتور"

        above_cnt = sum(1 for v in drawn_prices if v > last_close)
        below_cnt = sum(1 for v in drawn_prices if v <= last_close)
        levels_note = (
            f"سطوح رسم‌شده شما شامل **{above_cnt} نقطه بالای قیمت فعلی** (مقاومت/تارگت احتمالی) "
            f"و **{below_cnt} نقطه زیر قیمت** (حمایت/حد ضرر احتمالی) است."
        )
        analysis = (
            f"### ساختار بازار ({symbol} — {timeframe})\n"
            f"- **روند اخیر ({len(recent)} کندل):** {trend_label} با تغییر **{pct:+.2f}%** نسبت به ابتدای بازه.\n"
            f"- **کف و سقف بازه:** کف `{win_low:.6g}` | سقف `{win_high:.6g}` | قیمت فعلی `{last_close:.6g}`\n\n"
            f"### بررسی خطوط و ترسیم‌های شما\n"
            f"- تعداد اشکال بررسی‌شده: **{len(shapes)}** | اندیکاتورها: **{ind_str}**\n"
            f"- {levels_note}\n"
            f"- مقادیر کلیدی ثبت‌شده: `{', '.join(str(x) for x in near_levels)}`\n\n"
            f"### مدیریت ریسک (حالت تحلیل آفلاین)\n"
            f"- منتظر تثبیت کندل (Close) بالای مقاومت یا شکست معتبر خط روند بمانید و حد ضرر را پشت آخرین سویینگ قرار دهید.\n"
            f"- *نکته: کلید `LLM_API_KEY` روی سرور تنظیم نشده است؛ این خلاصه به‌صورت تحلیلی محلی و بدون اتصال به مدل زبانی تولید شده است.*"
        )
        return {
            "analysis": analysis,
            "provider": "heuristic-fallback",
            "model": "technical-rules-v1",
            "is_fallback": True,
        }

    @classmethod
    async def analyze_chart(
        cls,
        symbol: str,
        timeframe: str,
        candles: List[Dict[str, Any]],
        shapes: List[Dict[str, Any]],
        indicators: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not shapes:
            raise BusinessValidationError("لطفاً حداقل یک خط روند یا سطح حمایت/مقاومت روی چارت رسم کنید.")
        if not candles:
            raise BusinessValidationError("داده‌های کندل برای تحلیل در دسترس نیست.")

        api_key = settings.LLM_API_KEY.strip()
        if not api_key:
            return cls._build_offline_fallback(symbol, timeframe, candles, shapes, indicators)

        provider, model = cls._resolve_provider_and_model()
        user_prompt = cls._summarize_market_context(symbol, timeframe, candles, shapes, indicators)

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                if provider == "gemini":
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                    res = await client.post(
                        url,
                        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                        json={
                            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 700},
                        },
                    )
                    res.raise_for_status()
                    data = res.json()
                    text = (
                        data.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                        .strip()
                    )
                else:
                    res = await client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                        json={
                            "model": model,
                            "temperature": 0.3,
                            "max_tokens": 700,
                            "messages": [
                                {"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    res.raise_for_status()
                    data = res.json()
                    text = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()

            if not text:
                raise ValueError("Empty response from LLM provider")

            return {
                "analysis": text,
                "provider": provider,
                "model": model,
                "is_fallback": False,
            }
        except httpx.HTTPStatusError as e:
            status_code = e.response.status_code
            err_body = (e.response.text or str(e)).lower()
            logger.error(
                f"LLM API Call Failed (HTTP {status_code}, {provider}/{model}): {str(e)}",
                exc_info=True,
            )
            if status_code == 404 or "model not found" in err_body or ("model" in err_body and "not found" in err_body):
                raise AppException(
                    "Server Configuration Error: The specified LLM Model does not exist. Please contact the administrator to update the .env file.",
                    status_code=500,
                )
            raise AppException(
                "سرویس هوش مصنوعی موقتاً در دسترس نیست یا با خطای ارائه‌دهنده مواجه شد.",
                status_code=503,
            )
        except Exception as e:
            logger.error(f"LLM API Call Failed ({provider}/{model}): {str(e)}", exc_info=True)
            if "model not found" in str(e).lower():
                raise AppException(
                    "Server Configuration Error: The specified LLM Model does not exist. Please contact the administrator to update the .env file.",
                    status_code=500,
                )
            raise AppException(
                "سرویس هوش مصنوعی موقتاً در دسترس نیست یا با وقفه زمانی مواجه شد. لطفاً لحظاتی دیگر تلاش کنید.",
                status_code=503,
            )
