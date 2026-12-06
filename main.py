import hashlib
import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from aiogram.types import Update

from database.db import engine, Base
from bot.core import create_bot, create_dispatcher
from api.routes import router as api_router

load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
log = logging.getLogger("shiftflow")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEBAPP_DIR = os.path.join(BASE_DIR, "webapp")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Явно читаем PORT из окружения (Railway передаёт его сам)
PORT = int(os.getenv("PORT", "8080"))
log.info(f"🔌 PORT из окружения: {os.getenv('PORT', 'не задан')}")
log.info(f"🔌 Запуск на порту: {PORT}")

PUBLIC_URL = os.getenv("PUBLIC_URL", "")
if not PUBLIC_URL and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
    PUBLIC_URL = f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}"
if PUBLIC_URL:
    PUBLIC_URL = PUBLIC_URL.rstrip("/")
    log.info(f"🌐 PUBLIC_URL: {PUBLIC_URL}")

SECRET_TOKEN = hashlib.sha256(f"shiftflow:{BOT_TOKEN}".encode()).hexdigest()

bot = create_bot()
dp = create_dispatcher()


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("🔄 Запуск lifespan...")
    
    # Создаём таблицы в БД
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    log.info("✅ База данных готова")

    # Устанавливаем webhook только если есть PUBLIC_URL
    if PUBLIC_URL:
        webhook_url = f"{PUBLIC_URL}/webhook"
        await bot.set_webhook(
            url=webhook_url,
            secret_token=SECRET_TOKEN,
            drop_pending_updates=True,
            allowed_updates=dp.resolve_used_update_types(),
        )
        log.info(f"🔗 Webhook установлен: {webhook_url}")
    else:
        log.info("⚠️ PUBLIC_URL не задан, webhook не установлен")

    log.info("✅ Lifespan завершён, приложение готово")
    yield

    # Очистка при остановке
    if PUBLIC_URL:
        await bot.delete_webhook()
    await bot.session.close()
    log.info("🛑 Остановлено")


app = FastAPI(title="ShiftFlow", lifespan=lifespan)
app.include_router(api_router)


@app.get("/health")
async def health():
    log.info("✅ Health check запрошен")
    return {"status": "ok", "port": PORT}


@app.get("/")
async def root():
    log.info("📄 Запрошена главная страница")
    return {"message": "ShiftFlow API работает", "port": PORT}


@app.post("/webhook")
async def telegram_webhook(request: Request):
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if secret != SECRET_TOKEN:
        log.warning(f"❌ Неверный secret_token")
        raise HTTPException(status_code=403, detail="Forbidden")
    
    data = await request.json()
    log.info(f"📩 Получен webhook update_id: {data.get('update_id')}")
    
    update = Update.model_validate(data, context={"bot": bot})
    await dp.feed_update(bot, update)
    
    return JSONResponse({"ok": True})


# Монтируем статические файлы
app.mount("/static", StaticFiles(directory=WEBAPP_DIR), name="static")


@app.get("/app")
async def index():
    log.info("📄 Запрошена страница Mini App")
    return FileResponse(os.path.join(WEBAPP_DIR, "index.html"))


if __name__ == "__main__":
    log.info(f"🚀 Запуск uvicorn на 0.0.0.0:{PORT}")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=PORT,
        log_level="info",
        access_log=True
    )