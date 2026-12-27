"""Единый источник публичного адреса и подсказок по ошибкам БД."""

import logging
import os

log = logging.getLogger("shiftflow.runtime")

LEGACY_HOSTS = ("up.railway.app", "railway.app")


def _clean(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url and not url.startswith("http"):
        url = "https://" + url
    return url


def on_render() -> bool:
    return bool(os.getenv("RENDER_EXTERNAL_URL") or os.getenv("RENDER_EXTERNAL_HOSTNAME"))


def render_url() -> str:
    url = _clean(os.getenv("RENDER_EXTERNAL_URL"))
    if not url and os.getenv("RENDER_EXTERNAL_HOSTNAME"):
        url = _clean(f"https://{os.getenv('RENDER_EXTERNAL_HOSTNAME')}")
    return url


def public_url() -> str:
    """Render-адрес важнее устаревшего PUBLIC_URL от Railway."""
    explicit = _clean(os.getenv("PUBLIC_URL"))
    render = render_url()

    if on_render():
        if explicit and any(h in explicit for h in LEGACY_HOSTS):
            log.warning("⚠️ PUBLIC_URL указывает на Railway (%s) — игнорирую, использую %s", explicit, render)
            return render
        return explicit or render

    if explicit:
        return explicit
    if render:
        return render
    if os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        return _clean(f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}")
    return ""


def db_hint(error: str) -> str:
    e = (error or "").lower()
    if not e:
        return ""
    if "tenant/user" in e or "enotfound" in e:
        return ("Supabase не узнаёт проект: в DATABASE_URL неверный project-ref или регион pooler. "
                "Скопируй строку заново: Supabase → Connect → Session pooler (порт 5432), "
                "логин вида postgres.ТОЧНЫЙ_REF, хост вида aws-0-REGION.pooler.supabase.com. "
                "Проверь также, что проект не в статусе Paused.")
    if "quota" in e or "insufficientresources" in e:
        return ("Исчерпан бесплатный лимит Neon (compute hours). Дождись сброса периода "
                "или переключи DATABASE_URL на Supabase.")
    if "password authentication failed" in e or "invalid password" in e:
        return "Неверный пароль БД. Supabase → Settings → Database → Reset database password, затем обнови DATABASE_URL."
    if "шаблон" in e or "your-password" in e or "your_password" in e or "ipv4 or ipv6" in e:
        return "В DATABASE_URL остался шаблон [YOUR-PASSWORD]. Подставь реальный пароль без квадратных скобок."
    if "getaddrinfo" in e or "name or service not known" in e or "nodename nor servname" in e:
        return "Хост БД не резолвится — опечатка в адресе. Direct-подключение Supabase (db.xxx.supabase.co) работает только по IPv6, используй Session pooler."
    if "timeout" in e or "timed out" in e:
        return "Таймаут соединения: проект БД приостановлен (Paused) или неверный порт. Разбуди проект в дашборде."
    if "ssl" in e:
        return "Добавь ?sslmode=require в конец DATABASE_URL."
    if "too many connections" in e or "max_clients" in e:
        return "Лимит подключений БД. Используй Session pooler Supabase (порт 5432)."
    return ""