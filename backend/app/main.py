import os
import shutil
import uuid
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from aiogram.exceptions import TelegramConflictError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.exceptions import AppException
from app.core.logger import logger, TelegramLogNotifier
from app.core.dynamic_config import DynamicConfig
from app.core.access_control import AccessControl
from app.database.session import engine, AsyncSessionLocal, ensure_schema_columns
from app.database.seed import seed_initial_settings
from app.models.base import Base
from app.services.market_service import MarketService
from app.services.alert_service import AlertService
from app.services.alert_schedules import (
    CANDLE_CLOSE_TRIGGER,
    LONDON_OPEN_TRIGGER,
    NY_OPEN_TRIGGER,
)
from app.services.notifier import notification_dispatcher
from app.services.resilience_service import ResilienceService
from app.services.session_reminders import (
    dispatch_candle_close_reminders,
    dispatch_session_open_reminders,
)
from app.api.middlewares import GlobalErrorCatcherMiddleware
from app.api.v1.router import api_v1_router
from app.api.v1.trades import router as trades_router
from app.api.v1.admin import router as admin_router
from app.api.v1.payments import router as payments_router
from app.api.v1.market import connection_manager as market_connection_manager
from app.bot.loader import bot, dp
from app.bot.middlewares import BotAccessControlMiddleware
from app.bot.handlers import user_start, user_alerts, user_screener, admin_panel, alert_callbacks

# Ensure storage directories
os.makedirs(os.path.join(settings.STORAGE_DIR, "charts_auto"), exist_ok=True)
os.makedirs(os.path.join(settings.STORAGE_DIR, "charts_custom"), exist_ok=True)

scheduler = AsyncIOScheduler()
bot_polling_task = None
_scheduler_lock_fd = None
_bot_routers_registered = False


def _acquire_scheduler_leader_lock() -> bool:
    """Ensures APScheduler & bot polling run in strictly one worker process."""
    global _scheduler_lock_fd
    if _scheduler_lock_fd is not None:
        return True
    lock_path = os.path.join(settings.STORAGE_DIR, ".scheduler.lock")
    os.makedirs(settings.STORAGE_DIR, exist_ok=True)
    fd = open(lock_path, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            fd.seek(0)
            msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fd.seek(0)
        fd.truncate()
        fd.write(str(os.getpid()))
        fd.flush()
        _scheduler_lock_fd = fd
        return True
    except OSError:
        fd.close()
        return False


def _release_scheduler_leader_lock() -> None:
    global _scheduler_lock_fd
    if _scheduler_lock_fd is None:
        return
    try:
        if os.name == "nt":
            import msvcrt
            _scheduler_lock_fd.seek(0)
            msvcrt.locking(_scheduler_lock_fd.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(_scheduler_lock_fd.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        _scheduler_lock_fd.close()
    except OSError:
        pass
    _scheduler_lock_fd = None


async def watchdog_task():
    """Periodic 2-minute server vitals healthcheck."""
    try:
        # Check DB
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))

        # Check Disk
        total, used, free = shutil.disk_usage(".")
        free_pct = (free / total) * 100
        if free_pct < 10.0:
            logger.critical(f"Server disk space critically low: {free_pct:.1f}% free!")
            await TelegramLogNotifier.notify_admin_channel(
                trace_id="DISK_WARN",
                section="WATCHDOG / STORAGE",
                exc=Exception("Low disk space"),
                extra_info=f"Free: {free // (2**30)} GB ({free_pct:.1f}%)"
            )
    except Exception as e:
        logger.error(f"Watchdog healthcheck alert: {e}")


async def periodic_alerts_check_task():
    """Runs every 30 seconds to evaluate smart price alerts."""
    try:
        async with AsyncSessionLocal() as session:
            await AlertService.check_all_active_alerts(session)
    except Exception as e:
        logger.warning(f"Error during periodic alerts check: {e}")


async def refresh_global_resilience_task(target_app: FastAPI):
    """Recomputes macro BTC relative-strength rankings every 60 minutes without blocking the event loop."""
    try:
        snapshot = await ResilienceService.build_global_resilience_snapshot()
        if snapshot:
            target_app.state.global_resilience_data = snapshot
            logger.info("Global resilience scanner snapshot updated in app.state.")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning(f"Global resilience background task failed: {exc}")


async def _run_bot():
    try:
        logger.info("Connecting to Telegram Bot API...")
        me = await bot.get_me()
        logger.info(f"✅ Telegram bot connected: @{me.username} (ID: {me.id})")
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Cleared previous webhooks. Starting Aiogram polling loop...")
        await dp.start_polling(bot, handle_signals=False)
    except TelegramConflictError as e:
        logger.critical(
            f"❌ Telegram bot polling conflict (another instance is polling with the same token): {e}"
        )
    except asyncio.CancelledError:
        logger.info("Telegram bot polling task cancelled.")
        raise
    except Exception as e:
        logger.critical(f"❌ Telegram bot polling failed to start or stopped: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: orchestrates DB schema, RAM caches, scheduler, dispatcher, and bot polling."""
    global bot_polling_task, _bot_routers_registered
    resilience_warmup_task = None
    is_scheduler_leader = False
    logger.info("Initializing Trading Assistant backend...")
    logger.info(f"Loaded LLM Model from config: {settings.LLM_MODEL}")

    if not getattr(app.state, "global_resilience_data", None):
        app.state.global_resilience_data = ResilienceService.empty_snapshot()

    # 1. Create DB tables with retry loop in case PostgreSQL DNS/startup lags behind backend
    max_db_attempts = 5
    retry_delay_sec = 3
    for attempt in range(1, max_db_attempts + 1):
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                await ensure_schema_columns(conn)
            logger.info("Database schema verified.")
            break
        except Exception as e:
            if attempt == max_db_attempts:
                logger.error(f"Database initialization failed after {max_db_attempts} attempts: {e}")
                raise
            logger.warning(
                f"Database not ready (attempt {attempt}/{max_db_attempts}): {e}. Retrying in {retry_delay_sec}s..."
            )
            await asyncio.sleep(retry_delay_sec)

    # 2. Seed default dynamic configuration
    try:
        async with AsyncSessionLocal() as session:
            await seed_initial_settings(session)
            await DynamicConfig.load_all(session)
            await AccessControl.load_restricted_users(session)
    except Exception as e:
        logger.error(f"Failed to seed / load dynamic configs: {e}")

    # 3. Single-instance guard: run APScheduler, dispatcher workers & bot polling in strictly one worker
    is_scheduler_leader = _acquire_scheduler_leader_lock()
    if is_scheduler_leader:
        await notification_dispatcher.start(shared_bot=bot)

        scheduler.add_job(
            periodic_alerts_check_task,
            "interval",
            seconds=30,
            id="price_alerts",
            replace_existing=True,
        )
        scheduler.add_job(
            watchdog_task,
            "interval",
            minutes=2,
            id="system_watchdog",
            replace_existing=True,
        )
        scheduler.add_job(
            refresh_global_resilience_task,
            "interval",
            minutes=60,
            args=[app],
            id="global_resilience_scanner",
            replace_existing=True,
        )
        scheduler.add_job(
            dispatch_session_open_reminders,
            trigger=LONDON_OPEN_TRIGGER,
            args=["london_open"],
            id="alert_london_open",
            coalesce=True,
            misfire_grace_time=300,
            replace_existing=True,
        )
        scheduler.add_job(
            dispatch_session_open_reminders,
            trigger=NY_OPEN_TRIGGER,
            args=["ny_open"],
            id="alert_ny_open",
            coalesce=True,
            misfire_grace_time=300,
            replace_existing=True,
        )
        scheduler.add_job(
            dispatch_candle_close_reminders,
            trigger=CANDLE_CLOSE_TRIGGER,
            id="alert_candle_close",
            coalesce=True,
            misfire_grace_time=300,
            replace_existing=True,
        )
        if not scheduler.running:
            scheduler.start()
        resilience_warmup_task = asyncio.create_task(refresh_global_resilience_task(app))
        logger.info("APScheduler background jobs started (single leader instance).")

        # 4. Setup Bot Handlers & Middlewares once
        if not _bot_routers_registered:
            dp.message.outer_middleware(BotAccessControlMiddleware())
            dp.callback_query.outer_middleware(BotAccessControlMiddleware())

            dp.include_router(user_start.router)
            dp.include_router(user_alerts.router)
            dp.include_router(user_screener.router)
            dp.include_router(admin_panel.router)
            dp.include_router(alert_callbacks.router)
            _bot_routers_registered = True

        # 5. Start Bot Polling in background task if valid token
        if settings.BOT_TOKEN and "Placeholder" not in settings.BOT_TOKEN:
            bot_polling_task = asyncio.create_task(_run_bot())
        else:
            logger.warning(f"BOT_TOKEN is not configured or placeholder ('{settings.BOT_TOKEN[:12]}...'). Bot polling skipped.")
    else:
        logger.info(f"Worker PID {os.getpid()} skipped scheduler/bot startup (another worker holds leader lock).")

    yield

    # Shutdown sequence
    logger.info("Initiating shutdown sequence...")
    if resilience_warmup_task and not resilience_warmup_task.done():
        resilience_warmup_task.cancel()
        try:
            await resilience_warmup_task
        except asyncio.CancelledError:
            pass
    if is_scheduler_leader and scheduler.running:
        scheduler.shutdown(wait=False)

    await market_connection_manager.shutdown()

    if bot_polling_task and not bot_polling_task.done():
        bot_polling_task.cancel()
        try:
            await bot_polling_task
        except asyncio.CancelledError:
            pass
        bot_polling_task = None

    if is_scheduler_leader:
        await notification_dispatcher.stop()
        _release_scheduler_leader_lock()

    if settings.BOT_TOKEN and "Placeholder" not in settings.BOT_TOKEN:
        try:
            await bot.session.close()
        except Exception:
            pass

    await MarketService.close()
    await engine.dispose()
    logger.info("Shutdown completed cleanly.")


_is_dev = settings.ENV_MODE.lower() == "development"


def _resolve_cors_origins() -> list[str]:
    if settings.CORS_ORIGINS:
        return [o for o in settings.CORS_ORIGINS if o != "*"]
    origins = ["https://web.telegram.org"]
    if settings.MINI_APP_URL:
        origins.append(settings.MINI_APP_URL.rstrip("/"))
    if _is_dev:
        origins.extend(["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"])
    return list(dict.fromkeys(o for o in origins if o))


app = FastAPI(
    title="Trading Assistant & Risk Mini-App API",
    version="1.0.0",
    description="High-performance backend for Telegram Risk Calculator & Journal Mini-App",
    lifespan=lifespan,
    docs_url="/docs" if _is_dev else None,
    redoc_url="/redoc" if _is_dev else None,
    openapi_url="/openapi.json" if _is_dev else None,
)
app.state.global_resilience_data = ResilienceService.empty_snapshot()


@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    payload = {"success": False, "detail": exc.message, "details": exc.details}
    if getattr(exc, "code", None):
        payload["code"] = exc.code
    return JSONResponse(
        status_code=exc.status_code,
        content=payload,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning(f"Request validation error on {request.method} {request.url.path}: {exc.errors()}")
    return JSONResponse(
        status_code=422,
        content={"success": False, "detail": "اطلاعات ارسالی نامعتبر است. لطفاً ورودی‌ها را بررسی کرده و دوباره تلاش کنید."},
    )


def _sanitized_server_error_response(request: Request, exc: Exception, error_label: str) -> JSONResponse:
    """Log detailed English diagnostics server-side while returning a generic Persian error to clients."""
    trace_id = uuid.uuid4().hex[:8]
    logger.exception(f"{error_label} [#{trace_id}] on {request.method} {request.url.path}: {exc}")
    try:
        asyncio.create_task(
            TelegramLogNotifier.notify_admin_channel(
                trace_id=trace_id,
                section=f"API / {request.method} {request.url.path}",
                exc=exc,
                user_info=f"IP: {request.client.host if request.client else 'Unknown'}",
                extra_info=f"Query: {request.url.query}",
            )
        )
    except RuntimeError:
        pass
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "detail": f"خطای سرور: لطفاً چند دقیقه دیگر مجدداً تلاش کنید (کد پیگیری: #{trace_id})",
        },
    )


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
    return _sanitized_server_error_response(request, exc, "Database error")


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return _sanitized_server_error_response(request, exc, "Unhandled FastAPI exception")


# Global Error Handler Middleware
app.add_middleware(GlobalErrorCatcherMiddleware)

# CORS Middleware (explicit allowlist; avoid wildcard '*' with credentials)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_resolve_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Telegram-Init-Data"],
)

# Mount only non-sensitive chart image directories (receipts require require_admin via /api/v1/admin/payments/{id}/receipt)
app.mount(
    "/static/charts_auto",
    StaticFiles(directory=os.path.join(settings.STORAGE_DIR, "charts_auto")),
    name="static_charts_auto",
)
app.mount(
    "/static/charts_custom",
    StaticFiles(directory=os.path.join(settings.STORAGE_DIR, "charts_custom")),
    name="static_charts_custom",
)

# Mount API v1 router + /api route aliases for direct /api/admin/* and /api/trades/* access
app.include_router(api_v1_router)
app.include_router(trades_router, prefix="/api", include_in_schema=False)
app.include_router(admin_router, prefix="/api", include_in_schema=False)
app.include_router(payments_router, prefix="/api", include_in_schema=False)


@app.get("/health", tags=["Health"])
async def health_check():
    """Healthcheck endpoint for Docker / orchestration."""
    return {
        "status": "healthy",
        "maintenance_mode": DynamicConfig.get("maintenance_mode", False),
        "version": "1.0.0"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
