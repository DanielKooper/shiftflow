import asyncio
import logging
import time
from datetime import date, timedelta

from aiogram.types import InlineKeyboardButton, WebAppInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import tzones
import worktime as wt
from database import db as dbmod
from database.db import async_session
from database.models import User, ShiftEntry, ShiftType
from bot.keyboards import inline, hours_text, get_webapp_url

log = logging.getLogger("shiftflow.reminders")

WD = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

# Кэш списка получателей: без него планировщик будил бы Neon каждую минуту
# и сжигал compute-часы бесплатного тарифа.
CACHE_TTL = 1800
_users: list[dict] = []
_cached_at = 0.0


def _invalidate_cache():
    global _cached_at
    _cached_at = 0.0


async def _load_users(force: bool = False) -> list[dict]:
    global _users, _cached_at
    if not force and _users and time.time() - _cached_at < CACHE_TTL:
        return _users
    if not dbmod.DB_OK:
        return _users
    try:
        async with async_session() as s:
            rows = (await s.execute(select(User).where(User.reminder_enabled == True))).scalars().all()  # noqa: E712
            _users = [{
                "id": u.tg_id,
                "tz": u.timezone or "UTC",
                "time": u.reminder_time or "20:00",
                "last": u.last_reminded_on,
            } for u in rows]
            _cached_at = time.time()
    except Exception as e:
        dbmod.mark_down(str(e))
    return _users


async def reminder_text(session: AsyncSession, user: User, target: date) -> str:
    row = (await session.execute(
        select(ShiftEntry, ShiftType)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .where(ShiftEntry.user_id == user.tg_id, ShiftEntry.date == target)
    )).first()

    head = f"🔔 <b>Завтра, {target.strftime('%d.%m')} ({WD[target.weekday()]})</b>\n\n"
    if not row:
        upcoming = (await session.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id == user.tg_id,
                   ShiftEntry.date > target,
                   ShiftEntry.date <= target + timedelta(days=7))
            .order_by(ShiftEntry.date)
        )).first()
        text = head + "🌴 Смена не отмечена — свободный день.\n"
        if upcoming:
            e, t = upcoming
            text += f"\nБлижайшая: {t.emoji} {t.name} — {e.date.strftime('%d.%m')}"
        return text

    _, t = row
    if wt.is_rest(t):
        return head + f"{t.emoji} <b>{t.name}</b> — отдыхай, в часы не идёт.\n"

    text = head + f"{t.emoji} <b>{t.name}</b>\n"
    text += f"⏱ Рабочих часов: <b>{hours_text(wt.net(t))}</b>\n"
    if wt.break_hours(t):
        text += f"🍽 Обед: {wt.fmt_minutes(t.break_minutes)} (не считается)\n"
    if t.start_time:
        text += f"🕒 Начало: <b>{t.start_time}</b>\n"
        end = wt.end_time(t)
        if end:
            text += f"🏁 Окончание: <b>{end}</b>\n"
    return text


async def tick(bot, force: bool = False):
    if not dbmod.DB_OK:
        return
    users = await _load_users(force=force)
    if not users:
        return

    for item in users:
        try:
            now = tzones.now(item["tz"])
            today = now.date()
            if item["last"] == today:
                continue
            hh, mm = map(int, item["time"].split(":"))
            if now.hour * 60 + now.minute < hh * 60 + mm:
                continue

            async with async_session() as s:
                u = (await s.execute(select(User).where(User.tg_id == item["id"]))).scalar_one_or_none()
                if not u or not u.reminder_enabled or u.last_reminded_on == today:
                    item["last"] = today
                    continue

                tomorrow = today + timedelta(days=1)
                has_tomorrow = (await s.execute(
                    select(ShiftEntry.id).where(ShiftEntry.user_id == u.tg_id, ShiftEntry.date == tomorrow)
                )).first()
                if not has_tomorrow:
                    soon = (await s.execute(
                        select(ShiftEntry.id).where(ShiftEntry.user_id == u.tg_id,
                                                    ShiftEntry.date > tomorrow,
                                                    ShiftEntry.date <= tomorrow + timedelta(days=7))
                    )).first()
                    if not soon:
                        u.last_reminded_on = today
                        await s.commit()
                        item["last"] = today
                        continue

                text = await reminder_text(s, u, tomorrow)
                rows = []
                url = get_webapp_url()
                if url:
                    rows.append([InlineKeyboardButton(text="🚀 Открыть приложение", web_app=WebAppInfo(url=url))])
                rows.append([InlineKeyboardButton(text="📅 Календарь", callback_data="cal:open")])
                await bot.send_message(u.tg_id, text, reply_markup=inline(rows))
                u.last_reminded_on = today
                await s.commit()
                item["last"] = today
        except Exception as e:
            if "quota" in str(e).lower():
                dbmod.mark_down(str(e))
                return
            log.warning("reminder failed for %s: %s", item["id"], e)


def _next_delay() -> int:
    """Спим до ближайшего напоминания. Нет получателей — спим полчаса, БД не трогаем."""
    if not _users:
        return CACHE_TTL
    best = CACHE_TTL
    for item in _users:
        try:
            now = tzones.now(item["tz"])
            hh, mm = map(int, item["time"].split(":"))
            target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            delta = (target - now).total_seconds()
            if item["last"] == now.date() or delta < 0:
                delta += 86400
            best = min(best, max(60, int(delta)))
        except Exception:
            continue
    return max(60, min(best, CACHE_TTL))


async def reminder_loop(bot):
    log.info("🔔 Планировщик напоминаний запущен (экономный режим)")
    while True:
        try:
            await tick(bot)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("reminder loop: %s", e)
        await asyncio.sleep(_next_delay())