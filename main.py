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
from database import db as dbmod

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("shiftflow")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEBAPP_DIR = os.path.join(BASE_DIR, "webapp")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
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
KEEP_ALIVE_MINUTES = max(5, int(os.getenv("KEEP_ALIVE_MINUTES", "12")))

SECRET = hashlib.sha256(f"shiftflow:{BOT_TOKEN}".encode()).hexdigest()
CRON_KEY = (os.getenv("CRON_SECRET") or "").strip() or hashlib.sha256(f"cron:{BOT_TOKEN}".encode()).hexdigest()[:32]

bot = create_bot()
dp = create_dispatcher()
tasks: list[asyncio.Task] = []


async def keep_alive_loop():
    url = f"{PUBLIC_URL}/health"
    log.info(f"💓 Keep-alive каждые {KEEP_ALIVE_MINUTES} мин → {url} (без обращения к БД)")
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

    await dbmod.try_init_db()
    if not dbmod.DB_OK:
        log.warning("⏳ Стартуем без БД, watchdog будет переподключаться в фоне")

    if PUBLIC_URL:
        try:
            await bot.set_webhook(
                url=f"{PUBLIC_URL}/webhook",
                secret_token=SECRET,
                drop_pending_updates=False,
                allowed_updates=["message", "callback_query"],
                max_connections=20,
            )
            log.info(f"🔗 Webhook: {PUBLIC_URL}/webhook")
            log.info(f"⏰ Cron: {PUBLIC_URL}/cron/reminders?key={CRON_KEY}")
        except Exception as e:
            log.error("Не удалось установить webhook: %s", e)
    else:
        log.warning("⚠️ Публичный URL не определён")

    tasks.append(asyncio.create_task(dbmod.db_watchdog()))
    tasks.append(asyncio.create_task(reminder_loop(bot)))
    if PUBLIC_URL and KEEP_ALIVE:
        tasks.append(asyncio.create_task(keep_alive_loop()))

    yield

    for t in tasks:
        t.cancel()
    for t in tasks:
        try:
            await t
        except BaseException:
            pass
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


@app.middleware("http")
async def db_guard(request: Request, call_next):
    if request.url.path.startswith("/api/") and not dbmod.DB_OK:
        return JSONResponse(
            {"detail": "База данных временно недоступна. Проверь лимиты Neon или смени DATABASE_URL.",
             "db_error": dbmod.DB_ERROR},
            status_code=503,
        )
    try:
        return await call_next(request)
    except Exception as e:
        if "quota" in str(e).lower() or "InsufficientResources" in type(e).__name__:
            dbmod.mark_down(str(e))
            return JSONResponse({"detail": "Превышен лимит базы данных", "db_error": dbmod.DB_ERROR}, status_code=503)
        raise


app.include_router(api_router)


@app.get("/health")
async def health():
    return {"status": "ok", "db": "ok" if dbmod.DB_OK else "unavailable",
            "db_error": dbmod.DB_ERROR or None, "public_url": PUBLIC_URL or None}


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
    if not dbmod.DB_OK:
        return {"ok": False, "db": "unavailable"}
    await tick(bot, force=True)
    return {"ok": True}


app.mount("/static", StaticFiles(directory=WEBAPP_DIR), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")