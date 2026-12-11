from typing import List, Optional, Any, Dict
from app.schemas.common import CamelModel
from app.schemas.trade_schema import TradeResponseSchema


class UserProfileSchema(CamelModel):
    """User summary included in initial bootstrap."""
    id: int
    first_name: str
    default_balance: str
    discipline_badge: str
    status: str
    role: str = "USER"
    subscription_end_date: Optional[str] = None
    photo_url: Optional[str] = None
    ai_free_uses_today: int = 0
    ai_daily_free_limit: int = 3
    ai_tokens: int = 0
    daily_free_ai_tokens: int = 3
    daily_free_backtests: int = 3
    premium_ai_tokens: int = 0
    premium_backtest_tokens: int = 0
    last_free_token_reset: Optional[str] = None
    is_vip: bool = False
    has_accepted_tos: bool = False
    tos_accepted_at: Optional[str] = None


UserSchema = UserProfileSchema


class ConfigPairSchema(CamelModel):
    """Pair definition for UI selection."""
    symbol: str
    label: str
    base: str
    icon: str
    color: str
    default_price: str
    step: float


class DynamicAppConfigSchema(CamelModel):
    """Dynamic configuration values passed to frontend."""
    max_leverage: int
    pairs: List[ConfigPairSchema]
    default_strategies: List[str]


class BootstrapResponseSchema(CamelModel):
    """Unified payload returned by GET /api/v1/bootstrap."""
    user: UserProfileSchema
    config: DynamicAppConfigSchema
    custom_strategies: List[str]
    trades: List[TradeResponseSchema]
    vip_config: Optional[Dict[str, Any]] = None
    app_broadcast: Optional[Dict[str, Any]] = None
