from fastapi import APIRouter
from app.model_loader import model_manager

router = APIRouter()

@router.get("/health")
def health():
    return {
        "status": "healthy",
        "model_loaded": model_manager.model is not None,
    }



# @app.get("/health")
# def health_check():
#     """Health check endpoint"""
#     try:
#         conn = get_db_connection()
#         conn.close()
#         return {"status": "healthy", "database": "connected"}
#     except Exception as e:
#         return {"status": "unhealthy", "error": str(e)}