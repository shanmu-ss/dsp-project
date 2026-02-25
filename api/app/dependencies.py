import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from app.model_loader import model_manager
from fastapi import Depends, HTTPException



DATABASE_URL = os.getenv("DB_HOST")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit = False, autoFlush = False, bind=engine)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
    

def get_model():
    if model_manager.model is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Model not loaded. Service is not ready."
        )
    return model_manager