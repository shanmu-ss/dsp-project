from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional
from datetime import datetime

#Request Body
# Validate input automatically - wrong types or missing fields give an error (422)
class PredictionInput(BaseModel):
    home_team: str = Field(..., description="Home team name", examples=["Barcelona"])
    away_team: str = Field(..., description="Away team name", examples=["Real Madrid"])


class PredictionResponse(BaseModel):
    home_team: str
    away_team: str
    home_win: float
    draw: float
    away_win: float
    model_version: Optional[str] = None
    created_at: datetime


class ErrorResponse(BaseModel):
    detail: str


class ModelInfoResponse(BaseModel):
    model_name: str
    model_version: Optional[str]
    status: str

model_config = ConfigDict(from_attributes=True)