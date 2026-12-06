from sqlalchemy import Column, Integer, BigInteger, String, Date, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from .db import Base

# BigInteger для Postgres, Integer для SQLite (иначе автоинкремент не работает)
BigInt = BigInteger().with_variant(Integer, "sqlite")


class User(Base):
    __tablename__ = 'users'

    tg_id = Column(BigInteger, primary_key=True, unique=True)
    username = Column(String, nullable=True)
    first_name = Column(String, nullable=True)
    timezone = Column(String, default="UTC")


class Team(Base):
    __tablename__ = 'teams'

    id = Column(BigInt, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    owner_id = Column(BigInteger, ForeignKey('users.tg_id'))
    invite_code = Column(String, unique=True, nullable=False)

    members = relationship("TeamMember", back_populates="team", cascade="all, delete-orphan")


class TeamMember(Base):
    __tablename__ = 'team_members'

    team_id = Column(BigInt, ForeignKey('teams.id'), primary_key=True)
    user_id = Column(BigInteger, ForeignKey('users.tg_id'), primary_key=True)
    role = Column(String, default="member")

    team = relationship("Team", back_populates="members")


class ShiftType(Base):
    __tablename__ = 'shift_types'

    id = Column(BigInt, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey('users.tg_id'))
    name = Column(String, nullable=False)
    color_hex = Column(String, default="#3b82f6")
    emoji = Column(String, default="🟦")


class ShiftEntry(Base):
    __tablename__ = 'shift_entries'
    __table_args__ = (UniqueConstraint('user_id', 'date', name='uq_user_date'),)

    id = Column(BigInt, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey('users.tg_id'))
    date = Column(Date, nullable=False)
    shift_type_id = Column(BigInt, ForeignKey('shift_types.id'))