from datetime import date
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from database.db import async_session
from database.models import User, ShiftType, ShiftEntry, Team, TeamMember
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


class TypePatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=30)
    emoji: Optional[str] = Field(default=None, max_length=8)
    color_hex: Optional[str] = Field(default=None, max_length=9)


class BulkItem(BaseModel):
    year: int
    month: int
    day: int
    shift_type_id: Optional[int] = None


class BulkIn(BaseModel):
    items: List[BulkItem] = Field(default_factory=list, max_length=400)


def bounds(y: int, m: int):
    if not 1 <= m <= 12:
        raise HTTPException(400, "month 1..12")
    return date(y, m, 1), (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1))


def safe_date(y: int, m: int, d: int) -> date:
    try:
        return date(y, m, d)
    except ValueError:
        raise HTTPException(400, "Некорректная дата")


async def own_type(s: AsyncSession, uid: int, tid: int) -> ShiftType:
    t = (await s.execute(
        select(ShiftType).where(ShiftType.id == tid, ShiftType.user_id == uid)
    )).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "Тип смены не найден")
    return t


@router.get("/me")
async def me(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    u = (await s.execute(select(User).where(User.tg_id == uid))).scalar_one_or_none()
    if not u:
        u = User(tg_id=uid)
        s.add(u)
        await s.commit()
    return {"id": u.tg_id, "username": u.username, "first_name": u.first_name}


@router.get("/teams")
async def teams(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    res = await s.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
    )
    return [{"id": t.id, "name": t.name} for t in res.scalars().all()]


@router.get("/shift-types")
async def shift_types(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    res = await s.execute(select(ShiftType).where(ShiftType.user_id == uid).order_by(ShiftType.id))
    return [{"id": t.id, "name": t.name, "emoji": t.emoji, "color_hex": t.color_hex} for t in res.scalars().all()]


@router.post("/shift-types")
async def create_type(p: TypeIn, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    t = ShiftType(user_id=uid, name=p.name.strip(), emoji=p.emoji, color_hex=p.color_hex)
    s.add(t)
    await s.commit()
    return {"id": t.id, "name": t.name, "emoji": t.emoji, "color_hex": t.color_hex}


@router.patch("/shift-types/{tid}")
async def update_type(tid: int, p: TypePatch, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    t = await own_type(s, uid, tid)
    if p.name is not None:
        t.name = p.name.strip()
    if p.emoji is not None:
        t.emoji = p.emoji
    if p.color_hex is not None:
        t.color_hex = p.color_hex
    await s.commit()
    return {"id": t.id, "name": t.name, "emoji": t.emoji, "color_hex": t.color_hex}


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
        shifts = {
            e.date.isoformat(): {"emoji": t.emoji, "name": t.name, "color": t.color_hex, "type_id": t.id}
            for e, t in res.all()
        }
        return {"mode": "personal", "shifts": shifts, "legend": [], "members": []}

    teams = (await s.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
    )).scalars().all()
    if not teams:
        return {"mode": "team", "shifts": {}, "legend": [], "team": None, "members": []}

    team = next((t for t in teams if t.id == team_id), teams[0])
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
    for e, t, u in res.all():
        k = e.date.isoformat()
        label = ("Ты" if u.tg_id == uid else (u.first_name or u.username or str(u.tg_id)))
        shifts.setdefault(k, []).append({
            "emoji": t.emoji, "color": t.color_hex, "name": t.name,
            "type_id": t.id, "user": label, "user_id": u.tg_id,
        })
        legend.setdefault(label, set()).add(f"{t.emoji} {t.name}")

    members = [{"id": p.tg_id, "name": ("Ты" if p.tg_id == uid else (p.first_name or p.username or str(p.tg_id))),
                "username": p.username} for p in people]

    return {
        "mode": "team",
        "shifts": shifts,
        "legend": [{"username": k, "shifts": sorted(v)} for k, v in legend.items()],
        "team": {"id": team.id, "name": team.name},
        "members": members,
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
    return {"success": True}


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
        return {"success": True, "count": 0}

    allowed = {t.id for t in (await s.execute(select(ShiftType).where(ShiftType.user_id == uid))).scalars().all()}
    dates = [safe_date(i.year, i.month, i.day) for i in p.items]

    existing = (await s.execute(
        select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date.in_(dates))
    )).scalars().all()
    by_date = {e.date: e for e in existing}

    for item, d in zip(p.items, dates):
        tid = item.shift_type_id
        if tid is None:
            if d in by_date:
                await s.delete(by_date.pop(d))
            continue
        if tid not in allowed:
            raise HTTPException(404, f"Тип смены {tid} не найден")
        if d in by_date:
            by_date[d].shift_type_id = tid
        else:
            e = ShiftEntry(user_id=uid, date=d, shift_type_id=tid)
            s.add(e)
            by_date[d] = e

    await s.commit()
    return {"success": True, "count": len(p.items)}