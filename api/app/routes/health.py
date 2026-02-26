from fastapi import APIRouter
from app.model_loader import model_manager

router = APIRouter()

@router.get("/health")
def health():
    return {
        "status": "healthy",
        "model_loaded": model_manager.model is not None,
    }