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
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_free_ai_tokens INTEGER NOT NULL DEFAULT 3"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_free_backtests INTEGER NOT NULL DEFAULT 3"))
        pg_user_cols = (
            await conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'users'")
            )
        ).scalars().all()
        if "premium_ai_tokens" not in pg_user_cols:
            await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS premium_ai_tokens INTEGER NOT NULL DEFAULT 0"))
            await conn.execute(text("UPDATE users SET premium_ai_tokens = COALESCE(ai_tokens, 0) WHERE premium_ai_tokens = 0 AND COALESCE(ai_tokens, 0) > 0"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS premium_backtest_tokens INTEGER NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_free_token_reset DATE NOT NULL DEFAULT CURRENT_DATE"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS has_accepted_tos BOOLEAN NOT NULL DEFAULT FALSE"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_restricted BOOLEAN NOT NULL DEFAULT FALSE"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS tos_accepted_at TIMESTAMPTZ"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS notifications_enabled BOOLEAN NOT NULL DEFAULT TRUE"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_notifications_enabled ON users (notifications_enabled)"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS alert_preferences JSON"))
        await conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS payment_type VARCHAR(32) NOT NULL DEFAULT 'VIP_SUBSCRIPTION'"))
        await conn.execute(text("ALTER TABLE payments ADD COLUMN IF NOT EXISTS token_amount INTEGER NOT NULL DEFAULT 0"))
        await conn.execute(text("ALTER TABLE portfolio_trackers ADD COLUMN IF NOT EXISTS status VARCHAR(16) NOT NULL DEFAULT 'PLANNED'"))
        pg_pi_cols = (
            await conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'portfolio_items'")
            )
        ).scalars().all()
        if pg_pi_cols:
            if "entry_price" in pg_pi_cols and "realized_entry_price" not in pg_pi_cols:
                await conn.execute(text("ALTER TABLE portfolio_items RENAME COLUMN entry_price TO realized_entry_price"))
            await conn.execute(text("ALTER TABLE portfolio_items ADD COLUMN IF NOT EXISTS status VARCHAR(16) NOT NULL DEFAULT 'PLANNED'"))
            await conn.execute(text("ALTER TABLE portfolio_items ADD COLUMN IF NOT EXISTS realized_entry_price NUMERIC(24, 8)"))
            await conn.execute(text("ALTER TABLE portfolio_items ALTER COLUMN realized_entry_price DROP NOT NULL"))
            if "target_entry_price" not in pg_pi_cols:
                await conn.execute(text("ALTER TABLE portfolio_items ADD COLUMN IF NOT EXISTS target_entry_price NUMERIC(24, 8)"))
                await conn.execute(text("UPDATE portfolio_items SET target_entry_price = COALESCE(realized_entry_price, 1) WHERE target_entry_price IS NULL"))
                await conn.execute(text("ALTER TABLE portfolio_items ALTER COLUMN target_entry_price SET NOT NULL"))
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
            if "daily_free_ai_tokens" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN daily_free_ai_tokens INTEGER NOT NULL DEFAULT 3"))
            if "daily_free_backtests" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN daily_free_backtests INTEGER NOT NULL DEFAULT 3"))
            if "premium_ai_tokens" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN premium_ai_tokens INTEGER NOT NULL DEFAULT 0"))
                if "ai_tokens" in col_names:
                    await conn.execute(text("UPDATE users SET premium_ai_tokens = COALESCE(ai_tokens, 0) WHERE COALESCE(ai_tokens, 0) > 0"))
            if "premium_backtest_tokens" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN premium_backtest_tokens INTEGER NOT NULL DEFAULT 0"))
            if "last_free_token_reset" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN last_free_token_reset DATE"))
                await conn.execute(text("UPDATE users SET last_free_token_reset = CURRENT_DATE WHERE last_free_token_reset IS NULL"))
            if "has_accepted_tos" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN has_accepted_tos BOOLEAN NOT NULL DEFAULT 0"))
            if "is_restricted" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN is_restricted BOOLEAN NOT NULL DEFAULT 0"))
            if "tos_accepted_at" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN tos_accepted_at DATETIME"))
            if "notifications_enabled" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN notifications_enabled BOOLEAN NOT NULL DEFAULT 1"))
            await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_notifications_enabled ON users (notifications_enabled)"))
            if "alert_preferences" not in col_names:
                await conn.execute(text("ALTER TABLE users ADD COLUMN alert_preferences JSON"))
        pay_cols = (await conn.execute(text("PRAGMA table_info(payments)"))).fetchall()
        pay_names = {c[1] for c in pay_cols}
        if pay_cols:
            if "payment_type" not in pay_names:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN payment_type VARCHAR(32) NOT NULL DEFAULT 'VIP_SUBSCRIPTION'"))
            if "token_amount" not in pay_names:
                await conn.execute(text("ALTER TABLE payments ADD COLUMN token_amount INTEGER NOT NULL DEFAULT 0"))
        pt_cols = (await conn.execute(text("PRAGMA table_info(portfolio_trackers)"))).fetchall()
        if pt_cols and not any(c[1] == "status" for c in pt_cols):
            await conn.execute(text("ALTER TABLE portfolio_trackers ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT 'PLANNED'"))
        pi_cols = (await conn.execute(text("PRAGMA table_info(portfolio_items)"))).fetchall()
        if pi_cols:
            pi_map = {c[1]: c for c in pi_cols}
            needs_rebuild = (
                "entry_price" in pi_map
                or "target_entry_price" not in pi_map
                or "realized_entry_price" not in pi_map
                or (pi_map["realized_entry_price"][3] == 1)
            )
            if needs_rebuild:
                await conn.execute(
                    text(
                        """
                        CREATE TABLE portfolio_items_migrated (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            portfolio_id INTEGER NOT NULL REFERENCES portfolio_trackers(id) ON DELETE CASCADE,
                            symbol VARCHAR(32) NOT NULL,
                            status VARCHAR(16) NOT NULL DEFAULT 'PLANNED',
                            allocation_percentage NUMERIC(6, 2) NOT NULL,
                            allocated_usdt NUMERIC(18, 4) NOT NULL,
                            token_amount NUMERIC(24, 8) NOT NULL,
                            target_entry_price NUMERIC(24, 8) NOT NULL,
                            realized_entry_price NUMERIC(24, 8)
                        )
                        """
                    )
                )
                if "entry_price" in pi_map:
                    await conn.execute(
                        text(
                            """
                            INSERT INTO portfolio_items_migrated (
                                id, portfolio_id, symbol, status, allocation_percentage, allocated_usdt,
                                token_amount, target_entry_price, realized_entry_price
                            )
                            SELECT id, portfolio_id, symbol, 'ACTIVE', allocation_percentage, allocated_usdt,
                                   token_amount, entry_price, entry_price
                            FROM portfolio_items
                            """
                        )
                    )
                else:
                    status_expr = "COALESCE(status, 'PLANNED')" if "status" in pi_map else "'PLANNED'"
                    target_expr = "target_entry_price" if "target_entry_price" in pi_map else "1"
                    realized_expr = "realized_entry_price" if "realized_entry_price" in pi_map else "NULL"
                    await conn.execute(
                        text(
                            f"""
                            INSERT INTO portfolio_items_migrated (
                                id, portfolio_id, symbol, status, allocation_percentage, allocated_usdt,
                                token_amount, target_entry_price, realized_entry_price
                            )
                            SELECT id, portfolio_id, symbol, {status_expr}, allocation_percentage, allocated_usdt,
                                   token_amount, {target_expr}, {realized_expr}
                            FROM portfolio_items
                            """
                        )
                    )
                await conn.execute(text("DROP TABLE portfolio_items"))
                await conn.execute(text("ALTER TABLE portfolio_items_migrated RENAME TO portfolio_items"))
                await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_portfolio_items_portfolio_id ON portfolio_items (portfolio_id)"))
            elif "status" not in pi_map:
                await conn.execute(text("ALTER TABLE portfolio_items ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT 'PLANNED'"))
