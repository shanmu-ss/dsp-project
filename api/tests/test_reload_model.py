from unittest.mock import MagicMock, patch

import pytest

from app.model_loader import ModelManager, model_manager


def test_reload_model_returns_503_when_mlflow_unavailable(client):
    with patch(
        "app.routes.predict.model_manager.load_from_mlflow",
        side_effect=RuntimeError(
            "MLflow champion not available: MLFLOW_TRACKING_URI is not set."
        ),
    ):
        response = client.post("/reload-model")

    assert response.status_code == 503
    body = response.json()
    assert "detail" in body
    assert "MLflow champion not available" in body["detail"]


def test_reload_model_returns_503_when_no_champion_alias(client):
    with patch(
        "app.routes.predict.model_manager.load_from_mlflow",
        side_effect=RuntimeError(
            "MLflow champion not available: no @champion alias on GoalScorerModel."
        ),
    ):
        response = client.post("/reload-model")

    assert response.status_code == 503
    assert "@champion" in response.json()["detail"]


def test_reload_model_success_returns_200_with_new_version(client):
    def _fake_load():
        model_manager.model = MagicMock()
        model_manager.model_version = "7"
        model_manager.model_name = "GoalScorerModel"

    with patch(
        "app.routes.predict.model_manager.load_from_mlflow",
        side_effect=_fake_load,
    ):
        response = client.post("/reload-model")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "reloaded"
    assert body["model_version"] == "7"
    assert body["model_name"] == "GoalScorerModel"


def test_model_version_updates_on_singleton_after_reload(client):
    def _fake_load():
        model_manager.model = MagicMock()
        model_manager.model_version = "7"
        model_manager.model_name = "GoalScorerModel"

    with patch(
        "app.routes.predict.model_manager.load_from_mlflow",
        side_effect=_fake_load,
    ):
        client.post("/reload-model")

    assert model_manager.model_version == "7"
    assert model_manager.model_name == "GoalScorerModel"


def test_load_from_mlflow_raises_without_tracking_uri(monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    manager = ModelManager()
    with pytest.raises(RuntimeError, match="MLFLOW_TRACKING_URI"):
        manager.load_from_mlflow()
