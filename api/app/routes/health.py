"""
Health check endpoint.
GET /health  – returns service + model + DB status.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.model_loader import model_manager
from app.dependencies import get_db
from app.schemas import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["Health"])
def health(db: Session = Depends(get_db)):
    """Liveness + readiness probe."""
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        pass

    return HealthResponse(
        status="healthy" if (model_manager.model is not None and db_ok) else "degraded",
        model_loaded=model_manager.model is not None,
        db_connected=db_ok,
    )
