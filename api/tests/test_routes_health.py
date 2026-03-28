from unittest.mock import patch


def test_health_returns_200(client):
    with patch("app.routes.health.model_manager") as mock_mgr:
        mock_mgr.model = object()  # non-None → model loaded
        response = client.get("/health")
    assert response.status_code == 200


def test_health_response_has_required_fields(client):
    with patch("app.routes.health.model_manager") as mock_mgr:
        mock_mgr.model = object()
        response = client.get("/health")
    data = response.json()
    assert "status" in data
    assert "model_loaded" in data
    assert "db_connected" in data


def test_health_degraded_when_model_none(client):
    with patch("app.routes.health.model_manager") as mock_mgr:
        mock_mgr.model = None
        response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["model_loaded"] is False
    assert body["status"] == "degraded"


def test_health_healthy_when_model_loaded(client):
    with patch("app.routes.health.model_manager") as mock_mgr:
        mock_mgr.model = object()
        response = client.get("/health")
    body = response.json()
    assert body["model_loaded"] is True
