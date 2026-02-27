from fastapi import APIRouter, status, HTTPException, Depends
from app.schemas import PredictionResponse, PredictionInput
from app.model_loader import ModelManager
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
def predict(input_data: PredictionInput, model: ModelManager = Depends(get_model), db: Session = Depends(get_db),):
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



# @app.post("/predict", response_model=PredictionResponse)
# async def predict(prediction_data: PredictionData):
#     """
#     Predict new data and store it in the database
#     """
#     try:
#         # Make prediction
#         prediction_value = make_prediction(prediction_data.data)
        
#         # Store in database
#         conn = get_db_connection()
#         cur = conn.cursor(cursor_factory=RealDictCursor)
        
#         cur.execute(
#             """
#             INSERT INTO predictions (data, prediction, model_name)
#             VALUES (%s, %s, %s)
#             RETURNING id, data, prediction, model_name, created_at
#             """,
#             (json.dumps(prediction_data.data), prediction_value, prediction_data.model_name)
#         )
        
#         result = cur.fetchone()
#         conn.commit()
#         cur.close()
#         conn.close()
        
#         return PredictionResponse(
#             id=result['id'],
#             data=parse_data(result['data']),
#             prediction=result['prediction'],
#             model_name=result['model_name'],
#             created_at=result['created_at']
#         )
#     except Exception as e:
#         raise HTTPException(status_code=500, detail=f"Prediction failed: {str(e)}")




# @app.get("/list_old", response_model=List[PredictionResponse])
# async def list_old_predictions(limit: int = 100):
#     """
#     List all old predicted data from the database
#     """
#     try:
#         conn = get_db_connection()
#         cur = conn.cursor(cursor_factory=RealDictCursor)
        
#         cur.execute(
#             """
#             SELECT id, data, prediction, model_name, created_at
#             FROM predictions
#             ORDER BY created_at DESC
#             LIMIT %s
#             """,
#             (limit,)
#         )
        
#         results = cur.fetchall()
#         cur.close()
#         conn.close()
        
#         predictions = []
#         for row in results:
#             predictions.append(PredictionResponse(
#                 id=row['id'],
#                 data=parse_data(row['data']),
#                 prediction=row['prediction'],
#                 model_name=row['model_name'],
#                 created_at=row['created_at']
#             ))
        
#         return predictions
#     except Exception as e:
#         raise HTTPException(status_code=500, detail=f"Failed to fetch predictions: {str(e)}")