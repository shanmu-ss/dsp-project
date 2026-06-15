"""Shared fixtures for Airflow DAG unit tests (no scheduler required)."""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

AIRFLOW_ROOT = Path(__file__).resolve().parents[1]
DAGS_DIR = AIRFLOW_ROOT / "dags"


def _install_airflow_stubs():
    """Minimal airflow.sdk / airflow.models stubs so prediction_dag can be imported."""
    if "airflow.sdk" in sys.modules and getattr(
        sys.modules["airflow.sdk"], "_dsp_test_stub", False
    ):
        return

    airflow = MagicMock()
    airflow._dsp_test_stub = True

    _TASK_PLACEHOLDER = object()

    def _task_decorator(*args, **kwargs):
        if args and callable(args[0]):
            return lambda *_a, **_k: _TASK_PLACEHOLDER

        def _wrap(fn):
            return lambda *_a, **_k: _TASK_PLACEHOLDER

        return _wrap

    task_mock = MagicMock(side_effect=_task_decorator)
    task_mock.short_circuit = MagicMock(side_effect=_task_decorator)

    sdk = MagicMock()
    sdk._dsp_test_stub = True

    def _dag_decorator(**kwargs):
        def _wrap(fn):
            def _factory():
                return MagicMock(dag_id=getattr(fn, "__name__", "prediction_dag"))

            return _factory

        return _wrap

    sdk.dag = _dag_decorator
    sdk.task = task_mock

    models = MagicMock()
    models._dsp_test_stub = True

    def _default_var_get(key, default_var=None):
        return default_var

    variable_cls = MagicMock()
    variable_cls.get = MagicMock(side_effect=_default_var_get)
    variable_cls.set = MagicMock()
    models.Variable = variable_cls

    sys.modules["airflow"] = airflow
    sys.modules["airflow.sdk"] = sdk
    sys.modules["airflow.models"] = models


_install_airflow_stubs()
if str(DAGS_DIR) not in sys.path:
    sys.path.insert(0, str(DAGS_DIR))

import prediction_dag as prediction_dag_module  # noqa: E402


@pytest.fixture
def variable_store(monkeypatch):
    """In-memory Airflow Variable backend for tests."""
    mod = prediction_dag_module
    store: dict[str, str] = {}

    def _get(key, default_var=None):
        if key in store:
            return store[key]
        if default_var is not None:
            return default_var
        raise KeyError(key)

    def _set(key, value):
        store[key] = value

    monkeypatch.setattr(mod.Variable, "get", _get)
    monkeypatch.setattr(mod.Variable, "set", _set)
    return store


@pytest.fixture
def good_data_dir(tmp_path, monkeypatch):
    """Redirect GOOD_DATA_FOLDER to a temporary directory."""
    monkeypatch.setattr(prediction_dag_module, "GOOD_DATA_FOLDER", str(tmp_path))
    return tmp_path
