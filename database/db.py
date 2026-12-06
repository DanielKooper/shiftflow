import os
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()

# Берем DATABASE_URL из .env (для Railway). Если нет — fallback на SQLite для локальной разработки.
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./shiftflow.db")

engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass