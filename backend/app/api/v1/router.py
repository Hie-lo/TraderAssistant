from fastapi import APIRouter
from app.api.v1.ai import router as ai_router
from app.api.v1.alerts import router as alerts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.bootstrap import router as bootstrap_router
from app.api.v1.trades import backtest_router, router as trades_router
from app.api.v1.strategies import router as strategies_router
from app.api.v1.admin import router as admin_router
from app.api.v1.payments import router as payments_router
from app.api.v1.market import router as market_router
from app.api.v1.portfolios import router as portfolios_router
from app.api.v1.users import router as users_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(ai_router)
api_v1_router.include_router(alerts_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(bootstrap_router)
api_v1_router.include_router(trades_router)
api_v1_router.include_router(backtest_router)
api_v1_router.include_router(strategies_router)
api_v1_router.include_router(admin_router)
api_v1_router.include_router(payments_router)
api_v1_router.include_router(market_router)
api_v1_router.include_router(portfolios_router)
