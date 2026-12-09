import json
from datetime import date, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

import tzones
import worktime as wt
from database.db import async_session
from database.models import User, ShiftType, ShiftEntry, Team, TeamMember, Pattern
from api.auth import get_uid

router = APIRouter(prefix="/api")


async def get_session():
    async with async_session() as s:
        yield s


class SetShift(BaseModel):
    year: int
    month: int
    day: int
    shift_type_id: int


class DelShift(BaseModel):
    year: int
    month: int
    day: int


class TypeIn(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    emoji: str = Field(default="🟦", max_length=8)
    color_hex: str = Field(default="#3b82f6", max_length=9)
    hours: float = Field(default=0, ge=0, le=24)
    break_minutes: int = Field(default=0, ge=0, le=720)
    is_rest: bool = False
    start_time: Optional[str] = Field(default=None, max_length=5)


class TypePatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=30)
    emoji: Optional[str] = Field(default=None, max_length=8)
    color_hex: Optional[str] = Field(default=None, max_length=9)
    hours: Optional[float] = Field(default=None, ge=0, le=24)
    break_minutes: Optional[int] = Field(default=None, ge=0, le=720)
    is_rest: Optional[bool] = None
    start_time: Optional[str] = Field(default=None, max_length=5)


class BulkItem(BaseModel):
    year: int
    month: int
    day: int
    shift_type_id: Optional[int] = None


class BulkIn(BaseModel):
    items: List[BulkItem] = Field(default_factory=list, max_length=400)


class SettingsPatch(BaseModel):
    timezone: Optional[str] = None
    week_start: Optional[int] = Field(default=None, ge=0, le=1)
    reminder_enabled: Optional[bool] = None
    reminder_time: Optional[str] = Field(default=None, max_length=5)


class PatternIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    cycle: List[int] = Field(min_length=1, max_length=31)
    months: int = Field(default=1, ge=1, le=12)


class PatternApply(BaseModel):
    start: str
    months: int = Field(default=1, ge=1, le=12)
    overwrite: bool = True


def bounds(y: int, m: int):
    if not 1 <= m <= 12:
        raise HTTPException(400, "month 1..12")
    return date(y, m, 1), (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1))


def safe_date(y: int, m: int, d: int) -> date:
    try:
        return date(y, m, d)
    except ValueError:
        raise HTTPException(400, "Некорректная дата")


def clamp_break(hours: float, minutes: int) -> int:
    return max(0, min(int(minutes or 0), int(round(float(hours or 0) * 60))))


def type_dto(t: ShiftType):
    return {
        "id": t.id, "name": t.name, "emoji": t.emoji, "color_hex": t.color_hex,
        "hours": wt.gross(t),
        "break_minutes": int(t.break_minutes or 0),
        "break_hours": round(wt.break_hours(t), 2),
        "net_hours": round(wt.net(t), 2),
        "is_rest": wt.is_rest(t),
        "start_time": t.start_time,
        "end_time": wt.end_time(t),
    }


def shift_dto(t: ShiftType):
    return {
        "emoji": t.emoji, "name": t.name, "color": t.color_hex, "type_id": t.id,
        "hours": wt.gross(t),
        "break_minutes": int(t.break_minutes or 0),
        "net_hours": round(wt.net(t), 2),
        "is_rest": wt.is_rest(t),
        "start_time": t.start_time,
    }


async def get_user(s: AsyncSession, uid: int) -> User:
    u = (await s.execute(select(User).where(User.tg_id == uid))).scalar_one_or_none()
    if not u:
        u = User(tg_id=uid, timezone="UTC", week_start=1, reminder_enabled=False, reminder_time="20:00")
        s.add(u)
        await s.commit()
    return u


async def own_type(s: AsyncSession, uid: int, tid: int) -> ShiftType:
    t = (await s.execute(
        select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid)
    )).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "Тип смены не найден")
    return t


@router.get("/me")
async def me(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    u = await get_user(s, uid)
    return {"id": u.tg_id, "username": u.username, "first_name": u.first_name}


@router.get("/settings")
async def get_settings(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    u = await get_user(s, uid)
    tz = u.timezone or "UTC"
    return {
        "timezone": tz,
        "timezone_label": tzones.label(tz),
        "utc_offset": tzones.offset(tz),
        "local_time": tzones.now(tz).strftime("%H:%M"),
        "week_start": u.week_start if u.week_start is not None else 1,
        "reminder_enabled": bool(u.reminder_enabled),
        "reminder_time": u.reminder_time or "20:00",
    }


@router.patch("/settings")
async def patch_settings(p: SettingsPatch, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    u = await get_user(s, uid)
    if p.timezone is not None:
        if not tzones.valid(p.timezone):
            raise HTTPException(400, "Неизвестный часовой пояс")
        u.timezone = p.timezone
    if p.week_start is not None:
        u.week_start = p.week_start
    if p.reminder_enabled is not None:
        u.reminder_enabled = p.reminder_enabled
        if p.reminder_enabled:
            u.last_reminded_on = None
    if p.reminder_time is not None:
        if not tzones.hhmm_ok(p.reminder_time):
            raise HTTPException(400, "Время в формате ЧЧ:ММ")
        u.reminder_time = p.reminder_time
        u.last_reminded_on = None
    await s.commit()
    return await get_settings(uid, s)


@router.get("/timezones")
async def timezones():
    return [{"id": z, "label": title, "offset": tzones.offset(z)} for z, title in tzones.ZONES]


@router.get("/teams")
async def teams(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    res = await s.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
    )
    return [{"id": t.id, "name": t.name} for t in res.scalars().all()]


@router.get("/shift-types")
async def shift_types(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    res = await s.execute(select(ShiftType).where(ShiftType.user_id == uid).order_by(ShiftType.id))
    return [type_dto(t) for t in res.scalars().all()]


@router.post("/shift-types")
async def create_type(p: TypeIn, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    await get_user(s, uid)
    t = ShiftType(
        user_id=uid, name=p.name.strip(), emoji=p.emoji, color_hex=p.color_hex,
        hours=p.hours, break_minutes=clamp_break(p.hours, p.break_minutes),
        is_rest=bool(p.is_rest or p.hours == 0), start_time=p.start_time or None,
    )
    s.add(t)
    await s.commit()
    return type_dto(t)


@router.patch("/shift-types/{tid}")
async def update_type(tid: int, p: TypePatch, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    t = await own_type(s, uid, tid)
    if p.name is not None:
        t.name = p.name.strip()
    if p.emoji is not None:
        t.emoji = p.emoji
    if p.color_hex is not None:
        t.color_hex = p.color_hex
    if p.hours is not None:
        t.hours = p.hours
    if p.is_rest is not None:
        t.is_rest = p.is_rest
    if p.break_minutes is not None:
        t.break_minutes = p.break_minutes
    if p.start_time is not None:
        t.start_time = p.start_time or None
    if float(t.hours or 0) <= 0:
        t.is_rest = True
    t.break_minutes = clamp_break(t.hours, t.break_minutes)
    await s.commit()
    return type_dto(t)


@router.delete("/shift-types/{tid}")
async def delete_type(tid: int, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    t = await own_type(s, uid, tid)
    await s.execute(delete(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.shift_type_id == tid))
    await s.delete(t)
    await s.commit()
    return {"success": True}


@router.get("/calendar")
async def calendar(
    year: int, month: int, mode: str = "personal", team_id: Optional[int] = None,
    uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session),
):
    start, end = bounds(year, month)

    if mode == "personal":
        res = await s.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id == uid, ShiftEntry.date >= start, ShiftEntry.date < end)
        )
        rows = res.all()
        shifts = {e.date.isoformat(): shift_dto(t) for e, t in rows}
        return {
            "mode": "personal", "shifts": shifts, "legend": [], "members": [],
            "total_net": round(sum(wt.net(t) for _, t in rows), 2),
        }

    tms = (await s.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
    )).scalars().all()
    if not tms:
        return {"mode": "team", "shifts": {}, "legend": [], "team": None, "members": [], "total_net": 0}

    team = next((t for t in tms if t.id == team_id), tms[0])
    people = (await s.execute(
        select(User).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team.id)
    )).scalars().all()
    ids = [p.tg_id for p in people]

    res = await s.execute(
        select(ShiftEntry, ShiftType, User)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .join(User, ShiftEntry.user_id == User.tg_id)
        .where(ShiftEntry.user_id.in_(ids), ShiftEntry.date >= start, ShiftEntry.date < end)
        .order_by(ShiftEntry.date)
    )

    shifts, legend = {}, {}
    total_net = 0.0
    for e, t, u in res.all():
        k = e.date.isoformat()
        label = "Ты" if u.tg_id == uid else (u.first_name or u.username or str(u.tg_id))
        item = shift_dto(t)
        item.update({"user": label, "user_id": u.tg_id})
        shifts.setdefault(k, []).append(item)
        total_net += wt.net(t)
        legend.setdefault(label, set()).add(f"{t.emoji} {t.name}")

    members = [{"id": p.tg_id,
                "name": ("Ты" if p.tg_id == uid else (p.first_name or p.username or str(p.tg_id))),
                "username": p.username} for p in people]

    return {
        "mode": "team", "shifts": shifts,
        "legend": [{"username": k, "shifts": sorted(v)} for k, v in legend.items()],
        "team": {"id": team.id, "name": team.name}, "members": members,
        "total_net": round(total_net, 2),
    }


@router.get("/stats")
async def stats(year: int, month: int, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    start, end = bounds(year, month)
    prev_start = date(start.year - 1, 12, 1) if month == 1 else date(year, month - 1, 1)

    async def month_rows(a: date, b: date):
        res = await s.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id == uid, ShiftEntry.date >= a, ShiftEntry.date < b)
            .order_by(ShiftEntry.date)
        )
        return res.all()

    rows = await month_rows(start, end)
    prev_rows = await month_rows(prev_start, start)

    by_type = {}
    weeks = [0.0] * 5
    net_hours = 0.0
    gross_hours = 0.0
    break_hours = 0.0
    work_days = 0
    rest_days = 0

    for e, t in rows:
        n = wt.net(t)
        rest = wt.is_rest(t)
        if rest:
            rest_days += 1
        else:
            work_days += 1
            net_hours += n
            gross_hours += wt.gross(t)
            break_hours += wt.break_hours(t)

        item = by_type.setdefault(t.id, {
            "id": t.id, "name": t.name, "emoji": t.emoji, "color": t.color_hex,
            "is_rest": rest, "hours_each": wt.gross(t),
            "break_minutes": int(t.break_minutes or 0),
            "net_each": round(n, 2), "count": 0, "hours": 0.0,
        })
        item["count"] += 1
        item["hours"] += n
        weeks[min(4, (e.date.day - 1) // 7)] += n

    prev_hours = sum(wt.net(t) for _, t in prev_rows)

    return {
        "year": year, "month": month,
        "total_hours": round(net_hours, 2),
        "gross_hours": round(gross_hours, 2),
        "break_hours": round(break_hours, 2),
        "prev_hours": round(prev_hours, 2),
        "delta_hours": round(net_hours - prev_hours, 2),
        "shifts": work_days,
        "entries": len(rows),
        "work_days": work_days,
        "rest_days": rest_days,
        "avg_hours": round(net_hours / work_days, 2) if work_days else 0,
        "by_type": sorted(by_type.values(), key=lambda x: (-x["hours"], -x["count"])),
        "weeks": [round(w, 2) for w in weeks],
    }


@router.post("/set-shift")
async def set_shift(p: SetShift, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    d = safe_date(p.year, p.month, p.day)
    t = await own_type(s, uid, p.shift_type_id)
    e = (await s.execute(
        select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date == d)
    )).scalar_one_or_none()
    if e:
        e.shift_type_id = t.id
    else:
        s.add(ShiftEntry(user_id=uid, date=d, shift_type_id=t.id))
    await s.commit()
    return {"success": True, "net_hours": round(wt.net(t), 2)}


@router.post("/delete-shift")
async def del_shift(p: DelShift, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    await s.execute(delete(ShiftEntry).where(
        ShiftEntry.user_id == uid, ShiftEntry.date == safe_date(p.year, p.month, p.day)
    ))
    await s.commit()
    return {"success": True}


@router.post("/bulk-shifts")
async def bulk_shifts(p: BulkIn, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    if not p.items:
        return {"success": True, "count": 0, "hours": 0}
    types = {t.id: t for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    dates = [safe_date(i.year, i.month, i.day) for i in p.items]
    existing = (await s.execute(
        select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date.in_(dates))
    )).scalars().all()
    by_date = {e.date: e for e in existing}

    hours = 0.0
    for item, d in zip(p.items, dates):
        tid = item.shift_type_id
        if tid is None:
            if d in by_date:
                await s.delete(by_date.pop(d))
            continue
        if tid not in types:
            raise HTTPException(404, f"Тип смены {tid} не найден")
        if d in by_date:
            by_date[d].shift_type_id = tid
        else:
            e = ShiftEntry(user_id=uid, date=d, shift_type_id=tid)
            s.add(e)
            by_date[d] = e
        hours += wt.net(types[tid])
    await s.commit()
    return {"success": True, "count": len(p.items), "hours": round(hours, 2)}


@router.get("/patterns")
async def patterns(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    res = await s.execute(select(Pattern).where(Pattern.user_id == uid).order_by(Pattern.id))
    out = []
    for p in res.scalars().all():
        try:
            cycle = json.loads(p.cycle)
        except Exception:
            cycle = []
        out.append({"id": p.id, "name": p.name, "cycle": cycle, "months": p.months or 1})
    return out


@router.post("/patterns")
async def create_pattern(p: PatternIn, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    allowed = {t.id for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    if any(c not in allowed for c in p.cycle):
        raise HTTPException(400, "В цикле есть чужой тип смены")
    obj = Pattern(user_id=uid, name=p.name.strip(), cycle=json.dumps(p.cycle), months=p.months)
    s.add(obj)
    await s.commit()
    return {"id": obj.id, "name": obj.name, "cycle": p.cycle, "months": obj.months}


@router.delete("/patterns/{pid}")
async def delete_pattern(pid: int, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    p = (await s.execute(select(Pattern).where(Pattern.id == pid, Pattern.user_id == uid))).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Паттерн не найден")
    await s.delete(p)
    await s.commit()
    return {"success": True}


@router.post("/patterns/{pid}/apply")
async def apply_pattern(pid: int, p: PatternApply, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    obj = (await s.execute(select(Pattern).where(Pattern.id == pid, Pattern.user_id == uid))).scalar_one_or_none()
    if not obj:
        raise HTTPException(404, "Паттерн не найден")
    try:
        cycle = json.loads(obj.cycle)
        start = date.fromisoformat(p.start)
    except Exception:
        raise HTTPException(400, "Некорректные данные")
    if not cycle:
        raise HTTPException(400, "Пустой цикл")

    types = {t.id: t for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    if any(c not in types for c in cycle):
        raise HTTPException(400, "Типы смен изменились — пересобери паттерн")

    end = date(start.year + (start.month - 1 + p.months) // 12,
               (start.month - 1 + p.months) % 12 + 1, 1)
    days = []
    d = start
    while d < end and len(days) < 400:
        days.append(d)
        d += timedelta(days=1)

    existing = (await s.execute(
        select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date.in_(days))
    )).scalars().all()
    by_date = {e.date: e for e in existing}

    written = 0
    hours = 0.0
    for i, d in enumerate(days):
        tid = cycle[i % len(cycle)]
        if d in by_date:
            if not p.overwrite:
                continue
            by_date[d].shift_type_id = tid
        else:
            e = ShiftEntry(user_id=uid, date=d, shift_type_id=tid)
            s.add(e)
            by_date[d] = e
        written += 1
        hours += wt.net(types[tid])

    await s.commit()
    return {"success": True, "count": written, "hours": round(hours, 2)}