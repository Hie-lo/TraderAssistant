from typing import Any, Dict, List
import httpx
import google.generativeai as genai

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


OPENAI_COMPATIBLE_ENDPOINTS = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}
DEFAULT_MODELS = {
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
    "openrouter": "google/gemini-2.0-flash-001",
}


class AIService:
    """Analyzes chart OHLCV + user-drawn shapes via Gemini/OpenAI/OpenRouter with fail-safe fallback."""

    @staticmethod
    def _resolve_provider_and_model() -> tuple[str, str]:
        provider = (settings.LLM_PROVIDER or "").strip().strip("\"'").lower().replace("-", "")
        if provider == "open_router":
            provider = "openrouter"
        key = settings.LLM_API_KEY.strip().strip("\"'")
        if not provider:
            if key.startswith("AIza"):
                provider = "gemini"
            elif key.startswith("sk-or-"):
                provider = "openrouter"
            else:
                provider = "openai"
        if provider not in DEFAULT_MODELS:
            raise AppException(
                f"Server Configuration Error: Unsupported LLM_PROVIDER '{provider}'. Supported: gemini, openai, openrouter.",
                status_code=500,
            )
        model = (settings.LLM_MODEL or "").strip().strip("\"'")
        if provider == "gemini" and model.startswith("models/"):
            model = model[len("models/"):]
        if not model:
            model = DEFAULT_MODELS[provider]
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
            if provider == "gemini":
                genai.configure(api_key=api_key, transport="rest")
                gemini_model = genai.GenerativeModel(
                    model_name=model,
                    system_instruction=SYSTEM_PROMPT,
                )
                response = await gemini_model.generate_content_async(
                    user_prompt,
                    generation_config={"temperature": 0.3, "max_output_tokens": 700},
                    request_options={"timeout": 20.0},
                )
                text = (getattr(response, "text", None) or "").strip()
            else:
                endpoint_url = OPENAI_COMPATIBLE_ENDPOINTS[provider]
                headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                if provider == "openrouter":
                    headers["HTTP-Referer"] = settings.MINI_APP_URL or "https://localhost"
                    headers["X-Title"] = "TradeAssistant"

                async with httpx.AsyncClient(timeout=20.0) as client:
                    res = await client.post(
                        endpoint_url,
                        headers=headers,
                        json={
                            "model": model,
                            "temperature": 0.3,
                            "max_tokens": 1400,
                            "messages": [
                                {"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    res.raise_for_status()
                    data = res.json()
                    if isinstance(data, dict) and data.get("error"):
                        err_obj = data["error"]
                        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
                        raise ValueError(f"Provider returned error payload: {err_msg}")
                    choices = (data.get("choices") if isinstance(data, dict) else None) or []
                    first_choice = choices[0] if choices and isinstance(choices[0], dict) else {}
                    msg = first_choice.get("message") if isinstance(first_choice.get("message"), dict) else {}
                    raw_content = msg.get("content")
                    if isinstance(raw_content, list):
                        raw_content = "\n".join(
                            str(part.get("text") or "") for part in raw_content if isinstance(part, dict)
                        )
                    if not raw_content:
                        raw_content = msg.get("reasoning_content") or msg.get("reasoning")
                    text = str(raw_content or "").strip()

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
            err_lower = str(e).lower()
            exc_name = type(e).__name__.lower()
            logger.error(f"LLM API Call Failed ({provider}/{model}): {str(e)}", exc_info=True)
            if (
                "notfound" in exc_name
                or "404" in err_lower
                or "model not found" in err_lower
                or ("model" in err_lower and "not found" in err_lower)
            ):
                raise AppException(
                    "Server Configuration Error: The specified LLM Model does not exist. Please contact the administrator to update the .env file.",
                    status_code=500,
                )
            raise AppException(
                "سرویس هوش مصنوعی موقتاً در دسترس نیست یا با وقفه زمانی مواجه شد. لطفاً لحظاتی دیگر تلاش کنید.",
                status_code=503,
            )
