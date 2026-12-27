import asyncio
import logging
import os
import re
import ssl
from urllib.parse import urlparse, parse_qs, urlunparse, quote, unquote

from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()
log = logging.getLogger("shiftflow.db")

DB_OK = False
DB_ERROR = ""

PLACEHOLDER = re.compile(
    r"(\[?\s*(your[-_ ]?(database[-_ ]?)?password|your[-_ ]?password|password\s*here|"
    r"insert[-_ ]?password|вставь[-_ ]?пароль)\s*\]?|<\s*your[^>]*>)",
    re.IGNORECASE,
)

_CONFIG_ERROR = ""
_engine = None
_factory = None
IS_SQLITE = True


class Base(DeclarativeBase):
    pass


def _quote_credentials(url: str) -> str:
    """Пароль с @ : / # ? ломает urlparse — кодируем логин и пароль отдельно."""
    if "://" not in url:
        return url
    scheme, rest = url.split("://", 1)
    if "@" not in rest:
        return url
    creds, hostpart = rest.rsplit("@", 1)
    if ":" in creds:
        user, pwd = creds.split(":", 1)
    else:
        user, pwd = creds, ""
    user = quote(unquote(user), safe="")
    pwd = quote(unquote(pwd), safe="")
    return f"{scheme}://{user}:{pwd}@{hostpart}"


def _prepare(url: str):
    if PLACEHOLDER.search(url):
        raise ValueError(
            "DATABASE_URL содержит шаблон вместо пароля. "
            "Замени [YOUR-PASSWORD] / [YOUR-DATABASE-PASSWORD] на реальный пароль базы "
            "и убери квадратные скобки."
        )

    url = _quote_credentials(url)

    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    parsed = urlparse(url)
    if not parsed.hostname:
        raise ValueError("DATABASE_URL без хоста — проверь строку подключения")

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
    if "pooler" in host or port == 6543 or params.get("pgbouncer", [""])[0] == "true":
        connect_args["statement_cache_size"] = 0

    clean = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return clean, connect_args


def _build():
    """Собирает движок. При ошибке конфигурации — заглушка, чтобы сервис всё равно стартовал."""
    global _engine, _factory, IS_SQLITE, _CONFIG_ERROR
    raw = (os.getenv("DATABASE_URL") or "sqlite+aiosqlite:///./shiftflow.db").strip()
    IS_SQLITE = raw.startswith("sqlite")
    _CONFIG_ERROR = ""

    if IS_SQLITE:
        _engine = create_async_engine(raw, echo=False)
    else:
        try:
            url, cargs = _prepare(raw)
            _engine = create_async_engine(
                url,
                echo=False,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=0,
                pool_timeout=15,
                pool_recycle=300,
                connect_args=cargs,
            )
        except Exception as e:
            _CONFIG_ERROR = str(e)
            log.error("❌ DATABASE_URL некорректен: %s", _CONFIG_ERROR)
            _engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)

    _factory = async_sessionmaker(_engine, expire_on_commit=False)


_build()


def async_session():
    """Совместимо со всеми вызовами `async with async_session() as s`."""
    return _factory()


def _current_engine():
    return _engine


# Совместимость со старым импортом `from database.db import engine`
class _EngineProxy:
    def __getattr__(self, name):
        return getattr(_engine, name)

    def begin(self):
        return _engine.begin()

    def connect(self):
        return _engine.connect()

    def dispose(self):
        return _engine.dispose()


engine = _EngineProxy()


def mark_down(reason: str = ""):
    global DB_OK, DB_ERROR
    if DB_OK:
        log.warning("⚠️ База помечена недоступной: %s", reason)
    DB_OK = False
    DB_ERROR = str(reason)[:300]


async def init_db():
    from database import models  # noqa: F401

    async with _engine.begin() as conn:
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
    global DB_OK, DB_ERROR
    if _CONFIG_ERROR:
        DB_OK = False
        DB_ERROR = _CONFIG_ERROR[:300]
        return False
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


async def reconfigure() -> bool:
    """Пересобирает движок из актуального окружения (после правки DATABASE_URL)."""
    global _engine
    old = _engine
    _build()
    if old is not _engine:
        try:
            await old.dispose()
        except Exception:
            pass
    return await try_init_db()


async def db_watchdog():
    delay = 60
    while True:
        try:
            await asyncio.sleep(delay if not DB_OK else 30)
            if not DB_OK:
                ok = await reconfigure()
                delay = 60 if ok else min(delay * 2, 600)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("db watchdog: %s", e)