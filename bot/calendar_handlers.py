from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from database.models import ShiftType, ShiftEntry, Team, TeamMember, User
from datetime import datetime, date, timedelta
import calendar

router = Router()

# --- Генерация клавиатуры календаря (личный) ---
def generate_calendar_keyboard(year: int, month: int, user_id: int, shift_entries: dict, mode: str = "personal") -> InlineKeyboardMarkup:
    """
    shift_entries: dict {date_obj: shift_emoji}
    mode: 'personal' или 'team'
    """
    keyboard = []
    
    # Заголовок с навигацией
    month_name = calendar.month_name[month]
    mode_icon = "👥" if mode == "team" else "👤"
    header = [
        InlineKeyboardButton(text="◀️", callback_data=f"cal_prev_{year}_{month}_{mode}"),
        InlineKeyboardButton(text=f"{mode_icon} {month_name} {year}", callback_data="cal_noop"),
        InlineKeyboardButton(text="▶️", callback_data=f"cal_next_{year}_{month}_{mode}")
    ]
    keyboard.append(header)
    
    # Переключатель режима
    if mode == "personal":
        keyboard.append([
            InlineKeyboardButton(text="👥 Показать команду", callback_data=f"cal_switch_team_{year}_{month}")
        ])
    else:
        keyboard.append([
            InlineKeyboardButton(text="👤 Показать мой", callback_data=f"cal_switch_personal_{year}_{month}")
        ])
    
    # Дни недели
    keyboard.append([
        InlineKeyboardButton(text="Пн", callback_data="cal_noop"),
        InlineKeyboardButton(text="Вт", callback_data="cal_noop"),
        InlineKeyboardButton(text="Ср", callback_data="cal_noop"),
        InlineKeyboardButton(text="Чт", callback_data="cal_noop"),
        InlineKeyboardButton(text="Пт", callback_data="cal_noop"),
        InlineKeyboardButton(text="Сб", callback_data="cal_noop"),
        InlineKeyboardButton(text="Вс", callback_data="cal_noop"),
    ])
    
    # Получаем календарь месяца
    cal = calendar.monthcalendar(year, month)
    
    for week in cal:
        row = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(text=" ", callback_data="cal_noop"))
            else:
                current_date = date(year, month, day)
                if current_date in shift_entries:
                    emoji_data = shift_entries[current_date]
                    # Для команды может быть несколько эмодзи в один день
                    if isinstance(emoji_data, list):
                        # Показываем до 3 эмодзи, иначе "+"
                        if len(emoji_data) <= 3:
                            button_text = f"{day}{''.join(emoji_data)}"
                        else:
                            button_text = f"{day}{''.join(emoji_data[:3])}+"
                    else:
                        button_text = f"{day}{emoji_data}"
                else:
                    button_text = str(day)
                
                if mode == "personal":
                    row.append(InlineKeyboardButton(
                        text=button_text,
                        callback_data=f"cal_day_{year}_{month}_{day}"
                    ))
                else:
                    # В режиме команды нельзя редактировать — только просмотр
                    row.append(InlineKeyboardButton(
                        text=button_text,
                        callback_data=f"cal_team_day_{year}_{month}_{day}"
                    ))
        keyboard.append(row)
    
    # Нижние кнопки
    keyboard.append([
        InlineKeyboardButton(text="📅 Сегодня", callback_data=f"cal_today_{mode}"),
        InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_main")
    ])
    
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

# --- Открытие календаря ---
@router.callback_query(F.data == "open_calendar")
async def cb_open_calendar(callback: CallbackQuery, session: AsyncSession):
    today = date.today()
    await show_calendar(callback, today.year, today.month, session, mode="personal")

@router.callback_query(F.data.startswith("cal_today_"))
async def cb_cal_today(callback: CallbackQuery, session: AsyncSession):
    mode = callback.data.split("_")[2]
    today = date.today()
    await show_calendar(callback, today.year, today.month, session, mode=mode)

# --- Навигация по месяцам ---
@router.callback_query(F.data.startswith("cal_prev_"))
async def cb_cal_prev(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month, mode = int(parts[2]), int(parts[3]), parts[4]
    
    if month == 1:
        year -= 1
        month = 12
    else:
        month -= 1
    
    await show_calendar(callback, year, month, session, mode=mode)

@router.callback_query(F.data.startswith("cal_next_"))
async def cb_cal_next(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month, mode = int(parts[2]), int(parts[3]), parts[4]
    
    if month == 12:
        year += 1
        month = 1
    else:
        month += 1
    
    await show_calendar(callback, year, month, session, mode=mode)

# --- Переключение режимов ---
@router.callback_query(F.data.startswith("cal_switch_team_"))
async def cb_switch_to_team(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month = int(parts[3]), int(parts[4])
    user_id = callback.from_user.id
    
    # Проверяем, есть ли у пользователя команды
    result = await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == user_id)
    )
    teams = result.scalars().all()
    
    if not teams:
        await callback.answer("❌ У тебя пока нет команд. Создай в разделе '👥 Мои команды'", show_alert=True)
        return
    
    if len(teams) == 1:
        # Одна команда — показываем сразу её
        await show_calendar(callback, year, month, session, mode="team", team_id=teams[0].id)
    else:
        # Несколько команд — даём выбрать
        keyboard_rows = []
        for team in teams:
            keyboard_rows.append([
                InlineKeyboardButton(text=f"👥 {team.name}", callback_data=f"cal_team_select_{team.id}_{year}_{month}")
            ])
        keyboard_rows.append([
            InlineKeyboardButton(text="🔙 Назад", callback_data=f"cal_back_{year}_{month}")
        ])
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)
        
        await callback.message.edit_text(
            "👥 <b>Выбери команду для просмотра:</b>",
            reply_markup=keyboard,
            parse_mode="HTML"
        )
        await callback.answer()

@router.callback_query(F.data.startswith("cal_team_select_"))
async def cb_team_select(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    team_id, year, month = int(parts[3]), int(parts[4]), int(parts[5])
    await show_calendar(callback, year, month, session, mode="team", team_id=team_id)

@router.callback_query(F.data.startswith("cal_switch_personal_"))
async def cb_switch_to_personal(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month = int(parts[3]), int(parts[4])
    await show_calendar(callback, year, month, session, mode="personal")

# --- Показ календаря ---
async def show_calendar(callback: CallbackQuery, year: int, month: int, session: AsyncSession, mode: str = "personal", team_id: int = None):
    user_id = callback.from_user.id
    
    start_date = date(year, month, 1)
    if month == 12:
        end_date = date(year + 1, 1, 1)
    else:
        end_date = date(year, month + 1, 1)
    
    if mode == "personal":
        # Личный календарь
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
        
        keyboard = generate_calendar_keyboard(year, month, user_id, shift_entries, mode="personal")
        text = "📅 <b>Твой календарь смен</b>\n\nНажми на день, чтобы отметить смену:"
    else:
        # Календарь команды
        # Получаем всех участников команды
        result = await session.execute(
            select(User)
            .join(TeamMember, User.tg_id == TeamMember.user_id)
            .where(TeamMember.team_id == team_id)
        )
        members = result.scalars().all()
        member_ids = [m.tg_id for m in members]
        
        # Получаем информацию о команде
        result = await session.execute(select(Team).where(Team.id == team_id))
        team = result.scalar_one()
        
        # Получаем все смены всех участников за месяц
        result = await session.execute(
            select(ShiftEntry, ShiftType, User)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .join(User, ShiftEntry.user_id == User.tg_id)
            .where(
                ShiftEntry.user_id.in_(member_ids),
                ShiftEntry.date >= start_date,
                ShiftEntry.date < end_date
            )
        )
        entries = result.all()
        
        # Формируем словарь {дата: [список эмодзи]} и легенду
        shift_entries = {}
        legend = {}  # {username: [список "эмодзи тип"]}
        
        for entry, shift_type, user in entries:
            if entry.date not in shift_entries:
                shift_entries[entry.date] = []
            shift_entries[entry.date].append(shift_type.emoji)
            
            user_key = user.username or str(user.tg_id)
            if user_key not in legend:
                legend[user_key] = []
            shift_info = f"{shift_type.emoji} {shift_type.name}"
            if shift_info not in legend[user_key]:
                legend[user_key].append(shift_info)
        
        keyboard = generate_calendar_keyboard(year, month, user_id, shift_entries, mode="team")
        
        # Формируем легенду
        legend_text = "\n\n<b>👥 Участники:</b>\n"
        for username, shifts in legend.items():
            legend_text += f"• @{username}: {', '.join(shifts)}\n"
        
        if not legend:
            legend_text = "\n\n<i>Пока никто не отметил смены в этом месяце</i>"
        
        text = f"👥 <b>Календарь команды '{team.name}'</b>{legend_text}"
    
    await callback.message.edit_text(
        text,
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()

# --- Нажатие на конкретный день (личный режим) ---
@router.callback_query(F.data.startswith("cal_day_"))
async def cb_cal_day(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month, day = int(parts[2]), int(parts[3]), int(parts[4])
    selected_date = date(year, month, day)
    user_id = callback.from_user.id
    
    # Проверяем, есть ли уже смена на этот день
    result = await session.execute(
        select(ShiftEntry, ShiftType)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .where(ShiftEntry.user_id == user_id, ShiftEntry.date == selected_date)
    )
    existing = result.first()
    
    # Получаем все типы смен пользователя
    result = await session.execute(
        select(ShiftType).where(ShiftType.user_id == user_id)
    )
    shift_types = result.scalars().all()
    
    if not shift_types:
        await callback.answer("❌ Сначала создай типы смен в разделе 'Мой календарь'", show_alert=True)
        return
    
    # Формируем клавиатуру
    keyboard_rows = []
    
    if existing:
        entry, shift_type = existing
        keyboard_rows.append([
            InlineKeyboardButton(
                text=f"✅ Текущая: {shift_type.emoji} {shift_type.name}",
                callback_data="cal_noop"
            )
        ])
        keyboard_rows.append([
            InlineKeyboardButton(text="🗑 Удалить смену", callback_data=f"cal_delete_{year}_{month}_{day}")
        ])
        keyboard_rows.append([InlineKeyboardButton(text="🔄 Изменить тип:", callback_data="cal_noop")])
    
    # Кнопки выбора типа смены
    for st in shift_types:
        keyboard_rows.append([
            InlineKeyboardButton(
                text=f"{st.emoji} {st.name}",
                callback_data=f"cal_set_{year}_{month}_{day}_{st.id}"
            )
        ])
    
    keyboard_rows.append([
        InlineKeyboardButton(text="🔙 Назад к календарю", callback_data=f"cal_back_{year}_{month}")
    ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)
    
    date_str = selected_date.strftime("%d.%m.%Y")
    await callback.message.edit_text(
        f"📅 <b>{date_str}</b>\n\nВыбери тип смены:",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()

# --- Просмотр дня в режиме команды ---
@router.callback_query(F.data.startswith("cal_team_day_"))
async def cb_cal_team_day(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month, day = int(parts[3]), int(parts[4]), int(parts[5])
    selected_date = date(year, month, day)
    user_id = callback.from_user.id
    
    # Получаем все команды пользователя
    result = await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == user_id)
    )
    teams = result.scalars().all()
    
    # Собираем смены всех участников за этот день
    day_info = []
    for team in teams:
        # Участники команды
        result = await session.execute(
            select(User).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team.id)
        )
        members = result.scalars().all()
        member_ids = [m.tg_id for m in members]
        
        # Смены за день
        result = await session.execute(
            select(ShiftEntry, ShiftType, User)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .join(User, ShiftEntry.user_id == User.tg_id)
            .where(
                ShiftEntry.user_id.in_(member_ids),
                ShiftEntry.date == selected_date
            )
        )
        entries = result.all()
        
        for entry, shift_type, user in entries:
            day_info.append({
                "team": team.name,
                "user": user.username or str(user.tg_id),
                "shift": f"{shift_type.emoji} {shift_type.name}"
            })
    
    # Формируем текст
    date_str = selected_date.strftime("%d.%m.%Y")
    text = f"📅 <b>{date_str}</b>\n\n"
    
    if not day_info:
        text += "<i>Никто не отметил смены на этот день</i>"
    else:
        for info in day_info:
            text += f"• @{info['user']} ({info['team']}): {info['shift']}\n"
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Назад к календарю", callback_data=f"cal_back_{year}_{month}")]
    ])
    
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()

# --- Установка смены на день ---
@router.callback_query(F.data.startswith("cal_set_"))
async def cb_cal_set(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month, day, shift_type_id = int(parts[2]), int(parts[3]), int(parts[4]), int(parts[5])
    selected_date = date(year, month, day)
    user_id = callback.from_user.id
    
    result = await session.execute(
        select(ShiftEntry).where(ShiftEntry.user_id == user_id, ShiftEntry.date == selected_date)
    )
    existing = result.scalar_one_or_none()
    
    if existing:
        existing.shift_type_id = shift_type_id
    else:
        new_entry = ShiftEntry(
            user_id=user_id,
            date=selected_date,
            shift_type_id=shift_type_id
        )
        session.add(new_entry)
    
    await session.commit()
    await callback.answer("✅ Смена отмечена!")
    
    await show_calendar(callback, year, month, session, mode="personal")

# --- Удаление смены ---
@router.callback_query(F.data.startswith("cal_delete_"))
async def cb_cal_delete(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month, day = int(parts[2]), int(parts[3]), int(parts[4])
    selected_date = date(year, month, day)
    user_id = callback.from_user.id
    
    await session.execute(
        delete(ShiftEntry).where(ShiftEntry.user_id == user_id, ShiftEntry.date == selected_date)
    )
    await session.commit()
    
    await callback.answer("🗑 Смена удалена!")
    
    await show_calendar(callback, year, month, session, mode="personal")

# --- Возврат к календарю ---
@router.callback_query(F.data.startswith("cal_back_"))
async def cb_cal_back(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    year, month = int(parts[2]), int(parts[3])
    await show_calendar(callback, year, month, session, mode="personal")

# --- Заглушка для неактивных кнопок ---
@router.callback_query(F.data == "cal_noop")
async def cb_cal_noop(callback: CallbackQuery):
    await callback.answer()