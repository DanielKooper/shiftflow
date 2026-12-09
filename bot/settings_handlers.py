import json
from datetime import date, timedelta, datetime

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, WebAppInfo
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

import tzones
import worktime as wt
from database.models import User, ShiftType, ShiftEntry, Pattern
from bot.keyboards import inline, main_menu, hours_text, get_webapp_url
from bot.reminders import reminder_text

router = Router()

HOURS_PRESETS = [0, 4, 6, 8, 10, 12, 14, 16, 24]
BREAK_PRESETS = [0, 15, 30, 45, 60, 90, 120]
REM_PRESETS = ["08:00", "12:00", "18:00", "20:00", "21:00", "22:00"]
START_PRESETS = ["07:00", "08:00", "09:00", "10:00", "12:00", "16:00", "19:00", "20:00", "22:00"]
PAGE = 8


class St(StatesGroup):
    tz_manual = State()
    rem_custom = State()
    hours_custom = State()
    break_custom = State()
    pat_name = State()
    pat_date = State()


def hhmm_pack(value: str) -> str:
    return value.replace(":", "")


def hhmm_unpack(value: str):
    if value == "none":
        return None
    if len(value) == 4 and value.isdigit():
        return f"{value[:2]}:{value[2:]}"
    return None


def break_label(minutes: int) -> str:
    if minutes == 0:
        return "без обеда"
    if minutes < 60:
        return f"{minutes} мин"
    return f"{minutes // 60} ч" if minutes % 60 == 0 else f"{minutes // 60} ч {minutes % 60} м"


async def user_of(s: AsyncSession, uid: int) -> User:
    u = (await s.execute(select(User).where(User.tg_id == uid))).scalar_one_or_none()
    if not u:
        u = User(tg_id=uid, timezone="UTC", week_start=1, reminder_enabled=False, reminder_time="20:00")
        s.add(u)
        await s.commit()
    return u


# ================= Payloads =================

async def settings_payload(s: AsyncSession, uid: int):
    u = await user_of(s, uid)
    tz = u.timezone or "UTC"
    pats = (await s.execute(select(Pattern).where(Pattern.user_id == uid))).scalars().all()
    types = (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()
    no_hours = sum(1 for t in types if wt.gross(t) <= 0 and not wt.is_rest(t))
    local = tzones.now(tz)
    week = u.week_start if u.week_start is not None else 1

    text = (
        "⚙️ <b>Настройки</b>\n\n"
        f"🌍 Часовой пояс: <b>{tzones.label(tz)}</b> ({tzones.offset(tz)})\n"
        f"🕒 У тебя сейчас: <b>{local.strftime('%H:%M')}</b>, {local.strftime('%d.%m')}\n"
        f"🔔 Напоминания: <b>{'включены в ' + (u.reminder_time or '20:00') if u.reminder_enabled else 'выключены'}</b>\n"
        f"🗓 Неделя с: <b>{'понедельника' if week == 1 else 'воскресенья'}</b>\n"
        f"🔁 Автопаттернов: <b>{len(pats)}</b>\n"
        f"🎨 Смен: <b>{len(types)}</b>"
    )
    if no_hours:
        text += f"\n\n⚠️ У {no_hours} смен не указаны часы."

    rows = [
        [InlineKeyboardButton(text="🌍 Часовой пояс", callback_data="st:tz")],
        [InlineKeyboardButton(text=f"🔔 Напоминания · {'вкл' if u.reminder_enabled else 'выкл'}", callback_data="st:rem")],
        [InlineKeyboardButton(text=f"🔁 Автопаттерны ({len(pats)})", callback_data="st:pat")],
        [InlineKeyboardButton(text="⏱ Часы и обеды смен", callback_data="st:hours")],
        [InlineKeyboardButton(text="🗓 Первый день недели", callback_data="st:week")],
    ]
    url = get_webapp_url()
    if url:
        rows.append([InlineKeyboardButton(text="🚀 Открыть приложение", web_app=WebAppInfo(url=url))])
    rows.append([InlineKeyboardButton(text="🔙 В меню", callback_data="menu:main")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def tz_payload(uid: int, s: AsyncSession, page: int):
    u = await user_of(s, uid)
    pages = (len(tzones.ZONES) + PAGE - 1) // PAGE
    page = max(0, min(page, pages - 1))
    chunk = tzones.ZONES[page * PAGE:(page + 1) * PAGE]
    text = (f"🌍 <b>Часовой пояс</b>\n\nСейчас: <b>{tzones.label(u.timezone or 'UTC')}</b> "
            f"({tzones.offset(u.timezone or 'UTC')})\n\nОт него зависят напоминания и «сегодня».")
    rows = []
    for i, (z, title) in enumerate(chunk, start=page * PAGE):
        mark = "✅ " if z == (u.timezone or "UTC") else ""
        rows.append([InlineKeyboardButton(text=f"{mark}{title} · {tzones.offset(z)}", callback_data=f"st:tzset:{i}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"st:tzp:{page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data="st:noop"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"st:tzp:{page + 1}"))
    rows.append(nav)
    rows.append([InlineKeyboardButton(text="✏️ Ввести вручную", callback_data="st:tzmanual")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def rem_payload(uid: int, s: AsyncSession):
    u = await user_of(s, uid)
    tz = u.timezone or "UTC"
    text = (
        "🔔 <b>Напоминания о смене</b>\n\n"
        "Каждый вечер напишу, какая смена завтра, во сколько начало и сколько рабочих часов.\n\n"
        f"Состояние: <b>{'включены' if u.reminder_enabled else 'выключены'}</b>\n"
        f"Время: <b>{u.reminder_time or '20:00'}</b> · {tzones.label(tz)} ({tzones.offset(tz)})"
    )
    rows = [[InlineKeyboardButton(text="🔕 Выключить" if u.reminder_enabled else "🔔 Включить",
                                  callback_data="st:remtog")]]
    line = []
    for t in REM_PRESETS:
        line.append(InlineKeyboardButton(text=("• " if t == u.reminder_time else "") + t,
                                         callback_data=f"st:remt:{hhmm_pack(t)}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="✏️ Своё время", callback_data="st:remcustom")])
    rows.append([InlineKeyboardButton(text="🧪 Прислать пример", callback_data="st:remtest")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def hours_payload(uid: int, s: AsyncSession):
    types = (await s.execute(select(ShiftType).where(ShiftType.user_id == uid).order_by(ShiftType.id))).scalars().all()
    if not types:
        return {
            "text": "⏱ <b>Часы и обеды</b>\n\nСначала создай смену.",
            "reply_markup": inline([
                [InlineKeyboardButton(text="➕ Создать смену", callback_data="sh:create")],
                [InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")],
            ]),
        }
    text = "⏱ <b>Часы и обеды смен</b>\n\nОбед вычитается, выходные в зачёт не идут.\n\n"
    rows = []
    for t in types:
        if wt.is_rest(t):
            line = "🌴 выходной"
        else:
            line = hours_text(wt.net(t))
            if wt.break_hours(t):
                line += f" ({hours_text(wt.gross(t))} − {hours_text(wt.break_hours(t))})"
        text += f"{t.emoji} {t.name} — <b>{line}</b>\n"
        rows.append([InlineKeyboardButton(text=f"{t.emoji} {t.name} · {line}", callback_data=f"st:h:{t.id}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def type_payload(uid: int, tid: int, s: AsyncSession):
    t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none()
    if not t:
        return None
    end = wt.end_time(t)
    text = (f"{t.emoji} <b>{t.name}</b>\n\n"
            f"🏢 На работе: <b>{hours_text(wt.gross(t))}</b>\n"
            f"🍽 Обед: <b>{wt.fmt_minutes(t.break_minutes)}</b>\n"
            f"⏱ В зачёт: <b>{hours_text(wt.net(t))}</b>\n"
            f"🕒 Начало: <b>{t.start_time or 'не указано'}</b>")
    if end:
        text += f" → {end}"
    text += "\n\nВыбери длительность смены:"
    rows, line = [], []
    for h in HOURS_PRESETS:
        if h == 0:
            label = ("✅ " if wt.is_rest(t) else "") + "🌴 0 ч"
        else:
            label = ("✅ " if not wt.is_rest(t) and abs(wt.gross(t) - h) < 0.01 else "") + f"{h} ч"
        line.append(InlineKeyboardButton(text=label, callback_data=f"st:hv:{tid}:{h}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="✏️ Своё значение", callback_data=f"st:hc:{tid}")])
    rows.append([InlineKeyboardButton(text=f"🍽 Обед: {break_label(int(t.break_minutes or 0))}", callback_data=f"st:br:{tid}")])
    rows.append([InlineKeyboardButton(text="🌴 Это выходной" if not wt.is_rest(t) else "🧑‍🏭 Это рабочая смена",
                                      callback_data=f"st:hr:{tid}")])
    rows.append([InlineKeyboardButton(text="🕒 Время начала", callback_data=f"st:hs:{tid}")])
    rows.append([InlineKeyboardButton(text="🔙 К списку", callback_data="st:hours")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def break_payload(uid: int, tid: int, s: AsyncSession):
    t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none()
    if not t:
        return None
    cur = int(t.break_minutes or 0)
    text = (f"🍽 <b>Обед и перерывы</b>\n\n{t.emoji} {t.name}: смена {hours_text(wt.gross(t))}\n"
            f"Сейчас: <b>{wt.fmt_minutes(cur)}</b>\n"
            f"В зачёт идёт: <b>{hours_text(wt.net(t))}</b>\n\n"
            "Это время не считается рабочим.")
    rows, line = [], []
    for m in BREAK_PRESETS:
        if m > wt.gross(t) * 60:
            continue
        label = ("✅ " if m == cur else "") + break_label(m)
        line.append(InlineKeyboardButton(text=label, callback_data=f"st:bv:{tid}:{m}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="✏️ Своё значение", callback_data=f"st:bc:{tid}")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"st:h:{tid}")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def start_payload(uid: int, tid: int, s: AsyncSession):
    t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none()
    if not t:
        return None
    rows, line = [], []
    for v in START_PRESETS:
        label = ("✅ " if t.start_time == v else "") + v
        line.append(InlineKeyboardButton(text=label, callback_data=f"st:hsv:{tid}:{hhmm_pack(v)}"))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="🚫 Без времени", callback_data=f"st:hsv:{tid}:none")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data=f"st:h:{tid}")])
    end = wt.end_time(t)
    text = f"🕒 <b>Время начала</b>\n\n{t.emoji} {t.name}"
    if end:
        text += f"\nОкончание: <b>{end}</b>"
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def pat_payload(uid: int, s: AsyncSession):
    pats = (await s.execute(select(Pattern).where(Pattern.user_id == uid).order_by(Pattern.id))).scalars().all()
    types = {t.id: t for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    text = "🔁 <b>Автопаттерны</b>\n\nСобери цикл один раз — применяй на месяцы вперёд.\n"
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
            hours = sum(wt.net(types[c]) for c in cycle if c in types)
            text += f"• <b>{p.name}</b>: {signs} · {hours_text(hours)} за цикл\n"
            rows.append([InlineKeyboardButton(text=f"🔁 {p.name} · {len(cycle)} шагов", callback_data=f"st:pv:{p.id}")])
    rows.append([InlineKeyboardButton(text="➕ Собрать новый цикл", callback_data="st:pnew")])
    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


async def builder_payload(uid: int, s: AsyncSession, cycle: list):
    types = (await s.execute(select(ShiftType).where(ShiftType.user_id == uid).order_by(ShiftType.id))).scalars().all()
    by_id = {t.id: t for t in types}
    signs = " ".join(by_id[c].emoji for c in cycle if c in by_id) or "пока пусто"
    hours = sum(wt.net(by_id[c]) for c in cycle if c in by_id)
    text = ("🔁 <b>Сборка цикла</b>\n\n"
            f"Последовательность: {signs}\n"
            f"Шагов: <b>{len(cycle)}</b> · рабочих часов за цикл: <b>{hours_text(hours)}</b>\n\n"
            "Нажимай смены в том порядке, в котором они идут: День, День, Выходной, Выходной.")
    rows, line = [], []
    for t in types:
        line.append(InlineKeyboardButton(text=f"{t.emoji} {t.name}", callback_data=f"st:padd:{t.id}"))
        if len(line) == 2:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([InlineKeyboardButton(text="↩️ Убрать последний", callback_data="st:pback"),
                 InlineKeyboardButton(text="✅ Сохранить", callback_data="st:pdone")])
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="st:pat")])
    return {"text": text, "reply_markup": inline(rows), "parse_mode": "HTML"}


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
        hours += wt.net(t)
        lines.append(f"{i}. {t.emoji} {t.name} — {wt.summary(t)}")
    text = f"🔁 <b>{p.name}</b>\n\n" + "\n".join(lines) + f"\n\nРабочих часов за цикл: <b>{hours_text(hours)}</b>"
    return {"text": text, "reply_markup": inline([
        [InlineKeyboardButton(text="▶️ Применить", callback_data=f"st:pa:{pid}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"st:pd:{pid}")],
        [InlineKeyboardButton(text="🔙 К списку", callback_data="st:pat")],
    ]), "parse_mode": "HTML"}


async def months_payload(pid: int, start: date):
    iso = start.isoformat()
    return {
        "text": f"📆 Старт: <b>{start.strftime('%d.%m.%Y')}</b>\n\nНа сколько месяцев заполнить?",
        "reply_markup": inline([
            [InlineKeyboardButton(text="1 мес", callback_data=f"st:pm:{pid}:{iso}:1"),
             InlineKeyboardButton(text="3 мес", callback_data=f"st:pm:{pid}:{iso}:3")],
            [InlineKeyboardButton(text="6 мес", callback_data=f"st:pm:{pid}:{iso}:6"),
             InlineKeyboardButton(text="12 мес", callback_data=f"st:pm:{pid}:{iso}:12")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data=f"st:pa:{pid}")],
        ]),
    }


# ================= Единый диспетчер st: =================

@router.message(F.text == "⚙️ Настройки")
async def show_settings(message: Message, session: AsyncSession, state: FSMContext):
    await state.clear()
    await message.answer(**await settings_payload(session, message.from_user.id))


@router.callback_query(F.data.startswith("st:"))
async def st_dispatch(callback: CallbackQuery, session: AsyncSession, state: FSMContext):
    parts = callback.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    args = parts[2:]
    uid = callback.from_user.id
    s = session

    def num(i, default=None):
        try:
            return int(args[i])
        except (IndexError, ValueError):
            return default

    async def show(payload):
        if payload is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await callback.message.edit_text(**payload)
        await callback.answer()

    if action == "noop":
        await callback.answer()
        return

    if action == "open":
        await state.clear()
        await show(await settings_payload(s, uid))
        return

    # ---- часовой пояс ----
    if action == "tz":
        await state.clear()
        await show(await tz_payload(uid, s, 0))
        return
    if action == "tzp":
        await show(await tz_payload(uid, s, num(0, 0)))
        return
    if action == "tzset":
        idx = num(0)
        if idx is None or not 0 <= idx < len(tzones.ZONES):
            await callback.answer("Не найдено", show_alert=True)
            return
        u = await user_of(s, uid)
        u.timezone = tzones.ZONES[idx][0]
        u.last_reminded_on = None
        await s.commit()
        await callback.answer(f"Пояс: {tzones.label(u.timezone)}")
        await callback.message.edit_text(**await settings_payload(s, uid))
        return
    if action == "tzmanual":
        await callback.message.edit_text(
            "✏️ Напиши часовой пояс в формате IANA.\n\nПримеры: <code>Europe/Moscow</code>, <code>Asia/Novosibirsk</code>",
            reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="st:tz")]]),
        )
        await state.set_state(St.tz_manual)
        await callback.answer()
        return

    # ---- напоминания ----
    if action == "rem":
        await state.clear()
        await show(await rem_payload(uid, s))
        return
    if action == "remtog":
        u = await user_of(s, uid)
        u.reminder_enabled = not bool(u.reminder_enabled)
        u.last_reminded_on = None
        await s.commit()
        await callback.answer("Включены" if u.reminder_enabled else "Выключены")
        await callback.message.edit_text(**await rem_payload(uid, s))
        return
    if action == "remt":
        value = hhmm_unpack(args[0] if args else "")
        if not value or not tzones.hhmm_ok(value):
            await callback.answer("Неверное время", show_alert=True)
            return
        u = await user_of(s, uid)
        u.reminder_time = value
        u.last_reminded_on = None
        await s.commit()
        await callback.answer(f"Время: {value}")
        await callback.message.edit_text(**await rem_payload(uid, s))
        return
    if action == "remcustom":
        await callback.message.edit_text(
            "✏️ Напиши время в формате <code>ЧЧ:ММ</code>\n\nНапример: <code>19:30</code>",
            reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="st:rem")]]),
        )
        await state.set_state(St.rem_custom)
        await callback.answer()
        return
    if action == "remtest":
        u = await user_of(s, uid)
        tomorrow = tzones.now(u.timezone or "UTC").date() + timedelta(days=1)
        text = await reminder_text(s, u, tomorrow)
        await callback.bot.send_message(uid, "🧪 <b>Пример напоминания</b>\n\n" + text)
        await callback.answer("Отправил в чат")
        return

    # ---- неделя ----
    if action == "week":
        u = await user_of(s, uid)
        cur = u.week_start if u.week_start is not None else 1
        await show({"text": f"🗓 <b>Первый день недели</b>\n\nСейчас: <b>{'понедельник' if cur == 1 else 'воскресенье'}</b>",
                    "reply_markup": inline([
                        [InlineKeyboardButton(text=("✅ " if cur == 1 else "") + "Понедельник", callback_data="st:weekset:1"),
                         InlineKeyboardButton(text=("✅ " if cur == 0 else "") + "Воскресенье", callback_data="st:weekset:0")],
                        [InlineKeyboardButton(text="🔙 Назад", callback_data="st:open")],
                    ])})
        return
    if action == "weekset":
        value = num(0)
        if value not in (0, 1):
            await callback.answer("Неверное значение", show_alert=True)
            return
        u = await user_of(s, uid)
        u.week_start = value
        await s.commit()
        await callback.answer("Сохранил")
        await callback.message.edit_text(**await settings_payload(s, uid))
        return

    # ---- часы / обед / время ----
    if action == "hours":
        await state.clear()
        await show(await hours_payload(uid, s))
        return
    if action == "h":
        tid = num(0)
        if tid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await state.clear()
        await show(await type_payload(uid, tid, s))
        return
    if action == "hv":
        tid, h = num(0), num(1)
        if tid is None or h is None:
            await callback.answer("Некорректные данные", show_alert=True)
            return
        t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none()
        if not t:
            await callback.answer("Смена не найдена", show_alert=True)
            return
        t.hours = float(max(0, min(24, h)))
        t.is_rest = t.hours == 0
        t.break_minutes = max(0, min(int(t.break_minutes or 0), int(round(t.hours * 60))))
        await s.commit()
        await callback.answer("Сохранил")
        await callback.message.edit_text(**await type_payload(uid, tid, s))
        return
    if action == "hc":
        tid = num(0)
        if tid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await state.update_data(tid=tid)
        await callback.message.edit_text(
            "✏️ Напиши часы числом: <code>12</code>, <code>7.5</code>, <code>0</code>\n<i>0 — выходной.</i>",
            reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data=f"st:h:{tid}")]]),
        )
        await state.set_state(St.hours_custom)
        await callback.answer()
        return
    if action == "hr":
        tid = num(0)
        t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none() if tid else None
        if not t:
            await callback.answer("Смена не найдена", show_alert=True)
            return
        if wt.is_rest(t):
            t.is_rest = False
            if wt.gross(t) <= 0:
                t.hours = 8
        else:
            t.is_rest = True
        await s.commit()
        await callback.answer("Сохранил")
        await callback.message.edit_text(**await type_payload(uid, tid, s))
        return
    if action == "br":
        tid = num(0)
        if tid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await state.clear()
        await show(await break_payload(uid, tid, s))
        return
    if action == "bv":
        tid, minutes = num(0), num(1)
        if tid is None or minutes is None:
            await callback.answer("Некорректные данные", show_alert=True)
            return
        t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none()
        if not t:
            await callback.answer("Смена не найдена", show_alert=True)
            return
        t.break_minutes = max(0, min(minutes, int(round(wt.gross(t) * 60))))
        await s.commit()
        await callback.answer("Обед сохранён")
        await callback.message.edit_text(**await break_payload(uid, tid, s))
        return
    if action == "bc":
        tid = num(0)
        if tid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await state.update_data(tid=tid)
        await callback.message.edit_text(
            "✏️ Напиши обед в минутах: <code>30</code>, <code>60</code>, <code>90</code>\n<i>0 — без обеда.</i>",
            reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data=f"st:br:{tid}")]]),
        )
        await state.set_state(St.break_custom)
        await callback.answer()
        return
    if action == "hs":
        tid = num(0)
        if tid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await show(await start_payload(uid, tid, s))
        return
    if action == "hsv":
        tid = num(0)
        value = hhmm_unpack(args[1] if len(args) > 1 else "")
        if tid is None:
            await callback.answer("Некорректные данные", show_alert=True)
            return
        t = (await s.execute(select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid))).scalar_one_or_none()
        if not t:
            await callback.answer("Смена не найдена", show_alert=True)
            return
        t.start_time = value
        await s.commit()
        await callback.answer("Сохранил")
        await callback.message.edit_text(**await type_payload(uid, tid, s))
        return

    # ---- паттерны ----
    if action == "pat":
        await state.clear()
        await show(await pat_payload(uid, s))
        return
    if action == "pnew":
        types = (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()
        if not types:
            await callback.answer("Сначала создай смены", show_alert=True)
            return
        await state.update_data(cycle=[])
        await show(await builder_payload(uid, s, []))
        return
    if action == "padd":
        tid = num(0)
        if tid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        data = await state.get_data()
        cycle = list(data.get("cycle") or [])
        if len(cycle) >= 31:
            await callback.answer("Максимум 31 шаг", show_alert=True)
            return
        cycle.append(tid)
        await state.update_data(cycle=cycle)
        await show(await builder_payload(uid, s, cycle))
        return
    if action == "pback":
        data = await state.get_data()
        cycle = list(data.get("cycle") or [])
        if cycle:
            cycle.pop()
        await state.update_data(cycle=cycle)
        await show(await builder_payload(uid, s, cycle))
        return
    if action == "pdone":
        data = await state.get_data()
        if not (data.get("cycle") or []):
            await callback.answer("Добавь хотя бы одну смену", show_alert=True)
            return
        await callback.message.edit_text(
            "✏️ Как назвать цикл?\n\nНапример: <code>2 через 2</code>",
            reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data="st:pat")]]),
        )
        await state.set_state(St.pat_name)
        await callback.answer()
        return
    if action == "pv":
        pid = num(0)
        await show(await pat_view_payload(uid, pid, s) if pid is not None else None)
        return
    if action == "pd":
        pid = num(0)
        if pid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await s.execute(delete(Pattern).where(Pattern.id == pid, Pattern.user_id == uid))
        await s.commit()
        await callback.answer("Удалено")
        await callback.message.edit_text(**await pat_payload(uid, s))
        return
    if action == "pa":
        pid = num(0)
        if pid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        u = await user_of(s, uid)
        today = tzones.now(u.timezone or "UTC").date()
        await state.update_data(pid=pid)
        await show({
            "text": "▶️ <b>С какой даты начать?</b>",
            "reply_markup": inline([
                [InlineKeyboardButton(text=f"Сегодня · {today.strftime('%d.%m')}", callback_data=f"st:ps:{pid}:0"),
                 InlineKeyboardButton(text="Завтра", callback_data=f"st:ps:{pid}:1")],
                [InlineKeyboardButton(text="С 1-го числа месяца", callback_data=f"st:ps:{pid}:first")],
                [InlineKeyboardButton(text="✏️ Своя дата", callback_data=f"st:psd:{pid}")],
                [InlineKeyboardButton(text="🔙 Назад", callback_data=f"st:pv:{pid}")],
            ]),
        })
        return
    if action == "ps":
        pid, kind = num(0), (args[1] if len(args) > 1 else "0")
        if pid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        u = await user_of(s, uid)
        today = tzones.now(u.timezone or "UTC").date()
        start = today.replace(day=1) if kind == "first" else today + timedelta(days=int(kind) if kind.isdigit() else 0)
        await state.update_data(start=start.isoformat())
        await show(await months_payload(pid, start))
        return
    if action == "psd":
        pid = num(0)
        if pid is None:
            await callback.answer("Не найдено", show_alert=True)
            return
        await state.update_data(pid=pid)
        await callback.message.edit_text(
            "✏️ Напиши дату старта: <code>ДД.ММ.ГГГГ</code>\n\nНапример: <code>01.01.2027</code>",
            reply_markup=inline([[InlineKeyboardButton(text="❌ Отмена", callback_data=f"st:pa:{pid}")]]),
        )
        await state.set_state(St.pat_date)
        await callback.answer()
        return
    if action == "pm":
        pid, months = num(0), num(2)
        start_iso = args[1] if len(args) > 1 else ""
        if pid is None or months is None:
            await callback.answer("Некорректные данные", show_alert=True)
            return
        try:
            start = date.fromisoformat(start_iso)
        except ValueError:
            await callback.answer("Некорректная дата", show_alert=True)
            return
        months = max(1, min(12, months))
        p = (await s.execute(select(Pattern).where(Pattern.id == pid, Pattern.user_id == uid))).scalar_one_or_none()
        if not p:
            await callback.answer("Паттерн не найден", show_alert=True)
            return
        try:
            cycle = json.loads(p.cycle)
        except Exception:
            cycle = []
        types = {t.id: t for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
        if not cycle or any(c not in types for c in cycle):
            await callback.answer("Смены изменились — пересобери цикл", show_alert=True)
            return

        end = date(start.year + (start.month - 1 + months) // 12, (start.month - 1 + months) % 12 + 1, 1)
        days, d = [], start
        while d < end and len(days) < 400:
            days.append(d)
            d += timedelta(days=1)
        existing = (await s.execute(
            select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date.in_(days))
        )).scalars().all()
        by_date = {e.date: e for e in existing}
        hours = 0.0
        work = 0
        for i, d in enumerate(days):
            tid = cycle[i % len(cycle)]
            if d in by_date:
                by_date[d].shift_type_id = tid
            else:
                e = ShiftEntry(user_id=uid, date=d, shift_type_id=tid)
                s.add(e)
                by_date[d] = e
            hours += wt.net(types[tid])
            if not wt.is_rest(types[tid]):
                work += 1
        p.months = months
        await s.commit()
        await callback.answer("Готово!")
        await callback.message.edit_text(
            f"✅ <b>{p.name}</b> применён\n\n"
            f"📆 {start.strftime('%d.%m.%Y')} → {(end - timedelta(days=1)).strftime('%d.%m.%Y')}\n"
            f"🗓 Дней заполнено: <b>{len(days)}</b>\n"
            f"🧑‍🏭 Рабочих смен: <b>{work}</b>\n"
            f"⏱ Рабочих часов: <b>{hours_text(hours)}</b>",
            reply_markup=inline([
                [InlineKeyboardButton(text="📊 Статистика", callback_data="stat:today")],
                [InlineKeyboardButton(text="📅 Календарь", callback_data="cal:open")],
                [InlineKeyboardButton(text="🔙 К паттернам", callback_data="st:pat")],
            ]),
        )
        return

    await callback.answer("Кнопка устарела — открой меню заново", show_alert=True)


# ================= FSM: текстовый ввод =================

@router.message(St.tz_manual)
async def msg_tz_manual(message: Message, state: FSMContext, session: AsyncSession):
    name = (message.text or "").strip()
    if not tzones.valid(name):
        await message.answer("❌ Не знаю такой пояс. Пример: <code>Europe/Moscow</code>:")
        return
    u = await user_of(session, message.from_user.id)
    u.timezone = name
    u.last_reminded_on = None
    await session.commit()
    await state.clear()
    await message.answer(f"✅ Пояс: <b>{tzones.label(name)}</b> ({tzones.offset(name)})", reply_markup=main_menu())
    await message.answer(**await settings_payload(session, message.from_user.id))


@router.message(St.rem_custom)
async def msg_rem_custom(message: Message, state: FSMContext, session: AsyncSession):
    value = (message.text or "").strip()
    if not tzones.hhmm_ok(value):
        await message.answer("❌ Формат <code>ЧЧ:ММ</code>, например <code>19:30</code>:")
        return
    u = await user_of(session, message.from_user.id)
    u.reminder_time = value
    u.last_reminded_on = None
    await session.commit()
    await state.clear()
    await message.answer(**await rem_payload(message.from_user.id, session))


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
        await message.answer("❌ Смена не найдена.", reply_markup=main_menu())
        return
    t.hours = h
    t.is_rest = h == 0
    t.break_minutes = max(0, min(int(t.break_minutes or 0), int(round(h * 60))))
    await session.commit()
    await state.clear()
    await message.answer(**await type_payload(message.from_user.id, tid, session))


@router.message(St.break_custom)
async def msg_break_custom(message: Message, state: FSMContext, session: AsyncSession):
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("❌ Нужно целое число минут, например <code>60</code>:")
        return
    minutes = int(raw)
    data = await state.get_data()
    tid = data.get("tid")
    t = (await session.execute(select(ShiftType).where(ShiftType.id == tid,
                                                      ShiftType.user_id == message.from_user.id))).scalar_one_or_none()
    if not t:
        await state.clear()
        await message.answer("❌ Смена не найдена.", reply_markup=main_menu())
        return
    limit = int(round(wt.gross(t) * 60))
    if minutes > limit:
        await message.answer(f"❌ Обед не может быть длиннее смены ({limit} мин):")
        return
    t.break_minutes = minutes
    await session.commit()
    await state.clear()
    await message.answer(**await break_payload(message.from_user.id, tid, session))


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


@router.message(St.pat_date)
async def msg_pat_date(message: Message, state: FSMContext, session: AsyncSession):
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
    await message.answer(**await months_payload(pid, start))