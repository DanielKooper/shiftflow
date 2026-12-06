import os

from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo,
)

BTN_CALENDAR = "📅 Мой календарь"
BTN_TEAMS = "👥 Мои команды"
BTN_SETTINGS = "⚙️ Настройки"
BTN_HELP = "❓ Помощь"


def get_webapp_url():
    url = os.getenv("PUBLIC_URL")
    if not url and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        url = f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}"
    if not url:
        return None
    url = url.strip().rstrip("/")
    if not url.startswith("https://"):
        return None
    return url


def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_CALENDAR), KeyboardButton(text=BTN_TEAMS)],
            [KeyboardButton(text=BTN_SETTINGS), KeyboardButton(text=BTN_HELP)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие...",
    )


def calendar_menu():
    rows = []
    url = get_webapp_url()
    if url:
        rows.append([InlineKeyboardButton(text="🚀 Открыть календарь", web_app=WebAppInfo(url=url))])
    rows.append([InlineKeyboardButton(text="📅 Календарь в чате", callback_data="open_calendar")])
    rows.append([InlineKeyboardButton(text="🎨 Типы смен", callback_data="shifts_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def inline(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)