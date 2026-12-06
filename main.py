import hashlib
import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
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
PORT = int(os.getenv("PORT", "8080"))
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
    
    # Проверяем webapp
    if not os.path.exists(WEBAPP_DIR):
        log.error(f"❌ Папка webapp не найдена: {WEBAPP_DIR}")
    else:
        log.info(f"✅ Папка webapp найдена")
        files = os.listdir(WEBAPP_DIR)
        log.info(f"📁 Файлы: {files}")
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    log.info("✅ База данных готова")

    if PUBLIC_URL:
        webhook_url = f"{PUBLIC_URL}/webhook"
        await bot.set_webhook(
            url=webhook_url,
            secret_token=SECRET_TOKEN,
            drop_pending_updates=True,
            allowed_updates=dp.resolve_used_update_types(),
        )
        log.info(f"🔗 Webhook установлен: {webhook_url}")

    log.info("✅ Lifespan завершён")
    yield

    if PUBLIC_URL:
        await bot.delete_webhook()
    await bot.session.close()


app = FastAPI(title="ShiftFlow", lifespan=lifespan)

# CORS для Mini App
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
async def health():
    return {"status": "ok", "port": PORT}


@app.get("/")
async def root():
    return {"message": "ShiftFlow API работает", "port": PORT}


@app.post("/webhook")
async def telegram_webhook(request: Request):
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if secret != SECRET_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")
    
    data = await request.json()
    update = Update.model_validate(data, context={"bot": bot})
    await dp.feed_update(bot, update)
    
    return JSONResponse({"ok": True})


# Статические файлы
app.mount("/static", StaticFiles(directory=WEBAPP_DIR), name="static")


@app.get("/app")
async def index():
    index_path = os.path.join(WEBAPP_DIR, "index.html")
    if not os.path.exists(index_path):
        raise HTTPException(status_code=404, detail="index.html not found")
    return FileResponse(index_path, media_type="text/html")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")