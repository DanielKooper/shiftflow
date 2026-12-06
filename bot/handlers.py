from aiogram import Router, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from database.models import User, Team, TeamMember, ShiftType, ShiftEntry
from datetime import date
import secrets

router = Router()

# --- Вспомогательная функция для главного меню ---
def get_main_menu_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📅 Мой календарь"), KeyboardButton(text="👥 Мои команды")],
            [KeyboardButton(text="⚙️ Настройки"), KeyboardButton(text="❓ Помощь")]
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие..."
    )

# --- Обработчик /start и deep-link ---
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, session: AsyncSession):
    user_id = message.from_user.id
    username = message.from_user.username
    
    result = await session.execute(select(User).where(User.tg_id == user_id))
    user = result.scalar_one_or_none()
    
    if not user:
        new_user = User(tg_id=user_id, username=username)
        session.add(new_user)
        await session.commit()
        welcome_text = "👋 Привет! Я ShiftFlow. Твой личный и командный календарь смен."
    else:
        welcome_text = "👋 С возвращением в ShiftFlow!"

    if command.args and command.args.startswith("join_"):
        invite_code = command.args.replace("join_", "")
        await handle_team_invite(message, user_id, invite_code, session)
    else:
        await message.answer(welcome_text, reply_markup=get_main_menu_keyboard())

# --- Обработчик кнопки "👥 Мои команды" ---
@router.message(F.text == "👥 Мои команды")
async def cmd_my_teams(message: Message, session: AsyncSession):
    user_id = message.from_user.id
    
    result = await session.execute(
        select(Team)
        .join(TeamMember, Team.id == TeamMember.team_id)
        .where(TeamMember.user_id == user_id)
    )
    teams = result.scalars().all()
    
    if not teams:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Создать первую команду", callback_data="team_create")]
        ])
        await message.answer(
            "📭 У тебя пока нет команд.\n\nСоздай команду, чтобы вести общий календарь смен с друзьями или коллегами!", 
            reply_markup=keyboard
        )
        return
    
    keyboard_rows = []
    for team in teams:
        icon = "🔗" if team.owner_id == user_id else "👁"
        keyboard_rows.append([
            InlineKeyboardButton(text=f"{icon} {team.name}", callback_data=f"team_info_{team.id}")
        ])
    
    keyboard_rows.append([InlineKeyboardButton(text="➕ Создать новую команду", callback_data="team_create")])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)
    await message.answer("📋 <b>Твои команды:</b>\n\nВыберите команду для действий:", reply_markup=keyboard, parse_mode="HTML")

# --- Callback: Создать команду ---
@router.callback_query(F.data == "team_create")
async def cb_create_team(callback: CallbackQuery, session: AsyncSession):
    user_id = callback.from_user.id
    
    team_name = f"Команда {callback.from_user.username or user_id}"
    invite_code = secrets.token_urlsafe(12)
    
    new_team = Team(name=team_name, owner_id=user_id, invite_code=invite_code)
    session.add(new_team)
    await session.commit()
    
    new_member = TeamMember(team_id=new_team.id, user_id=user_id, role="owner")
    session.add(new_member)
    await session.commit()
    
    bot_username = (await callback.message.bot.me()).username
    invite_link = f"https://t.me/{bot_username}?start=join_{invite_code}"
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 Скопировать ссылку", url=invite_link)],
        [InlineKeyboardButton(text="🔙 Назад к командам", callback_data="teams_list")]
    ])
    
    await callback.message.edit_text(
        f"✅ Команда '<b>{team_name}</b>' создана!\n\n"
        f"🔗 Ссылка для приглашения:\n<code>{invite_link}</code>\n\n"
        f"Нажми на кнопку выше, чтобы скопировать ссылку и отправить её друзьям.",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()

# --- Callback: Вернуться к списку команд ---
@router.callback_query(F.data == "teams_list")
async def cb_teams_list(callback: CallbackQuery, session: AsyncSession):
    user_id = callback.from_user.id
    result = await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == user_id)
    )
    teams = result.scalars().all()
    
    keyboard_rows = []
    for team in teams:
        icon = "🔗" if team.owner_id == user_id else "👁"
        keyboard_rows.append([InlineKeyboardButton(text=f"{icon} {team.name}", callback_data=f"team_info_{team.id}")])
    keyboard_rows.append([InlineKeyboardButton(text="➕ Создать новую", callback_data="team_create")])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)
    await callback.message.edit_text("📋 <b>Твои команды:</b>", reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()

# --- Вспомогательная функция обработки инвайта ---
async def handle_team_invite(message: Message, user_id: int, invite_code: str, session: AsyncSession):
    result = await session.execute(select(Team).where(Team.invite_code == invite_code))
    team = result.scalar_one_or_none()
    
    if not team:
        await message.answer("❌ Ссылка недействительна или устарела.", reply_markup=get_main_menu_keyboard())
        return
        
    result = await session.execute(
        select(TeamMember).where(TeamMember.team_id == team.id, TeamMember.user_id == user_id)
    )
    is_member = result.scalar_one_or_none()
    
    if is_member:
        await message.answer(f"ℹ️ Ты уже состоишь в команде '<b>{team.name}</b>'.", reply_markup=get_main_menu_keyboard(), parse_mode="HTML")
        return
        
    new_member = TeamMember(team_id=team.id, user_id=user_id, role="member")
    session.add(new_member)
    await session.commit()
    
    await message.answer(
        f"🎉 Успех! Ты добавлен в общий календарь команды '<b>{team.name}</b>'.\n\nТеперь ты видишь смены всех участников!", 
        reply_markup=get_main_menu_keyboard(), 
        parse_mode="HTML"
    )

# --- Обработчик кнопки "📅 Мой календарь" ---
@router.message(F.text == "📅 Мой календарь")
async def cmd_calendar(message: Message, session: AsyncSession):
    user_id = message.from_user.id
    
    # Проверяем, есть ли типы смен
    result = await session.execute(
        select(ShiftType).where(ShiftType.user_id == user_id)
    )
    shift_types = result.scalars().all()
    
    if not shift_types:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Создать первый тип смены", callback_data="shift_create")],
            [InlineKeyboardButton(text="📅 Открыть календарь", callback_data="open_calendar")]
        ])
        await message.answer(
            "📅 <b>Твой календарь смен</b>\n\n"
            "Сначала создай хотя бы один тип смены (например, 'День' или 'Ночь'), чтобы отмечать их в календаре.",
            reply_markup=keyboard,
            parse_mode="HTML"
        )
        return
    
    # Открываем календарь напрямую
    today = date.today()
    
    start_date = date(today.year, today.month, 1)
    if today.month == 12:
        end_date = date(today.year + 1, 1, 1)
    else:
        end_date = date(today.year, today.month + 1, 1)
    
    result = await session.execute(
        select(ShiftEntry, ShiftType)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .where(
            ShiftEntry.user_id == user_id,
            ShiftEntry.date >= start_date,
            ShiftEntry.date < end_date
        )
    )
    entries = result.all()
    
    shift_entries = {}
    for entry, shift_type in entries:
        shift_entries[entry.date] = shift_type.emoji
    
    from bot.calendar_handlers import generate_calendar_keyboard
    keyboard = generate_calendar_keyboard(today.year, today.month, user_id, shift_entries, mode="personal")
    
    await message.answer(
        "📅 <b>Твой календарь смен</b>\n\nНажми на день, чтобы отметить смену:",
        reply_markup=keyboard,
        parse_mode="HTML"
    )

# --- Заглушки для остальных кнопок главного меню ---
@router.message(F.text == "⚙️ Настройки")
async def cmd_settings(message: Message):
    await message.answer("⚙️ Настройки будут доступны в следующем обновлении.")

@router.message(F.text == "❓ Помощь")
async def cmd_help(message: Message):
    await message.answer(
        "ℹ️ <b>ShiftFlow</b> помогает отслеживать твои смены и делиться расписанием с близкими.\n\n"
        "📅 <b>Мой календарь</b> — отмечай свои смены на конкретные даты.\n"
        "👥 <b>Мои команды</b> — создай общий календарь и пригласи друзей.\n"
        "🔄 <b>Переключение режимов</b> — в календаре нажми '👥 Показать команду', чтобы видеть смены всех участников.\n\n"
        "💡 <b>Совет:</b> Отправь ссылку-приглашение коллегам, чтобы все видели график друг друга!",
        parse_mode="HTML"
    )