from fastapi import APIRouter, status, HTTPException, Depends
from app.schemas import PredictionResponse, PredictionInput
from app.model_loader import model_manager
from app.dependencies import get_model, get_db
from sqlalchemy.orm import Session


router = APIRouter()

@router.post(
    "/predict",
    response_model = PredictionResponse,
    status_code= status.HTTP_200_OK,
    responses= {
        400: {"description": "Bad input data"},
        503: {"description": "Model not available"},
    }
)
def predict(input_data: PredictionInput, model: model_manager = Depends(get_model), db: Session = Depends(get_db),):
    try:
        if len(input_data.features) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Features list cannot be empty"
            )
        result = model.predict(input_data.features)

        db_prediction = Prediction(
            features=input_data.features,
            prediction=float(result),
            model_version=model.model_version,
        )
        # db.add(db_prediction)
        # db.commit()
        # db.refresh(db_prediction)

        return db_prediction
    except HTTPException:
        raise
    except Exception as e:
        # db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prediction failed: {str(e)}"
        )

