"""Unit tests for prediction_dag task logic (no live Airflow scheduler)."""

import json
import shutil
from unittest.mock import MagicMock, patch

import pandas as pd
import prediction_dag
import pytest
from prediction_dag import (
    VARIABLE_KEY,
    check_for_new_data_impl,
    make_predictions_impl,
)


def _write_csv(folder, name: str, rows: list[dict]) -> str:
    path = folder / name
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)


# ── check_for_new_data_impl ───────────────────────────────────────────────────


def test_check_returns_false_when_good_data_empty(good_data_dir, variable_store):
    assert check_for_new_data_impl() is False


def test_check_returns_false_when_all_files_already_processed(
    good_data_dir, variable_store
):
    _write_csv(
        good_data_dir,
        "a.csv",
        [{"scorer": "Pelé", "team": "Brazil", "opponent": "Italy"}],
    )
    variable_store[VARIABLE_KEY] = json.dumps(["a.csv"])

    assert check_for_new_data_impl() is False


def test_check_returns_paths_for_new_csv_files(good_data_dir, variable_store):
    _write_csv(
        good_data_dir,
        "new.csv",
        [{"scorer": "Pelé", "team": "Brazil", "opponent": "Italy"}],
    )
    variable_store[VARIABLE_KEY] = json.dumps(["old.csv"])

    result = check_for_new_data_impl()

    assert result == [str(good_data_dir / "new.csv")]


# ── make_predictions_impl ─────────────────────────────────────────────────────


def test_make_predictions_posts_once_for_multiple_files(
    good_data_dir, variable_store
):
    mod = prediction_dag
    path_a = _write_csv(
        good_data_dir,
        "a.csv",
        [{"scorer": "Pelé", "team": "Brazil", "opponent": "Italy"}],
    )
    path_b = _write_csv(
        good_data_dir,
        "b.csv",
        [{"scorer": "Ronaldo", "team": "Brazil", "opponent": "Germany"}],
    )

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "total": 2,
        "successful": 2,
        "failed": 0,
        "errors": [],
    }

    with patch.object(mod.requests, "post", return_value=mock_resp) as mock_post:
        make_predictions_impl([path_a, path_b])

    assert mock_post.call_count == 1
    call_kwargs = mock_post.call_args.kwargs
    assert call_kwargs["params"] == {"source": "scheduled"}
    assert call_kwargs["timeout"] == 120
    assert mock_post.call_args.args[0] == f"{mod.API_URL}/batch_predict"

    upload = call_kwargs["files"]["file"]
    assert upload[0] == "batch_2_files.csv"
    body = upload[1].read().decode("utf-8")
    assert "Pelé" in body and "Ronaldo" in body

    processed = json.loads(variable_store[VARIABLE_KEY])
    assert set(processed) == {"a.csv", "b.csv"}


def test_make_predictions_marks_empty_file_without_api_call(
    good_data_dir, variable_store
):
    mod = prediction_dag
    path = _write_csv(
        good_data_dir,
        "empty.csv",
        [{"scorer": "Pelé", "team": "INVALID_TEAM", "opponent": "Italy"}],
    )

    with patch.object(mod.requests, "post") as mock_post:
        make_predictions_impl([path])

    mock_post.assert_not_called()
    processed = json.loads(variable_store[VARIABLE_KEY])
    assert processed == ["empty.csv"]


def test_make_predictions_does_not_mark_processed_on_api_failure(
    good_data_dir, variable_store
):
    mod = prediction_dag
    path = _write_csv(
        good_data_dir,
        "fail.csv",
        [{"scorer": "Pelé", "team": "Brazil", "opponent": "Italy"}],
    )

    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_resp.text = "internal error"

    with patch.object(mod.requests, "post", return_value=mock_resp):
        with pytest.raises(RuntimeError, match="batch_predict returned 500"):
            make_predictions_impl([path])

    assert VARIABLE_KEY not in variable_store
    assert (good_data_dir / "fail.csv").exists()


def test_make_predictions_does_not_archive_files(good_data_dir, variable_store):
    mod = prediction_dag
    path = _write_csv(
        good_data_dir,
        "stay.csv",
        [{"scorer": "Pelé", "team": "Brazil", "opponent": "Italy"}],
    )

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "total": 1,
        "successful": 1,
        "failed": 0,
        "errors": [],
    }

    with patch.object(mod.requests, "post", return_value=mock_resp):
        with patch.object(shutil, "move") as mock_move, patch.object(
            shutil, "copy"
        ) as mock_copy:
            make_predictions_impl([path])

    mock_move.assert_not_called()
    mock_copy.assert_not_called()
    assert (good_data_dir / "stay.csv").exists()


def test_prepare_csv_maps_home_away_columns(good_data_dir):
    mod = prediction_dag
    path = _write_csv(
        good_data_dir,
        "home_away.csv",
        [
            {
                "scorer": "Pelé",
                "home_team": "Brazil",
                "away_team": "Italy",
            }
        ],
    )

    batch_df, original_rows = mod._prepare_csv_for_batch(path)

    assert original_rows == 1
    assert list(batch_df.columns) == ["scorer", "team", "opponent"]
    assert batch_df.iloc[0]["team"] == "Brazil"
    assert batch_df.iloc[0]["opponent"] == "Italy"
