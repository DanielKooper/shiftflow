from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import date
from typing import List, Optional
import os

from database.db import async_session
from database.models import User, ShiftType, ShiftEntry, Team, TeamMember

app = FastAPI()

# CORS для локальной разработки
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Модели для запросов
class SetShiftRequest(BaseModel):
    user_id: int
    year: int
    month: int
    day: int
    shift_type_id: int

# --- API Endpoints ---

@app.get("/api/calendar")
async def get_calendar(year: int, month: int, mode: str, user_id: int):
    """Получить данные календаря"""
    async with async_session() as session:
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
            
            shifts = {}
            for entry, shift_type in entries:
                date_key = entry.date.isoformat()
                shifts[date_key] = shift_type.emoji
            
            return {"shifts": shifts, "legend": None}
        
        else:  # team
            # Календарь команды
            # Получаем все команды пользователя
            result = await session.execute(
                select(Team).join(TeamMember, Team.id == TeamMember.team_id).where(TeamMember.user_id == user_id)
            )
            teams = result.scalars().all()
            
            if not teams:
                return {"shifts": {}, "legend": []}
            
            # Берем первую команду (упрощение)
            team = teams[0]
            
            # Получаем участников
            result = await session.execute(
                select(User).join(TeamMember, User.tg_id == TeamMember.user_id).where(TeamMember.team_id == team.id)
            )
            members = result.scalars().all()
            member_ids = [m.tg_id for m in members]
            
            # Получаем смены всех участников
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
            
            shifts = {}
            legend_dict = {}
            
            for entry, shift_type, user in entries:
                date_key = entry.date.isoformat()
                if date_key not in shifts:
                    shifts[date_key] = []
                shifts[date_key].append(shift_type.emoji)
                
                user_key = user.username or str(user.tg_id)
                if user_key not in legend_dict:
                    legend_dict[user_key] = {"username": user_key, "shifts": set()}
                legend_dict[user_key]["shifts"].add(f"{shift_type.emoji} {shift_type.name}")
            
            legend = []
            for user_data in legend_dict.values():
                legend.append({
                    "username": user_data["username"],
                    "shifts": list(user_data["shifts"])
                })
            
            return {"shifts": shifts, "legend": legend}

@app.get("/api/shift-types")
async def get_shift_types(user_id: int):
    """Получить типы смен пользователя"""
    async with async_session() as session:
        result = await session.execute(
            select(ShiftType).where(ShiftType.user_id == user_id)
        )
        types = result.scalars().all()
        
        return [
            {
                "id": t.id,
                "name": t.name,
                "emoji": t.emoji,
                "color_hex": t.color_hex
            }
            for t in types
        ]

@app.post("/api/set-shift")
async def set_shift(request: SetShiftRequest):
    """Установить смену на дату"""
    async with async_session() as session:
        selected_date = date(request.year, request.month, request.day)
        
        # Проверяем, есть ли уже смена
        result = await session.execute(
            select(ShiftEntry).where(
                ShiftEntry.user_id == request.user_id,
                ShiftEntry.date == selected_date
            )
        )
        existing = result.scalar_one_or_none()
        
        if existing:
            existing.shift_type_id = request.shift_type_id
        else:
            new_entry = ShiftEntry(
                user_id=request.user_id,
                date=selected_date,
                shift_type_id=request.shift_type_id
            )
            session.add(new_entry)
        
        await session.commit()
        return {"success": True}

# --- Статические файлы веб-приложения ---

# Монтируем папку webapp как статические файлы
webapp_path = os.path.join(os.path.dirname(__file__), "..", "webapp")
app.mount("/static", StaticFiles(directory=webapp_path), name="static")

@app.get("/")
async def root():
    """Главная страница — отдаем index.html"""
    return FileResponse(os.path.join(webapp_path, "index.html"))