import asyncio
import hashlib
import logging
import os
import traceback
from contextlib import asynccontextmanager

import uvicorn
from aiogram.types import Update
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api.routes import router as api_router
from bot.core import create_bot, create_dispatcher
from bot.reminders import reminder_loop
from database.db import init_db

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("shiftflow")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEBAPP_DIR = os.path.join(BASE_DIR, "webapp")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "8080"))

PUBLIC_URL = (os.getenv("PUBLIC_URL") or "").strip().rstrip("/")
if not PUBLIC_URL and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
    PUBLIC_URL = f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}"
if PUBLIC_URL and not PUBLIC_URL.startswith("http"):
    PUBLIC_URL = "https://" + PUBLIC_URL

SECRET = hashlib.sha256(f"shiftflow:{BOT_TOKEN}".encode()).hexdigest()

bot = create_bot()
dp = create_dispatcher()
reminder_task: asyncio.Task | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global reminder_task
    log.info(f"🔌 PORT={PORT} | PUBLIC_URL={PUBLIC_URL or 'не задан'}")
    log.info(f"📁 webapp: {os.listdir(WEBAPP_DIR) if os.path.isdir(WEBAPP_DIR) else 'НЕ НАЙДЕНА'}")

    await init_db()
    log.info("✅ База данных готова")

    if PUBLIC_URL:
        await bot.set_webhook(
            url=f"{PUBLIC_URL}/webhook",
            secret_token=SECRET,
            drop_pending_updates=True,
            allowed_updates=["message", "callback_query"],
        )
        log.info(f"🔗 Webhook: {PUBLIC_URL}/webhook")
    else:
        log.info("⚠️ PUBLIC_URL нет — бот не будет получать сообщения")

    reminder_task = asyncio.create_task(reminder_loop(bot))

    yield

    if reminder_task:
        reminder_task.cancel()
    try:
        await bot.delete_webhook()
        await bot.session.close()
    except Exception:
        pass


app = FastAPI(title="ShiftFlow", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/webhook")
async def webhook(request: Request):
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token") != SECRET:
        log.warning("❌ Неверный secret_token")
        raise HTTPException(403, "Forbidden")
    data = await request.json()
    try:
        update = Update.model_validate(data, context={"bot": bot})
        await dp.feed_update(bot, update)
    except Exception:
        log.error("❌ Ошибка обработки апдейта:\n" + traceback.format_exc())
    return JSONResponse({"ok": True})


app.mount("/static", StaticFiles(directory=WEBAPP_DIR), name="static")


@app.get("/")
async def index():
    return FileResponse(os.path.join(WEBAPP_DIR, "index.html"), media_type="text/html")


@app.get("/app")
async def app_page():
    return FileResponse(os.path.join(WEBAPP_DIR, "index.html"), media_type="text/html")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")