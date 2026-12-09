import os
import ssl
from urllib.parse import urlparse, parse_qs, urlunparse

from dotenv import load_dotenv
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()


def _prepare(url: str):
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    connect_args = {}
    sslmode = params.pop("sslmode", [None])[0]
    params.pop("channel_binding", None)
    if sslmode in ("require", "prefer", "verify-ca", "verify-full"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ctx
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", "")), connect_args


RAW_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./shiftflow.db")
IS_SQLITE = RAW_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_async_engine(RAW_URL, echo=False)
else:
    _url, _cargs = _prepare(RAW_URL)
    engine = create_async_engine(_url, echo=False, pool_pre_ping=True, connect_args=_cargs)

async_session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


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
            # выходные не должны попадать в рабочее время
            await conn.execute(text(f"UPDATE shift_types SET is_rest = {true_lit} WHERE hours <= 0"))
            for word in ("выход", "отдых", "отсып", "отгул", "свобод"):
                await conn.execute(text(
                    f"UPDATE shift_types SET is_rest = {true_lit} "
                    f"WHERE LOWER(name) LIKE '%{word}%'"
                ))
            # обед не может быть длиннее смены
            await conn.execute(text(
                "UPDATE shift_types SET break_minutes = CAST(hours * 60 AS INTEGER) "
                "WHERE break_minutes > hours * 60"
            ))