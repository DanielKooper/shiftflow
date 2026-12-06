import os
import ssl
from urllib.parse import urlparse, parse_qs, urlunparse

from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()


def _prepare(url: str):
    """Готовит URL для asyncpg: меняет схему, вынимает sslmode/channel_binding."""
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    connect_args = {}

    sslmode = params.pop("sslmode", [None])[0]
    params.pop("channel_binding", None)  # asyncpg не поддерживает, просто убираем

    if sslmode in ("require", "prefer", "verify-ca", "verify-full"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ctx

    clean_url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return clean_url, connect_args


RAW_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./shiftflow.db")
IS_SQLITE = RAW_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_async_engine(RAW_URL, echo=False)
else:
    url, cargs = _prepare(RAW_URL)
    engine = create_async_engine(url, echo=False, pool_pre_ping=True, connect_args=cargs)

async_session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def init_db():
    """Создаёт таблицы и добавляет недостающие колонки."""
    from database import models  # noqa: F401  (регистрируем модели)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        def get_cols(sync_conn):
            insp = inspect(sync_conn)
            out = {}
            for t in ("users", "teams", "team_members", "shift_types", "shift_entries"):
                if insp.has_table(t):
                    out[t] = [c["name"] for c in insp.get_columns(t)]
            return out

        existing = await conn.run_sync(get_cols)

        if "users" in existing and "first_name" not in existing["users"]:
            await conn.execute(text("ALTER TABLE users ADD COLUMN first_name VARCHAR"))