import asyncio
import os
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage
from dotenv import load_dotenv

from database.db import engine, Base
from bot.handlers import router
from bot.shift_handlers import router as shift_router
from bot.calendar_handlers import router as calendar_router
from database.db import async_session

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

async def main():
    # Создаем таблицы в БД при первом запуске
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher(storage=MemoryStorage())
    
    # Регистрируем роутеры
    dp.include_router(router)
    dp.include_router(shift_router)
    dp.include_router(calendar_router)
    
    # Middleware для проброса сессии БД в хендлеры
    @dp.update.outer_middleware
    async def db_session_middleware(handler, event, data):
        async with async_session() as session:
            data['session'] = session
            return await handler(event, data)

    print("🚀 Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("Бот остановлен.")