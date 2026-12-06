import hashlib
import hmac
import json
import os
import time
from typing import Optional
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException, Query

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"
MAX_AUTH_AGE = 60 * 60 * 24  # 24 часа


def validate_init_data(init_data: str) -> dict:
    """Проверка подписи Telegram WebApp initData."""
    if not BOT_TOKEN:
        raise HTTPException(status_code=500, detail="BOT_TOKEN не настроен")

    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    except Exception:
        raise HTTPException(status_code=401, detail="Некорректный initData")

    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise HTTPException(status_code=401, detail="Нет подписи initData")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise HTTPException(status_code=401, detail="Неверная подпись initData")

    auth_date = int(pairs.get("auth_date", 0))
    if time.time() - auth_date > MAX_AUTH_AGE:
        raise HTTPException(status_code=401, detail="initData устарел, открой приложение заново")

    return json.loads(pairs.get("user", "{}"))


async def get_current_user_id(
    x_telegram_init_data: Optional[str] = Header(default=None),
    user_id: Optional[int] = Query(default=None),
) -> int:
    """Возвращает проверенный Telegram ID пользователя."""
    if x_telegram_init_data:
        user = validate_init_data(x_telegram_init_data)
        uid = user.get("id")
        if not uid:
            raise HTTPException(status_code=401, detail="Нет user.id в initData")
        return int(uid)

    # Локальная отладка в браузере (без Telegram)
    if DEV_MODE and user_id:
        return int(user_id)

    raise HTTPException(status_code=401, detail="Открой приложение через Telegram")