import asyncio
import logging
import os
import ssl
from urllib.parse import urlparse, parse_qs, urlunparse

from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()
log = logging.getLogger("shiftflow.db")

DB_OK = False
DB_ERROR = ""


def _prepare(url: str):
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    connect_args = {"timeout": 15, "command_timeout": 25}

    sslmode = params.pop("sslmode", [None])[0]
    params.pop("channel_binding", None)
    if sslmode in ("require", "prefer", "verify-ca", "verify-full"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ctx

    host = (parsed.hostname or "").lower()
    port = parsed.port or 5432
    # PgBouncer / Supabase pooler не дружит с prepared statements asyncpg
    if "pooler" in host or port == 6543 or params.get("pgbouncer", [""])[0] == "true":
        connect_args["statement_cache_size"] = 0

    clean = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return clean, connect_args


RAW_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./shiftflow.db")
IS_SQLITE = RAW_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_async_engine(RAW_URL, echo=False)
else:
    _url, _cargs = _prepare(RAW_URL)
    engine = create_async_engine(
        _url,
        echo=False,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=0,
        pool_timeout=15,
        pool_recycle=300,
        connect_args=_cargs,
    )

async_session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def mark_down(reason: str = ""):
    global DB_OK, DB_ERROR
    if DB_OK:
        log.warning("⚠️ База помечена недоступной: %s", reason)
    DB_OK = False
    DB_ERROR = str(reason)[:300]


async def init_db():
    from database import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        def existing_cols(sync_conn):
            insp = inspect(sync_conn)
            out = {}
            for t in ("users", "teams", "team_members", "shift_types", "shift_entries", "patterns"):
                if insp.has_table(t):
                    out[t] = [c["name"] for c in insp.get_columns(t)]
            return out

        cols = await conn.run_sync(existing_cols)
        false_lit = "0" if IS_SQLITE else "FALSE"
        true_lit = "1" if IS_SQLITE else "TRUE"

        wanted = {
            "users": [
                ("first_name", "VARCHAR"),
                ("week_start", "INTEGER DEFAULT 1"),
                ("reminder_enabled", f"BOOLEAN DEFAULT {false_lit}"),
                ("reminder_time", "VARCHAR DEFAULT '20:00'"),
                ("last_reminded_on", "DATE"),
            ],
            "shift_types": [
                ("hours", "FLOAT DEFAULT 0"),
                ("break_minutes", "INTEGER DEFAULT 0"),
                ("is_rest", f"BOOLEAN DEFAULT {false_lit}"),
                ("start_time", "VARCHAR"),
            ],
        }
        for table, items in wanted.items():
            if table not in cols:
                continue
            for name, ddl in items:
                if name not in cols[table]:
                    await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))

        if "shift_types" in cols:
            await conn.execute(text("UPDATE shift_types SET hours = 0 WHERE hours IS NULL"))
            await conn.execute(text("UPDATE shift_types SET break_minutes = 0 WHERE break_minutes IS NULL"))
            await conn.execute(text(f"UPDATE shift_types SET is_rest = {true_lit} WHERE hours <= 0"))
            for word in ("выход", "отдых", "отсып", "отгул", "свобод"):
                await conn.execute(text(
                    f"UPDATE shift_types SET is_rest = {true_lit} WHERE LOWER(name) LIKE '%{word}%'"
                ))
            await conn.execute(text(
                "UPDATE shift_types SET break_minutes = CAST(hours * 60 AS INTEGER) "
                "WHERE break_minutes > hours * 60"
            ))


async def try_init_db() -> bool:
    """Пробует поднять схему. Никогда не бросает — сервис должен стартовать в любом случае."""
    global DB_OK, DB_ERROR
    try:
        await init_db()
        DB_OK = True
        DB_ERROR = ""
        log.info("✅ База данных готова")
        return True
    except Exception as e:
        DB_OK = False
        DB_ERROR = f"{type(e).__name__}: {e}"[:300]
        log.error("❌ База недоступна: %s", DB_ERROR)
        return False


async def db_watchdog():
    """Переподключается только когда база помечена недоступной — в норме нулевая нагрузка."""
    delay = 60
    while True:
        try:
            await asyncio.sleep(delay if not DB_OK else 30)
            if not DB_OK:
                ok = await try_init_db()
                delay = 60 if ok else min(delay * 2, 600)
                if ok:
                    delay = 60
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("db watchdog: %s", e)