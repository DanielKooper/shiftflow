import secrets
from datetime import date

from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import worktime as wt
from database.models import User, Team, TeamMember, ShiftType, ShiftEntry
from bot.keyboards import (
    main_menu, calendar_menu, inline, hours_text,
    BTN_CALENDAR, BTN_TEAMS, BTN_STATS, BTN_HELP,
)

router = Router()

MONTHS = ["", "январь", "февраль", "март", "апрель", "май", "июнь",
          "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]


async def ensure_user(session: AsyncSession, tg_user) -> User:
    user = (await session.execute(select(User).where(User.tg_id == tg_user.id))).scalar_one_or_none()
    if not user:
        user = User(tg_id=tg_user.id, username=tg_user.username, first_name=tg_user.first_name,
                    timezone="UTC", week_start=1, reminder_enabled=False, reminder_time="20:00")
        session.add(user)
        await session.commit()
    else:
        user.username = tg_user.username
        user.first_name = tg_user.first_name
        await session.commit()
    return user


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, session: AsyncSession):
    await ensure_user(session, message.from_user)
    if command.args and command.args.startswith("join_"):
        await handle_invite(message, command.args[5:], session)
        return
    await message.answer(
        "👋 Привет! Я <b>ShiftFlow</b> — календарь смен и рабочего времени.\n\n"
        "Создай смену, укажи длительность и обед — выходные и перерывы я в часы не считаю.",
        reply_markup=main_menu(),
    )


async def handle_invite(message: Message, code: str, session: AsyncSession):
    team = (await session.execute(select(Team).where(Team.invite_code == code))).scalar_one_or_none()
    if not team:
        await message.answer("❌ Ссылка недействительна или устарела.", reply_markup=main_menu())
        return
    exists = (await session.execute(
        select(TeamMember).where(TeamMember.team_id == team.id, TeamMember.user_id == message.from_user.id)
    )).scalar_one_or_none()
    if exists:
        await message.answer(f"ℹ️ Ты уже в команде «{team.name}».", reply_markup=main_menu())
        return
    session.add(TeamMember(team_id=team.id, user_id=message.from_user.id, role="member"))
    await session.commit()
    await message.answer(f"🎉 Ты добавлен в команду «{team.name}»!", reply_markup=main_menu())


@router.callback_query(F.data == "menu:main")
async def cb_main_menu(callback: CallbackQuery):
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.message.answer("🏠 Главное меню", reply_markup=main_menu())
    await callback.answer()


# ---------- КАЛЕНДАРЬ ----------

@router.message(F.text == BTN_CALENDAR)
async def show_calendar_menu(message: Message, session: AsyncSession):
    await ensure_user(session, message.from_user)
    types = (await session.execute(select(ShiftType).where(ShiftType.user_id == message.from_user.id))).scalars().all()
    if not types:
        await message.answer(
            "📅 Сначала создай хотя бы одну <b>смену</b> — например «День, 12 ч, обед 1 ч».",
            reply_markup=inline([[InlineKeyboardButton(text="➕ Создать смену", callback_data="sh:create")]]),
        )
        return
    await message.answer("📅 <b>Твой календарь смен</b>\n\nВыбери режим:", reply_markup=calendar_menu())


# ---------- СТАТИСТИКА ----------

async def stats_payload(session: AsyncSession, uid: int, y: int, m: int):
    start = date(y, m, 1)
    end = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    rows = (await session.execute(
        select(ShiftEntry, ShiftType)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .where(ShiftEntry.user_id == uid, ShiftEntry.date >= start, ShiftEntry.date < end)
        .order_by(ShiftEntry.date)
    )).all()

    net = gross = brk = 0.0
    work = rest = 0
    per, weeks = {}, [0.0] * 5
    for e, t in rows:
        n = wt.net(t)
        if wt.is_rest(t):
            rest += 1
        else:
            work += 1
            net += n
            gross += wt.gross(t)
            brk += wt.break_hours(t)
        d = per.setdefault(t.id, {"t": t, "n": 0, "h": 0.0})
        d["n"] += 1
        d["h"] += n
        weeks[min(4, (e.date.day - 1) // 7)] += n

    prev_start = date(y - 1, 12, 1) if m == 1 else date(y, m - 1, 1)
    prev_rows = (await session.execute(
        select(ShiftEntry, ShiftType)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .where(ShiftEntry.user_id == uid, ShiftEntry.date >= prev_start, ShiftEntry.date < start)
    )).all()
    prev = sum(wt.net(t) for _, t in prev_rows)
    delta = net - prev

    text = f"📊 <b>{MONTHS[m].capitalize()} {y}</b>\n\n"
    text += f"⏱ Рабочее время: <b>{hours_text(net)}</b>"
    if prev:
        text += f"  ({'+' if delta >= 0 else '−'}{hours_text(abs(delta))} к прошлому)"
    text += "\n"
    if brk > 0:
        text += f"🍽 Обеды: <b>{hours_text(brk)}</b> (в часы не входят)\n"
        text += f"🏢 На работе всего: {hours_text(gross)}\n"
    text += f"\n🧑‍🏭 Рабочих смен: <b>{work}</b>   🌴 Выходных: <b>{rest}</b>\n"
    if work:
        text += f"📐 Средняя смена: <b>{hours_text(net / work)}</b> (только рабочие)\n"

    if not rows:
        text += "\n<i>В этом месяце отметок нет.</i>\n"
    else:
        text += "\n<b>По типам смен:</b>\n"
        for d in sorted(per.values(), key=lambda x: -x["h"]):
            t = d["t"]
            if wt.is_rest(t):
                text += f"{t.emoji} {t.name}: {d['n']} × выходной = <b>0 ч</b>\n"
            else:
                each = wt.net(t)
                extra = f" (−{hours_text(wt.break_hours(t))} обед)" if wt.break_hours(t) else ""
                text += f"{t.emoji} {t.name}: {d['n']} × {hours_text(each)}{extra} = <b>{hours_text(d['h'])}</b>\n"
        text += "\n<b>Рабочие часы по неделям:</b>\n"
        for i, w in enumerate(weeks):
            if w or i < 4:
                bar = "▰" * min(10, int(round(w / 12))) or "▱"
                text += f"{i + 1} нед: {bar} {hours_text(w)}\n"

    rows_kb = [
        [InlineKeyboardButton(text="◀️", callback_data=f"stat:{y}:{m}:-1"),
         InlineKeyboardButton(text="Сегодня", callback_data="stat:today"),
         InlineKeyboardButton(text="▶️", callback_data=f"stat:{y}:{m}:1")],
        [InlineKeyboardButton(text="⏱ Часы и обеды смен", callback_data="st:hours")],
        [InlineKeyboardButton(text="📅 Календарь", callback_data="cal:open")],
        [InlineKeyboardButton(text="🔙 В меню", callback_data="menu:main")],
    ]
    return {"text": text, "reply_markup": inline(rows_kb), "parse_mode": "HTML"}


@router.message(F.text == BTN_STATS)
async def show_stats(message: Message, session: AsyncSession):
    await ensure_user(session, message.from_user)
    t = date.today()
    await message.answer(**await stats_payload(session, message.from_user.id, t.year, t.month))


@router.callback_query(F.data.startswith("stat:"))
async def cb_stats(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split(":")
    if len(parts) == 2 and parts[1] == "today":
        t = date.today()
        y, m = t.year, t.month
    elif len(parts) == 4:
        try:
            y, m, delta = int(parts[1]), int(parts[2]), int(parts[3])
        except ValueError:
            await callback.answer("Некорректные данные", show_alert=True)
            return
        m += delta
        if m < 1:
            m, y = 12, y - 1
        elif m > 12:
            m, y = 1, y + 1
    else:
        await callback.answer()
        return
    await callback.message.edit_text(**await stats_payload(session, callback.from_user.id, y, m))
    await callback.answer()


# ---------- КОМАНДЫ ----------

async def teams_payload(user_id: int, session: AsyncSession):
    tms = (await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == user_id)
    )).scalars().all()
    if not tms:
        return {
            "text": "📭 У тебя пока нет команд.\n\nСоздай команду, чтобы вести общий календарь!",
            "reply_markup": inline([[InlineKeyboardButton(text="➕ Создать команду", callback_data="team:create")]]),
        }
    rows = [[InlineKeyboardButton(
        text=f"{'🔗' if t.owner_id == user_id else '👥'} {t.name}", callback_data=f"team:info:{t.id}"
    )] for t in tms]
    rows.append([InlineKeyboardButton(text="➕ Создать новую команду", callback_data="team:create")])
    rows.append([InlineKeyboardButton(text="🔙 В меню", callback_data="menu:main")])
    return {"text": "📋 <b>Твои команды:</b>", "reply_markup": inline(rows)}


@router.message(F.text == BTN_TEAMS)
async def show_teams(message: Message, session: AsyncSession):
    await ensure_user(session, message.from_user)
    await message.answer(**await teams_payload(message.from_user.id, session))


@router.callback_query(F.data == "team:list")
async def cb_teams_list(callback: CallbackQuery, session: AsyncSession):
    await callback.message.edit_text(**await teams_payload(callback.from_user.id, session))
    await callback.answer()


@router.callback_query(F.data == "team:create")
async def cb_team_create(callback: CallbackQuery, session: AsyncSession):
    uid = callback.from_user.id
    await ensure_user(session, callback.from_user)
    name = f"Команда {callback.from_user.first_name or uid}"
    code = secrets.token_urlsafe(10)
    team = Team(name=name, owner_id=uid, invite_code=code)
    session.add(team)
    await session.flush()
    session.add(TeamMember(team_id=team.id, user_id=uid, role="owner"))
    await session.commit()

    me = await callback.bot.me()
    link = f"https://t.me/{me.username}?start=join_{code}"
    await callback.message.edit_text(
        f"✅ Команда «<b>{name}</b>» создана!\n\n🔗 Ссылка (нажми, чтобы скопировать):\n<code>{link}</code>",
        reply_markup=inline([
            [InlineKeyboardButton(text="📤 Поделиться", url=f"https://t.me/share/url?url={link}")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="team:list")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("team:info:"))
async def cb_team_info(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        await callback.answer("Некорректные данные", show_alert=True)
        return
    team_id = int(parts[2])
    uid = callback.from_user.id
    team = (await session.execute(select(Team).where(Team.id == team_id))).scalar_one_or_none()
    if not team:
        await callback.answer("Команда не найдена", show_alert=True)
        return
    members = (await session.execute(
        select(User).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team_id)
    )).scalars().all()
    text = f"👥 <b>{team.name}</b>\n\nУчастники ({len(members)}):\n"
    for m in members:
        text += f"• @{m.username}\n" if m.username else f"• {m.first_name or m.tg_id}\n"
    rows = []
    if team.owner_id == uid:
        me = await callback.bot.me()
        link = f"https://t.me/{me.username}?start=join_{team.invite_code}"
        text += f"\n🔗 <code>{link}</code>"
        rows.append([InlineKeyboardButton(text="📤 Поделиться", url=f"https://t.me/share/url?url={link}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="team:list")])
    await callback.message.edit_text(text, reply_markup=inline(rows))
    await callback.answer()


# ---------- ПОМОЩЬ ----------

@router.message(F.text == BTN_HELP)
async def show_help(message: Message):
    await message.answer(
        "ℹ️ <b>ShiftFlow</b>\n\n"
        "🎨 <b>Смены</b> — знак, цвет, длительность и обед\n"
        "🍽 <b>Обед</b> вычитается: 12 ч − 1 ч = 11 ч рабочих\n"
        "🌴 <b>Выходные</b> в рабочее время не входят\n"
        "🔁 <b>Автопаттерны</b> — цикл 2/2, 3/3, день-ночь на месяцы вперёд\n"
        "📊 <b>Статистика</b> — рабочие часы за месяц и по неделям\n"
        "🔔 <b>Напоминания</b> — вечером расскажу о завтрашней смене\n"
        "👥 <b>Команды</b> — общий график с друзьями по ссылке"
    )