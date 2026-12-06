from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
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


def bounds(y: int, m: int):
    if not 1 <= m <= 12:
        raise HTTPException(400, "month 1..12")
    return date(y, m, 1), (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1))


@router.get("/me")
async def me(uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    u = (await s.execute(select(User).where(User.tg_id == uid))).scalar_one_or_none()
    if not u:
        u = User(tg_id=uid)
        s.add(u)
        await s.commit()
    return {"id": u.tg_id, "username": u.username}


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
        return {"mode": "personal", "shifts": shifts, "legend": []}

    teams = (await s.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
    )).scalars().all()
    if not teams:
        return {"mode": "team", "shifts": {}, "legend": [], "team": None}

    team = next((t for t in teams if t.id == team_id), teams[0])
    members = (await s.execute(
        select(User.tg_id).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team.id)
    )).scalars().all()

    res = await s.execute(
        select(ShiftEntry, ShiftType, User)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .join(User, ShiftEntry.user_id == User.tg_id)
        .where(ShiftEntry.user_id.in_(members), ShiftEntry.date >= start, ShiftEntry.date < end)
    )

    shifts, legend = {}, {}
    for e, t, u in res.all():
        k = e.date.isoformat()
        shifts.setdefault(k, []).append({"emoji": t.emoji, "color": t.color_hex, "name": t.name})
        name = u.username or u.first_name or str(u.tg_id)
        legend.setdefault(name, set()).add(f"{t.emoji} {t.name}")

    return {
        "mode": "team",
        "shifts": shifts,
        "legend": [{"username": k, "shifts": sorted(v)} for k, v in legend.items()],
        "team": {"id": team.id, "name": team.name},
    }


@router.post("/set-shift")
async def set_shift(p: SetShift, uid: int = Depends(get_uid), s: AsyncSession = Depends(get_session)):
    d = date(p.year, p.month, p.day)
    t = (await s.execute(
        select(ShiftType).where(ShiftType.id == p.shift_type_id, ShiftType.user_id == uid)
    )).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "Тип не найден")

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
        ShiftEntry.user_id == uid, ShiftEntry.date == date(p.year, p.month, p.day)
    ))
    await s.commit()
    return {"success": True}