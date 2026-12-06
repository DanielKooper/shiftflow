from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from database.models import ShiftType

router = Router()

# --- Состояния для FSM (машина состояний) ---
class CreateShiftTypeStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_emoji = State()
    waiting_for_color = State()

# --- Главное меню смен ---
@router.callback_query(F.data == "shifts_menu")
async def cb_shifts_menu(callback: CallbackQuery, session: AsyncSession):
    user_id = callback.from_user.id
    
    result = await session.execute(
        select(ShiftType).where(ShiftType.user_id == user_id)
    )
    shift_types = result.scalars().all()
    
    keyboard_rows = []
    
    if not shift_types:
        keyboard_rows.append([
            InlineKeyboardButton(text="➕ Создать первый тип смены", callback_data="shift_create")
        ])
    else:
        for st in shift_types:
            keyboard_rows.append([
                InlineKeyboardButton(
                    text=f"{st.emoji} {st.name}", 
                    callback_data=f"shift_view_{st.id}"
                )
            ])
        keyboard_rows.append([
            InlineKeyboardButton(text="➕ Добавить ещё тип", callback_data="shift_create")
        ])
    
    keyboard_rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_main")])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)
    
    await callback.message.edit_text(
        "🎨 <b>Твои типы смен</b>\n\nВыбери тип для просмотра или создай новый:",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()

# --- Создание типа смены: начало ---
@router.callback_query(F.data == "shift_create")
async def cb_shift_create(callback: CallbackQuery, state: FSMContext):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="shifts_menu")]
    ])
    
    await callback.message.edit_text(
        "✏️ <b>Создание типа смены</b>\n\n"
        "Шаг 1/3: Введи <b>название</b> типа смены.\n\n"
        "Примеры: <code>День</code>, <code>Ночная смена</code>, <code>Выходной</code>",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await state.set_state(CreateShiftTypeStates.waiting_for_name)
    await callback.answer()

# --- Шаг 2: получение эмодзи ---
@router.message(CreateShiftTypeStates.waiting_for_name)
async def process_name(message: Message, state: FSMContext):
    if not message.text or len(message.text) > 30:
        await message.answer("❌ Название должно быть от 1 до 30 символов. Попробуй снова:")
        return
    
    await state.update_data(name=message.text.strip())
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🟡 День", callback_data="emoji_🟡"),
            InlineKeyboardButton(text="🌙 Ночь", callback_data="emoji_🌙"),
            InlineKeyboardButton(text="🟢 Выходной", callback_data="emoji_🟢")
        ],
        [
            InlineKeyboardButton(text="🔴", callback_data="emoji_🔴"),
            InlineKeyboardButton(text="🔵", callback_data="emoji_🔵"),
            InlineKeyboardButton(text="🟣", callback_data="emoji_🟣")
        ],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="shifts_menu")]
    ])
    
    await message.answer(
        f"✅ Название: <b>{message.text}</b>\n\n"
        "Шаг 2/3: Выбери <b>эмодзи</b> для этого типа:",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await state.set_state(CreateShiftTypeStates.waiting_for_emoji)

# --- Шаг 3: получение цвета ---
@router.callback_query(F.data.startswith("emoji_"))
async def process_emoji(callback: CallbackQuery, state: FSMContext):
    emoji = callback.data.replace("emoji_", "")
    await state.update_data(emoji=emoji)
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🟡 Жёлтый", callback_data="color_#fbbf24"),
            InlineKeyboardButton(text="🔵 Синий", callback_data="color_#3b82f6"),
            InlineKeyboardButton(text="🟢 Зелёный", callback_data="color_#10b981")
        ],
        [
            InlineKeyboardButton(text="🔴 Красный", callback_data="color_#ef4444"),
            InlineKeyboardButton(text="🟣 Фиолетовый", callback_data="color_#8b5cf6"),
            InlineKeyboardButton(text="⚫ Тёмный", callback_data="color_#374151")
        ],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="shifts_menu")]
    ])
    
    await callback.message.edit_text(
        f"✅ Эмодзи: {emoji}\n\n"
        "Шаг 3/3: Выбери <b>цвет</b> для календаря:",
        reply_markup=keyboard
    )
    await state.set_state(CreateShiftTypeStates.waiting_for_color)
    await callback.answer()

# --- Финал: сохранение в БД ---
@router.callback_query(F.data.startswith("color_"))
async def process_color(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    color = callback.data.replace("color_", "")
    data = await state.get_data()
    
    new_shift = ShiftType(
        user_id=callback.from_user.id,
        name=data["name"],
        emoji=data["emoji"],
        color_hex=color
    )
    session.add(new_shift)
    await session.commit()
    
    await state.clear()
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 К списку типов", callback_data="shifts_menu")],
        [InlineKeyboardButton(text="➕ Создать ещё", callback_data="shift_create")]
    ])
    
    await callback.message.edit_text(
        f"✅ Тип смены создан!\n\n"
        f"{data['emoji']} <b>{data['name']}</b>\n"
        f"🎨 Цвет: <code>{color}</code>",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()

# --- Просмотр типа смены ---
@router.callback_query(F.data.startswith("shift_view_"))
async def cb_shift_view(callback: CallbackQuery, session: AsyncSession):
    shift_id = int(callback.data.replace("shift_view_", ""))
    
    result = await session.execute(select(ShiftType).where(ShiftType.id == shift_id))
    shift = result.scalar_one_or_none()
    
    if not shift:
        await callback.answer("❌ Тип смены не найден", show_alert=True)
        return
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"shift_delete_{shift.id}")],
        [InlineKeyboardButton(text="🔙 Назад к списку", callback_data="shifts_menu")]
    ])
    
    await callback.message.edit_text(
        f"📋 <b>Тип смены</b>\n\n"
        f"{shift.emoji} <b>{shift.name}</b>\n"
        f"🎨 Цвет: <code>{shift.color_hex}</code>\n"
        f"🆔 ID: {shift.id}",
        reply_markup=keyboard,
        parse_mode="HTML"
    )
    await callback.answer()

# --- Удаление типа смены ---
@router.callback_query(F.data.startswith("shift_delete_"))
async def cb_shift_delete(callback: CallbackQuery, session: AsyncSession):
    shift_id = int(callback.data.replace("shift_delete_", ""))
    
    await session.execute(delete(ShiftType).where(ShiftType.id == shift_id))
    await session.commit()
    
    await callback.answer("🗑 Тип смены удалён", show_alert=True)
    
    # Возвращаемся в меню типов
    user_id = callback.from_user.id
    result = await session.execute(select(ShiftType).where(ShiftType.user_id == user_id))
    shift_types = result.scalars().all()
    
    keyboard_rows = []
    if not shift_types:
        keyboard_rows.append([InlineKeyboardButton(text="➕ Создать первый тип", callback_data="shift_create")])
    else:
        for st in shift_types:
            keyboard_rows.append([InlineKeyboardButton(text=f"{st.emoji} {st.name}", callback_data=f"shift_view_{st.id}")])
        keyboard_rows.append([InlineKeyboardButton(text="➕ Добавить ещё", callback_data="shift_create")])
    
    keyboard_rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_main")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)
    
    await callback.message.edit_text(
        "🎨 <b>Твои типы смен</b>\n\nВыбери тип для просмотра или создай новый:",
        reply_markup=keyboard,
        parse_mode="HTML"
    )

# --- Возврат в главное меню ---
@router.callback_query(F.data == "back_to_main")
async def cb_back_to_main(callback: CallbackQuery):
    from bot.handlers import get_main_menu_keyboard
    await callback.message.delete()
    await callback.message.answer(
        "🏠 Главное меню", 
        reply_markup=get_main_menu_keyboard()
    )
    await callback.answer()