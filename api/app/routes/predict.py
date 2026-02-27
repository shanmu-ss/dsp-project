from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.schemas import PredictionInput, PredictionResponse
from app.model_loader import ModelManager
from app.dependencies import get_model, get_db
from app.database.models import Prediction

router = APIRouter()

@router.post(
    "/predict",
    response_model=PredictionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"description": "Bad input data"},
        503: {"description": "Model not available"},
    }
)
def predict(
    input_data: PredictionInput,
    model: ModelManager = Depends(get_model),
    db: Session = Depends(get_db),
):
    try:
        result = model.predict(input_data.home_team, input_data.away_team)

        db_prediction = Prediction(
            home_team=input_data.home_team,
            away_team=input_data.away_team,
            home_win=result["home_win"],
            draw=result["draw"],
            away_win=result["away_win"],
            model_version=model.model_version,
        )
        db.add(db_prediction)
        db.commit()
        db.refresh(db_prediction)

        return db_prediction

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prediction failed: {str(e)}"
        )
