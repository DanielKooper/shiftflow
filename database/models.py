from sqlalchemy import Column, Integer, BigInteger, String, Date, Float, Boolean, ForeignKey, Text
from sqlalchemy.orm import relationship

from database.db import Base

BigInt = BigInteger().with_variant(Integer, "sqlite")


class User(Base):
    __tablename__ = "users"

    tg_id = Column(BigInteger, primary_key=True, autoincrement=False)
    username = Column(String, nullable=True)
    first_name = Column(String, nullable=True)
    timezone = Column(String, default="UTC")
    week_start = Column(Integer, default=1)          # 1 = Пн, 0 = Вс
    reminder_enabled = Column(Boolean, default=False)
    reminder_time = Column(String, default="20:00")
    last_reminded_on = Column(Date, nullable=True)


class Team(Base):
    __tablename__ = "teams"

    id = Column(BigInt, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    owner_id = Column(BigInteger, ForeignKey("users.tg_id"))
    invite_code = Column(String, unique=True, nullable=False)

    members = relationship("TeamMember", back_populates="team", cascade="all, delete-orphan")


class TeamMember(Base):
    __tablename__ = "team_members"

    team_id = Column(BigInt, ForeignKey("teams.id"), primary_key=True)
    user_id = Column(BigInteger, ForeignKey("users.tg_id"), primary_key=True)
    role = Column(String, default="member")

    team = relationship("Team", back_populates="members")


class ShiftType(Base):
    __tablename__ = "shift_types"

    id = Column(BigInt, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.tg_id"))
    name = Column(String, nullable=False)
    color_hex = Column(String, default="#3b82f6")
    emoji = Column(String, default="🟦")
    hours = Column(Float, default=0)                 # длительность смены
    is_rest = Column(Boolean, default=False)         # выходной / отсыпной
    start_time = Column(String, nullable=True)       # "08:00"


class ShiftEntry(Base):
    __tablename__ = "shift_entries"

    id = Column(BigInt, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.tg_id"))
    date = Column(Date, nullable=False)
    shift_type_id = Column(BigInt, ForeignKey("shift_types.id"))


class Pattern(Base):
    __tablename__ = "patterns"

    id = Column(BigInt, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.tg_id"))
    name = Column(String, nullable=False)
    cycle = Column(Text, nullable=False)             # JSON: [type_id, ...]
    months = Column(Integer, default=1)