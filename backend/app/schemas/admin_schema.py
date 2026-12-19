from typing import Optional, Any, List, Dict, Literal
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from app.schemas.common import CamelModel


class UpdateUserStatusSchema(CamelModel):
    """Schema for updating a user's status by admin."""
    status: str  # 'ACTIVE', 'RESTRICTED', 'TEMP_BANNED', 'BANNED'
    ban_reason: Optional[str] = None
    duration_minutes: Optional[int] = None  # For TEMP_BANNED


class UpdateConfigSchema(CamelModel):
    """Schema for updating a dynamic configuration parameter."""
    key: str
    value: Any
    description: Optional[str] = None


class AdminUserItemSchema(CamelModel):
    """Admin representation of a user."""
    id: int
    username: Optional[str]
    first_name: str
    role: str
    status: str
    banned_until: Optional[str]
    ban_reason: Optional[str]
    default_balance: str
    trades_count: int
    daily_free_ai_tokens: int = 3
    daily_free_backtests: int = 3
    premium_ai_tokens: int = 0
    premium_backtest_tokens: int = 0
    subscription_end_date: Optional[str] = None
    created_at: str
    last_active_at: str


class ChannelTemplateSchema(CamelModel):
    """Schema for reading/updating the Jinja2 channel post template and target channel."""
    template: str
    channel_id: Optional[str] = None


class ManualVipEditSchema(CamelModel):
    """Schema for admin manual VIP day/date/role edits."""
    action: str  # 'add_days', 'sub_days', 'set_date', 'revoke', 'set_role'
    days: Optional[int] = None
    exact_date: Optional[str] = None
    role: Optional[str] = None


class VipSettingsUpdateSchema(CamelModel):
    """Schema for admin updates to bank card details and VIP plan prices."""
    admin_card_number: str
    admin_card_name: str
    vip_prices: Any


class AiEconomySettingsSchema(CamelModel):
    """Schema for admin updates to dynamic AI & backtest economy settings."""
    ai_daily_free_limit: int = Field(..., ge=0, le=500)
    vip_bundle_tokens: int = Field(..., ge=0, le=5000)
    backtest_token_unit_price: Optional[int] = Field(default=None, ge=100, le=100_000_000)
    vip_backtest_tokens_bonus: Optional[int] = Field(default=None, ge=0, le=5000)


class AdminAddTokensSchema(CamelModel):
    """Schema for manually crediting premium tokens and/or updating daily_free_backtests."""
    amount: Optional[int] = Field(default=None, gt=0, le=100000)
    daily_free_backtests: Optional[int] = Field(default=None, ge=0, le=10000)
    premium_backtest_tokens: Optional[int] = Field(default=None, gt=0, le=100000)


class BroadcastMessageSchema(CamelModel):
    """Schema for in-app banner or Telegram bot-wide broadcast messages."""
    message: str = Field(..., max_length=4000)


class TokenPlanItemSchema(CamelModel):
    """Editable AI token package pricing item."""
    id: str = Field(..., min_length=1, max_length=32)
    tokens: int = Field(..., gt=0, le=100000)
    price: int = Field(..., gt=0, le=1_000_000_000)
    label: str = Field(..., min_length=1, max_length=128)
    is_active: bool = True


class TokenPlansUpdateSchema(CamelModel):
    """Batch update payload for AI token plans."""
    plans: List[TokenPlanItemSchema] = Field(..., min_length=1, max_length=20)


class AdminFeatureAlertPatchSchema(BaseModel):
    """Partial update fields for a single dynamic alert feature."""

    model_config = ConfigDict(extra="forbid")

    enabled: Optional[StrictBool] = None
    vip_only: Optional[StrictBool] = None
    lead_minutes: Optional[int] = Field(default=None, ge=1, le=60)
    custom_message: Optional[str] = Field(default=None, max_length=1500)
    custom_help: Optional[str] = None

    @field_validator("custom_help")
    @classmethod
    def validate_custom_help_utf16(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            return None
        utf16_units = len(clean.encode("utf-16-le")) // 2
        if utf16_units >= 170:
            raise ValueError("متن راهنمای تلگرام باید کمتر از ۱۷۰ کاراکتر (UTF-16) باشد.")
        return clean


class AdminAlertsConfigPatchSchema(BaseModel):
    """Strict patch schema for global alerts configuration."""

    model_config = ConfigDict(extra="forbid")

    master_enabled: Optional[StrictBool] = None
    features: Optional[Dict[Literal["london_open", "ny_open", "daily_close", "weekly_close"], AdminFeatureAlertPatchSchema]] = None


class AdminAlertTestSchema(BaseModel):
    """Payload for triggering a live admin test alert via the real dispatcher."""

    model_config = ConfigDict(extra="forbid")

    feature_key: Literal["london_open", "ny_open", "daily_close", "weekly_close", "candle_close_combined"]
