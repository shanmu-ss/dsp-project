"""
SQLAlchemy ORM models.
"""
from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, Float, String,
    DateTime, Text, JSON
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Prediction(Base):
    """Stores every /predict call — football match outcome predictions."""
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    home_team = Column(String, nullable=False)
    away_team = Column(String, nullable=False)
    home_win = Column(Float, nullable=False)
    draw = Column(Float, nullable=False)
    away_win = Column(Float, nullable=False)
    model_version = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class PlayerStat(Base):
    """Pre-computed player statistics loaded from goalscorers.csv."""
    __tablename__ = "player_stats"

    id = Column(Integer, primary_key=True, index=True)
    scorer = Column(String(200), unique=True, nullable=False, index=True)
    total_goals = Column(Integer, default=0)
    penalty_goals = Column(Integer, default=0)
    own_goals = Column(Integer, default=0)
    avg