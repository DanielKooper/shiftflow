import os

from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo,
)

from worktime import fmt as hours_text, net, gross, is_rest, summary, fmt_minutes, end_time  # noqa: F401

BTN_CALENDAR = "📅 Мой календарь"
BTN_TEAMS = "👥 Мои команды"
BTN_STATS = "📊 Статистика"
BTN_SETTINGS = "⚙️ Настройки"
BTN_HELP = "❓ Помощь"


def get_webapp_url():
    """Render: RENDER_EXTERNAL_URL / RENDER_EXTERNAL_HOSTNAME. Railway — legacy fallback."""
    url = (os.getenv("PUBLIC_URL") or "").strip()
    if not url:
        url = (os.getenv("RENDER_EXTERNAL_URL") or "").strip()
    if not url and os.getenv("RENDER_EXTERNAL_HOSTNAME"):
        url = f"https://{os.getenv('RENDER_EXTERNAL_HOSTNAME')}"
    if not url and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        url = f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}"
    if not url:
        return None
    url = url.strip().rstrip("/")
    if not url.startswith("http"):
        url = "https://" + url
    return url if url.startswith("https://") else None


def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_CALENDAR), KeyboardButton(text=BTN_TEAMS)],
            [KeyboardButton(text=BTN_STATS), KeyboardButton(text=BTN_SETTINGS)],
            [KeyboardButton(text=BTN_HELP)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие...",
    )


def calendar_menu():
    rows = []
    url = get_webapp_url()
    if url:
        rows.append([InlineKeyboardButton(text="🚀 Открыть приложение", web_app=WebAppInfo(url=url))])
    rows.append([InlineKeyboardButton(text="📅 Календарь в чате", callback_data="cal:open")])
    rows.append([InlineKeyboardButton(text="🎨 Типы смен", callback_data="sh:menu")])
    rows.append([InlineKeyboardButton(text="🔁 Автопаттерны", callback_data="st:pat")])
    rows.append([InlineKeyboardButton(text="📊 Часы за месяц", callback_data="stat:today")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def inline(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def webapp_row(text="🚀 Открыть приложение"):
    url = get_webapp_url()
    return [InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))] if url else []