from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, UploadFile, File, Form
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user, check_heavy_limit, resolve_authoritative_role
from app.core.security import AuthenticatedUser
from app.repositories.payment_repo import PaymentRepository
from app.repositories.user_repo import UserRepository
from app.schemas.common import CamelModel
from app.services.subscription_service import SubscriptionService

router = APIRouter(tags=["Payments & VIP"])


class UserPaymentSummarySchema(BaseModel):
    id: int
    planDuration: int
    status: str
    createdAt: str


class VipPlansResponseSchema(CamelModel):
    admin_card_number: str
    admin_card_name: str
    vip_prices: Dict[str, Any]
    role: str
    subscription_end_date: Optional[str] = None
    payments: List[UserPaymentSummarySchema]


@router.get("/vip/plans", response_model=VipPlansResponseSchema)
async def get_vip_plans_and_status(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Returns VIP plans, admin bank card info, user's active subscription, and sanitized receipt history."""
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
        role=effective_role,
        subscription_end_date=(
            db_user.subscription_end_date.isoformat()
            if db_user and db_user.subscription_end_date
            else None
        ),
        payments=[
            UserPaymentSummarySchema(
                id=p.id,
                planDuration=p.plan_duration,
                status=p.status,
                createdAt=p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else "",
            )
            for p in payments
        ],
    )


@router.post("/payments", status_code=201)
async def submit_vip_payment(
    plan_duration: int = Form(...),
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(check_heavy_limit),
    db: AsyncSession = Depends(get_db)
):
    """Submits a VIP payment receipt image (1, 3, or 6 months) for admin review."""
    file_bytes = await file.read()
    payment = await SubscriptionService.submit_payment(
        session=db,
        user_id=current_user.id,
        plan_duration=plan_duration,
        file_bytes=file_bytes,
    )
    return {
        "success": True,
        "message": "فیش واریزی شما با موفقیت ثبت شد و در انتظار تأیید ادمین است.",
        "payment": UserPaymentSummarySchema(
            id=payment.id,
            planDuration=payment.plan_duration,
            status=payment.status,
            createdAt=payment.created_at.strftime("%Y-%m-%d %H:%M") if payment.created_at else "",
        ),
    }
