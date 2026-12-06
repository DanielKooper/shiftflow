import hashlib
import hmac
import json
import os
import time
from typing import Optional
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException, Query

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"
MAX_AGE = 86400


def validate(init_data: str) -> dict:
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", None)
    if not received:
        raise HTTPException(401, "Нет подписи")

    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calc, received):
        raise HTTPException(401, "Неверная подпись")

    if time.time() - int(pairs.get("auth_date", 0)) > MAX_AGE:
        raise HTTPException(401, "Устарело, открой заново")

    return json.loads(pairs.get("user", "{}"))


async def get_uid(
    x_telegram_init_data: Optional[str] = Header(default=None),
    user_id: Optional[int] = Query(default=None),
) -> int:
    if x_telegram_init_data:
        user = validate(x_telegram_init_data)
        if not user.get("id"):
            raise HTTPException(401, "Нет user.id")
        return int(user["id"])
    if DEV_MODE and user_id:
        return int(user_id)
    raise HTTPException(401, "Открой через Telegram")