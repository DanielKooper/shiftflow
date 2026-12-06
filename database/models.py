from sqlalchemy import Column, Integer, String, Date, ForeignKey
from sqlalchemy.orm import relationship
from .db import Base

class User(Base):
    __tablename__ = 'users'
    
    tg_id = Column(Integer, primary_key=True, unique=True)
    username = Column(String, nullable=True)
    timezone = Column(String, default="UTC")

class Team(Base):
    __tablename__ = 'teams'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    owner_id = Column(Integer, ForeignKey('users.tg_id'))
    invite_code = Column(String, unique=True, nullable=False)
    
    members = relationship("TeamMember", back_populates="team")

class TeamMember(Base):
    __tablename__ = 'team_members'
    
    team_id = Column(Integer, ForeignKey('teams.id'), primary_key=True)
    user_id = Column(Integer, ForeignKey('users.tg_id'), primary_key=True)
    role = Column(String, default="member")
    
    team = relationship("Team", back_populates="members")

class ShiftType(Base):
    __tablename__ = 'shift_types'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.tg_id'))
    name = Column(String, nullable=False)
    color_hex = Column(String, default="#3b82f6")
    emoji = Column(String, default="🟦")

class ShiftEntry(Base):
    __tablename__ = 'shift_entries'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.tg_id'))
    date = Column(Date, nullable=False)
    shift_type_id = Column(Integer, ForeignKey('shift_types.id'))