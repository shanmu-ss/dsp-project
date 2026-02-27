"""
FastAPI dependency injection functions.
"""
from sqlalchemy.orm import Session
from fastapi import Depends, HTTPException, status

from app.database.session import SessionLocal
from app.model_loader import model_manager


def get_db() -> Session:
    """Yield a database session, ensuring it's closed after request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_model():
    """Ensure the ML model is loaded before handling a prediction request."""
    if model_manager.model is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Model not loaded. Service is not ready."
        )
    return model_manager
