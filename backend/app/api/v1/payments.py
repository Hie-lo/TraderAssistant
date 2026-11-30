from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, UploadFile, File, Form
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user, check_heavy_limit, resolve_authoritative_role
from app.core.exceptions import AuthorizationError
from app.core.security import AuthenticatedUser
from app.models.payment import PAYMENT_TYPE_VIP, PAYMENT_TYPE_AI_TOKENS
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
    status: str
    createdAt: str


class VipPlansResponseSchema(CamelModel):
    admin_card_number: str
    admin_card_name: str
    vip_prices: Dict[str, Any]
    vip_bundled_ai_tokens: Dict[str, Any]
    ai_token_packs: Dict[str, Any]
    role: str
    ai_tokens: int = 0
    subscription_end_date: Optional[str] = None
    payments: List[UserPaymentSummarySchema]


@router.get("/vip/plans", response_model=VipPlansResponseSchema)
async def get_vip_plans_and_status(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Returns VIP plans, bundled & standalone AI token packs, active subscription, and sanitized receipt history."""
    user_repo = UserRepository(db)
    pay_repo = PaymentRepository(db)
    db_user = await user_repo.get_by_id(current_user.id)
    effective_role = await resolve_authoritative_role(current_user, db)
    payments = await pay_repo.list_by_user(current_user.id, limit=15)
    pub_cfg = SubscriptionService.get_vip_public_config()

    return VipPlansResponseSchema(
        admin_card_number=pub_cfg["adminCardNumber"],
        admin_card_name=pub_cfg["adminCardName"],
        vip_prices=pub_cfg["vipPrices"],
        vip_bundled_ai_tokens=pub_cfg["vipBundledAiTokens"],
        ai_token_packs=pub_cfg["aiTokenPacks"],
        role=effective_role,
        ai_tokens=int(db_user.ai_tokens or 0) if db_user else 0,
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
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(check_heavy_limit),
    db: AsyncSession = Depends(get_db)
):
    """Submits a VIP subscription OR standalone AI Token Pack receipt image for admin review."""
    norm_type = (payment_type or PAYMENT_TYPE_VIP).strip().upper()
    if norm_type == PAYMENT_TYPE_AI_TOKENS:
        effective_role = await resolve_authoritative_role(current_user, db)
        if effective_role not in ("VIP", "ADMIN"):
            raise AuthorizationError("خرید بسته‌های توکن هوش مصنوعی فقط برای کاربران VIP فعال است.")

    file_bytes = await file.read()
    payment = await SubscriptionService.submit_payment(
        session=db,
        user_id=current_user.id,
        plan_duration=plan_duration,
        file_bytes=file_bytes,
        payment_type=norm_type,
        token_pack_id=token_pack_id,
    )
    msg = (
        f"فیش خرید بسته {payment.token_amount} توکن AI ثبت شد و پس از تأیید ادمین فعال می‌شود."
        if norm_type == PAYMENT_TYPE_AI_TOKENS
        else "فیش واریزی شما با موفقیت ثبت شد و در انتظار تأیید ادمین است."
    )
    return {
        "success": True,
        "message": msg,
        "payment": UserPaymentSummarySchema(
            id=payment.id,
            paymentType=payment.payment_type,
            planDuration=payment.plan_duration,
            tokenAmount=int(payment.token_amount or 0),
            status=payment.status,
            createdAt=payment.created_at.strftime("%Y-%m-%d %H:%M") if payment.created_at else "",
        ),
    }
