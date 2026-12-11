from typing import Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.system import SystemSetting, TokenPlan
from app.core.logger import logger

DEFAULT_PAIRS = [
    {
        "symbol": "BTCUSDT",
        "label": "BTC / USDT",
        "base": "BTC",
        "icon": "₿",
        "color": "text-yellow-500 bg-yellow-500/10",
        "defaultPrice": "64250.00",
        "step": 5
    },
    {
        "symbol": "ETHUSDT",
        "label": "ETH / USDT",
        "base": "ETH",
        "icon": "Ξ",
        "color": "text-indigo-400 bg-indigo-500/10",
        "defaultPrice": "3420.00",
        "step": 1
    },
    {
        "symbol": "SOLUSDT",
        "label": "SOL / USDT",
        "base": "SOL",
        "icon": "◎",
        "color": "text-purple-400 bg-purple-500/10",
        "defaultPrice": "148.50",
        "step": 0.1
    },
    {
        "symbol": "BNBUSDT",
        "label": "BNB / USDT",
        "base": "BNB",
        "icon": "❖",
        "color": "text-amber-400 bg-amber-500/10",
        "defaultPrice": "585.00",
        "step": 0.1
    },
    {
        "symbol": "TONUSDT",
        "label": "TON / USDT",
        "base": "TON",
        "icon": "💎",
        "color": "text-sky-400 bg-sky-500/10",
        "defaultPrice": "5.45",
        "step": 0.001
    },
    {
        "symbol": "XRPUSDT",
        "label": "XRP / USDT",
        "base": "XRP",
        "icon": "✕",
        "color": "text-gray-300 bg-gray-500/10",
        "defaultPrice": "0.58",
        "step": 0.0001
    }
]

DEFAULT_STRATEGIES = [
    "Price Action",
    "Smart Money / ICT",
    "Breakout",
    "RSI Divergence",
    "Support & Resistance",
    "Scalp / Momentum",
    "Fibonacci Retracement",
    "EMA Crossover",
    "Order Block / FVG",
    "Liquidity Sweep"
]

DEFAULT_SETTINGS: Dict[str, Any] = {
    "maintenance_mode": False,
    "max_leverage": 2000,
    "default_weekly_drawdown_pct": 5.0,
    "max_active_alerts_free": 5,
    "free_max_trades": 15,
    "free_max_alerts": 3,
    "max_chart_upload_mb": 10.0,
    "api_rate_limit_per_min": 60,
    "heavy_rate_limit_per_min": 6,
    "auto_ban_threshold_per_10s": 50,
    "telegram_init_data_ttl_sec": 3600,
    "supported_pairs": DEFAULT_PAIRS,
    "default_strategies": DEFAULT_STRATEGIES,
    "admin_card_number": "6037-9911-0000-0000",
    "admin_card_name": "مدیر سیستم",
    "vip_prices": {
        "1": 290000,
        "3": 750000,
        "6": 1350000
    },
    "ai_daily_free_limit": 3,
    "vip_bundle_tokens": 30,
    "vip_backtest_tokens_bonus": 30,
    "backtest_token_unit_price": 5000,
    "vip_bundled_ai_tokens": {
        "1": 30,
        "3": 30,
        "6": 30
    },
    "app_broadcast": None,
    "ai_token_packs": {
        "50": {"id": "50", "tokens": 50, "price": 120000, "label": "بسته ۵۰ توکن AI"},
        "100": {"id": "100", "tokens": 100, "price": 210000, "label": "بسته ۱۰۰ توکن AI"},
        "250": {"id": "250", "tokens": 250, "price": 450000, "label": "بسته ۲۵۰ توکن AI"}
    },
    "channel_id": "",
    "channel_post_template": (
        "📊 <b>گزارش معامله {{ pair }}</b>\n\n"
        "• جهت: <b>{{ direction }}</b> ({{ leverage }}x)\n"
        "• نقطه ورود: <code>{{ entry_price }}</code>\n"
        "• حد ضرر (SL): <code>{{ sl }}</code>\n"
        "• حد سود (TP): <code>{{ tp }}</code>\n"
        "• ریسک به ریوارد: <code>{{ rr }}</code>\n"
        "• استراتژی: #{{ strategy | replace(' ', '_') }}\n"
        "• وضعیت: <b>{{ status }}</b>\n"
        "{% if notes %}\n📝 <i>{{ notes }}</i>{% endif %}"
    )
}


async def seed_initial_settings(session: AsyncSession) -> None:
    """Seeds the database with initial dynamic settings if they do not already exist."""
    created_count = 0
    for key, value in DEFAULT_SETTINGS.items():
        res = await session.execute(select(SystemSetting).where(SystemSetting.key == key))
        if not res.scalar_one_or_none():
            setting = SystemSetting(
                key=key,
                value_json=value,
                description=f"Default system setting for {key}"
            )
            session.add(setting)
            created_count += 1

    if created_count > 0:
        await session.commit()
        logger.info(f"Seeded {created_count} default system settings into database.")
    else:
        logger.debug("System settings already seeded.")

    existing_plans = (await session.execute(select(TokenPlan))).scalars().all()
    if not existing_plans:
        default_packs = DEFAULT_SETTINGS["ai_token_packs"]
        for pid, pack in default_packs.items():
            session.add(
                TokenPlan(
                    id=str(pid),
                    tokens=int(pack["tokens"]),
                    price=int(pack["price"]),
                    label=str(pack["label"]),
                    is_active=True,
                )
            )
        await session.commit()
        logger.info(f"Seeded {len(default_packs)} default TokenPlan rows.")
