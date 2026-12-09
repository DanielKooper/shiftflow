from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

import worktime as wt
from database.models import ShiftType, ShiftEntry
from bot.keyboards import inline, main_menu, hours_text

router = Router()

HOURS_PRESETS = [8, 10, 12, 16, 24]
BREAK_PRESETS = [0, 30, 45, 60, 90]


class CreateShift(StatesGroup):
    name = State()
    emoji = State()
    color = State()
    hours = State()
    lunch = State()


def break_label(minutes: int) -> str:
    return "без обеда" if minutes == 0 else (f"{minutes} мин" if minutes < 60 else
                                            (f"{minutes // 60} ч" if minutes % 60 == 0
                                             else f"{minutes // 60} ч {minutes % 60} м"))


async def types_payload(user_id: int, session: AsyncSession):
    types = (await session.execute(
        select(ShiftType).where(ShiftType.user_id == user_id).order_by(ShiftType.id)
    )).scalars().all()
    rows = [[InlineKeyboardButton(
        text=f"{t.emoji} {t.name} · {'🌴 вых' if wt.is_rest(t) else hours_text(wt.net(t))}",
        callback_data=f"sh:view:{t.id}")] for t in types]
    rows.append([InlineKeyboardButton(
        text="➕ Создать первую смену" if not types else "➕ Добавить смену", callback_data="sh:create")])
    rows.append([InlineKeyboardButton(text="⏱ Часы и обеды", callback_data="st:hours")])
    rows.append([InlineKeyboardButton(text="🔙 В меню", callback_data="menu:main")])
    return {"text": "🎨 <b>Твои смены</b>\n\nЧасы указаны уже без обеда.", "reply_markup": inline(rows)}


@router.callback_query(F.data == "sh:menu")
async def cb_menu(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    await state.clear()
    await callback.message.edit_text(**await types_payload(callback.from_user.id, session))
    await callback.answer()


@router.callback_query(F.data == "sh:create")
async def cb_create(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "✏️ <b>Новая смена</b>\n\nШаг 1/5: название.\n\nПримеры: <code>День</code>, <code>Ночь</code>, <code>Выходной</code>",
        reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="sh:menu")]]),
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
        f"✅ Название: <b>{name}</b>\n\nШаг 2/5: выбери знак:",
        reply_markup=inline([
            [InlineKeyboardButton(text="☀️", callback_data="sh:e:☀️"),
             InlineKeyboardButton(text="🌙", callback_data="sh:e:🌙"),
             InlineKeyboardButton(text="🌴", callback_data="sh:e:🌴")],
            [InlineKeyboardButton(text="🛌", callback_data="sh:e:🛌"),
             InlineKeyboardButton(text="⚡", callback_data="sh:e:⚡"),
             InlineKeyboardButton(text="🔧", callback_data="sh:e:🔧")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="sh:menu")],
        ]),
    )
    await state.set_state(CreateShift.emoji)


@router.callback_query(CreateShift.emoji, F.data.startswith("sh:e:"))
async def step_emoji(callback: CallbackQuery, state: FSMContext):
    await state.update_data(emoji=callback.data.split(":", 2)[2])
    await callback.message.edit_text(
        "Шаг 3/5: выбери цвет:",
        reply_markup=inline([
            [InlineKeyboardButton(text="🟡 Жёлтый", callback_data="sh:c:fbbf24"),
             InlineKeyboardButton(text="🔵 Синий", callback_data="sh:c:3b82f6")],
            [InlineKeyboardButton(text="🟢 Зелёный", callback_data="sh:c:10b981"),
             InlineKeyboardButton(text="🔴 Красный", callback_data="sh:c:ef4444")],
            [InlineKeyboardButton(text="🟣 Фиолетовый", callback_data="sh:c:8b5cf6"),
             InlineKeyboardButton(text="🩵 Голубой", callback_data="sh:c:22d3ee")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="sh:menu")],
        ]),
    )
    await state.set_state(CreateShift.color)
    await callback.answer()


@router.callback_query(CreateShift.color, F.data.startswith("sh:c:"))
async def step_color(callback: CallbackQuery, state: FSMContext):
    await state.update_data(color="#" + callback.data.split(":", 2)[2])
    rows = [[InlineKeyboardButton(text=f"{h} ч", callback_data=f"sh:h:{h}") for h in HOURS_PRESETS[:3]],
            [InlineKeyboardButton(text=f"{h} ч", callback_data=f"sh:h:{h}") for h in HOURS_PRESETS[3:]],
            [InlineKeyboardButton(text="🌴 Это выходной (0 ч)", callback_data="sh:h:0")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="sh:menu")]]
    await callback.message.edit_text(
        "Шаг 4/5: <b>сколько часов ты на работе?</b>\n\n"
        "Указывай всё время на смене — обед вычтем отдельным шагом.",
        reply_markup=inline(rows),
    )
    await state.set_state(CreateShift.hours)
    await callback.answer()


@router.callback_query(CreateShift.hours, F.data.startswith("sh:h:"))
async def step_hours(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    try:
        hours = float(callback.data.split(":", 2)[2])
    except ValueError:
        await callback.answer("Некорректные часы", show_alert=True)
        return
    hours = max(0.0, min(24.0, hours))
    await state.update_data(hours=hours)

    if hours == 0:
        await save_shift(callback, state, session, 0)
        return

    rows, line = [], []
    for m in BREAK_PRESETS:
        if m > hours * 60:
            continue
        line.append(InlineKeyboardButton(text=break_label(m), callback_data=f"sh:b:{m}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="sh:menu")])
    await callback.message.edit_text(
        f"Шаг 5/5: <b>обед и перерывы</b>\n\nСмена {hours_text(hours)}. "
        "Выбери, сколько времени не идёт в рабочее время.",
        reply_markup=inline(rows),
    )
    await state.set_state(CreateShift.lunch)
    await callback.answer()


@router.callback_query(CreateShift.lunch, F.data.startswith("sh:b:"))
async def step_lunch(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    try:
        minutes = int(callback.data.split(":", 2)[2])
    except ValueError:
        await callback.answer("Некорректное значение", show_alert=True)
        return
    await save_shift(callback, state, session, minutes)


async def save_shift(callback: CallbackQuery, state: FSMContext, session: AsyncSession, minutes: int):
    data = await state.get_data()
    hours = float(data.get("hours") or 0)
    minutes = max(0, min(int(minutes), int(round(hours * 60))))
    t = ShiftType(
        user_id=callback.from_user.id,
        name=data.get("name") or "Смена",
        emoji=data.get("emoji") or "🟦",
        color_hex=data.get("color") or "#3b82f6",
        hours=hours, break_minutes=minutes, is_rest=(hours == 0),
    )
    session.add(t)
    await session.commit()
    await state.clear()
    await callback.message.edit_text(
        f"✅ Смена создана: {t.emoji} <b>{t.name}</b>\n⏱ {wt.summary(t)}",
        reply_markup=inline([
            [InlineKeyboardButton(text="🕒 Время начала", callback_data=f"st:hs:{t.id}")],
            [InlineKeyboardButton(text="📋 К списку смен", callback_data="sh:menu")],
            [InlineKeyboardButton(text="➕ Создать ещё", callback_data="sh:create")],
        ]),
    )
    await callback.answer("Готово!")


@router.callback_query(F.data.startswith("sh:view:"))
async def cb_view(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        await callback.answer("Некорректные данные", show_alert=True)
        return
    sid = int(parts[2])
    t = (await session.execute(
        select(ShiftType).where(ShiftType.id == sid, ShiftType.user_id == callback.from_user.id)
    )).scalar_one_or_none()
    if not t:
        await callback.answer("Не найдено", show_alert=True)
        return
    end = wt.end_time(t)
    text = (f"{t.emoji} <b>{t.name}</b>\n\n"
            f"🏢 На работе: <b>{hours_text(wt.gross(t))}</b>\n"
            f"🍽 Обед: <b>{wt.fmt_minutes(t.break_minutes)}</b>\n"
            f"⏱ В зачёт: <b>{hours_text(wt.net(t))}</b>\n"
            f"🕒 Начало: {t.start_time or 'не указано'}")
    if end:
        text += f" → {end}"
    await callback.message.edit_text(
        text,
        reply_markup=inline([
            [InlineKeyboardButton(text="⏱ Часы", callback_data=f"st:h:{t.id}"),
             InlineKeyboardButton(text="🍽 Обед", callback_data=f"st:br:{t.id}")],
            [InlineKeyboardButton(text="🕒 Время начала", callback_data=f"st:hs:{t.id}")],
            [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"sh:del:{t.id}")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="sh:menu")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("sh:del:"))
async def cb_delete(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        await callback.answer("Некорректные данные", show_alert=True)
        return
    sid = int(parts[2])
    uid = callback.from_user.id
    await session.execute(delete(ShiftEntry).where(ShiftEntry.shift_type_id == sid, ShiftEntry.user_id == uid))
    await session.execute(delete(ShiftType).where(ShiftType.id == sid, ShiftType.user_id == uid))
    await session.commit()
    await callback.answer("🗑 Удалено")
    await callback.message.edit_text(**await types_payload(uid, session))