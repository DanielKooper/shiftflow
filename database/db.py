import os
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()


def _normalize_url(url: str) -> str:
    """Railway отдаёт postgresql://..., а SQLAlchemy нужен драйвер asyncpg."""
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


DATABASE_URL = _normalize_url(
    os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./shiftflow.db")
)

IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine_kwargs = {"echo": False, "pool_pre_ping": True}
if IS_SQLITE:
    engine_kwargs = {"echo": False}

# Если БД доступна только через публичный прокси Railway — включи DB_SSL=true
if not IS_SQLITE and os.getenv("DB_SSL", "false").lower() == "true":
    import ssl
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    engine_kwargs["connect_args"] = {"ssl": ctx}

engine = create_async_engine(DATABASE_URL, **engine_kwargs)
async_session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass