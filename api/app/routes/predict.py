"""
Prediction endpoints.

POST /predict              – predict goal minute bucket for a scorer
GET  /predict/history      – retrieve past predictions
GET  /model/info           – model metadata
GET  /players              – list known player names
GET  /teams                – list known team names
"""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session

from app.schemas import (
    GoalScorerPredictionInput,
    PredictionResponse,
    ModelInfoResponse,
    PlayerStatsResponse,
    TeamStatsResponse,
    ErrorResponse,
)
from app.model_loader import model_manager, ModelManager
from app.database.models import Prediction, PlayerStat, TeamStat
from app.dependencies import get_db, get_model

router = APIRouter()


# ─────────────────────────────────────────────────────────────
# POST /predict
# ─────────────────────────────────────────────────────────────
@router.post(
    "/predict",
    response_model=PredictionResponse,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"model": ErrorResponse, "description": "Bad input"},
        503: {"model": ErrorResponse, "description": "Model unavailable"},
    },
    summary="Predict goal minute bucket for a player",
    description=(
        "Given a player name and their team, predict which time window "
        "they are most likely to score in: Early (0-30), Mid (31-60), "
        "Late (61-90), or Extra Time (90+). "
        "Player and team names must match those in the training dataset."
    ),
)
def predict(
    input_data: GoalScorerPredictionInput,
    model: ModelManager = Depends(get_model),
    db:    Session      = Depends(get_db),
):
    # ── Validation ──────────────────────────────────────────
    if not input_data.scorer.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "scorer cannot be blank.")
    if not input_data.team.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "team cannot be blank.")

    # Warn if scorer / team unseen (still predict with defaults)
    scorer_known = model.player_exists(input_data.scorer)
    team_known   = model.team_exists(input_data.team)

    # ── Prediction ──────────────────────────────────────────
    try:
        result = model.predict(scorer=input_data.scorer, team=input_data.team)
    except Exception as exc:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Prediction failed: {str(exc)}",
        )

    # ── Persist to DB ────────────────────────────────────────
    db_record = Prediction(
        scorer_name      = input_data.scorer,
        team_name        = input_data.team,
        opponent_team    = input_data.opponent,
        is_penalty       = False,
        features_json    = result["feature_vector"],
        predicted_label  = result["predicted_label"],
        predicted_class  = result["predicted_class"],
        confidence       = result["confidence"],
        probabilities    = result["probabilities"],
        model_version    = model.model_version,
        source           = input_data.source,
        status           = "success",
        created_at       = datetime.utcnow(),
    )
    db.add(db_record)
    db.commit()
    db.refresh(db_record)

    return PredictionResponse(
        prediction_id    = db_record.id,
        scorer           = db_record.scorer_name,
        team             = db_record.team_name,
        predicted_label  = db_record.predicted_label,
        predicted_class  = db_record.predicted_class,
        confidence       = db_record.confidence,
        probabilities    = db_record.probabilities,
        model_version    = db_record.model_version,
        status           = db_record.status,
        created_at       = db_record.created_at,
    )


# ─────────────────────────────────────────────────────────────
# GET /predict/history
# ─────────────────────────────────────────────────────────────
@router.get(
    "/predict/history",
    response_model=List[PredictionResponse],
    summary="Retrieve past predictions with date and source filters",
)
def get_history(
    start_date: Optional[datetime] = Query(None, description="Start date (inclusive)"),
    end_date:   Optional[datetime] = Query(None, description="End date (inclusive)"),
    source:     Optional[str]      = Query("all", description="Prediction source: webapp, scheduled, or all"),
    limit:      int                = Query(100, ge=1, le=1000, description="Max records to return"),
    scorer:     Optional[str]      = Query(None, description="Filter by player name"),
    db:         Session            = Depends(get_db),
):
    query = db.query(Prediction).order_by(Prediction.created_at.desc())

    # Date filters
    if start_date:
        query = query.filter(Prediction.created_at >= start_date)
    if end_date:
        query = query.filter(Prediction.created_at <= end_date)

    # Source filter
    if source and source != "all":
        if source not in ("webapp", "scheduled"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source must be 'webapp', 'scheduled', or 'all'"
            )
        query = query.filter(Prediction.source == source)

    # Player filter
    if scorer:
        query = query.filter(Prediction.scorer_name.ilike(f"%{scorer}%"))

    records = query.limit(limit).all()

    return [
        PredictionResponse(
            prediction_id    = r.id,
            scorer           = r.scorer_name,
            team             = r.team_name,
            predicted_label  = r.predicted_label,
            predicted_class  = r.predicted_class,
            confidence       = r.confidence,
            probabilities    = r.probabilities,
            model_version    = r.model_version,
            source           = r.source,
            status           = r.status,
            created_at       = r.created_at,
        )
        for r in records
    ]


# ─────────────────────────────────────────────────────────────
# GET /model/info
# ─────────────────────────────────────────────────────────────
@router.get("/model/info", response_model=ModelInfoResponse, summary="Model metadata")
def model_info(model: ModelManager = Depends(get_model)):
    return ModelInfoResponse(
        model_name          = model.model_name,
        model_version       = model.model_version,
        status              = "loaded",
        known_scorers_count = len(model.known_scorers()),
        known_teams_count   = len(model.known_teams()),
    )


# ─────────────────────────────────────────────────────────────
# GET /players  –  searchable list of known scorers
# ─────────────────────────────────────────────────────────────
@router.get(
    "/players",
    response_model=List[PlayerStatsResponse],
    summary="List players with their aggregated stats",
)
def list_players(
    search: Optional[str] = Query(None, description="Partial name search"),
    limit:  int           = Query(50, ge=1, le=500),
    db:     Session       = Depends(get_db),
):
    query = db.query(PlayerStat).order_by(PlayerStat.total_goals.desc())
    if search:
        query = query.filter(PlayerStat.scorer.ilike(f"%{search}%"))
    records = query.limit(limit).all()
    return [
        PlayerStatsResponse(
            scorer        = r.scorer,
            total_goals   = r.total_goals,
            penalty_goals = r.penalty_goals,
            own_goals     = r.own_goals,
            avg_minute    = r.avg_minute,
            penalty_rate  = r.penalty_rate,
        )
        for r in records
    ]


# ─────────────────────────────────────────────────────────────
# GET /teams  –  searchable list of known teams
# ─────────────────────────────────────────────────────────────
@router.get(
    "/teams",
    response_model=List[TeamStatsResponse],
    summary="List teams with goal totals",
)
def list_teams(
    search: Optional[str] = Query(None, description="Partial name search"),
    limit:  int           = Query(50, ge=1, le=500),
    db:     Session       = Depends(get_db),
):
    query = db.query(TeamStat).order_by(TeamStat.team_total_goals.desc())
    if search:
        query = query.filter(TeamStat.team.ilike(f"%{search}%"))
    records = query.limit(limit).all()
    return [
        TeamStatsResponse(
            team             = r.team,
            team_total_goals = r.team_total_goals,
        )
        for r in records
    ]
