from pydantic import BaseModel, Field, ConfigDict
from typing import Dict, List, Optional
from datetime import datetime


# ── Request ───────────────────────────────────────────────────

class GoalScorerPredictionInput(BaseModel):
    scorer:   str           = Field(..., description="Player name", examples=["Cristiano Ronaldo"])
    team:     str           = Field(..., description="Team name",   examples=["Portugal"])
    opponent: Optional[str] = Field(None, description="Opponent team (context only)")
    source:   str           = Field("webapp", description="Prediction source: webapp or scheduled")

    model_config = ConfigDict(
        json_schema_extra={"examples": [{"scorer": "Cristiano Ronaldo", "team": "Portugal", "opponent": "Spain"}]}
    )


# ── Responses ─────────────────────────────────────────────────

class PredictionResponse(BaseModel):
    # suppress pydantic warning: fields starting with "model_" clash with
    # pydantic's protected namespace — resolved by disabling it here
    model_config = ConfigDict(protected_namespaces=())

    prediction_id:   int
    scorer:          str
    team:            str
    predicted_label: str
    predicted_class: int
    confidence:      float
    source:          str = "webapp"
    probabilities:   Dict[str, float]
    model_version:   Optional[str]
    status:          str = "success"
    created_at:      datetime


class RowError(BaseModel):
    row: int
    detail: str


class BatchPredictionResponse(BaseModel):
    total: int
    successful: int
    failed: int
    predictions: list[PredictionResponse]
    errors: list[RowError]


class ErrorResponse(BaseModel):
    detail: str


class ModelInfoResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_name:          str
    model_version:       Optional[str]
    status:              str
    known_scorers_count: int
    known_teams_count:   int


class ReloadModelResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    status:        str
    model_version: str
    model_name:    str


class HealthResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    status:       str
    model_loaded: bool
    db_connected: bool


class PlayerStatsResponse(BaseModel):
    scorer:        str
    total_goals:   int
    penalty_goals: int
    own_goals:     int
    avg_minute:    Optional[float]
    penalty_rate:  float


class TeamStatsResponse(BaseModel):
    team:             str
    team_total_goals: int


class DataSplitResponse(BaseModel):
    split_id:      int
    total_records: int
    train_records: int
    val_records:   int
    test_records:  int
    train_ratio:   float
    val_ratio:     float
    test_ratio:    float
    random_state:  int
    split_date:    datetime
    notes:         Optional[str]
