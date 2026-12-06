import asyncio
import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import tzones
from database.db import async_session
from database.models import User, ShiftEntry, ShiftType
from bot.keyboards import inline, hours_text

log = logging.getLogger("shiftflow.reminders")

WD = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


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
    if t.is_rest:
        return head + f"{t.emoji} <b>{t.name}</b> — отдыхай, часов не считаем.\n"

    text = head + f"{t.emoji} <b>{t.name}</b>\n"
    text += f"⏱ Длительность: <b>{hours_text(t.hours)}</b>\n"
    if t.start_time:
        text += f"🕒 Начало: <b>{t.start_time}</b>\n"
        try:
            h, m = map(int, t.start_time.split(":"))
            total = h * 60 + m + int(round(float(t.hours or 0) * 60))
            text += f"🏁 Окончание: <b>{(total // 60) % 24:02d}:{total % 60:02d}</b>"
            if total >= 24 * 60:
                text += " (следующего дня)"
            text += "\n"
        except Exception:
            pass
    return text


async def tick(bot):
    async with async_session() as s:
        users = (await s.execute(select(User).where(User.reminder_enabled == True))).scalars().all()  # noqa: E712
        for u in users:
            try:
                tz = u.timezone or "UTC"
                now = tzones.now(tz)
                today = now.date()
                if u.last_reminded_on == today:
                    continue
                target_hhmm = u.reminder_time or "20:00"
                hh, mm = map(int, target_hhmm.split(":"))
                if now.hour * 60 + now.minute < hh * 60 + mm:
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
                        continue

                text = await reminder_text(s, u, tomorrow)
                from bot.keyboards import get_webapp_url
                rows = [[
                    __import__("aiogram").types.InlineKeyboardButton(text="📅 Календарь", callback_data="open_calendar")
                ]]
                url = get_webapp_url()
                if url:
                    from aiogram.types import InlineKeyboardButton, WebAppInfo
                    rows.insert(0, [InlineKeyboardButton(text="🚀 Открыть приложение", web_app=WebAppInfo(url=url))])
                await bot.send_message(u.tg_id, text, reply_markup=inline(rows))
                u.last_reminded_on = today
                await s.commit()
            except Exception as e:
                log.warning("reminder failed for %s: %s", u.tg_id, e)


async def reminder_loop(bot):
    log.info("🔔 Планировщик напоминаний запущен")
    while True:
        try:
            await tick(bot)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("reminder loop: %s", e)
        await asyncio.sleep(60)