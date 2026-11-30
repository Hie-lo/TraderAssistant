from typing import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession, AsyncConnection
from app.core.config import settings
from app.core.logger import logger

# Configure async engine
# Note: pool_pre_ping checks connectivity before checking out a connection
connect_args = {}
if "sqlite" in settings.DATABASE_URL:
    connect_args["check_same_thread"] = False

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    pool_pre_ping=True,
    connect_args=connect_args
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # Mandatory to prevent MissingGreenlet in SQLAlchemy 2.0
    autoflush=False
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for yielding an async database session per request."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def ensure_schema_columns(conn: AsyncConnection) -> None:
    """Idempotently adds new columns on existing databases where create_all does not alter tables."""
    if engine.dialect.name == "postgresql":
        await conn.execute(text("ALTER TABLE trades ADD COLUMN IF NOT EXISTS telegram_message_id INTEGER"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_end_date TIMESTAMPTZ"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS ai_free_uses_today INTEGER NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS ai_last_reset_date DATE NOT NULL DEFAULT CURRENT_DATE"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS ai_tokens INTEGER NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS has_accepted_tos BOOLEAN NOT NULL DEFAULT FALSE"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS tos_accepted_at TIMESTAMPTZ"))
        await conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS payment_type VARCHAR(32) NOT NULL DEFAULT 'VIP_SUBSCRIPTION'"))
        await conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS token_amount INTEGER NOT NULL DEFAULT 0"))
    else:
        trade_cols = (await conn.execute(text("PRAGMA table_info(trades)"))).fetchall()
        if trade_cols and not any(c[1] == "telegram_message_id" for c in trade_cols):
            await conn.execute(text("ALTER TABLE trades ADD COLUMN telegram_message_id INTEGER"))
        user_cols = (await conn.execute(text("PRAGMA table_info(users)"))).fetchall()
        col_names = {c[1] for c in user_cols}
        if user_cols:
            if "subscription_end_date" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN subscription_end_date DATETIME"))
            if "ai_free_uses_today" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN ai_free_uses_today INTEGER NOT NULL DEFAULT 0"))
            if "ai_last_reset_date" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN ai_last_reset_date DATE"))
                await conn.execute(text("UPDATE users SET ai_last_reset_date = CURRENT_DATE WHERE ai_last_reset_date IS NULL"))
            if "ai_tokens" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN ai_tokens INTEGER NOT NULL DEFAULT 0"))
            if "has_accepted_tos" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN has_accepted_tos BOOLEAN NOT NULL DEFAULT 0"))
            if "tos_accepted_at" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN tos_accepted_at DATETIME"))
        pay_cols = (await conn.execute(text("PRAGMA table_info(payments)"))).fetchall()
        pay_names = {c[1] for c in pay_cols}
        if pay_cols:
            if "payment_type" not in pay_names:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN payment_type VARCHAR(32) NOT NULL DEFAULT 'VIP_SUBSCRIPTION'"))
            if "token_amount" not in pay_names:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN token_amount INTEGER NOT NULL DEFAULT 0"))
