from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, UploadFile, File, Form
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user, check_heavy_limit, resolve_authoritative_role
from app.core.exceptions import AuthorizationError
from app.core.security import AuthenticatedUser
from app.models.payment import PAYMENT_TYPE_VIP, PAYMENT_TYPE_AI_TOKENS, PAYMENT_TYPE_BACKTEST_TOKENS
from app.repositories.payment_repo import PaymentRepository
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel
from app.services.subscription_service import SubscriptionService

router = APIRouter(tags=["Payments & VIP"])


class UserPaymentSummarySchema(BaseModel):
    id: int
    paymentType: str = PAYMENT_TYPE_VIP
    planDuration: int
    tokenAmount: int = 0
    computedTotalPrice: Optional[int] = None
    status: str
    createdAt: str


class VipPlansResponseSchema(CamelModel):
    admin_card_number: str
    admin_card_name: str
    vip_prices: Dict[str, Any]
    vip_bundled_ai_tokens: Dict[str, Any]
    vip_backtest_tokens_bonus: int = 30
    backtest_token_unit_price: int = 5000
    ai_token_packs: Dict[str, Any]
    role: str
    ai_tokens: int = 0
    daily_free_backtests: int = 3
    premium_backtest_tokens: int = 0
    subscription_end_date: Optional[str] = None
    payments: List[UserPaymentSummarySchema]


@router.get("/vip/plans", response_model=VipPlansResponseSchema)
async def get_vip_plans_and_status(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Returns VIP plans, bundled & standalone token pricing, active subscription, and sanitized receipt history."""
    user_repo = UserRepository(db)
    pay_repo = PaymentRepository(db)
    db_user = await user_repo.get_by_id(current_user.id)
    effective_role = await resolve_authoritative_role(current_user, db)
    payments = await pay_repo.list_by_user(current_user.id, limit=15)
    pub_cfg = SubscriptionService.get_vip_public_config()
    unit_price = pub_cfg["backtestTokenUnitPrice"]

    return VipPlansResponseSchema(
        admin_card_number=pub_cfg["adminCardNumber"],
        admin_card_name=pub_cfg["adminCardName"],
        vip_prices=pub_cfg["vipPrices"],
        vip_bundled_ai_tokens=pub_cfg["vipBundledAiTokens"],
        vip_backtest_tokens_bonus=pub_cfg["vipBacktestTokensBonus"],
        backtest_token_unit_price=unit_price,
        ai_token_packs=pub_cfg["aiTokenPacks"],
        role=effective_role,
        ai_tokens=int(getattr(db_user, "premium_ai_tokens", 0) or 0) if db_user else 0,
        daily_free_backtests=int(getattr(db_user, "daily_free_backtests", 3) or 0) if db_user else 3,
        premium_backtest_tokens=int(getattr(db_user, "premium_backtest_tokens", 0) or 0) if db_user else 0,
        subscription_end_date=(
            db_user.subscription_end_date.isoformat()
            if db_user and db_user.subscription_end_date
            else None
        ),
        payments=[
            UserPaymentSummarySchema(
                id=p.id,
                paymentType=getattr(p, "payment_type", PAYMENT_TYPE_VIP) or PAYMENT_TYPE_VIP,
                planDuration=p.plan_duration,
                tokenAmount=int(getattr(p, "token_amount", 0) or 0),
                computedTotalPrice=(
                    int(getattr(p, "token_amount", 0) or 0) * unit_price
                    if (getattr(p, "payment_type", PAYMENT_TYPE_VIP) or PAYMENT_TYPE_VIP) == PAYMENT_TYPE_BACKTEST_TOKENS
                    else None
                ),
                status=p.status,
                createdAt=p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else "",
            )
            for p in payments
        ],
    )


@router.post("/payments", status_code=201)
async def submit_vip_payment(
    plan_duration: Optional[int] = Form(default=None),
    payment_type: str = Form(default=PAYMENT_TYPE_VIP),
    token_pack_id: Optional[str] = Form(default=None),
    quantity: Optional[int] = Form(default=None),
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(check_heavy_limit),
    db: AsyncSession = Depends(get_db)
):
    """Submits a VIP subscription, AI Token Pack, or Backtest Token receipt image for admin review."""
    norm_type = (payment_type or PAYMENT_TYPE_VIP).strip().upper()
    file_bytes = await file.read()
    payment = await SubscriptionService.submit_payment(
        session=db,
        user_id=current_user.id,
        plan_duration=plan_duration,
        file_bytes=file_bytes,
        payment_type=norm_type,
        token_pack_id=token_pack_id,
        quantity=quantity,
    )
    unit_price = SubscriptionService.get_backtest_token_unit_price()
    computed_total = int(payment.token_amount or 0) * unit_price if norm_type == PAYMENT_TYPE_BACKTEST_TOKENS else None
    if norm_type == PAYMENT_TYPE_AI_TOKENS:
        msg = f"فیش خرید بسته {payment.token_amount} توکن AI ثبت شد و پس از تأیید ادمین فعال می‌شود."
    elif norm_type == PAYMENT_TYPE_BACKTEST_TOKENS:
        msg = f"فیش خرید {payment.token_amount} توکن بک‌تست (مبلغ {computed_total:,} تومان) ثبت شد و پس از تأیید ادمین فعال می‌شود."
    else:
        msg = "فیش واریزی شما با موفقیت ثبت شد و در انتظار تأیید ادمین است."
    return {
        "success": True,
        "message": msg,
        "unitPrice": unit_price if norm_type == PAYMENT_TYPE_BACKTEST_TOKENS else None,
        "totalPrice": computed_total,
        "payment": UserPaymentSummarySchema(
            id=payment.id,
            paymentType=payment.payment_type,
            planDuration=payment.plan_duration,
            tokenAmount=int(payment.token_amount or 0),
            computedTotalPrice=computed_total,
            status=payment.status,
            createdAt=payment.created_at.strftime("%Y-%m-%d %H:%M") if payment.created_at else "",
        ),
    }
