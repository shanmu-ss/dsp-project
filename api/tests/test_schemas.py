import pytest
from pydantic import ValidationError

from app.schemas import (
    GoalScorerPredictionInput,
    HealthResponse,
    ModelInfoResponse,
)


def test_valid_input():
    data = GoalScorerPredictionInput(scorer="Pelé", team="Brazil")
    assert data.scorer == "Pelé"
    assert data.team == "Brazil"
    assert data.source == "webapp"
    assert data.opponent is None


def test_custom_source():
    data = GoalScorerPredictionInput(scorer="Pelé", team="Brazil", source="scheduled")
    assert data.source == "scheduled"


def test_with_opponent():
    data = GoalScorerPredictionInput(scorer="Pelé", team="Brazil", opponent="Argentina")
    assert data.opponent == "Argentina"


def test_missing_scorer_raises():
    with pytest.raises(ValidationError):
        GoalScorerPredictionInput(team="Brazil")


def test_missing_team_raises():
    with pytest.raises(ValidationError):
        GoalScorerPredictionInput(scorer="Pelé")


def test_health_response_healthy():
    h = HealthResponse(status="healthy", model_loaded=True, db_connected=True)
    assert h.status == "healthy"
    assert h.model_loaded is True
    assert h.db_connected is True


def test_health_response_degraded():
    h = HealthResponse(status="degraded", model_loaded=False, db_connected=True)
    assert h.status == "degraded"
    assert h.model_loaded is False


def test_model_info_response():
    info = ModelInfoResponse(
        model_name="goal-scorer-rf-v1",
        model_version="1.0.0",
        status="loaded",
        known_scorers_count=100,
        known_teams_count=50,
    )
    assert info.model_name == "goal-scorer-rf-v1"
    assert info.known_scorers_count == 100
    assert info.known_teams_count == 50
