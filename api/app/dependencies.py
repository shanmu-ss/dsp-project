
from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database.session import SessionLocal
from app.model_loader import model_manager, ModelManager






def get_db():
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