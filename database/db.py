import os
import ssl
from urllib.parse import urlparse, parse_qs, urlunparse
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()


def _normalize_url(url: str) -> tuple[str, dict]:
    """
    Нормализует DATABASE_URL для asyncpg:
    1. postgres:// -> postgresql+asyncpg://
    2. Обрабатывает sslmode через SSL-контекст
    3. Все остальные query-параметры (включая channel_binding) 
       передаёт через server_settings
    """
    connect_args = {}
    server_settings = {}
    
    # Меняем схему на asyncpg
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    
    # Парсим URL
    parsed = urlparse(url)
    query_params = parse_qs(parsed.query)
    
    # Обрабатываем sslmode отдельно
    sslmode = query_params.pop("sslmode", [None])[0]
    if sslmode in ("require", "prefer", "verify-ca", "verify-full"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = (sslmode == "verify-full")
        ctx.verify_mode = ssl.CERT_REQUIRED if sslmode in ("verify-ca", "verify-full") else ssl.CERT_NONE
        connect_args["ssl"] = ctx
    
    # Все остальные параметры (включая channel_binding) 
    # передаём через server_settings
    for key, values in query_params.items():
        if values:
            server_settings[key] = values[0]
    
    if server_settings:
        connect_args["server_settings"] = server_settings
    
    # Пересобираем URL БЕЗ query-параметров
    url = urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        "",  # params
        "",  # query — очищаем
        ""   # fragment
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