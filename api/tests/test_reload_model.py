from unittest.mock import patch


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


def test_reload_model_returns_503_when_load_not_implemented(client):
    with patch(
        "app.routes.predict.model_manager.load_from_mlflow",
        side_effect=RuntimeError(
            "MLflow champion not available: champion model loading is not implemented yet."
        ),
    ):
        response = client.post("/reload-model")

    assert response.status_code == 503
    assert "not implemented" in response.json()["detail"]
