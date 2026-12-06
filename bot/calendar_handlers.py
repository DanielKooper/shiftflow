import calendar
from datetime import date

from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardButton
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ShiftType, ShiftEntry, Team, TeamMember, User
from bot.keyboards import inline

router = Router()

MONTHS_RU = ["", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
             "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]


def month_bounds(y: int, m: int):
    start = date(y, m, 1)
    end = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return start, end


def build_grid(y: int, m: int, marks: dict, mode: str, team_id: int = 0):
    rows = [
        [InlineKeyboardButton(text="◀️", callback_data=f"nav_{y}_{m}_-1_{mode}_{team_id}"),
         InlineKeyboardButton(text=f"{MONTHS_RU[m]} {y}", callback_data="noop"),
         InlineKeyboardButton(text="▶️", callback_data=f"nav_{y}_{m}_1_{mode}_{team_id}")],
    ]

    if mode == "personal":
        rows.append([InlineKeyboardButton(text="👥 Календарь команды", callback_data=f"team_pick_{y}_{m}")])
    else:
        rows.append([InlineKeyboardButton(text="👤 Мой календарь", callback_data=f"nav_{y}_{m}_0_personal_0")])

    rows.append([InlineKeyboardButton(text=d, callback_data="noop") for d in ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]])

    for week in calendar.monthcalendar(y, m):
        row = []
        for d in week:
            if d == 0:
                row.append(InlineKeyboardButton(text=" ", callback_data="noop"))
                continue
            key = date(y, m, d)
            mark = marks.get(key, "")
            cb = f"day_{y}_{m}_{d}" if mode == "personal" else f"tday_{y}_{m}_{d}_{team_id}"
            row.append(InlineKeyboardButton(text=f"{d}{mark}", callback_data=cb))
        rows.append(row)

    rows.append([InlineKeyboardButton(text="🔙 В меню", callback_data="back_to_main")])
    return inline(rows)


async def render(callback: CallbackQuery, y: int, m: int, session: AsyncSession, mode="personal", team_id=0):
    uid = callback.from_user.id
    start, end = month_bounds(y, m)

    if mode == "personal":
        res = await session.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id == uid, ShiftEntry.date >= start, ShiftEntry.date < end)
        )
        marks = {e.date: t.emoji for e, t in res.all()}
        text = "📅 <b>Мой календарь</b>\n\nНажми на день, чтобы отметить смену:"
        kb = build_grid(y, m, marks, "personal")
    else:
        team = (await session.execute(select(Team).where(Team.id == team_id))).scalar_one_or_none()
        if not team:
            await callback.answer("Команда не найдена", show_alert=True)
            return

        members = (await session.execute(
            select(User.tg_id).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team_id)
        )).scalars().all()

        res = await session.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id.in_(members), ShiftEntry.date >= start, ShiftEntry.date < end)
        )
        marks = {}
        for e, t in res.all():
            marks[e.date] = marks.get(e.date, "") + t.emoji

        text = f"👥 <b>{team.name}</b>\n\nСмены всех участников:"
        kb = build_grid(y, m, marks, "team", team_id)

    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data == "open_calendar")
async def cb_open(callback: CallbackQuery, session: AsyncSession):
    t = date.today()
    await render(callback, t.year, t.month, session)


@router.callback_query(F.data.startswith("nav_"))
async def cb_nav(callback: CallbackQuery, session: AsyncSession):
    _, y, m, delta, mode, team_id = callback.data.split("_")
    y, m, delta, team_id = int(y), int(m), int(delta), int(team_id)
    m += delta
    if m < 1:
        m, y = 12, y - 1
    elif m > 12:
        m, y = 1, y + 1
    await render(callback, y, m, session, mode, team_id)


@router.callback_query(F.data.startswith("team_pick_"))
async def cb_team_pick(callback: CallbackQuery, session: AsyncSession):
    _, _, y, m = callback.data.split("_")
    y, m = int(y), int(m)

    teams = (await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == callback.from_user.id)
    )).scalars().all()

    if not teams:
        await callback.answer("Сначала создай команду в «👥 Мои команды»", show_alert=True)
        return

    if len(teams) == 1:
        await render(callback, y, m, session, "team", teams[0].id)
        return

    rows = [[InlineKeyboardButton(text=f"👥 {t.name}", callback_data=f"tsel_{t.id}_{y}_{m}")] for t in teams]
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"nav_{y}_{m}_0_personal_0")])
    await callback.message.edit_text("Выбери команду:", reply_markup=inline(rows))
    await callback.answer()


@router.callback_query(F.data.startswith("tsel_"))
async def cb_team_select(callback: CallbackQuery, session: AsyncSession):
    _, tid, y, m = callback.data.split("_")
    await render(callback, int(y), int(m), session, "team", int(tid))


@router.callback_query(F.data.startswith("day_"))
async def cb_day(callback: CallbackQuery, session: AsyncSession):
    _, y, m, d = callback.data.split("_")
    y, m, d = int(y), int(m), int(d)
    uid = callback.from_user.id
    selected = date(y, m, d)

    types = (await session.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()
    if not types:
        await callback.answer("Сначала создай тип смены", show_alert=True)
        return

    current = (await session.execute(
        select(ShiftEntry, ShiftType)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .where(ShiftEntry.user_id == uid, ShiftEntry.date == selected)
    )).first()

    rows = []
    if current:
        rows.append([InlineKeyboardButton(text=f"✅ Сейчас: {current[1].emoji} {current[1].name}", callback_data="noop")])
        rows.append([InlineKeyboardButton(text="🗑 Убрать смену", callback_data=f"del_{y}_{m}_{d}")])

    for t in types:
        rows.append([InlineKeyboardButton(text=f"{t.emoji} {t.name}", callback_data=f"set_{y}_{m}_{d}_{t.id}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"nav_{y}_{m}_0_personal_0")])

    await callback.message.edit_text(f"📅 <b>{selected.strftime('%d.%m.%Y')}</b>\n\nВыбери смену:", reply_markup=inline(rows))
    await callback.answer()


@router.callback_query(F.data.startswith("set_"))
async def cb_set(callback: CallbackQuery, session: AsyncSession):
    _, y, m, d, sid = callback.data.split("_")
    y, m, d, sid = int(y), int(m), int(d), int(sid)
    uid = callback.from_user.id
    selected = date(y, m, d)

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


@router.callback_query(F.data.startswith("del_"))
async def cb_del(callback: CallbackQuery, session: AsyncSession):
    _, y, m, d = callback.data.split("_")
    y, m, d = int(y), int(m), int(d)
    await session.execute(delete(ShiftEntry).where(
        ShiftEntry.user_id == callback.from_user.id, ShiftEntry.date == date(y, m, d)
    ))
    await session.commit()
    await callback.answer("🗑 Удалено")
    await render(callback, y, m, session)


@router.callback_query(F.data.startswith("tday_"))
async def cb_team_day(callback: CallbackQuery, session: AsyncSession):
    _, y, m, d, tid = callback.data.split("_")
    y, m, d, tid = int(y), int(m), int(d), int(tid)
    selected = date(y, m, d)

    members = (await session.execute(
        select(User.tg_id).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == tid)
    )).scalars().all()

    res = await session.execute(
        select(ShiftEntry, ShiftType, User)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .join(User, ShiftEntry.user_id == User.tg_id)
        .where(ShiftEntry.user_id.in_(members), ShiftEntry.date == selected)
    )

    text = f"📅 <b>{selected.strftime('%d.%m.%Y')}</b>\n\n"
    rows = res.all()
    if not rows:
        text += "<i>Никто не отметил смену</i>"
    else:
        for _, t, u in rows:
            name = f"@{u.username}" if u.username else (u.first_name or str(u.tg_id))
            text += f"• {name}: {t.emoji} {t.name}\n"

    await callback.message.edit_text(
        text,
        reply_markup=inline([[InlineKeyboardButton(text="🔙 Назад", callback_data=f"nav_{y}_{m}_0_team_{tid}")]]),
    )
    await callback.answer()


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery):
    await callback.answer()