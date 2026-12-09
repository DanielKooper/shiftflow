import asyncio
import logging
from datetime import date, timedelta

from aiogram.types import InlineKeyboardButton, WebAppInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import tzones
import worktime as wt
from database.db import async_session
from database.models import User, ShiftEntry, ShiftType
from bot.keyboards import inline, hours_text, get_webapp_url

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


async def tick(bot):
    async with async_session() as s:
        users = (await s.execute(select(User).where(User.reminder_enabled == True))).scalars().all()  # noqa: E712
        for u in users:
            try:
                now = tzones.now(u.timezone or "UTC")
                today = now.date()
                if u.last_reminded_on == today:
                    continue
                hh, mm = map(int, (u.reminder_time or "20:00").split(":"))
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
                rows = []
                url = get_webapp_url()
                if url:
                    rows.append([InlineKeyboardButton(text="🚀 Открыть приложение", web_app=WebAppInfo(url=url))])
                rows.append([InlineKeyboardButton(text="📅 Календарь", callback_data="cal:open")])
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