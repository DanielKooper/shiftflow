import os
import secrets
from datetime import date

from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import (
    Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from database.models import User, Team, TeamMember, ShiftType, ShiftEntry

router = Router()


def get_webapp_url() -> str | None:
    url = os.getenv("PUBLIC_URL")
    if not url and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        url = f"https://{os.getenv('RAILWAY_PUBLIC_DOMAIN')}"
    if url and url.startswith("https://"):
        return url.rstrip("/")
    return None


def get_main_menu_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📅 Мой календарь"), KeyboardButton(text="👥 Мои команды")],
            [KeyboardButton(text="⚙️ Настройки"), KeyboardButton(text="❓ Помощь")]
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие..."
    )


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, session: AsyncSession):
    user_id = message.from_user.id
    result = await session.execute(select(User).where(User.tg_id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        session.add(User(
            tg_id=user_id,
            username=message.from_user.username,
            first_name=message.from_user.first_name
        ))
        await session.commit()
        welcome_text = "👋 Привет! Я ShiftFlow. Твой личный и командный календарь смен."
    else:
        user.username = message.from_user.username
        user.first_name = message.from_user.first_name
        await session.commit()
        welcome_text = "👋 С возвращением в ShiftFlow!"

    if command.args and command.args.startswith("join_"):
        await handle_team_invite(message, user_id, command.args.replace("join_", ""), session)
    else:
        await message.answer(welcome_text, reply_markup=get_main_menu_keyboard())


@router.message(F.text == "👥 Мои команды")
async def cmd_my_teams(message: Message, session: AsyncSession):
    await message.answer(**await build_teams_payload(message.from_user.id, session))


async def build_teams_payload(user_id: int, session: AsyncSession):
    result = await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == user_id)
    )
    teams = result.scalars().all()

    if not teams:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Создать первую команду", callback_data="team_create")]
        ])
        return {
            "text": "📭 У тебя пока нет команд.\n\nСоздай команду, чтобы вести общий календарь смен с друзьями или коллегами!",
            "reply_markup": keyboard
        }

    rows = [
        [InlineKeyboardButton(
            text=f"{'🔗' if t.owner_id == user_id else '👁'} {t.name}",
            callback_data=f"team_info_{t.id}"
        )] for t in teams
    ]
    rows.append([InlineKeyboardButton(text="➕ Создать новую команду", callback_data="team_create")])
    return {
        "text": "📋 <b>Твои команды:</b>",
        "reply_markup": InlineKeyboardMarkup(inline_keyboard=rows),
        "parse_mode": "HTML"
    }


@router.callback_query(F.data == "team_create")
async def cb_create_team(callback: CallbackQuery, session: AsyncSession):
    user_id = callback.from_user.id
    team_name = f"Команда {callback.from_user.username or user_id}"
    invite_code = secrets.token_urlsafe(12)

    team = Team(name=team_name, owner_id=user_id, invite_code=invite_code)
    session.add(team)
    await session.flush()
    session.add(TeamMember(team_id=team.id, user_id=user_id, role="owner"))
    await session.commit()

    bot_username = (await callback.bot.me()).username
    invite_link = f"https://t.me/{bot_username}?start=join_{invite_code}"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Поделиться ссылкой", url=f"https://t.me/share/url?url={invite_link}&text=Присоединяйся к моему календарю смен!")],
        [InlineKeyboardButton(text="🔙 Назад к командам", callback_data="teams_list")]
    ])

    await callback.message.edit_text(
        f"✅ Команда '<b>{team_name}</b>' создана!\n\n"
        f"🔗 Ссылка для приглашения (нажми, чтобы скопировать):\n<code>{invite_link}</code>",
        reply_markup=keyboard, parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "teams_list")
async def cb_teams_list(callback: CallbackQuery, session: AsyncSession):
    payload = await build_teams_payload(callback.from_user.id, session)
    await callback.message.edit_text(**payload)
    await callback.answer()


@router.callback_query(F.data.startswith("team_info_"))
async def cb_team_info(callback: CallbackQuery, session: AsyncSession):
    team_id = int(callback.data.split("_")[2])
    team = (await session.execute(select(Team).where(Team.id == team_id))).scalar_one_or_none()
    if not team:
        await callback.answer("Команда не найдена", show_alert=True)
        return

    members = (await session.execute(
        select(User).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team_id)
    )).scalars().all()

    text = f"👥 <b>{team.name}</b>\n\nУчастники ({len(members)}):\n"
    for m in members:
        text += f"• @{m.username}" if m.username else f"• {m.first_name or m.tg_id}"
        text += "\n"

    rows = []
    if team.owner_id == callback.from_user.id:
        bot_username = (await callback.bot.me()).username
        link = f"https://t.me/{bot_username}?start=join_{team.invite_code}"
        text += f"\n🔗 <code>{link}</code>"
        rows.append([InlineKeyboardButton(text="📤 Поделиться", url=f"https://t.me/share/url?url={link}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="teams_list")])

    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")
    await callback.answer()


async def handle_team_invite(message: Message, user_id: int, invite_code: str, session: AsyncSession):
    team = (await session.execute(select(Team).where(Team.invite_code == invite_code))).scalar_one_or_none()
    if not team:
        await message.answer("❌ Ссылка недействительна или устарела.", reply_markup=get_main_menu_keyboard())
        return

    exists = (await session.execute(
        select(TeamMember).where(TeamMember.team_id == team.id, TeamMember.user_id == user_id)
    )).scalar_one_or_none()

    if exists:
        await message.answer(f"ℹ️ Ты уже состоишь в команде '<b>{team.name}</b>'.",
                             reply_markup=get_main_menu_keyboard(), parse_mode="HTML")
        return

    session.add(TeamMember(team_id=team.id, user_id=user_id, role="member"))
    await session.commit()
    await message.answer(
        f"🎉 Ты добавлен в общий календарь команды '<b>{team.name}</b>'!",
        reply_markup=get_main_menu_keyboard(), parse_mode="HTML"
    )


@router.message(F.text == "📅 Мой календарь")
async def cmd_calendar(message: Message, session: AsyncSession):
    user_id = message.from_user.id
    shift_types = (await session.execute(select(ShiftType).where(ShiftType.user_id == user_id))).scalars().all()

    if not shift_types:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Создать первый тип смены", callback_data="shift_create")]
        ])
        await message.answer(
            "📅 <b>Твой календарь смен</b>\n\nСначала создай хотя бы один тип смены (например, «День» или «Ночь»).",
            reply_markup=keyboard, parse_mode="HTML"
        )
        return

    rows = []
    url = get_webapp_url()
    if url:
        rows.append([InlineKeyboardButton(text="🚀 Открыть календарь", web_app=WebAppInfo(url=url))])
    rows.append([InlineKeyboardButton(text="📅 Календарь в чате", callback_data="open_calendar")])
    rows.append([InlineKeyboardButton(text="🎨 Типы смен", callback_data="shifts_menu")])

    await message.answer(
        "📅 <b>Твой календарь смен</b>\n\nВыбери режим просмотра:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML"
    )


@router.message(F.text == "⚙️ Настройки")
async def cmd_settings(message: Message):
    url = get_webapp_url()
    text = "⚙️ <b>Настройки</b>\n\n"
    text += f"🌐 Mini App: {url}\n" if url else "🌐 Mini App: не настроен (задай PUBLIC_URL)\n"
    text += "\nСкоро: часовой пояс, напоминания, автопаттерны смен."
    await message.answer(text, parse_mode="HTML")


@router.message(F.text == "❓ Помощь")
async def cmd_help(message: Message):
    await message.answer(
        "ℹ️ <b>ShiftFlow</b> — календарь смен для тебя и твоей команды.\n\n"
        "📅 <b>Мой календарь</b> — создай типы смен и отмечай даты.\n"
        "👥 <b>Мои команды</b> — общий календарь, пригласи друзей по ссылке.\n"
        "🚀 <b>Mini App</b> — красивый визуальный календарь внутри Telegram.",
        parse_mode="HTML"
    )