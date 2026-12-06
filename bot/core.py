import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage

from database.db import async_session
from bot.handlers import router as main_router
from bot.shift_handlers import router as shift_router
from bot.calendar_handlers import router as calendar_router
from bot.settings_handlers import router as settings_router


def create_bot() -> Bot:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN не задан")
    return Bot(token=token, default=DefaultBotProperties(parse_mode="HTML"))


def create_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(main_router)
    dp.include_router(settings_router)
    dp.include_router(shift_router)
    dp.include_router(calendar_router)

    @dp.update.outer_middleware
    async def db_middleware(handler, event, data):
        async with async_session() as session:
            data["session"] = session
            return await handler(event, data)

    return dp