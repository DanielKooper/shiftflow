import calendar
from datetime import date

from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardButton
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

import worktime as wt
from database.models import ShiftType, ShiftEntry, Team, TeamMember, User
from bot.keyboards import inline, hours_text

router = Router()

MONTHS_RU = ["", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
             "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]


def month_bounds(y, m):
    return date(y, m, 1), (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1))


def build_grid(y, m, marks, mode, team_id=0, week=1):
    rows = [
        [InlineKeyboardButton(text="◀️", callback_data=f"cal:nav:{y}:{m}:-1:{mode}:{team_id}"),
         InlineKeyboardButton(text=f"{MONTHS_RU[m]} {y}", callback_data="cal:noop"),
         InlineKeyboardButton(text="▶️", callback_data=f"cal:nav:{y}:{m}:1:{mode}:{team_id}")],
    ]
    if mode == "personal":
        rows.append([InlineKeyboardButton(text="👥 Календарь команды", callback_data=f"cal:pick:{y}:{m}")])
    else:
        rows.append([InlineKeyboardButton(text="👤 Мой календарь", callback_data=f"cal:nav:{y}:{m}:0:personal:0")])

    names = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
    start = 0 if week == 1 else 6
    rows.append([InlineKeyboardButton(text=names[(start + i) % 7], callback_data="cal:noop") for i in range(7)])

    for w in calendar.Calendar(firstweekday=start).monthdayscalendar(y, m):
        row = []
        for d in w:
            if d == 0:
                row.append(InlineKeyboardButton(text=" ", callback_data="cal:noop"))
                continue
            mark = marks.get(date(y, m, d), "")
            cb = f"cal:day:{y}:{m}:{d}" if mode == "personal" else f"cal:tday:{y}:{m}:{d}:{team_id}"
            row.append(InlineKeyboardButton(text=f"{d}{mark}", callback_data=cb))
        rows.append(row)

    if mode == "personal":
        rows.append([InlineKeyboardButton(text="📊 Часы за месяц", callback_data=f"stat:{y}:{m}:0")])
    rows.append([InlineKeyboardButton(text="🔙 В меню", callback_data="menu:main")])
    return inline(rows)


async def render(callback: CallbackQuery, y, m, session: AsyncSession, mode="personal", team_id=0):
    uid = callback.from_user.id
    start, end = month_bounds(y, m)
    u = (await session.execute(select(User).where(User.tg_id == uid))).scalar_one_or_none()
    week = u.week_start if u and u.week_start is not None else 1

    if mode == "personal":
        rows = (await session.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id == uid, ShiftEntry.date >= start, ShiftEntry.date < end)
        )).all()
        marks = {e.date: t.emoji for e, t in rows}
        net = sum(wt.net(t) for _, t in rows)
        work = sum(1 for _, t in rows if not wt.is_rest(t))
        rest = sum(1 for _, t in rows if wt.is_rest(t))
        text = (f"📅 <b>Мой календарь</b>\n"
                f"⏱ {hours_text(net)} рабочих · 🧑‍🏭 {work} смен · 🌴 {rest} вых\n\n"
                "Нажми на день, чтобы отметить смену:")
        kb = build_grid(y, m, marks, "personal", week=week)
    else:
        team = (await session.execute(select(Team).where(Team.id == team_id))).scalar_one_or_none()
        if not team:
            await callback.answer("Команда не найдена", show_alert=True)
            return
        members = (await session.execute(
            select(User.tg_id).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team_id)
        )).scalars().all()
        rows = (await session.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id.in_(members), ShiftEntry.date >= start, ShiftEntry.date < end)
        )).all()
        marks = {}
        for e, t in rows:
            marks[e.date] = marks.get(e.date, "") + t.emoji
        net = sum(wt.net(t) for _, t in rows)
        text = f"👥 <b>{team.name}</b>\n⏱ {hours_text(net)} рабочих у всей команды\n\nСмены участников:"
        kb = build_grid(y, m, marks, "team", team_id, week=week)

    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("cal:"))
async def cal_dispatch(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    args = parts[2:]
    uid = callback.from_user.id

    def num(i, default=None):
        try:
            return int(args[i])
        except (IndexError, ValueError):
            return default

    if action == "noop":
        await callback.answer()
        return

    if action == "open":
        t = date.today()
        await render(callback, t.year, t.month, session)
        return

    if action == "nav":
        y, m, delta = num(0), num(1), num(2, 0)
        mode = args[3] if len(args) > 3 else "personal"
        tid = num(4, 0)
        if y is None or m is None:
            await callback.answer("Некорректные данные", show_alert=True)
            return
        m += delta
        if m < 1:
            m, y = 12, y - 1
        elif m > 12:
            m, y = 1, y + 1
        await render(callback, y, m, session, mode, tid)
        return

    if action == "pick":
        y, m = num(0), num(1)
        if y is None or m is None:
            await callback.answer("Некорректные данные", show_alert=True)
            return
        tms = (await session.execute(
            select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
        )).scalars().all()
        if not tms:
            await callback.answer("Сначала создай команду в «👥 Мои команды»", show_alert=True)
            return
        if len(tms) == 1:
            await render(callback, y, m, session, "team", tms[0].id)
            return
        rows = [[InlineKeyboardButton(text=f"👥 {t.name}", callback_data=f"cal:tsel:{t.id}:{y}:{m}")] for t in tms]
        rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"cal:nav:{y}:{m}:0:personal:0")])
        await callback.message.edit_text("Выбери команду:", reply_markup=inline(rows))
        await callback.answer()
        return

    if action == "tsel":
        tid, y, m = num(0), num(1), num(2)
        if None in (tid, y, m):
            await callback.answer("Некорректные данные", show_alert=True)
            return
        await render(callback, y, m, session, "team", tid)
        return

    if action == "day":
        y, m, d = num(0), num(1), num(2)
        if None in (y, m, d):
            await callback.answer("Некорректные данные", show_alert=True)
            return
        try:
            selected = date(y, m, d)
        except ValueError:
            await callback.answer("Некорректная дата", show_alert=True)
            return
        types = (await session.execute(
            select(ShiftType).where(ShiftType.user_id == uid).order_by(ShiftType.id))).scalars().all()
        if not types:
            await callback.answer("Сначала создай смену", show_alert=True)
            return
        current = (await session.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id == uid, ShiftEntry.date == selected)
        )).first()

        head = f"📅 <b>{selected.strftime('%d.%m.%Y')}</b>\n\n"
        rows = []
        if current:
            t = current[1]
            head += f"Сейчас: {t.emoji} <b>{t.name}</b> · {wt.summary(t)}\n\n"
            rows.append([InlineKeyboardButton(text="🗑 Убрать смену", callback_data=f"cal:del:{y}:{m}:{d}")])
        head += "Выбери смену:"
        for t in types:
            label = "🌴 вых" if wt.is_rest(t) else hours_text(wt.net(t))
            rows.append([InlineKeyboardButton(text=f"{t.emoji} {t.name} · {label}",
                                              callback_data=f"cal:set:{y}:{m}:{d}:{t.id}")])
        rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"cal:nav:{y}:{m}:0:personal:0")])
        await callback.message.edit_text(head, reply_markup=inline(rows))
        await callback.answer()
        return

    if action == "set":
        y, m, d, sid = num(0), num(1), num(2), num(3)
        if None in (y, m, d, sid):
            await callback.answer("Некорректные данные", show_alert=True)
            return
        try:
            selected = date(y, m, d)
        except ValueError:
            await callback.answer("Некорректная дата", show_alert=True)
            return
        t = (await session.execute(select(ShiftType).where(ShiftType.id == sid,
                                                          ShiftType.user_id == uid))).scalar_one_or_none()
        if not t:
            await callback.answer("Смена не найдена", show_alert=True)
            return
        entry = (await session.execute(
            select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date == selected)
        )).scalar_one_or_none()
        if entry:
            entry.shift_type_id = sid
        else:
            session.add(ShiftEntry(user_id=uid, date=selected, shift_type_id=sid))
        await session.commit()
        await callback.answer("✅ Отмечено")
        await render(callback, y, m, session)
        return

    if action == "del":
        y, m, d = num(0), num(1), num(2)
        if None in (y, m, d):
            await callback.answer("Некорректные данные", show_alert=True)
            return
        try:
            selected = date(y, m, d)
        except ValueError:
            await callback.answer("Некорректная дата", show_alert=True)
            return
        await session.execute(delete(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date == selected))
        await session.commit()
        await callback.answer("🗑 Удалено")
        await render(callback, y, m, session)
        return

    if action == "tday":
        y, m, d, tid = num(0), num(1), num(2), num(3)
        if None in (y, m, d, tid):
            await callback.answer("Некорректные данные", show_alert=True)
            return
        try:
            selected = date(y, m, d)
        except ValueError:
            await callback.answer("Некорректная дата", show_alert=True)
            return
        members = (await session.execute(
            select(User.tg_id).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == tid)
        )).scalars().all()
        rows = (await session.execute(
            select(ShiftEntry, ShiftType, User)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .join(User, ShiftEntry.user_id == User.tg_id)
            .where(ShiftEntry.user_id.in_(members), ShiftEntry.date == selected)
        )).all()
        text = f"📅 <b>{selected.strftime('%d.%m.%Y')}</b>\n\n"
        if not rows:
            text += "<i>Никто не отметил смену</i>"
        else:
            total = 0.0
            for _, t, u in rows:
                name = f"@{u.username}" if u.username else (u.first_name or str(u.tg_id))
                total += wt.net(t)
                label = "🌴 вых" if wt.is_rest(t) else hours_text(wt.net(t))
                text += f"• {name}: {t.emoji} {t.name} · {label}\n"
            text += f"\n⏱ Рабочих часов у команды: <b>{hours_text(total)}</b>"
        await callback.message.edit_text(
            text, reply_markup=inline([[InlineKeyboardButton(
                text="🔙 Назад", callback_data=f"cal:nav:{y}:{m}:0:team:{tid}")]]))
        await callback.answer()
        return

    await callback.answer("Кнопка устарела — открой календарь заново", show_alert=True)