from datetime import date
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from database.db import async_session
from database.models import User, ShiftType, ShiftEntry, Team, TeamMember
from api.auth import get_current_user_id

router = APIRouter(prefix="/api")


async def get_session():
    async with async_session() as session:
        yield session


class SetShiftRequest(BaseModel):
    year: int
    month: int
    day: int
    shift_type_id: int


class DeleteShiftRequest(BaseModel):
    year: int
    month: int
    day: int


def month_range(year: int, month: int):
    if not 1 <= month <= 12:
        raise HTTPException(status_code=400, detail="month должен быть 1..12")
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


@router.get("/me")
async def me(uid: int = Depends(get_current_user_id), session: AsyncSession = Depends(get_session)):
    user = (await session.execute(select(User).where(User.tg_id == uid))).scalar_one_or_none()
    if not user:
        user = User(tg_id=uid)
        session.add(user)
        await session.commit()
    return {"id": user.tg_id, "username": user.username, "timezone": user.timezone}


@router.get("/teams")
async def teams(uid: int = Depends(get_current_user_id), session: AsyncSession = Depends(get_session)):
    result = await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
    )
    return [{"id": t.id, "name": t.name, "is_owner": t.owner_id == uid} for t in result.scalars().all()]


@router.get("/shift-types")
async def shift_types(uid: int = Depends(get_current_user_id), session: AsyncSession = Depends(get_session)):
    result = await session.execute(select(ShiftType).where(ShiftType.user_id == uid))
    return [
        {"id": t.id, "name": t.name, "emoji": t.emoji, "color_hex": t.color_hex}
        for t in result.scalars().all()
    ]


@router.get("/calendar")
async def calendar(
    year: int,
    month: int,
    mode: str = "personal",
    team_id: Optional[int] = None,
    uid: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    start, end = month_range(year, month)

    if mode == "personal":
        result = await session.execute(
            select(ShiftEntry, ShiftType)
            .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
            .where(ShiftEntry.user_id == uid, ShiftEntry.date >= start, ShiftEntry.date < end)
        )
        shifts = {}
        for entry, st in result.all():
            shifts[entry.date.isoformat()] = {
                "emoji": st.emoji,
                "name": st.name,
                "color": st.color_hex,
                "type_id": st.id,
            }
        return {"mode": "personal", "shifts": shifts, "legend": [], "team": None}

    # --- режим команды ---
    result = await session.execute(
        select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == uid)
    )
    user_teams = result.scalars().all()
    if not user_teams:
        return {"mode": "team", "shifts": {}, "legend": [], "team": None}

    team = next((t for t in user_teams if t.id == team_id), user_teams[0])

    members = (await session.execute(
        select(User).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team.id)
    )).scalars().all()
    member_ids = [m.tg_id for m in members]

    result = await session.execute(
        select(ShiftEntry, ShiftType, User)
        .join(ShiftType, ShiftEntry.shift_type_id == ShiftType.id)
        .join(User, ShiftEntry.user_id == User.tg_id)
        .where(ShiftEntry.user_id.in_(member_ids), ShiftEntry.date >= start, ShiftEntry.date < end)
        .order_by(ShiftEntry.date)
    )

    shifts, legend = {}, {}
    for entry, st, user in result.all():
        key = entry.date.isoformat()
        shifts.setdefault(key, []).append({
            "emoji": st.emoji,
            "color": st.color_hex,
            "user": user.username or user.first_name or str(user.tg_id),
            "name": st.name,
        })
        name = user.username or user.first_name or str(user.tg_id)
        legend.setdefault(name, set()).add(f"{st.emoji} {st.name}")

    return {
        "mode": "team",
        "shifts": shifts,
        "legend": [{"username": k, "shifts": sorted(v)} for k, v in legend.items()],
        "team": {"id": team.id, "name": team.name},
    }


@router.post("/set-shift")
async def set_shift(
    payload: SetShiftRequest,
    uid: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    d = date(payload.year, payload.month, payload.day)

    st = (await session.execute(
        select(ShiftType).where(ShiftType.id == payload.shift_type_id, ShiftType.user_id == uid)
    )).scalar_one_or_none()
    if not st:
        raise HTTPException(status_code=404, detail="Тип смены не найден")

    entry = (await session.execute(
        select(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date == d)
    )).scalar_one_or_none()

    if entry:
        entry.shift_type_id = st.id
    else:
        session.add(ShiftEntry(user_id=uid, date=d, shift_type_id=st.id))

    await session.commit()
    return {"success": True}


@router.post("/delete-shift")
async def delete_shift(
    payload: DeleteShiftRequest,
    uid: int = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
):
    d = date(payload.year, payload.month, payload.day)
    await session.execute(delete(ShiftEntry).where(ShiftEntry.user_id == uid, ShiftEntry.date == d))
    await session.commit()
    return {"success": True}