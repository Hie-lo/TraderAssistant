from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dynamic_config import DynamicConfig
from app.core.exceptions import BusinessValidationError, NotFoundError
from app.core.logger import logger
from app.core.security import TokenRevocationStore
from app.models.payment import Payment, PAYMENT_TYPE_VIP, PAYMENT_TYPE_AI_TOKENS, PAYMENT_TYPE_BACKTEST_TOKENS
from app.models.system import TokenPlan
from app.models.user import User
from app.repositories.payment_repo import PaymentRepository
from app.repositories.system_repo import SystemRepository
from app.repositories.user_repo import UserRepository
from app.services.chart_service import ChartService


class SubscriptionService:
    """Handles VIP subscriptions, bundled/standalone AI tokens, receipt submissions, and approvals."""

    VALID_PLANS = (1, 3, 6)
    VIP_GIFT_PREMIUM_TOKENS = 30
    VIP_GIFT_BACKTEST_TOKENS = 30
    DEFAULT_BACKTEST_TOKEN_UNIT_PRICE = 5000
    DEFAULT_BUNDLED_TOKENS = {"1": 30, "3": 30, "6": 30}
    DEFAULT_TOKEN_PACKS = {
        "50": {"id": "50", "tokens": 50, "price": 120000, "label": "بسته ۵۰ توکن AI"},
        "100": {"id": "100", "tokens": 100, "price": 210000, "label": "بسته ۱۰۰ توکن AI"},
        "250": {"id": "250", "tokens": 250, "price": 450000, "label": "بسته ۲۵۰ توکن AI"},
    }

    @classmethod
    def get_backtest_token_unit_price(cls) -> int:
        return max(100, int(DynamicConfig.get("backtest_token_unit_price", cls.DEFAULT_BACKTEST_TOKEN_UNIT_PRICE) or cls.DEFAULT_BACKTEST_TOKEN_UNIT_PRICE))

    @classmethod
    def get_vip_backtest_tokens_bonus(cls) -> int:
        return max(0, int(DynamicConfig.get("vip_backtest_tokens_bonus", cls.VIP_GIFT_BACKTEST_TOKENS) or 0))

    @classmethod
    def get_vip_public_config(cls) -> Dict[str, Any]:
        prices = DynamicConfig.get("vip_prices", {"1": 290000, "3": 750000, "6": 1350000})
        base_bundle = cls.VIP_GIFT_PREMIUM_TOKENS
        bundled = {"1": base_bundle, "3": base_bundle, "6": base_bundle}
        packs = DynamicConfig.get("ai_token_packs", cls.DEFAULT_TOKEN_PACKS)
        return {
            "adminCardNumber": str(DynamicConfig.get("admin_card_number", "6037-9911-0000-0000")),
            "adminCardName": str(DynamicConfig.get("admin_card_name", "مدیر سیستم")),
            "vipPrices": prices,
            "vipBundleTokens": base_bundle,
            "vipBundledAiTokens": bundled,
            "vipBacktestTokensBonus": cls.get_vip_backtest_tokens_bonus(),
            "backtestTokenUnitPrice": cls.get_backtest_token_unit_price(),
            "aiTokenPacks": packs,
        }

    @classmethod
    def serialize_payment(cls, p: Payment, user: Optional[User] = None) -> Dict[str, Any]:
        pay_type = getattr(p, "payment_type", PAYMENT_TYPE_VIP) or PAYMENT_TYPE_VIP
        qty = int(getattr(p, "token_amount", 0) or 0)
        computed_total = qty * cls.get_backtest_token_unit_price() if pay_type == PAYMENT_TYPE_BACKTEST_TOKENS else None
        return {
            "id": p.id,
            "userId": p.user_id,
            "username": user.username if user else None,
            "firstName": user.first_name if user else f"User {p.user_id}",
            "paymentType": pay_type,
            "planDuration": p.plan_duration,
            "tokenAmount": qty,
            "computedTotalPrice": computed_total,
            "receiptImageUrl": p.receipt_image_url,
            "status": p.status,
            "createdAt": p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else "",
        }

    @classmethod
    async def submit_payment(
        cls,
        session: AsyncSession,
        user_id: int,
        plan_duration: Optional[int],
        file_bytes: bytes,
        payment_type: str = PAYMENT_TYPE_VIP,
        token_pack_id: Optional[str] = None,
        quantity: Optional[int] = None,
    ) -> Payment:
        if not file_bytes:
            raise BusinessValidationError("تصویر فیش واریزی ارسال نشده است.")

        norm_type = (payment_type or PAYMENT_TYPE_VIP).strip().upper()
        if norm_type == PAYMENT_TYPE_AI_TOKENS:
            pack_key = str(token_pack_id or "").strip()
            db_plan = (await session.execute(select(TokenPlan).where(TokenPlan.id == pack_key, TokenPlan.is_active.is_(True)))).scalar_one_or_none()
            if db_plan and int(db_plan.tokens) > 0:
                token_amount = int(db_plan.tokens)
            else:
                packs = DynamicConfig.get("ai_token_packs", cls.DEFAULT_TOKEN_PACKS)
                pack = packs.get(pack_key) if isinstance(packs, dict) else None
                if not pack or int(pack.get("tokens", 0)) <= 0:
                    raise BusinessValidationError("بسته توکن انتخابی معتبر نیست.")
                token_amount = int(pack["tokens"])
            stored_duration = 0
        elif norm_type == PAYMENT_TYPE_BACKTEST_TOKENS:
            try:
                qty = int(quantity or 0)
            except (TypeError, ValueError) as exc:
                raise BusinessValidationError("تعداد توکن بک‌تست نامعتبر است.") from exc
            if qty < 1 or qty > 10000:
                raise BusinessValidationError("تعداد توکن بک‌تست باید بین ۱ تا ۱۰,۰۰۰ عدد باشد.")
            # Strict backend calculation: price is never accepted from the client
            _ = qty * cls.get_backtest_token_unit_price()
            token_amount = qty
            stored_duration = 0
        elif norm_type == PAYMENT_TYPE_VIP:
            dur = int(plan_duration or 0)
            if dur not in cls.VALID_PLANS:
                raise BusinessValidationError("مدت اشتراک انتخابی معتبر نیست (فقط ۱، ۳ یا ۶ ماهه).")
            token_amount = cls.VIP_GIFT_PREMIUM_TOKENS
            stored_duration = dur
        else:
            raise BusinessValidationError("نوع پرداخت نامعتبر است.")

        receipt_url = await ChartService.process_receipt_upload(file_bytes)
        payment = Payment(
            user_id=user_id,
            payment_type=norm_type,
            plan_duration=stored_duration,
            token_amount=token_amount,
            receipt_image_url=receipt_url,
            status="PENDING",
        )
        saved = await PaymentRepository(session).create(payment)
        logger.info(
            f"User {user_id} submitted payment #{saved.id} (type={norm_type}, duration={stored_duration}m, tokens={token_amount})"
        )
        return saved

    @classmethod
    async def approve_payment(
        cls,
        session: AsyncSession,
        admin_id: int,
        payment_id: int,
    ) -> Dict[str, Any]:
        pay_repo = PaymentRepository(session)
        user_repo = UserRepository(session)
        sys_repo = SystemRepository(session)

        payment = await pay_repo.get_by_id(payment_id)
        if not payment:
            raise NotFoundError("تراکنش مورد نظر یافت نشد.")
        if payment.status != "PENDING":
            raise BusinessValidationError(f"این فیش قبلاً بررسی شده است (وضعیت: {payment.status}).")

        user = await user_repo.get_by_id_for_update(payment.user_id)
        if not user:
            raise NotFoundError("کاربر صاحب فیش یافت نشد.")

        pay_type = getattr(payment, "payment_type", PAYMENT_TYPE_VIP) or PAYMENT_TYPE_VIP
        credited_tokens = 0
        credited_backtests = 0
        now = datetime.now(timezone.utc)

        if pay_type == PAYMENT_TYPE_AI_TOKENS:
            credited_tokens = max(0, int(getattr(payment, "token_amount", 0) or 0))
            if credited_tokens <= 0:
                raise BusinessValidationError("مقدار توکن بسته نامعتبر است.")
            user.premium_ai_tokens = int(getattr(user, "premium_ai_tokens", 0) or 0) + credited_tokens
            user.ai_tokens = user.premium_ai_tokens
        elif pay_type == PAYMENT_TYPE_BACKTEST_TOKENS:
            credited_backtests = max(0, int(getattr(payment, "token_amount", 0) or 0))
            if credited_backtests <= 0:
                raise BusinessValidationError("تعداد توکن بک‌تست نامعتبر است.")
            user.premium_backtest_tokens = int(getattr(user, "premium_backtest_tokens", 0) or 0) + credited_backtests
        else:
            current_end = user.subscription_end_date
            if current_end and current_end.tzinfo is None:
                current_end = current_end.replace(tzinfo=timezone.utc)

            base_dt = current_end if (current_end and current_end > now) else now
            new_end = base_dt + timedelta(days=30 * payment.plan_duration)
            user.role = "ADMIN" if user.role == "ADMIN" else "VIP"
            user.subscription_end_date = new_end

            credited_tokens = cls.VIP_GIFT_PREMIUM_TOKENS
            user.premium_ai_tokens = int(getattr(user, "premium_ai_tokens", 0) or 0) + credited_tokens
            user.ai_tokens = user.premium_ai_tokens

            credited_backtests = cls.get_vip_backtest_tokens_bonus()
            if credited_backtests > 0:
                user.premium_backtest_tokens = int(getattr(user, "premium_backtest_tokens", 0) or 0) + credited_backtests

        payment.status = "APPROVED"
        await session.commit()
        await session.refresh(payment)
        await session.refresh(user)

        await sys_repo.add_audit_log(
            admin_id=admin_id,
            action="APPROVE_PAYMENT",
            target_id=str(payment.id),
            details={
                "user_id": user.id,
                "payment_type": pay_type,
                "plan_duration": payment.plan_duration,
                "credited_ai_tokens": credited_tokens,
                "credited_backtest_tokens": credited_backtests,
                "premium_ai_tokens": user.premium_ai_tokens,
                "premium_backtest_tokens": int(getattr(user, "premium_backtest_tokens", 0) or 0),
                "new_end_date": user.subscription_end_date.isoformat() if user.subscription_end_date else None,
            },
        )
        logger.info(
            f"Admin {admin_id} approved payment #{payment.id} ({pay_type}) for user {user.id}: "
            f"+{credited_tokens} AI, +{credited_backtests} Backtest"
        )
        return {
            "payment": cls.serialize_payment(payment, user),
            "paymentType": pay_type,
            "creditedAiTokens": credited_tokens,
            "creditedBacktestTokens": credited_backtests,
            "aiTokens": int(user.premium_ai_tokens or 0),
            "premiumAiTokens": int(user.premium_ai_tokens or 0),
            "dailyFreeAiTokens": int(getattr(user, "daily_free_ai_tokens", 3) or 0),
            "dailyFreeBacktests": int(getattr(user, "daily_free_backtests", 3) or 0),
            "premiumBacktestTokens": int(getattr(user, "premium_backtest_tokens", 0) or 0),
            "subscriptionEndDate": user.subscription_end_date.isoformat() if user.subscription_end_date else None,
            "userRole": user.role,
        }

    @classmethod
    async def reject_payment(
        cls,
        session: AsyncSession,
        admin_id: int,
        payment_id: int,
    ) -> Dict[str, Any]:
        pay_repo = PaymentRepository(session)
        sys_repo = SystemRepository(session)

        payment = await pay_repo.get_by_id(payment_id)
        if not payment:
            raise NotFoundError("تراکنش مورد نظر یافت نشد.")
        if payment.status != "PENDING":
            raise BusinessValidationError(f"این فیش قبلاً بررسی شده است (وضعیت: {payment.status}).")

        payment.status = "REJECTED"
        await session.commit()
        await session.refresh(payment)

        await sys_repo.add_audit_log(
            admin_id=admin_id,
            action="REJECT_PAYMENT",
            target_id=str(payment.id),
            details={"user_id": payment.user_id, "plan_duration": payment.plan_duration},
        )
        logger.info(f"Admin {admin_id} rejected payment #{payment.id}")
        return cls.serialize_payment(payment)

    @classmethod
    async def manual_update_vip(
        cls,
        session: AsyncSession,
        admin_id: int,
        target_user_id: int,
        action: str,
        days: Optional[int] = None,
        exact_date: Optional[str] = None,
        role: Optional[str] = None,
    ) -> User:
        user_repo = UserRepository(session)
        sys_repo = SystemRepository(session)

        user = await user_repo.get_by_id_for_update(target_user_id)
        if not user:
            raise NotFoundError(f"کاربری با شناسه {target_user_id} یافت نشد.")

        prev_role = user.role
        now = datetime.now(timezone.utc)
        current_end = user.subscription_end_date
        if current_end and current_end.tzinfo is None:
            current_end = current_end.replace(tzinfo=timezone.utc)

        new_end = current_end
        new_role = user.role

        if action == "add_days":
            d = int(days or 0)
            if d <= 0:
                raise BusinessValidationError("تعداد روز برای افزودن باید بزرگتر از صفر باشد.")
            base_dt = current_end if (current_end and current_end > now) else now
            new_end = base_dt + timedelta(days=d)
            if new_role != "ADMIN":
                new_role = "VIP"
        elif action == "sub_days":
            d = int(days or 0)
            if d <= 0:
                raise BusinessValidationError("تعداد روز برای کسر باید بزرگتر از صفر باشد.")
            base_dt = current_end or now
            new_end = base_dt - timedelta(days=d)
            if new_end <= now and new_role != "ADMIN":
                new_role = "USER"
        elif action == "set_date":
            if not exact_date:
                raise BusinessValidationError("تاریخ دقیق انقضای اشتراک الزامی است.")
            try:
                parsed = datetime.fromisoformat(exact_date.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
            except ValueError as exc:
                raise BusinessValidationError("فرمت تاریخ نامعتبر است (از YYYY-MM-DD استفاده کنید).") from exc
            new_end = parsed
            if new_role != "ADMIN":
                new_role = "VIP" if new_end > now else "USER"
        elif action == "revoke":
            new_end = None
            if new_role != "ADMIN":
                new_role = "USER"
        elif action == "set_role":
            target_role = (role or "").upper()
            if target_role not in ("USER", "VIP", "ADMIN"):
                raise BusinessValidationError("نقش کاربر نامعتبر است.")
            new_role = target_role
            if target_role == "USER":
                new_end = None
        else:
            raise BusinessValidationError("عملیات VIP نامعتبر است.")

        gifted_tokens = 0
        gifted_backtests = 0
        if new_role == "VIP" and (action == "add_days" or (action in ("set_date", "set_role") and prev_role != "VIP")):
            gifted_tokens = cls.VIP_GIFT_PREMIUM_TOKENS
            user.premium_ai_tokens = int(getattr(user, "premium_ai_tokens", 0) or 0) + gifted_tokens
            user.ai_tokens = user.premium_ai_tokens

            gifted_backtests = cls.get_vip_backtest_tokens_bonus()
            if gifted_backtests > 0:
                user.premium_backtest_tokens = int(getattr(user, "premium_backtest_tokens", 0) or 0) + gifted_backtests

        updated = await user_repo.update_vip_subscription(user, new_role, new_end)
        if new_role != prev_role or action in ("revoke", "sub_days", "set_role", "set_date"):
            TokenRevocationStore.revoke_user_tokens(target_user_id)
        await sys_repo.add_audit_log(
            admin_id=admin_id,
            action="MANUAL_VIP_EDIT",
            target_id=str(target_user_id),
            details={
                "action": action,
                "days": days,
                "exact_date": exact_date,
                "new_role": new_role,
                "gifted_premium_tokens": gifted_tokens,
                "gifted_backtest_tokens": gifted_backtests,
                "premium_ai_tokens": updated.premium_ai_tokens,
                "premium_backtest_tokens": int(getattr(updated, "premium_backtest_tokens", 0) or 0),
                "subscription_end_date": new_end.isoformat() if new_end else None,
            },
        )
        logger.info(
            f"Admin {admin_id} manual VIP edit ({action}) on user {target_user_id} -> role={new_role}, end={new_end}, +{gifted_tokens} AI, +{gifted_backtests} Backtest"
        )
        return updated

    @classmethod
    async def add_manual_tokens(
        cls,
        session: AsyncSession,
        admin_id: int,
        target_user_id: int,
        amount: Optional[int] = None,
        daily_free_backtests: Optional[int] = None,
        premium_backtest_tokens: Optional[int] = None,
    ) -> User:
        if amount is None and daily_free_backtests is None and premium_backtest_tokens is None:
            raise BusinessValidationError("حداقل یکی از مقادیر توکن AI یا سهمیه بک‌تست باید ارسال شود.")
        if amount is not None and int(amount) <= 0:
            raise BusinessValidationError("تعداد توکن باید بزرگتر از صفر باشد.")
        if daily_free_backtests is not None and int(daily_free_backtests) < 0:
            raise BusinessValidationError("سهمیه بک‌تست نمی‌تواند منفی باشد.")
        if premium_backtest_tokens is not None and int(premium_backtest_tokens) <= 0:
            raise BusinessValidationError("تعداد توکن پریمیوم بک‌تست باید بزرگتر از صفر باشد.")

        user_repo = UserRepository(session)
        sys_repo = SystemRepository(session)
        user = await user_repo.get_by_id_for_update(target_user_id)
        if not user:
            raise NotFoundError(f"کاربری با شناسه {target_user_id} یافت نشد.")

        audit_details = {}
        if amount is not None:
            user.premium_ai_tokens = int(getattr(user, "premium_ai_tokens", 0) or 0) + int(amount)
            user.ai_tokens = user.premium_ai_tokens
            audit_details["amount"] = int(amount)
            audit_details["premium_ai_tokens"] = user.premium_ai_tokens

        if daily_free_backtests is not None:
            user.daily_free_backtests = int(daily_free_backtests)
            audit_details["daily_free_backtests"] = user.daily_free_backtests

        if premium_backtest_tokens is not None:
            user.premium_backtest_tokens = int(getattr(user, "premium_backtest_tokens", 0) or 0) + int(premium_backtest_tokens)
            audit_details["added_premium_backtest_tokens"] = int(premium_backtest_tokens)
            audit_details["premium_backtest_tokens"] = user.premium_backtest_tokens

        await session.commit()
        await session.refresh(user)
        await sys_repo.add_audit_log(
            admin_id=admin_id,
            action="ADMIN_ADD_TOKENS",
            target_id=str(target_user_id),
            details=audit_details,
        )
        logger.info(f"Admin {admin_id} updated quotas for user {target_user_id}: {audit_details}")
        return user
