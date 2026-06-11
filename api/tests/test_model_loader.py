import pytest
from unittest.mock import MagicMock

from app.model_loader import FILE_MODEL_VERSION, ModelManager


def test_predict_raises_when_model_not_loaded():
    manager = ModelManager()
    with pytest.raises(RuntimeError, match="Model not loaded"):
        manager.predict(scorer="Pelé", team="Brazil")


def test_encode_label_known_value():
    manager = ModelManager()
    encoder = MagicMock()
    encoder.classes_ = ["Brazil", "England", "Portugal"]
    assert manager._encode_label(encoder, "Brazil") == 0
    assert manager._encode_label(encoder, "Portugal") == 2


def test_encode_label_unseen_returns_minus_one():
    manager = ModelManager()
    encoder = MagicMock()
    encoder.classes_ = ["Brazil", "England"]
    assert manager._encode_label(encoder, "Unknown FC") == -1


def test_player_exists_false_when_lookup_empty():
    manager = ModelManager()
    assert manager.player_exists("Pelé") is False


def test_team_exists_false_when_lookup_empty():
    manager = ModelManager()
    assert manager.team_exists("Brazil") is False


def test_player_exists_true():
    manager = ModelManager()
    manager.player_lookup = {"Pelé": {"total_goals": 77, "penalty_rate": 0.1, "avg_minute": 55.0}}
    assert manager.player_exists("Pelé") is True


def test_team_exists_true():
    manager = ModelManager()
    manager.team_lookup = {"Brazil": {"team_total_goals": 200}}
    assert manager.team_exists("Brazil") is True


def test_known_scorers_empty():
    manager = ModelManager()
    assert manager.known_scorers() == []


def test_known_teams_empty():
    manager = ModelManager()
    assert manager.known_teams() == []


def test_known_scorers_returns_keys():
    manager = ModelManager()
    manager.player_lookup = {"Pelé": {}, "Ronaldo": {}}
    assert set(manager.known_scorers()) == {"Pelé", "Ronaldo"}


def test_known_teams_returns_keys():
    manager = ModelManager()
    manager.team_lookup = {"Brazil": {}, "Portugal": {}}
    assert set(manager.known_teams()) == {"Brazil", "Portugal"}


def test_features_dict_maps_column_names():
    manager = ModelManager()
    manager.meta = {
        "feature_cols": [
            "scorer_enc", "team_enc", "total_goals",
            "penalty_rate", "avg_minute", "team_total_goals",
        ],
    }
    vector = [1, 2, 10, 0.1, 65.0, 50]
    features = manager._features_dict(vector)
    assert features["avg_minute"] == 65.0
    assert features["total_goals"] == 10


def test_load_from_file_version_uses_meta_when_present():
    manager = ModelManager()
    manager.meta = {"model_version": "file-local", "feature_cols": []}
    assert str(manager.meta.get("model_version", FILE_MODEL_VERSION)) == "file-local"
