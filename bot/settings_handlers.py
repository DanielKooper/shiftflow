import json
from datetime import date, timedelta

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

import tzones
from database.models import User, ShiftType, ShiftEntry, Pattern
from bot.keyboards import inline, main_menu, hours_text, get_webapp_url
from bot.reminders import reminder_text

router = Router()

HOURS_PRESETS = [0, 4, 6, 8, 10, 12, 14, 16, 24]
REM_PRESETS = ["08:00", "12:00", "18:00", "20:00", "21:00", "22:00"]
PAGE = 8


class St(StatesGroup):
    tz_manual = State()
    rem_custom = State()
    hours_custom = State()
    pat_name = State()
    pat_date = State()


async def user_of(s: AsyncSession, uid: int) -> User:
    u = (await s.execute(select(User).where(User.tg_id == uid))).scalar_one_or_none()
    if not u:
        u = User(tg_id=uid, timezone="UTC", week_start=1, reminder_enabled=False, reminder_time="20:00")
        s.add(u)
        await s.commit()
    return u


# ---------- ГЛАВНОЕ МЕНЮ НАСТРОЕК ----------

async def settings_payload(s: AsyncSession, uid: int):
    u = await user_of(s, uid)
    tz = u.timezone or "UTC"
    pats = (await s.execute(select(Pattern).where(Pattern.user_id == uid))).scalars().all()
    types = (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()
    no_hours = sum(1 for t in types if not (t.hours or 0) and not t.is_rest)

    local = tzones.now(tz)
    text = (
        "⚙️ <b>Настройки</b>\n\n"
        f"🌍 Часовой пояс: <b>{tzones.label(tz)}</b> ({tzones.offset(tz)})\n"
        f"🕒 У тебя сейчас: <b>{local.strftime('%H:%M')}</b>, {local.strftime('%d.%m')}\n"
        f"🔔 Напоминания: <b>{'включены в ' + (u.reminder_time or '20:00') if u.reminder_enabled else 'выключены'}</b>\n"
        f"🗓 Неделя начинается с: <b>{'понедельника' if (u.week_start if u.week_start is not None else 1) == 1 else 'воскресенья'}</b>\n"
        f"🔁 Автопаттернов: <b>{len(pats)}</b>\n"
        f"⏱ Типов смен: <b>{len(types)}</b>"
    )
    if no_hours:
        text += f"\n\n⚠️ У {no_hours} смен не указаны часы — статистика будет неполной."

    rows = [
        [InlineKeyboardButton(text="🌍 Часовой пояс", callback_data="st:tz")],
        [InlineKeyboardButton(text=f"🔔 Напоминания · {'вкл' if u.reminder_enabled else 'выкл'}", callback_data="st:rem")],
        [InlineKeyboardButton(text=f"🔁 Автопаттерны ({len(pats)})", callback_data="st:pat")],
        [InlineKeyboardButton(text="⏱ Часы смен", callback_data="st:hours")],
        [InlineKeyboardButton(text="🗓 Первый день недели", callback_data="st:week")],
    ]
    url = get_webapp_url()
    if url:
        from aiogram.types import WebAppInfo
        rows.append([InlineKeyboardButton(text="🚀 Открыть приложение", web_app=WebAppInfo(url=url))])
    rows.append([InlineKeyboardButton(text="🔙 В меню", callback_data="back_to_main")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.message(F.text == "⚙️ Настройки")
async def show_settings(message: Message, session: AsyncSession, state: FSMContext):
    await state.clear()
    await message.answer(**await settings_payload(session, message.from_user.id))


@router.callback_query(F.data == "st:open")
async def cb_settings(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(**await settings_payload(session, callback.from_user.id))
    await callback.answer()


# ---------- ЧАСОВОЙ ПОЯС ----------

async def tz_payload(uid: int, s: AsyncSession, page: int):
    u = await user_of(s, uid)
    pages = (len(tzones.ZONES) + PAGE - 1) // PAGE
    page = max(0, min(page, pages - 1))
    chunk = tzones.ZONES[page * PAGE:(page + 1) * PAGE]
    text = (f"🌍 <b>Часовой пояс</b>\n\nСейчас: <b>{tzones.label(u.timezone or 'UTC')}</b> "
            f"({tzones.offset(u.timezone or 'UTC')})\nВыбери свой город — от него зависят напоминания и «сегодня».")
    rows = []
    for i, (z, title) in enumerate(chunk, start=page * PAGE):
        mark = "✅ " if z == (u.timezone or "UTC") else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{title} · {tzones.offset(z)}", callback_data=f"st:tzset_{i}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"st:tzp_{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data="st:noop"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"st:tzp_{page + 1}"))
    rows.append(nav)
    rows.append([InlineKeyboardButton(text="✏️ Ввести вручную", callback_data="st:tzmanual")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.callback_query(F.data == "st:tz")
async def cb_tz(callback: CallbackQuery, session: AsyncSession):
    await callback.message.edit_text(**await tz_payload(callback.from_user.id, session, 0))
    await callback.answer()


@router.callback_query(F.data.startswith("st:tzp_"))
async def cb_tz_page(callback: CallbackQuery, session: AsyncSession):
    page = int(callback.data.split("_")[2])
    await callback.message.edit_text(**await tz_payload(callback.from_user.id, session, page))
    await callback.answer()


@router.callback_query(F.data.startswith("st:tzset_"))
async def cb_tz_set(callback: CallbackQuery, session: AsyncSession):
    idx = int(callback.data.split("_")[2])
    if not 0 <= idx < len(tzones.ZONES):
        await callback.answer("Не найдено", show_alert=True)
        return
    u = await user_of(session, callback.from_user.id)
    u.timezone = tzones.ZONES[idx][0]
    u.last_reminded_on = None
    await session.commit()
    await callback.answer(f"Часовой пояс: {tzones.label(u.timezone)}")
    await callback.message.edit_text(**await settings_payload(session, callback.from_user.id))


@router.callback_query(F.data == "st:tzmanual")
async def cb_tz_manual(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "✏️ Напиши название часового пояса в формате IANA.\n\n"
        "Примеры: <code>Europe/Moscow</code>, <code>Asia/Novosibirsk</code>, <code>Europe/Berlin</code>",
        reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="st:tz")]]),
    )
    await state.set_state(St.tz_manual)
    await callback.answer()


@router.message(St.tz_manual)
async def msg_tz_manual(message: Message, state: FSMContext, session: AsyncSession):
    name = (message.text or "").strip()
    if not tzones.valid(name):
        await message.answer("❌ Не знаю такой пояс. Пример: <code>Europe/Moscow</code>. Попробуй ещё:")
        return
    u = await user_of(session, message.from_user.id)
    u.timezone = name
    u.last_reminded_on = None
    await session.commit()
    await state.clear()
    await message.answer(f"✅ Пояс: <b>{tzones.label(name)}</b> ({tzones.offset(name)})",
                         reply_markup=main_menu())
    await message.answer(**await settings_payload(session, message.from_user.id))


# ---------- НАПОМИНАНИЯ ----------

async def rem_payload(uid: int, s: AsyncSession):
    u = await user_of(s, uid)
    tz = u.timezone or "UTC"
    text = (
        "🔔 <b>Напоминания о смене</b>\n\n"
        "Каждый вечер я напишу, какая смена завтра, во сколько начало и сколько часов.\n\n"
        f"Состояние: <b>{'включены' if u.reminder_enabled else 'выключены'}</b>\n"
        f"Время: <b>{u.reminder_time or '20:00'}</b> по {tzones.label(tz)} ({tzones.offset(tz)})"
    )
    rows = [[InlineKeyboardButton(
        text="🔕 Выключить" if u.reminder_enabled else "🔔 Включить", callback_data="st:remtog"
    )]]
    line = []
    for t in REM_PRESETS:
        line.append(InlineKeyboardButton(text=("• " if t == u.reminder_time else "") + t, callback_data=f"st:remt_{t}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="✏️ Своё время", callback_data="st:remcustom")])
    rows.append([InlineKeyboardButton(text="🧪 Прислать пример", callback_data="st:remtest")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.callback_query(F.data == "st:rem")
async def cb_rem(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(**await rem_payload(callback.from_user.id, session))
    await callback.answer()


@router.callback_query(F.data == "st:remtog")
async def cb_rem_toggle(callback: CallbackQuery, session: AsyncSession):
    u = await user_of(session, callback.from_user.id)
    u.reminder_enabled = not bool(u.reminder_enabled)
    u.last_reminded_on = None
    await session.commit()
    await callback.answer("Напоминания включены" if u.reminder_enabled else "Напоминания выключены")
    await callback.message.edit_text(**await rem_payload(callback.from_user.id, session))


@router.callback_query(F.data.startswith("st:remt_"))
async def cb_rem_time(callback: CallbackQuery, session: AsyncSession):
    value = callback.data.split("_", 2)[2]
    if not tzones.hhmm_ok(value):
        await callback.answer("Неверное время", show_alert=True)
        return
    u = await user_of(session, callback.from_user.id)
    u.reminder_time = value
    u.last_reminded_on = None
    await session.commit()
    await callback.answer(f"Время: {value}")
    await callback.message.edit_text(**await rem_payload(callback.from_user.id, session))


@router.callback_query(F.data == "st:remcustom")
async def cb_rem_custom(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "✏️ Напиши время напоминания в формате <code>ЧЧ:ММ</code>\n\nНапример: <code>19:30</code>",
        reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="st:rem")]]),
    )
    await state.set_state(St.rem_custom)
    await callback.answer()


@router.message(St.rem_custom)
async def msg_rem_custom(message: Message, state: FSMContext, session: AsyncSession):
    value = (message.text or "").strip()
    if not tzones.hhmm_ok(value):
        await message.answer("❌ Формат <code>ЧЧ:ММ</code>, например <code>19:30</code>. Попробуй ещё:")
        return
    u = await user_of(session, message.from_user.id)
    u.reminder_time = value
    u.last_reminded_on = None
    await session.commit()
    await state.clear()
    await message.answer(**await rem_payload(message.from_user.id, session))


@router.callback_query(F.data == "st:remtest")
async def cb_rem_test(callback: CallbackQuery, session: AsyncSession):
    u = await user_of(session, callback.from_user.id)
    tomorrow = tzones.now(u.timezone or "UTC").date() + timedelta(days=1)
    text = await reminder_text(session, u, tomorrow)
    await callback.bot.send_message(callback.from_user.id, "🧪 <b>Пример напоминания</b>\n\n" + text)
    await callback.answer("Отправил в чат")


# ---------- ПЕРВЫЙ ДЕНЬ НЕДЕЛИ ----------

@router.callback_query(F.data == "st:week")
async def cb_week(callback: CallbackQuery, session: AsyncSession):
    u = await user_of(session, callback.from_user.id)
    cur = u.week_start if u.week_start is not None else 1
    await callback.message.edit_text(
        f"🗓 <b>Первый день недели</b>\n\nСейчас: <b>{'понедельник' if cur == 1 else 'воскресенье'}</b>",
        reply_markup=inline([
            [InlineKeyboardButton(text=("✅ " if cur == 1 else "") + "Понедельник", callback_data="st:weekset_1"),
             InlineKeyboardButton(text=("✅ " if cur == 0 else "") + "Воскресенье", callback_data="st:weekset_0")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("st:weekset_"))
async def cb_week_set(callback: CallbackQuery, session: AsyncSession):
    u = await user_of(session, callback.from_user.id)
    u.week_start = int(callback.data.split("_")[2])
    await session.commit()
    await callback.answer("Сохранил")
    await callback.message.edit_text(**await settings_payload(session, callback.from_user.id))


# ---------- ЧАСЫ СМЕН ----------

async def hours_payload(uid: int, s: AsyncSession):
    types = (await s.execute(select(ShiftType).where(ShiftType.user_id == uid).order_by(ShiftType.id))).scalars().all()
    if not types:
        return {
            "text": "⏱ <b>Часы смен</b>\n\nСначала создай тип смены.",
            "reply_markup": inline([
                [InlineKeyboardButton(text="➕ Создать тип", callback_data="shift_create")],
                [InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")],
            ]),
        }
    total = sum(float(t.hours or 0) for t in types)
    text = "⏱ <b>Часы смен</b>\n\nУкажи длительность каждой смены — я посчитаю часы за месяц.\n\n"
    rows = []
    for t in types:
        mark = "🌴 выходной" if t.is_rest else hours_text(t.hours)
        start = f" · с {t.start_time}" if t.start_time else ""
        text += f"{t.emoji} {t.name} — <b>{mark}</b>{start}\n"
        rows.append([InlineKeyboardButton(text=f"{t.emoji} {t.name} · {mark}", callback_data=f"st:h_{t.id}")])
    text += f"\nСуммарно в наборе: {hours_text(total)}"
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.callback_query(F.data == "st:hours")
async def cb_hours(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(**await hours_payload(callback.from_user.id, session))
    await callback.answer()


async def one_type_payload(uid: int, tid: int, s: AsyncSession):
    t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none()
    if not t:
        return None
    text = (f"{t.emoji} <b>{t.name}</b>\n\n"
            f"Длительность: <b>{'выходной' if t.is_rest else hours_text(t.hours)}</b>\n"
            f"Начало: <b>{t.start_time or 'не указано'}</b>\n\n"
            "Выбери количество часов:")
    rows, line = [], []
    for h in HOURS_PRESETS:
        label = "🌴 0 ч" if h == 0 else f"{h} ч"
        if not t.is_rest and float(t.hours or 0) == h and h != 0:
            label = "✅ " + label
        if t.is_rest and h == 0:
            label = "✅ 🌴 0 ч"
        line.append(InlineKeyboardButton(text=label, callback_data=f"st:hv_{tid}_{h}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="✏️ Своё значение", callback_data=f"st:hc_{tid}")])
    rows.append([InlineKeyboardButton(
        text="🌴 Это выходной" if not t.is_rest else "🧑‍🏭 Это рабочая смена",
        callback_data=f"st:hr_{tid}")])
    rows.append([InlineKeyboardButton(text="🕒 Время начала", callback_data=f"st:hs_{tid}")])
    rows.append([InlineKeyboardButton(text="🔙 К списку", callback_data="st:hours")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.callback_query(F.data.startswith("st:h_"))
async def cb_one_type(callback: CallbackQuery, session: AsyncSession):
    tid = int(callback.data.split("_")[2])
    payload = await one_type_payload(callback.from_user.id, tid, session)
    if not payload:
        await callback.answer("Тип не найден", show_alert=True)
        return
    await callback.message.edit_text(**payload)
    await callback.answer()


@router.callback_query(F.data.startswith("st:hv_"))
async def cb_hours_value(callback: CallbackQuery, session: AsyncSession):
    _, _, tid, h = callback.data.split("_")
    tid, h = int(tid), float(h)
    t = (await session.execute(select(ShiftType).where(ShiftType.id == tid,
                                                      ShiftType.user_id == callback.from_user.id))).scalar_one_or_none()
    if not t:
        await callback.answer("Тип не найден", show_alert=True)
        return
    t.hours = h
    t.is_rest = (h == 0)
    await session.commit()
    await callback.answer("Сохранил")
    await callback.message.edit_text(**await one_type_payload(callback.from_user.id, tid, session))


@router.callback_query(F.data.startswith("st:hr_"))
async def cb_hours_rest(callback: CallbackQuery, session: AsyncSession):
    tid = int(callback.data.split("_")[2])
    t = (await session.execute(select(ShiftType).where(ShiftType.id == tid,
                                                      ShiftType.user_id == callback.from_user.id))).scalar_one_or_none()
    if not t:
        await callback.answer("Тип не найден", show_alert=True)
        return
    t.is_rest = not bool(t.is_rest)
    if t.is_rest:
        t.hours = 0
    elif not (t.hours or 0):
        t.hours = 8
    await session.commit()
    await callback.answer("Сохранил")
    await callback.message.edit_text(**await one_type_payload(callback.from_user.id, tid, session))


@router.callback_query(F.data.startswith("st:hc_"))
async def cb_hours_custom(callback: CallbackQuery, state: FSMContext):
    tid = int(callback.data.split("_")[2])
    await state.update_data(tid=tid)
    await callback.message.edit_text(
        "✏️ Напиши количество часов числом.\n\nПримеры: <code>12</code>, <code>7.5</code>, <code>0</code>\n"
        "<i>0 — это выходной.</i>",
        reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data=f"st:h_{tid}")]]),
    )
    await state.set_state(St.hours_custom)
    await callback.answer()


@router.message(St.hours_custom)
async def msg_hours_custom(message: Message, state: FSMContext, session: AsyncSession):
    raw = (message.text or "").replace(",", ".").strip()
    try:
        h = float(raw)
    except ValueError:
        await message.answer("❌ Нужно число, например <code>12</code> или <code>7.5</code>:")
        return
    if not 0 <= h <= 24:
        await message.answer("❌ От 0 до 24 часов:")
        return
    data = await state.get_data()
    tid = data.get("tid")
    t = (await session.execute(select(ShiftType).where(ShiftType.id == tid,
                                                      ShiftType.user_id == message.from_user.id))).scalar_one_or_none()
    if not t:
        await state.clear()
        await message.answer("❌ Тип смены не найден.", reply_markup=main_menu())
        return
    t.hours = h
    t.is_rest = (h == 0)
    await session.commit()
    await state.clear()
    await message.answer(**await one_type_payload(message.from_user.id, tid, session))


@router.callback_query(F.data.startswith("st:hs_"))
async def cb_start_time(callback: CallbackQuery, session: AsyncSession):
    tid = int(callback.data.split("_")[2])
    rows, line = [], []
    for t in ["07:00", "08:00", "09:00", "10:00", "12:00", "16:00", "19:00", "20:00", "22:00"]:
        line.append(InlineKeyboardButton(text=t, callback_data=f"st:hsv_{tid}_{t}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="🚫 Без времени", callback_data=f"st:hsv_{tid}_none")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"st:h_{tid}")])
    await callback.message.edit_text("🕒 <b>Время начала смены</b>\n\nИспользуется в напоминаниях.",
                                     reply_markup=inline(rows))
    await callback.answer()


@router.callback_query(F.data.startswith("st:hsv_"))
async def cb_start_value(callback: CallbackQuery, session: AsyncSession):
    _, _, tid, value = callback.data.split("_")
    tid = int(tid)
    t = (await session.execute(select(ShiftType).where(ShiftType.id == tid,
                                                      ShiftType.user_id == callback.from_user.id))).scalar_one_or_none()
    if not t:
        await callback.answer("Тип не найден", show_alert=True)
        return
    t.start_time = None if value == "none" else value
    await session.commit()
    await callback.answer("Сохранил")
    await callback.message.edit_text(**await one_type_payload(callback.from_user.id, tid, session))


# ---------- АВТОПАТТЕРНЫ ----------

async def pat_payload(uid: int, s: AsyncSession):
    pats = (await s.execute(select(Pattern).where(Pattern.user_id == uid).order_by(Pattern.id))).scalars().all()
    types = {t.id: t for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    text = "🔁 <b>Автопаттерны</b>\n\nСобери цикл смен один раз — применяй на месяцы вперёд.\n"
    rows = []
    if not pats:
        text += "\n<i>Пока нет сохранённых циклов.</i>"
    else:
        text += "\n"
        for p in pats:
            try:
                cycle = json.loads(p.cycle)
            except Exception:
                cycle = []
            signs = "".join(types[c].emoji for c in cycle if c in types) or "—"
            hours = sum(float(types[c].hours or 0) for c in cycle if c in types)
            text += f"• <b>{p.name}</b>: {signs} · {hours_text(hours)} за цикл\n"
            rows.append([InlineKeyboardButton(text=f"🔁 {p.name} · {len(cycle)} шагов", callback_data=f"st:pv_{p.id}")])
    rows.append([InlineKeyboardButton(text="➕ Собрать новый цикл", callback_data="st:pnew")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.callback_query(F.data == "st:pat")
async def cb_pat(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(**await pat_payload(callback.from_user.id, session))
    await callback.answer()


async def builder_payload(uid: int, s: AsyncSession, cycle: list):
    types = (await s.execute(select(ShiftType).where(ShiftType.user_id == uid).order_by(ShiftType.id))).scalars().all()
    by_id = {t.id: t for t in types}
    signs = " ".join(by_id[c].emoji for c in cycle if c in by_id) or "пока пусто"
    hours = sum(float(by_id[c].hours or 0) for c in cycle if c in by_id)
    text = ("🔁 <b>Сборка цикла</b>\n\n"
            f"Последовательность: {signs}\n"
            f"Шагов: <b>{len(cycle)}</b> · часов за цикл: <b>{hours_text(hours)}</b>\n\n"
            "Нажимай на смены в том порядке, в котором они идут. Например: День, День, Выходной, Выходной.")
    rows, line = [], []
    for t in types:
        line.append(InlineKeyboardButton(text=f"{t.emoji} {t.name}", callback_data=f"st:padd_{t.id}"))
        if len(line) == 2:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="↩️ Убрать последний", callback_data="st:pback"),
                 InlineKeyboardButton(text="✅ Сохранить", callback_data="st:pdone")])
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="st:pat")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.callback_query(F.data == "st:pnew")
async def cb_pat_new(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    types = (await session.execute(select(ShiftType).where(ShiftType.user_id == callback.from_user.id))).scalars().all()
    if not types:
        await callback.answer("Сначала создай типы смен", show_alert=True)
        return
    await state.update_data(cycle=[])
    await callback.message.edit_text(**await builder_payload(callback.from_user.id, session, []))
    await callback.answer()


@router.callback_query(F.data.startswith("st:padd_"))
async def cb_pat_add(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    data = await state.get_data()
    cycle = list(data.get("cycle") or [])
    if len(cycle) >= 31:
        await callback.answer("Максимум 31 шаг", show_alert=True)
        return
    cycle.append(int(callback.data.split("_")[2]))
    await state.update_data(cycle=cycle)
    await callback.message.edit_text(**await builder_payload(callback.from_user.id, session, cycle))
    await callback.answer()


@router.callback_query(F.data == "st:pback")
async def cb_pat_back(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    data = await state.get_data()
    cycle = list(data.get("cycle") or [])
    if cycle:
        cycle.pop()
    await state.update_data(cycle=cycle)
    await callback.message.edit_text(**await builder_payload(callback.from_user.id, session, cycle))
    await callback.answer()


@router.callback_query(F.data == "st:pdone")
async def cb_pat_done(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    cycle = data.get("cycle") or []
    if not cycle:
        await callback.answer("Добавь хотя бы одну смену", show_alert=True)
        return
    await callback.message.edit_text(
        "✏️ Как назвать цикл?\n\nНапример: <code>2 через 2</code> или <code>День-ночь</code>",
        reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="st:pat")]]),
    )
    await state.set_state(St.pat_name)
    await callback.answer()


@router.message(St.pat_name)
async def msg_pat_name(message: Message, state: FSMContext, session: AsyncSession):
    name = (message.text or "").strip()[:40]
    if not name:
        await message.answer("❌ Нужно название:")
        return
    data = await state.get_data()
    cycle = data.get("cycle") or []
    if not cycle:
        await state.clear()
        await message.answer("❌ Цикл пуст.", reply_markup=main_menu())
        return
    session.add(Pattern(user_id=message.from_user.id, name=name, cycle=json.dumps(cycle), months=1))
    await session.commit()
    await state.clear()
    await message.answer(**await pat_payload(message.from_user.id, session))


async def pat_view_payload(uid: int, pid: int, s: AsyncSession):
    p = (await s.execute(select(Pattern).where(Pattern.id == pid, Pattern.user_id == uid))).scalar_one_or_none()
    if not p:
        return None
    types = {t.id: t for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    try:
        cycle = json.loads(p.cycle)
    except Exception:
        cycle = []
    lines, hours = [], 0.0
    for i, c in enumerate(cycle, 1):
        t = types.get(c)
        if not t:
            lines.append(f"{i}. ⚠️ удалённая смена")
            continue
        hours += float(t.hours or 0)
        lines.append(f"{i}. {t.emoji} {t.name} — {'выходной' if t.is_rest else hours_text(t.hours)}")
    text = f"🔁 <b>{p.name}</b>\n\n" + "\n".join(lines) + f"\n\nЧасов за цикл: <b>{hours_text(hours)}</b>"
    rows = [
        [InlineKeyboardButton(text="▶️ Применить", callback_data=f"st:pa_{pid}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"st:pd_{pid}")],
        [InlineKeyboardButton(text="🔙 К списку", callback_data="st:pat")],
    ]
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


@router.callback_query(F.data.startswith("st:pv_"))
async def cb_pat_view(callback: CallbackQuery, session: AsyncSession):
    pid = int(callback.data.split("_")[2])
    payload = await pat_view_payload(callback.from_user.id, pid, session)
    if not payload:
        await callback.answer("Не найдено", show_alert=True)
        return
    await callback.message.edit_text(**payload)
    await callback.answer()


@router.callback_query(F.data.startswith("st:pd_"))
async def cb_pat_del(callback: CallbackQuery, session: AsyncSession):
    pid = int(callback.data.split("_")[2])
    await session.execute(delete(Pattern).where(Pattern.id == pid, Pattern.user_id == callback.from_user.id))
    await session.commit()
    await callback.answer("Удалено")
    await callback.message.edit_text(**await pat_payload(callback.from_user.id, session))


@router.callback_query(F.data.startswith("st:pa_"))
async def cb_pat_apply(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    pid = int(callback.data.split("_")[2])
    u = await user_of(session, callback.from_user.id)
    today = tzones.now(u.timezone or "UTC").date()
    await state.update_data(pid=pid)
    rows = [
        [InlineKeyboardButton(text=f"Сегодня · {today.strftime('%d.%m')}", callback_data=f"st:ps_{pid}_0"),
         InlineKeyboardButton(text="Завтра", callback_data=f"st:ps_{pid}_1")],
        [InlineKeyboardButton(text="С 1-го числа этого месяца", callback_data=f"st:ps_{pid}_first")],
        [InlineKeyboardButton(text="✏️ Своя дата", callback_data=f"st:psd_{pid}")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data=f"st:pv_{pid}")],
    ]
    await callback.message.edit_text("▶️ <b>С какой даты начать?</b>", reply_markup=inline(rows))
    await callback.answer()


async def months_payload(uid: int, pid: int, start: date, s: AsyncSession):
    return {
        "text": f"📆 Старт: <b>{start.strftime('%d.%m.%Y')}</b>\n\nНа сколько месяцев заполнить?",
        "reply_markup": inline([
            [InlineKeyboardButton(text="1 мес", callback_data=f"st:pm_{pid}_{start.isoformat()}_1"),
             InlineKeyboardButton(text="3 мес", callback_data=f"st:pm_{pid}_{start.isoformat()}_3")],
            [InlineKeyboardButton(text="6 мес", callback_data=f"st:pm_{pid}_{start.isoformat()}_6"),
             InlineKeyboardButton(text="12 мес", callback_data=f"st:pm_{pid}_{start.isoformat()}_12")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data=f"st:pa_{pid}")],
        ]),
    }


@router.callback_query(F.data.startswith("st:ps_"))
async def cb_pat_start(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    _, _, pid, kind = callback.data.split("_")
    pid = int(pid)
    u = await user_of(session, callback.from_user.id)
    today = tzones.now(u.timezone or "UTC").date()
    start = today.replace(day=1) if kind == "first" else today + timedelta(days=int(kind))
    await state.update_data(start=start.isoformat())
    await callback.message.edit_text(**await months_payload(callback.from_user.id, pid, start, session))
    await callback.answer()


@router.callback_query(F.data.startswith("st:psd_"))
async def cb_pat_date(callback: CallbackQuery, state: FSMContext):
    pid = int(callback.data.split("_")[2])
    await state.update_data(pid=pid)
    await callback.message.edit_text(
        "✏️ Напиши дату старта в формате <code>ДД.ММ.ГГГГ</code>\n\nНапример: <code>01.01.2027</code>",
        reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data=f"st:pa_{pid}")]]),
    )
    await state.set_state(St.pat_date)
    await callback.answer()


@router.message(St.pat_date)
async def msg_pat_date(message: Message, state: FSMContext, session: AsyncSession):
    from datetime import datetime
    raw = (message.text or "").strip()
    try:
        start = datetime.strptime(raw, "%d.%m.%Y").date()
    except ValueError:
        await message.answer("❌ Формат <code>ДД.ММ.ГГГГ</code>, например <code>01.01.2027</code>:")
        return
    data = await state.get_data()
    pid = data.get("pid")
    await state.update_data(start=start.isoformat())
    await state.set_state(None)
    await message.answer(**await months_payload(message.from_user.id, pid, start, session))


@router.callback_query(F.data.startswith("st:pm_"))
async def cb_pat_months(callback: CallbackQuery, session: AsyncSession):
    _, _, pid, start_iso, months = callback.data.split("_")
    pid, months = int(pid), int(months)
    start = date.fromisoformat(start_iso)
    uid = callback.from_user.id

    p = (await session.execute(select(Pattern).where(Pattern.id == pid, Pattern.user_id == uid))).scalar_one_or_none()
    if not p:
        await callback.answer("Паттерн не найден", show_alert=True)
        return
    try:
        cycle = json.loads(p.cycle)
    except Exception:
        cycle = []
    types = {t.id: t for t in (await session.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    if not cycle or any(c not in types for c in cycle):
        await callback.answer("Типы смен изменились — пересобери цикл", show_alert=True)
        return

    end = date(start.year + (start.month - 1 + months) // 12, (start.month - 1 + months) % 12 + 1, 1)
    days = []
    d = start
    while d < end and len(days) < 400:
        days.append(d)
        d += timedelta(days=1)

    existing = (await session.execute(
        select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date.in_(days))
    )).scalars().all()
    by_date = {e.date: e for e in existing}

    hours = 0.0
    for i, d in enumerate(days):
        tid = cycle[i % len(cycle)]
        if d in by_date:
            by_date[d].shift_type_id = tid
        else:
            e = ShiftEntry(user_id=uid, date=d, shift_type_id=tid)
            session.add(e)
            by_date[d] = e
        hours += float(types[tid].hours or 0)
    p.months = months
    await session.commit()

    await callback.answer("Готово!")
    await callback.message.edit_text(
        f"✅ <b>{p.name}</b> применён\n\n"
        f"📆 {start.strftime('%d.%m.%Y')} → {(end - timedelta(days=1)).strftime('%d.%m.%Y')}\n"
        f"🗓 Заполнено дней: <b>{len(days)}</b>\n"
        f"⏱ Часов: <b>{hours_text(hours)}</b>",
        reply_markup=inline([
            [InlineKeyboardButton(text="📊 Статистика", callback_data="stat_today")],
            [InlineKeyboardButton(text="📅 Календарь в чате", callback_data="open_calendar")],
            [InlineKeyboardButton(text="🔙 К паттернам", callback_data="st:pat")],
        ]),
    )


@router.callback_query(F.data == "st:noop")
async def cb_noop(callback: CallbackQuery):
    await callback.answer()