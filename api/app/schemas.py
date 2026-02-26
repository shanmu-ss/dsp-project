from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional

#Request Body
# Validate input automatically - wrong types or missing fields give an error (422)
class PredictionInput(BaseModel):
    features: List[float] = Field(..., description="Feature vector for prediction"), 
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"features": [5.1, 3.5, 1.4, 0.2]}]}
    )

    
#Response Model
class PredictionResponse(BaseModel):
    prediction: float
    modelVersion: Optional[str] = None
    status: str = "success" 


class ErrorResponse(BaseModel):
    detail: str


class ModelInfoResponse(BaseModel):
    model_name: str
    model_version: Optional[str]
    status: str