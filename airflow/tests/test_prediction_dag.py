"""
Unit tests for prediction_dag task logic.

Design:
  - No live Airflow executor, scheduler, or database required.
  - Each @task function is imported and called directly (TaskFlow unit test pattern).
  - Filesystem and HTTP calls are replaced with mocks.

Run locally:
    pip install pytest pytest-mock apache-airflow pandas requests
    pytest airflow/tests/test_prediction_dag.py -v
"""

import io
import json
import os
import sys
import types
import pytest

from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# Make the DAG module importable without a running Airflow metastore.
# We stub only the Airflow SDK symbols that prediction_dag imports at module
# level; everything else comes from the real module.
# ---------------------------------------------------------------------------
def _stub_airflow():
    """
    Insert lightweight stubs for airflow.sdk and airflow.models so that
    importing prediction_dag does not require a live Airflow environment.
    """
    # airflow.sdk  ── @dag and @task decorators become pass-throughs
    sdk = types.ModuleType("airflow.sdk")

    def dag(*args, **kwargs):
        """Decorator that returns a no-op callable so prediction_dag() at
        module level does not execute the DAG body on import."""
        def decorator(fn):
            def noop(*a, **kw):
                pass
            return noop
        return decorator

    class task:  # noqa: N801
        """
        Stub for @task and @task.short_circuit decorators.
        Returns the wrapped function unchanged so task logic
        can be called directly in tests.
        """
        @staticmethod
        def short_circuit(fn):
            return fn

        def __new__(cls, fn=None, **kwargs):
            # @task(retries=3, ...) — returns a decorator
            def decorator(f):
                return f
            return decorator

    sdk.dag = dag
    sdk.task = task
    sys.modules["airflow"] = types.ModuleType("airflow")
    sys.modules["airflow.sdk"] = sdk

    # airflow.models  ── Variable stub
    models = types.ModuleType("airflow.models")

    class Variable:
        _store: dict = {}

        @classmethod
        def get(cls, key, default_var=None):
            if key in cls._store:
                return cls._store[key]
            if default_var is not None:
                return default_var
            raise KeyError(key)

        @classmethod
        def set(cls, key, value):
            cls._store[key] = value

        @classmethod
        def reset(cls):
            cls._store.clear()

    models.Variable = Variable
    sys.modules["airflow.models"] = models


_stub_airflow()

# Now we can safely import the module under test.
# Adjust the path so Python finds the dag file.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "dags"))
import prediction_dag as dag_module  # noqa: E402

# Grab the module-level Variable stub for use in tests
from airflow.models import Variable  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

GOOD_DATA = "/opt/airflow/data/good_data"
ARCHIVE   = "/opt/airflow/data/archive"

_VALID_CSV_CONTENT = "scorer,team,opponent\nCristiano Ronaldo,Portugal,Spain\nPelé,Brazil,Argentina\n"
_VALID_CSV_BYTES   = _VALID_CSV_CONTENT.encode("utf-8")


def _make_api_response(total=2, successful=2, failed=0, errors=None):
    """Return a mock requests.Response for a successful /batch_predict call."""
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "total": total,
        "successful": successful,
        "failed": failed,
        "predictions": [],
        "errors": errors or [],
    }
    return resp


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_variable_store():
    """Clear the in-memory Variable store before every test."""
    Variable.reset()
    yield
    Variable.reset()


# ---------------------------------------------------------------------------
# Tests: check_for_new_data  (short-circuit task)
# ---------------------------------------------------------------------------

class TestCheckForNewData:

    def test_returns_false_when_folder_is_empty(self):
        """Short-circuits (returns False) when good_data/ has no CSV files."""
        with patch("os.path.isdir", return_value=True), \
             patch("os.listdir", return_value=[]):

            result = dag_module.check_for_new_data()

        assert result is False

    def test_returns_false_when_folder_does_not_exist(self):
        """Short-circuits when good_data/ folder is absent."""
        with patch("os.path.isdir", return_value=False):
            result = dag_module.check_for_new_data()

        assert result is False

    def test_returns_false_when_all_files_already_processed(self):
        """Short-circuits when every CSV in the folder is already in the Variable."""
        Variable.set("prediction_processed_files", json.dumps(["good_data_1.csv"]))

        with patch("os.path.isdir", return_value=True), \
             patch("os.listdir", return_value=["good_data_1.csv"]):

            result = dag_module.check_for_new_data()

        assert result is False

    def test_returns_file_paths_for_new_files(self):
        """Returns a list of full paths for unprocessed CSV files."""
        with patch("os.path.isdir", return_value=True), \
             patch("os.listdir", return_value=["good_data_1.csv", "good_data_2.csv"]):

            result = dag_module.check_for_new_data()

        assert isinstance(result, list)
        assert len(result) == 2
        assert all(f.endswith(".csv") for f in result)

    def test_ignores_non_csv_files(self):
        """Only CSV files are considered — other extensions are skipped."""
        with patch("os.path.isdir", return_value=True), \
             patch("os.listdir", return_value=["notes.txt", "good_data_1.csv"]):

            result = dag_module.check_for_new_data()

        assert len(result) == 1
        assert "good_data_1.csv" in result[0]

    def test_skips_already_processed_returns_only_new(self):
        """Returns only files not yet in the processed-files Variable."""
        Variable.set(
            "prediction_processed_files",
            json.dumps(["good_data_1.csv"]),
        )

        with patch("os.path.isdir", return_value=True), \
             patch("os.listdir", return_value=["good_data_1.csv", "good_data_2.csv"]):

            result = dag_module.check_for_new_data()

        assert len(result) == 1
        assert "good_data_2.csv" in result[0]


# ---------------------------------------------------------------------------
# Tests: make_predictions  (main task)
# ---------------------------------------------------------------------------

class TestMakePredictions:

    def _file_path(self, name="good_data_1.csv"):
        return os.path.join(GOOD_DATA, name)

    # ── batch predict payload ────────────────────────────────────────────────

    def test_posts_correct_payload_to_api(self):
        """
        Verifies that requests.post is called with:
          - the correct URL  (/batch_predict)
          - source=scheduled as a query param
          - a CSV file in the multipart body
        """
        fpath = self._file_path()

        with patch("os.path.exists", return_value=True), \
             patch("pandas.read_csv", return_value=__import__("pandas").DataFrame({
                 "scorer": ["Cristiano Ronaldo"],
                 "team":   ["Portugal"],
                 "opponent": ["Spain"],
             })), \
             patch("requests.post", return_value=_make_api_response()) as mock_post, \
             patch("shutil.move"), \
             patch("os.makedirs"):

            dag_module.make_predictions([fpath])

        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args

        # URL contains /batch_predict
        assert "/batch_predict" in call_kwargs.args[0]

        # source=scheduled passed as query param
        assert call_kwargs.kwargs.get("params", {}).get("source") == "scheduled"

        # A file was included in the multipart upload
        assert "files" in call_kwargs.kwargs
        assert "file" in call_kwargs.kwargs["files"]

    # ── archive on success ───────────────────────────────────────────────────

    def test_file_moved_to_archive_after_successful_prediction(self):
        """Processed files are moved to ARCHIVE_FOLDER via shutil.move."""
        fpath = self._file_path()

        with patch("os.path.exists", return_value=True), \
             patch("pandas.read_csv", return_value=__import__("pandas").DataFrame({
                 "scorer": ["Pelé"],
                 "team":   ["Brazil"],
                 "opponent": ["Argentina"],
             })), \
             patch("requests.post", return_value=_make_api_response()), \
             patch("shutil.move") as mock_move, \
             patch("os.makedirs"), \
             patch("os.path.exists", side_effect=lambda p: True):

            dag_module.make_predictions([fpath])

        mock_move.assert_called_once()
        src, dst = mock_move.call_args.args
        assert src == fpath
        assert ARCHIVE in dst

    def test_file_marked_as_processed_after_success(self):
        """File name is persisted to the Airflow Variable after archiving."""
        fname = "good_data_1.csv"
        fpath = self._file_path(fname)

        with patch("os.path.exists", return_value=True), \
             patch("pandas.read_csv", return_value=__import__("pandas").DataFrame({
                 "scorer": ["Pelé"],
                 "team":   ["Brazil"],
                 "opponent": [""],
             })), \
             patch("requests.post", return_value=_make_api_response()), \
             patch("shutil.move"), \
             patch("os.makedirs"):

            dag_module.make_predictions([fpath])

        processed = json.loads(Variable.get("prediction_processed_files"))
        assert fname in processed

    # ── error handling ───────────────────────────────────────────────────────

    def test_file_not_moved_on_api_error(self):
        """When the API returns a non-200 response the file is NOT archived."""
        fpath = self._file_path()

        error_resp = MagicMock()
        error_resp.status_code = 500
        error_resp.text = "Internal Server Error"

        with patch("os.path.exists", return_value=True), \
             patch("pandas.read_csv", return_value=__import__("pandas").DataFrame({
                 "scorer": ["Pelé"],
                 "team":   ["Brazil"],
                 "opponent": [""],
             })), \
             patch("requests.post", return_value=error_resp), \
             patch("shutil.move") as mock_move, \
             patch("os.makedirs"):

            # All files fail → task should raise
            with pytest.raises(RuntimeError):
                dag_module.make_predictions([fpath])

        mock_move.assert_not_called()

    def test_missing_file_is_skipped_gracefully(self):
        """A file that disappeared between check and process is logged, not crashed."""
        fpath = self._file_path("gone.csv")

        with patch("os.path.exists", return_value=False), \
             patch("shutil.move") as mock_move:

            # Should not raise even though the file is missing
            dag_module.make_predictions([fpath])

        mock_move.assert_not_called()

    def test_raises_when_all_files_fail(self):
        """
        If every file in the batch fails (API error / network error),
        the task raises RuntimeError so Airflow triggers a retry.
        """
        fpath = self._file_path()

        import requests as req_mod
        with patch("os.path.exists", return_value=True), \
             patch("pandas.read_csv", return_value=__import__("pandas").DataFrame({
                 "scorer": ["Pelé"],
                 "team":   ["Brazil"],
                 "opponent": [""],
             })), \
             patch("requests.post", side_effect=req_mod.RequestException("timeout")), \
             patch("os.makedirs"):

            with pytest.raises(RuntimeError, match="triggering Airflow retry"):
                dag_module.make_predictions([fpath])

    def test_empty_dataframe_after_filter_archives_without_api_call(self):
        """
        A file whose rows are all invalid (filtered out) is archived
        without calling the API at all.
        """
        import pandas as pd
        fpath = self._file_path("bad_rows.csv")

        # All rows will be filtered out by _prepare_csv_for_batch
        dirty_df = pd.DataFrame({
            "scorer": ["123Invalid", ""],
            "team":   ["Portugal", "Brazil"],
            "opponent": ["", ""],
        })

        with patch("os.path.exists", return_value=True), \
             patch("pandas.read_csv", return_value=dirty_df), \
             patch("requests.post") as mock_post, \
             patch("shutil.move") as mock_move, \
             patch("os.makedirs"):

            dag_module.make_predictions([fpath])

        mock_post.assert_not_called()
        mock_move.assert_called_once()  # still archived


# ---------------------------------------------------------------------------
# Tests: _prepare_csv_for_batch  (helper)
# ---------------------------------------------------------------------------

class TestPrepareCsvForBatch:

    def _write_tmp_csv(self, tmp_path, content: str) -> str:
        p = tmp_path / "data.csv"
        p.write_text(content)
        return str(p)

    def test_uses_team_column_when_present(self, tmp_path):
        fpath = self._write_tmp_csv(
            tmp_path,
            "scorer,team,opponent\nPelé,Brazil,Argentina\n",
        )
        df, total = dag_module._prepare_csv_for_batch(fpath)
        assert "team" in df.columns
        assert df.iloc[0]["team"] == "Brazil"
        assert total == 1

    def test_falls_back_to_home_team_column(self, tmp_path):
        fpath = self._write_tmp_csv(
            tmp_path,
            "scorer,home_team,away_team\nPelé,Brazil,Argentina\n",
        )
        df, total = dag_module._prepare_csv_for_batch(fpath)
        assert df.iloc[0]["team"] == "Brazil"
        assert df.iloc[0]["opponent"] == "Argentina"

    def test_raises_when_no_team_column(self, tmp_path):
        fpath = self._write_tmp_csv(
            tmp_path,
            "scorer,date\nPelé,2000-01-01\n",
        )
        with pytest.raises(ValueError, match="Cannot determine 'team'"):
            dag_module._prepare_csv_for_batch(fpath)

    def test_filters_out_invalid_scorer_format(self, tmp_path):
        fpath = self._write_tmp_csv(
            tmp_path,
            "scorer,team,opponent\n123BadName,Portugal,Spain\nCristiano Ronaldo,Portugal,Spain\n",
        )
        df, total = dag_module._prepare_csv_for_batch(fpath)
        assert total == 2
        assert len(df) == 1
        assert df.iloc[0]["scorer"] == "Cristiano Ronaldo"

    def test_filters_out_blank_scorer(self, tmp_path):
        fpath = self._write_tmp_csv(
            tmp_path,
            "scorer,team,opponent\n,Portugal,Spain\nPelé,Brazil,Argentina\n",
        )
        df, total = dag_module._prepare_csv_for_batch(fpath)
        assert len(df) == 1

    def test_fills_empty_opponent_when_missing(self, tmp_path):
        fpath = self._write_tmp_csv(
            tmp_path,
            "scorer,team\nPelé,Brazil\n",
        )
        df, _ = dag_module._prepare_csv_for_batch(fpath)
        assert "opponent" in df.columns
        assert df.iloc[0]["opponent"] == ""