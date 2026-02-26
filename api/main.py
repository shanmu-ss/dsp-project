from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import psycopg2
from psycopg2.extras import RealDictCursor
import os
from datetime import datetime
import pandas as pd
import io
import json

app = FastAPI()

# Add CORS middleware to allow Streamlit to communicate
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database connection configuration
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "database"),
    "database": os.getenv("DB_NAME", "predictions_db"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", "postgres"),
    "port": os.getenv("DB_PORT", "5432")
}

class PredictionData(BaseModel):
    data: dict
    prediction: Optional[float] = None
    model_name: Optional[str] = "default_model"

class PredictionResponse(BaseModel):
    id: int
    data: dict
    prediction: float
    model_name: str
    created_at: datetime

def parse_data(data_str: str) -> dict:
    """
    Parse data string - handles both JSON format and Python str() format for backwards compatibility
    """
    try:
        # Try JSON first (preferred format)
        return json.loads(data_str)
    except json.JSONDecodeError:
        # Fall back to eval for old data stored with str() - safe here as data comes from our own DB
        import ast
        return ast.literal_eval(data_str)

def get_db_connection():
    """Create a database connection"""
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        return conn
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database connection failed: {str(e)}")

def make_prediction(data: dict) -> float:
    """
    Simple prediction logic - can be replaced with actual ML model
    For demonstration, we'll sum all numeric values in the data
    """
    total = 0
    for key, value in data.items():
        if isinstance(value, (int, float)):
            total += value
    # Simple mock prediction: average of numeric values
    return total / len(data) if len(data) > 0 else 0.0

@app.get("/")
def read_root():
    return {"message": "Prediction API is running", "version": "1.0"}

@app.get("/health")
def health_check():
    """Health check endpoint"""
    try:
        conn = get_db_connection()
        conn.close()
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}

@app.post("/predict", response_model=PredictionResponse)
async def predict(prediction_data: PredictionData):
    """
    Predict new data and store it in the database
    """
    try:
        # Make prediction
        prediction_value = make_prediction(prediction_data.data)
        
        # Store in database
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute(
            """
            INSERT INTO predictions (data, prediction, model_name)
            VALUES (%s, %s, %s)
            RETURNING id, data, prediction, model_name, created_at
            """,
            (json.dumps(prediction_data.data), prediction_value, prediction_data.model_name)
        )
        
        result = cur.fetchone()
        conn.commit()
        cur.close()
        conn.close()
        
        return PredictionResponse(
            id=result['id'],
            data=parse_data(result['data']),
            prediction=result['prediction'],
            model_name=result['model_name'],
            created_at=result['created_at']
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Prediction failed: {str(e)}")

@app.get("/list_old", response_model=List[PredictionResponse])
async def list_old_predictions(limit: int = 100):
    """
    List all old predicted data from the database
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute(
            """
            SELECT id, data, prediction, model_name, created_at
            FROM predictions
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (limit,)
        )
        
        results = cur.fetchall()
        cur.close()
        conn.close()
        
        predictions = []
        for row in results:
            predictions.append(PredictionResponse(
                id=row['id'],
                data=parse_data(row['data']),
                prediction=row['prediction'],
                model_name=row['model_name'],
                created_at=row['created_at']
            ))
        
        return predictions
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch predictions: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
