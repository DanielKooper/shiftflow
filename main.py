import asyncio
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
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("shiftflow")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEBAPP_DIR = os.path.join(BASE_DIR, "webapp")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PORT = int(os.getenv("PORT", 8000))

PUBLIC_URL = os.getenv("PUBLIC_URL")
if not PUBLIC_URL and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
    PUBLIC_URL = f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}"
if PUBLIC_URL:
    PUBLIC_URL = PUBLIC_URL.rstrip("/")

SECRET_TOKEN = hashlib.sha256(f"shiftflow:{BOT_TOKEN}".encode()).hexdigest()

bot = create_bot()
dp = create_dispatcher()
polling_task: asyncio.Task | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global polling_task

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    log.info("✅ База данных готова")

    if PUBLIC_URL:
        await bot.set_webhook(
            url=f"{PUBLIC_URL}/webhook",
            secret_token=SECRET_TOKEN,
            drop_pending_updates=True,
            allowed_updates=dp.resolve_used_update_types(),
        )
        log.info(f"🔗 Webhook установлен: {PUBLIC_URL}/webhook")
        log.info(f"🌐 Mini App: {PUBLIC_URL}")
    else:
        await bot.delete_webhook(drop_pending_updates=True)
        polling_task = asyncio.create_task(dp.start_polling(bot))
        log.info("🤖 Локальный режим: polling запущен")

    yield

    if polling_task:
        polling_task.cancel()
    if PUBLIC_URL:
        await bot.delete_webhook()
    await bot.session.close()
    log.info("🛑 Остановлено")


app = FastAPI(title="ShiftFlow", lifespan=lifespan)
app.include_router(api_router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/webhook")
async def telegram_webhook(request: Request):
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET_TOKEN:
        raise HTTPException(status_code=403, detail="Forbidden")
    data = await request.json()
    update = Update.model_validate(data, context={"bot": bot})
    await dp.feed_update(bot, update)
    return JSONResponse({"ok": True})


app.mount("/static", StaticFiles(directory=WEBAPP_DIR), name="static")


@app.get("/")
async def index():
    return FileResponse(os.path.join(WEBAPP_DIR, "index.html"))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")