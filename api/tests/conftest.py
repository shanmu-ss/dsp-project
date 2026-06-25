import os
import pytest
from datetime import datetime
from unittest.mock import MagicMock, patch

# Must be set before any app module is imported (session.py reads it at module level)
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test")


@pytest.fixture
def mock_model():
    manager = MagicMock()
    manager.model = MagicMock()
    manager.model_version = "1.0.0"
    manager.model_name = "goal-scorer-rf-v1"
    manager.player_exists.return_value = True
    manager.team_exists.return_value = True
    manager.predict.return_value = {
        "predicted_class": 2,
        "predicted_label": "Late (61-90)",
        "confidence": 0.45,
        "probabilities": {
            "Early (0-30)": 0.20,
            "Mid (31-60)": 0.20,
            "Late (61-90)": 0.45,
            "Extra Time (90+)": 0.15,
        },
        "feature_vector": [1, 2, 10, 0.1, 65.0, 50],
        "features_json": {
            "scorer_enc": 1,
            "team_enc": 2,
            "total_goals": 10,
            "penalty_rate": 0.1,
            "avg_minute": 65.0,
            "team_total_goals": 50,
        },
    }
    # predict_batch returns one result dict per input row (mirrors predict())
    manager.predict_batch.side_effect = lambda scorers, teams, opponents=None: [
        manager.predict.return_value for _ in scorers
    ]
    manager.known_scorers.return_value = ["Cristiano Ronaldo", "Pelé"]
    manager.known_teams.return_value = ["Portugal", "Brazil"]
    return manager


@pytest.fixture
def mock_db():
    db = MagicMock()

    def _refresh(obj):
        obj.id = 1
        if not hasattr(obj, "created_at") or obj.created_at is None:
            obj.created_at = datetime.utcnow()

    db.refresh.side_effect = _refresh
    return db


@pytest.fixture
def client(mock_model, mock_db):
    from app.main import app
    from app.dependencies import get_db, get_model

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_model] = lambda: mock_model

    with patch("app.main.Base.metadata.create_all"), \
         patch("app.data_split.bootstrap_if_needed"), \
         patch("app.model_loader.model_manager.load_from_mlflow"), \
         patch("app.model_loader.model_manager.load_from_file"):
        from starlette.testclient import TestClient
        with TestClient(app) as c:
            yield c

    app.dependency_overrides.clear()
