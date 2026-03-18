import sys
from unittest.mock import MagicMock, patch

import requests

# Mock streamlit before importing app to avoid Streamlit runtime errors
sys.modules["streamlit"] = MagicMock()

from app import (  # noqa: E402
    check_api_health,
    fetch_players,
    fetch_past_predictions,
    call_prediction_api,
)


# ── check_api_health ──────────────────────────────────────────────────────────

def test_check_api_health_returns_true_on_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    with patch("app.requests.get", return_value=mock_resp):
        assert check_api_health() is True


def test_check_api_health_returns_false_on_non_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 503
    with patch("app.requests.get", return_value=mock_resp):
        assert check_api_health() is False


def test_check_api_health_returns_false_on_connection_error():
    with patch("app.requests.get", side_effect=requests.RequestException()):
        assert check_api_health() is False


# ── fetch_players ─────────────────────────────────────────────────────────────

def test_fetch_players_returns_list_on_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [{"scorer": "Pelé", "total_goals": 77}]
    with patch("app.requests.get", return_value=mock_resp):
        result = fetch_players()
    assert len(result) == 1
    assert result[0]["scorer"] == "Pelé"


def test_fetch_players_returns_empty_on_non_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 500
    with patch("app.requests.get", return_value=mock_resp):
        assert fetch_players() == []


def test_fetch_players_returns_empty_on_request_error():
    with patch("app.requests.get", side_effect=requests.RequestException()):
        assert fetch_players() == []


def test_fetch_players_passes_search_param():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = []
    with patch("app.requests.get", return_value=mock_resp) as mock_get:
        fetch_players(search="Ronaldo", limit=10)
    call_kwargs = mock_get.call_args
    assert call_kwargs[1]["params"]["search"] == "Ronaldo"
    assert call_kwargs[1]["params"]["limit"] == 10


# ── fetch_past_predictions ────────────────────────────────────────────────────

def test_fetch_past_predictions_returns_list_on_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [{"prediction_id": 1, "scorer": "Pelé"}]
    with patch("app.requests.get", return_value=mock_resp):
        result = fetch_past_predictions(None, None, "all", 100, None)
    assert len(result) == 1
    assert result[0]["prediction_id"] == 1


def test_fetch_past_predictions_returns_empty_on_connection_error():
    with patch("app.requests.get", side_effect=requests.ConnectionError()):
        result = fetch_past_predictions(None, None, "all", 100, None)
    assert result == []


def test_fetch_past_predictions_returns_empty_on_timeout():
    with patch("app.requests.get", side_effect=requests.Timeout()):
        result = fetch_past_predictions(None, None, "all", 100, None)
    assert result == []


# ── call_prediction_api ───────────────────────────────────────────────────────

def test_call_prediction_api_returns_predictions():
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "prediction_id": 1,
        "scorer": "Pelé",
        "predicted_label": "Late (61-90)",
        "confidence": 0.45,
    }
    features = [{"scorer": "Pelé", "team": "Brazil", "opponent": "Argentina"}]
    with patch("app.requests.post", return_value=mock_resp):
        result = call_prediction_api(features)
    assert result is not None
    assert len(result["predictions"]) == 1


def test_call_prediction_api_returns_none_on_connection_error():
    features = [{"scorer": "Pelé", "team": "Brazil", "opponent": "Argentina"}]
    with patch("app.requests.post", side_effect=requests.ConnectionError()):
        result = call_prediction_api(features)
    assert result is None


def test_call_prediction_api_returns_none_on_timeout():
    features = [{"scorer": "Pelé", "team": "Brazil", "opponent": "Argentina"}]
    with patch("app.requests.post", side_effect=requests.Timeout()):
        result = call_prediction_api(features)
    assert result is None


def test_call_prediction_api_returns_none_on_non_200():
    mock_resp = MagicMock()
    mock_resp.status_code = 400
    mock_resp.json.return_value = {"detail": "bad input"}
    features = [{"scorer": "Pelé", "team": "Brazil", "opponent": "Argentina"}]
    with patch("app.requests.post", return_value=mock_resp):
        result = call_prediction_api(features)
    assert result is None
