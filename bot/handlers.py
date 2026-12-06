import secrets

from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import User, Team, TeamMember, ShiftType
from bot.keyboards import (
    main_menu, calendar_menu, inline, get_webapp_url,
    BTN_CALENDAR, BTN_TEAMS, BTN_SETTINGS, BTN_HELP,
)

router = Router()


async def ensure_user(session: AsyncSession, tg_user) -> User:
    user = (await session.execute(select(User).where(User.tg_id == tg_user.id))).scalar_one_or_none()
    if not user:
        user = User(tg_id=tg_user.id, username=tg_user.username, first_name=tg_user.first_name)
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
        "👋 Привет! Я <b>ShiftFlow</b> — календарь смен для тебя и твоей команды.",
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
    types = (await session.execute(
        select(ShiftType).where(ShiftType.user_id == message.from_user.id)
    )).scalars().all()

    if not types:
        await message.answer(
            "📅 Сначала создай хотя бы один <b>тип смены</b> (например «День» или «Ночь»).",
            reply_markup=inline([[InlineKeyboardButton(text="➕ Создать тип смены", callback_data="shift_create")]]),
        )
        return

    await message.answer("📅 <b>Твой календарь смен</b>\n\nВыбери режим:", reply_markup=calendar_menu())


# ---------- КОМАНДЫ ----------

async def teams_payload(user_id: int, session: AsyncSession):
    teams = (await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == user_id)
    )).scalars().all()

    if not teams:
        return {
            "text": "📭 У тебя пока нет команд.\n\nСоздай команду, чтобы вести общий календарь!",
            "reply_markup": inline([[InlineKeyboardButton(text="➕ Создать команду", callback_data="team_create")]]),
        }

    rows = [
        [InlineKeyboardButton(
            text=f"{'🔗' if t.owner_id == user_id else '👥'} {t.name}",
            callback_data=f"team_info_{t.id}",
        )] for t in teams
    ]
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
        f"✅ Команда «<b>{name}</b>» создана!\n\n"
        f"🔗 Ссылка (нажми, чтобы скопировать):\n<code>{link}</code>",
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


# ---------- НАСТРОЙКИ / ПОМОЩЬ ----------

@router.message(F.text == BTN_SETTINGS)
async def show_settings(message: Message):
    url = get_webapp_url()
    text = "⚙️ <b>Настройки</b>\n\n"
    text += f"🌐 Mini App: {url}\n" if url else "🌐 Mini App: не настроен (PUBLIC_URL)\n"
    text += "\nСкоро: часовой пояс, напоминания, автопаттерны смен."
    await message.answer(text)


@router.message(F.text == BTN_HELP)
async def show_help(message: Message):
    await message.answer(
        "ℹ️ <b>ShiftFlow</b>\n\n"
        "🎨 Создай типы смен (День, Ночь, Выходной)\n"
        "📅 Отмечай их в календаре\n"
        "👥 Создай команду и позови друзей по ссылке\n"
        "🚀 В Mini App — красивый визуальный календарь"
    )