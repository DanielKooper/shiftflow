import asyncio
import hashlib
import logging
import os
import traceback
from contextlib import asynccontextmanager

import aiohttp
import uvicorn
from aiogram.types import Update
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from api.routes import router as api_router
from bot.core import create_bot, create_dispatcher
from bot.reminders import reminder_loop, tick
from database.db import init_db

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("shiftflow")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEBAPP_DIR = os.path.join(BASE_DIR, "webapp")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# Render отдаёт PORT (по умолчанию 10000), Railway — 8080. Читаем из окружения.
PORT = int(os.getenv("PORT", "10000"))


def resolve_public_url() -> str:
    url = (os.getenv("PUBLIC_URL") or "").strip()
    if not url:
        url = (os.getenv("RENDER_EXTERNAL_URL") or "").strip()
    if not url and os.getenv("RENDER_EXTERNAL_HOSTNAME"):
        url = f"https://{os.getenv('RENDER_EXTERNAL_HOSTNAME')}"
    if not url and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        url = f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}"
    url = url.rstrip("/")
    if url and not url.startswith("http"):
        url = "https://" + url
    return url


PUBLIC_URL = resolve_public_url()
KEEP_ALIVE = os.getenv("KEEP_ALIVE", "true").lower() == "true"
KEEP_ALIVE_MINUTES = max(5, int(os.getenv("KEEP_ALIVE_MINUTES", "10")))

SECRET = hashlib.sha256(f"shiftflow:{BOT_TOKEN}".encode()).hexdigest()
CRON_KEY = (os.getenv("CRON_SECRET") or "").strip() or hashlib.sha256(f"cron:{BOT_TOKEN}".encode()).hexdigest()[:32]

bot = create_bot()
dp = create_dispatcher()

tasks: list[asyncio.Task] = []


async def keep_alive_loop():
    """Render free засыпает без трафика — пингуем себя, чтобы бот не молчал."""
    url = f"{PUBLIC_URL}/health"
    log.info(f"💓 Keep-alive каждые {KEEP_ALIVE_MINUTES} мин → {url}")
    while True:
        try:
            await asyncio.sleep(KEEP_ALIVE_MINUTES * 60)
            timeout = aiohttp.ClientTimeout(total=25)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as resp:
                    log.info(f"💓 keep-alive {resp.status}")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("keep-alive: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info(f"🔌 PORT={PORT}")
    log.info(f"🌐 PUBLIC_URL={PUBLIC_URL or 'не задан'}")
    log.info(f"📁 webapp: {os.listdir(WEBAPP_DIR) if os.path.isdir(WEBAPP_DIR) else 'НЕ НАЙДЕНА'}")

    await init_db()
    log.info("✅ База данных готова")

    if PUBLIC_URL:
        await bot.set_webhook(
            url=f"{PUBLIC_URL}/webhook",
            secret_token=SECRET,
            drop_pending_updates=False,   # сообщения, отправленные во время сна, дойдут после пробуждения
            allowed_updates=["message", "callback_query"],
            max_connections=20,
        )
        log.info(f"🔗 Webhook: {PUBLIC_URL}/webhook")
        log.info(f"⏰ Cron-напоминания: {PUBLIC_URL}/cron/reminders?key={CRON_KEY}")
    else:
        log.warning("⚠️ Публичный URL не определён — Telegram не сможет доставлять сообщения")

    tasks.append(asyncio.create_task(reminder_loop(bot)))
    if PUBLIC_URL and KEEP_ALIVE:
        tasks.append(asyncio.create_task(keep_alive_loop()))

    yield

    for t in tasks:
        t.cancel()
    for t in tasks:
        try:
            await t
        except (asyncio.CancelledError, Exception):
            pass
    # Webhook НЕ удаляем: при рестарте/сне Telegram повторит доставку и разбудит сервис.
    try:
        await bot.session.close()
    except Exception:
        pass
    log.info("🛑 Остановлено (webhook сохранён)")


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
    return {"status": "ok", "public_url": PUBLIC_URL or None}


@app.head("/health")
async def health_head():
    return PlainTextResponse("")


@app.get("/")
async def index():
    return FileResponse(os.path.join(WEBAPP_DIR, "index.html"), media_type="text/html")


@app.get("/app")
async def app_page():
    return FileResponse(os.path.join(WEBAPP_DIR, "index.html"), media_type="text/html")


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


@app.api_route("/cron/reminders", methods=["GET", "POST"])
async def cron_reminders(request: Request, key: str = ""):
    supplied = key or request.headers.get("X-Cron-Key", "")
    if supplied != CRON_KEY:
        raise HTTPException(403, "Forbidden")
    await tick(bot)
    return {"ok": True}


app.mount("/static", StaticFiles(directory=WEBAPP_DIR), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")