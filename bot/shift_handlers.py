from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ShiftType, ShiftEntry
from bot.keyboards import inline, main_menu, hours_text

router = Router()

HOURS_PRESETS = [0, 8, 10, 12, 16, 24]


class CreateShift(StatesGroup):
    name = State()
    emoji = State()
    color = State()
    hours = State()


async def types_payload(user_id: int, session: AsyncSession):
    types = (await session.execute(
        select(ShiftType).where(ShiftType.user_id == user_id).order_by(ShiftType.id)
    )).scalars().all()
    rows = [[InlineKeyboardButton(
        text=f"{t.emoji} {t.name} · {'🌴' if t.is_rest else hours_text(t.hours)}",
        callback_data=f"shift_view_{t.id}")] for t in types]
    rows.append([InlineKeyboardButton(
        text="➕ Создать первый тип" if not types else "➕ Добавить тип", callback_data="shift_create")])
    rows.append([InlineKeyboardButton(text="⏱ Часы всех смен", callback_data="st:hours")])
    rows.append([InlineKeyboardButton(text="🔙 В меню", callback_data="back_to_main")])
    return {"text": "🎨 <b>Твои типы смен</b>", "reply_markup": inline(rows)}


@router.callback_query(F.data == "shifts_menu")
async def cb_menu(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    await state.clear()
    await callback.message.edit_text(**await types_payload(callback.from_user.id, session))
    await callback.answer()


@router.callback_query(F.data == "shift_create")
async def cb_create(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "✏️ <b>Новая смена</b>\n\nШаг 1/4: название.\n\nПримеры: <code>День</code>, <code>Ночь</code>, <code>Выходной</code>",
        reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="shifts_menu")]]),
    )
    await state.set_state(CreateShift.name)
    await callback.answer()


@router.message(CreateShift.name)
async def step_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if not name or len(name) > 30:
        await message.answer("❌ Название от 1 до 30 символов:")
        return
    await state.update_data(name=name)
    await message.answer(
        f"✅ Название: <b>{name}</b>\n\nШаг 2/4: выбери знак:",
        reply_markup=inline([
            [InlineKeyboardButton(text="🟡", callback_data="e_🟡"),
             InlineKeyboardButton(text="🌙", callback_data="e_🌙"),
             InlineKeyboardButton(text="🟢", callback_data="e_🟢")],
            [InlineKeyboardButton(text="🔴", callback_data="e_🔴"),
             InlineKeyboardButton(text="🔵", callback_data="e_🔵"),
             InlineKeyboardButton(text="🟣", callback_data="e_🟣")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="shifts_menu")],
        ]),
    )
    await state.set_state(CreateShift.emoji)


@router.callback_query(CreateShift.emoji, F.data.startswith("e_"))
async def step_emoji(callback: CallbackQuery, state: FSMContext):
    await state.update_data(emoji=callback.data[2:])
    await callback.message.edit_text(
        "Шаг 3/4: выбери цвет:",
        reply_markup=inline([
            [InlineKeyboardButton(text="🟡 Жёлтый", callback_data="c_fbbf24"),
             InlineKeyboardButton(text="🔵 Синий", callback_data="c_3b82f6")],
            [InlineKeyboardButton(text="🟢 Зелёный", callback_data="c_10b981"),
             InlineKeyboardButton(text="🔴 Красный", callback_data="c_ef4444")],
            [InlineKeyboardButton(text="🟣 Фиолетовый", callback_data="c_8b5cf6"),
             InlineKeyboardButton(text="⚫ Тёмный", callback_data="c_374151")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="shifts_menu")],
        ]),
    )
    await state.set_state(CreateShift.color)
    await callback.answer()


@router.callback_query(CreateShift.color, F.data.startswith("c_"))
async def step_color(callback: CallbackQuery, state: FSMContext):
    await state.update_data(color="#" + callback.data[2:])
    rows, line = [], []
    for h in HOURS_PRESETS:
        line.append(InlineKeyboardButton(text="🌴 выходной" if h == 0 else f"{h} ч", callback_data=f"h_{h}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="shifts_menu")])
    await callback.message.edit_text(
        "Шаг 4/4: <b>сколько часов длится смена?</b>\n\n"
        "Это нужно для статистики часов за месяц. 0 — выходной.",
        reply_markup=inline(rows),
    )
    await state.set_state(CreateShift.hours)
    await callback.answer()


@router.callback_query(CreateShift.hours, F.data.startswith("h_"))
async def step_hours(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    hours = float(callback.data[2:])
    data = await state.get_data()
    t = ShiftType(
        user_id=callback.from_user.id,
        name=data["name"], emoji=data["emoji"], color_hex=data["color"],
        hours=hours, is_rest=(hours == 0),
    )
    session.add(t)
    await session.commit()
    await state.clear()
    await callback.message.edit_text(
        f"✅ Создана смена: {t.emoji} <b>{t.name}</b>\n"
        f"⏱ {'выходной' if t.is_rest else hours_text(t.hours)}",
        reply_markup=inline([
            [InlineKeyboardButton(text="🕒 Указать время начала", callback_data=f"st:hs_{t.id}")],
            [InlineKeyboardButton(text="📋 К списку смен", callback_data="shifts_menu")],
            [InlineKeyboardButton(text="➕ Создать ещё", callback_data="shift_create")],
        ]),
    )
    await callback.answer("Готово!")


@router.callback_query(F.data.startswith("shift_view_"))
async def cb_view(callback: CallbackQuery, session: AsyncSession):
    sid = int(callback.data.split("_")[2])
    t = (await session.execute(
        select(ShiftType).where(ShiftType.id == sid, ShiftType.user_id == callback.from_user.id)
    )).scalar_one_or_none()
    if not t:
        await callback.answer("Не найдено", show_alert=True)
        return
    await callback.message.edit_text(
        f"{t.emoji} <b>{t.name}</b>\n"
        f"⏱ {'выходной' if t.is_rest else hours_text(t.hours)}\n"
        f"🕒 Начало: {t.start_time or 'не указано'}\n"
        f"🎨 Цвет: <code>{t.color_hex}</code>",
        reply_markup=inline([
            [InlineKeyboardButton(text="⏱ Часы и время", callback_data=f"st:h_{t.id}")],
            [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"shift_del_{t.id}")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="shifts_menu")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("shift_del_"))
async def cb_delete(callback: CallbackQuery, session: AsyncSession):
    sid = int(callback.data.split("_")[2])
    uid = callback.from_user.id
    await session.execute(delete(ShiftEntry).where(ShiftEntry.shift_type_id == sid, ShiftEntry.user_id == uid))
    await session.execute(delete(ShiftType).where(ShiftType.id == sid, ShiftType.user_id == uid))
    await session.commit()
    await callback.answer("🗑 Удалено")
    await callback.message.edit_text(**await types_payload(uid, session))


@router.callback_query(F.data == "back_to_main")
async def cb_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.message.answer("🏠 Главное меню", reply_markup=main_menu())
    await callback.answer()