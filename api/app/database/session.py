"""
Database session configuration for PostgreSQL using SQLAlchemy.
Connection URL is read from DATABASE_URL environment variable.
Default: postgresql://postgres:postgres@localhost:5432/goalscorer_db
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

DATABASE_URL = os.environ["DATABASE_URL"]

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,        # Reconnect on stale connections
    pool_size=10,
    max_overflow=20,
    echo=False,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()
