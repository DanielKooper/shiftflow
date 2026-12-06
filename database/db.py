import os
import ssl
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()


def _normalize_url(url: str) -> tuple[str, dict]:
    """
    Нормализует DATABASE_URL для asyncpg:
    1. postgres:// -> postgresql+asyncpg://
    2. Извлекает sslmode из query-параметров
    3. Возвращает (чистый URL, kwargs для engine)
    """
    connect_args = {}
    
    # Меняем схему на asyncpg
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    
    # Парсим URL и извлекаем sslmode
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query)
    
    sslmode = query_params.pop("sslmode", [None])[0]
    
    # Если sslmode=require или prefer — включаем SSL
    if sslmode in ("require", "prefer", "verify-ca", "verify-full"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE  # Для Neon можно отключить проверку
        connect_args["ssl"] = ctx
    
    # Пересобираем URL без sslmode
    new_query = urlencode(query_params, doseq=True)
    url = urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        parsed.params,
        new_query,
        parsed.fragment
    ))
    
    return url, connect_args


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./shiftflow.db")
IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine_url = DATABASE_URL
    engine_kwargs = {"echo": False}
else:
    engine_url, connect_args = _normalize_url(DATABASE_URL)
    engine_kwargs = {
        "echo": False,
        "pool_pre_ping": True,
        "connect_args": connect_args
    }

engine = create_async_engine(engine_url, **engine_kwargs)
async_session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass