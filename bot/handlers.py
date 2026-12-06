import secrets
from datetime import date

from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import User, Team, TeamMember, ShiftType, ShiftEntry
from bot.keyboards import (
    main_menu, calendar_menu, inline, hours_text,
    BTN_CALENDAR, BTN_TEAMS, BTN_STATS, BTN_SETTINGS, BTN_HELP,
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
        "👋 Привет! Я <b>ShiftFlow</b> — календарь смен, часов и общего графика.\n\n"
        "Создай типы смен, укажи длительность — и я посчитаю часы за месяц.",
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


# ---------- КАЛЕНДАРЬ ----------

@router.message(F.text == BTN_CALENDAR)
async def show_calendar_menu(message: Message, session: AsyncSession):
    await ensure_user(session, message.from_user)
    types = (await session.execute(select(ShiftType).where(ShiftType.user_id == message.from_user.id))).scalars().all()
    if not types:
        await message.answer(
            "📅 Сначала создай хотя бы один <b>тип смены</b> — например «День, 12 ч».",
            reply_markup=inline([[InlineKeyboardButton(text="➕ Создать тип смены", callback_data="shift_create")]]),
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

    total = 0.0
    work = rest = 0
    per = {}
    weeks = [0.0] * 5
    for e, t in rows:
        h = float(t.hours or 0)
        total += h
        if t.is_rest:
            rest += 1
        else:
            work += 1
        d = per.setdefault(t.id, {"t": t, "n": 0, "h": 0.0})
        d["n"] += 1
        d["h"] += h
        weeks[min(4, (e.date.day - 1) // 7)] += h

    prev_start = date(y - 1, 12, 1) if m == 1 else date(y, m - 1, 1)
    prev_rows = (await session.execute(
        select(ShiftEntry, ShiftType)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .where(ShiftEntry.user_id == uid, ShiftEntry.date >= prev_start, ShiftEntry.date < start)
    )).all()
    prev = sum(float(t.hours or 0) for _, t in prev_rows)
    delta = total - prev

    text = f"📊 <b>{MONTHS[m].capitalize()} {y}</b>\n\n"
    text += f"⏱ <b>{hours_text(total)}</b> за месяц"
    if prev:
        sign = "+" if delta >= 0 else "−"
        text += f"  ({sign}{hours_text(abs(delta))} к прошлому)"
    text += "\n"
    text += f"🧑‍🏭 Рабочих дней: <b>{work}</b>   🌴 Выходных: <b>{rest}</b>\n"
    if rows:
        text += f"📐 Средняя смена: <b>{hours_text(total / len(rows))}</b>\n"
    text += "\n"

    if not rows:
        text += "<i>В этом месяце смен нет.</i>\n"
    else:
        text += "<b>По типам смен:</b>\n"
        for d in sorted(per.values(), key=lambda x: -x["h"]):
            t = d["t"]
            each = hours_text(t.hours)
            text += f"{t.emoji} {t.name}: {d['n']} × {each} = <b>{hours_text(d['h'])}</b>\n"
        text += "\n<b>По неделям:</b>\n"
        for i, w in enumerate(weeks):
            if w or i < 4:
                bar = "▰" * min(10, int(round(w / 12))) or "▱"
                text += f"{i + 1} нед: {bar} {hours_text(w)}\n"

    rows_kb = [
        [InlineKeyboardButton(text="◀️", callback_data=f"stat_{y}_{m}_-1"),
         InlineKeyboardButton(text="Сегодня", callback_data="stat_today"),
         InlineKeyboardButton(text="▶️", callback_data=f"stat_{y}_{m}_1")],
        [InlineKeyboardButton(text="⏱ Часы смен", callback_data="st:hours")],
        [InlineKeyboardButton(text="🔙 В меню", callback_data="back_to_main")],
    ]
    return {"text": text, "reply_markup": inline(rows_kb), "parse_mode": "HTML"}


@router.message(F.text == BTN_STATS)
async def show_stats(message: Message, session: AsyncSession):
    await ensure_user(session, message.from_user)
    t = date.today()
    await message.answer(**await stats_payload(session, message.from_user.id, t.year, t.month))


@router.callback_query(F.data.startswith("stat_"))
async def cb_stats(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    if parts[1] == "today":
        t = date.today()
        y, m = t.year, t.month
    else:
        y, m, delta = int(parts[1]), int(parts[2]), int(parts[3])
        m += delta
        if m < 1:
            m, y = 12, y - 1
        elif m > 12:
            m, y = 1, y + 1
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
            "reply_markup": inline([[InlineKeyboardButton(text="➕ Создать команду", callback_data="team_create")]]),
        }
    rows = [[InlineKeyboardButton(
        text=f"{'🔗' if t.owner_id == user_id else '👥'} {t.name}", callback_data=f"team_info_{t.id}"
    )] for t in tms]
    rows.append([InlineKeyboardButton(text="➕ Создать новую команду", callback_data="team_create")])
    return {"text": "📋 <b>Твои команды:</b>", "reply_markup": inline(rows)}


@router.message(F.text == BTN_TEAMS)
async def show_teams(message: Message, session: AsyncSession):
    await ensure_user(session, message.from_user)
    await message.answer(**await teams_payload(message.from_user.id, session))


@router.callback_query(F.data == "teams_list")
async def cb_teams_list(callback: CallbackQuery, session: AsyncSession):
    await callback.message.edit_text(**await teams_payload(callback.from_user.id, session))
    await callback.answer()


@router.callback_query(F.data == "team_create")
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
            [InlineKeyboardButton(text="🔙 Назад", callback_data="teams_list")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("team_info_"))
async def cb_team_info(callback: CallbackQuery, session: AsyncSession):
    team_id = int(callback.data.split("_")[2])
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
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="teams_list")])
    await callback.message.edit_text(text, reply_markup=inline(rows))
    await callback.answer()


# ---------- ПОМОЩЬ ----------

@router.message(F.text == BTN_HELP)
async def show_help(message: Message):
    await message.answer(
        "ℹ️ <b>ShiftFlow</b>\n\n"
        "🎨 <b>Типы смен</b> — название, знак, цвет и длительность в часах\n"
        "📅 <b>Календарь</b> — отметки по дням, в чате или в приложении\n"
        "🔁 <b>Автопаттерны</b> — цикл 2/2, 3/3, день-ночь на месяцы вперёд\n"
        "📊 <b>Статистика</b> — часы за месяц, дни, серии\n"
        "🔔 <b>Напоминания</b> — вечером расскажу о завтрашней смене\n"
        "👥 <b>Команды</b> — общий график с друзьями по ссылке"
    )