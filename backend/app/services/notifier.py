import asyncio
from dataclasses import dataclass
from typing import Optional

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy import update

from app.core.access_control import AccessControl
from app.core.config import settings
from app.core.logger import logger
from app.database.session import AsyncSessionLocal
from app.models.user import User


@dataclass(slots=True)
class NotificationItem:
    user_id: int
    text: str
    reply_markup: Optional[InlineKeyboardMarkup] = None
    critical: bool = False


class ConcurrentNotificationDispatcher:
    """Memory-bounded concurrent Telegram dispatcher with shared 20 msg/s pacing and global 429 pause."""

    QUEUE_MAXSIZE = 2000
    WORKER_COUNT = 6
    MIN_INTERVAL_SEC = 0.05  # ~20 msg/sec across all workers
    MAX_RETRIES = 2

    def __init__(self) -> None:
        self._queue: Optional[asyncio.Queue[Optional[NotificationItem]]] = None
        self._workers: list[asyncio.Task] = []
        self._bot: Optional[Bot] = None
        self._owns_bot: bool = False
        self._pace_lock: Optional[asyncio.Lock] = None
        self._db_write_lock: Optional[asyncio.Lock] = None
        self._last_slot: float = 0.0
        self._paused_until: float = 0.0
        self._running: bool = False

    async def start(self, shared_bot: Optional[Bot] = None) -> None:
        if self._running:
            return
        if shared_bot is not None:
            self._bot = shared_bot
            self._owns_bot = False
        else:
            self._bot = Bot(
                token=settings.BOT_TOKEN,
                default=DefaultBotProperties(parse_mode=ParseMode.HTML),
            )
            self._owns_bot = True

        self._queue = asyncio.Queue(maxsize=self.QUEUE_MAXSIZE)
        self._pace_lock = asyncio.Lock()
        self._db_write_lock = asyncio.Lock()
        self._last_slot = 0.0
        self._paused_until = 0.0
        self._running = True
        self._workers = [
            asyncio.create_task(self._worker_loop(idx), name=f"notifier_worker_{idx}")
            for idx in range(self.WORKER_COUNT)
        ]
        logger.info(f"Notification dispatcher started with {self.WORKER_COUNT} workers (queue maxsize={self.QUEUE_MAXSIZE}).")

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._queue is not None:
            for _ in self._workers:
                try:
                    self._queue.put_nowait(None)
                except asyncio.QueueFull:
                    pass
        for w in self._workers:
            if not w.done():
                w.cancel()
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        if self._owns_bot and self._bot is not None:
            try:
                await self._bot.session.close()
            except Exception:
                pass
        self._bot = None
        self._owns_bot = False
        self._queue = None
        self._pace_lock = None
        self._db_write_lock = None
        logger.info("Notification dispatcher stopped cleanly.")

    @property
    def is_running(self) -> bool:
        return bool(self._running)

    def get_health(self) -> dict:
        workers_alive = sum(1 for w in self._workers if not w.done())
        queue_size = self._queue.qsize() if self._queue is not None else 0
        return {
            "running": bool(self._running),
            "queue_size": int(queue_size),
            "queue_maxsize": self.QUEUE_MAXSIZE,
            "workers_alive": int(workers_alive),
            "worker_count": self.WORKER_COUNT,
        }

    def enqueue(
        self,
        user_id: int,
        text: str,
        reply_markup: Optional[InlineKeyboardMarkup] = None,
        critical: bool = False,
    ) -> bool:
        """Queues a message without blocking; drops non-critical reminders when queue is full."""
        if not self._running or self._queue is None:
            return False
        if not user_id or int(user_id) <= 0:
            return False
        access = AccessControl.get_user_status(int(user_id))
        if access is not None and access.is_restricted:
            return False

        item = NotificationItem(
            user_id=int(user_id),
            text=text,
            reply_markup=reply_markup,
            critical=critical,
        )
        try:
            self._queue.put_nowait(item)
            return True
        except asyncio.QueueFull:
            if critical:
                logger.error(f"Notification queue full ({self.QUEUE_MAXSIZE}); critical notification could not be queued synchronously for user {user_id}.")
            else:
                logger.warning(f"Notification queue full ({self.QUEUE_MAXSIZE}); dropping reminder for user {user_id}.")
            return False

    async def _reserve_send_slot(self) -> None:
        loop = asyncio.get_running_loop()
        assert self._pace_lock is not None
        async with self._pace_lock:
            now = loop.time()
            slot = max(now, self._paused_until, self._last_slot + self.MIN_INTERVAL_SEC)
            self._last_slot = slot
        delay = slot - loop.time()
        if delay > 0:
            await asyncio.sleep(delay)

    async def _set_global_pause(self, retry_after: float) -> None:
        loop = asyncio.get_running_loop()
        assert self._pace_lock is not None
        async with self._pace_lock:
            target = loop.time() + max(0.5, float(retry_after)) + 0.5
            if target > self._paused_until:
                self._paused_until = target

    async def _disable_user_notifications(self, user_id: int, reason: str) -> None:
        assert self._db_write_lock is not None
        async with self._db_write_lock:
            try:
                async with AsyncSessionLocal() as session:
                    await session.execute(
                        update(User)
                        .where(User.id == user_id)
                        .values(notifications_enabled=False)
                    )
                    await session.commit()
                logger.info(f"Disabled notifications_enabled for user {user_id} ({reason}).")
            except Exception as exc:
                logger.warning(f"Failed disabling notifications for user {user_id}: {exc}")

    @staticmethod
    def _is_permanent_chat_error(exc: TelegramBadRequest) -> bool:
        msg = str(exc).lower()
        return any(
            token in msg
            for token in (
                "chat not found",
                "bot was blocked",
                "user is deactivated",
                "chat_id is empty",
            )
        )

    async def _deliver_item(self, item: NotificationItem) -> None:
        if self._bot is None:
            return
        if not settings.BOT_TOKEN or "Placeholder" in settings.BOT_TOKEN:
            return

        access = AccessControl.get_user_status(item.user_id)
        if access is not None and access.is_restricted:
            return

        for attempt in range(self.MAX_RETRIES + 1):
            await self._reserve_send_slot()
            try:
                await self._bot.send_message(
                    chat_id=item.user_id,
                    text=item.text,
                    reply_markup=item.reply_markup,
                    parse_mode=ParseMode.HTML,
                )
                return
            except TelegramRetryAfter as e:
                await self._set_global_pause(e.retry_after)
                logger.warning(
                    f"Telegram 429 RetryAfter={e.retry_after}s on user {item.user_id} (attempt {attempt + 1}/{self.MAX_RETRIES + 1})."
                )
                if attempt >= self.MAX_RETRIES:
                    return
            except TelegramForbiddenError as e:
                await self._disable_user_notifications(item.user_id, f"Forbidden: {e}")
                return
            except TelegramBadRequest as e:
                if self._is_permanent_chat_error(e):
                    await self._disable_user_notifications(item.user_id, f"BadRequest: {e}")
                else:
                    logger.warning(f"TelegramBadRequest delivering to {item.user_id}: {e}")
                return
            except Exception as e:
                logger.warning(f"Unexpected notification error for user {item.user_id}: {e}")
                return

    async def _worker_loop(self, worker_id: int) -> None:
        assert self._queue is not None
        while self._running:
            try:
                item = await self._queue.get()
            except asyncio.CancelledError:
                raise
            try:
                if item is None:
                    return
                await self._deliver_item(item)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"Notifier worker #{worker_id} caught isolated error: {exc}")
            finally:
                self._queue.task_done()


notification_dispatcher = ConcurrentNotificationDispatcher()
