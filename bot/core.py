import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy.exc import SQLAlchemyError

from database import db as dbmod
from database.db import async_session
from bot.handlers import router as main_router
from bot.shift_handlers import router as shift_router
from bot.settings_handlers import router as settings_router
from bot.calendar_handlers import router as calendar_router

log = logging.getLogger("shiftflow.bot")

DB_DOWN_TEXT = (
    "⚠️ База данных сейчас недоступна — бесплатный лимит хостинга БД исчерпан или идёт переподключение.\n\n"
    "Я продолжу пробовать автоматически. Попробуй нажать кнопку через минуту."
)


def create_bot() -> Bot:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN не задан")
    return Bot(token=token, default=DefaultBotProperties(parse_mode="HTML"))


def create_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(main_router)
    dp.include_router(shift_router)
    dp.include_router(settings_router)
    dp.include_router(calendar_router)

    async def notify_down(event) -> bool:
        try:
            if getattr(event, "callback_query", None):
                await event.callback_query.answer("База недоступна, попробуй позже", show_alert=True)
                return True
            if getattr(event, "message", None):
                await event.message.answer(DB_DOWN_TEXT)
                return True
        except Exception:
            pass
        return False

    @dp.update.outer_middleware
    async def db_middleware(handler, event, data):
        if not dbmod.DB_OK:
            await notify_down(event)
            return
        try:
            async with async_session() as session:
                data["session"] = session
                return await handler(event, data)
        except SQLAlchemyError as e:
            dbmod.mark_down(str(e))
            await notify_down(event)
            return

    return dp