"""
Tests for the admin data-ingestion endpoints (api/app/routes/admin.py).

The shared `client` fixture (conftest) overrides get_db with a MagicMock and
patches startup, so these tests exercise auth, validation, filesystem write
(into a tmp RAW_DATA_DIR) and the Airflow trigger (mocked) without a real DB,
filesystem location or Airflow.
"""
import io
from datetime import datetime
from unittest.mock import patch

import pytest

from app.services.airflow_client import AirflowClientError

VALID_CSV = (
    "date,home_team,away_team,team,scorer,minute,own_goal,penalty\n"
    "1916-07-02,Chile,Uruguay,Uruguay,Jose Piendibene,44,False,False\n"
    "1916-07-02,Chile,Uruguay,Uruguay,Isabelino Gradin,55,False,False\n"
)


@pytest.fixture
def admin_env(monkeypatch, tmp_path):
    """Enable the admin surface and redirect raw_data writes to a tmp dir."""
    monkeypatch.setenv("ADMIN_TOKEN", "secret-token")
    monkeypatch.setenv("RAW_DATA_DIR", str(tmp_path))
    return "secret-token", tmp_path


def _files(content: str, name: str = "data.csv"):
    return {"file": (name, io.BytesIO(content.encode()), "text/csv")}


# ── Auth guard ────────────────────────────────────────────────────────────────

def test_upload_missing_token_returns_401(client, admin_env):
    resp = client.post("/admin/upload-csv", files=_files(VALID_CSV))
    assert resp.status_code == 401


def test_upload_wrong_token_returns_401(client, admin_env):
    resp = client.post(
        "/admin/upload-csv",
        files=_files(VALID_CSV),
        headers={"X-Admin-Token": "nope"},
    )
    assert resp.status_code == 401


def test_upload_disabled_when_admin_token_unset_returns_503(client, monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    resp = client.post(
        "/admin/upload-csv",
        files=_files(VALID_CSV),
        headers={"X-Admin-Token": "anything"},
    )
    assert resp.status_code == 503


# ── Upload happy path ─────────────────────────────────────────────────────────

def test_upload_valid_csv_triggers_dag(client, admin_env):
    token, tmp_path = admin_env
    with patch("app.routes.admin.AirflowClient") as MockClient:
        MockClient.from_env.return_value.trigger_dag.return_value = "run_123"
        resp = client.post(
            "/admin/upload-csv",
            files=_files(VALID_CSV),
            headers={"X-Admin-Token": token},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["rows"] == 2
    assert "scorer" in data["columns"]
    assert data["dag_triggered"] is True
    assert data["dag_run_id"] == "run_123"
    # File actually landed in the (tmp) raw_data dir
    written = list(tmp_path.glob("uploaded_*.csv"))
    assert len(written) == 1


def test_upload_no_trigger_skips_airflow(client, admin_env):
    token, tmp_path = admin_env
    resp = client.post(
        "/admin/upload-csv?trigger_dag=false",
        files=_files(VALID_CSV),
        headers={"X-Admin-Token": token},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["dag_triggered"] is False
    assert data["dag_run_id"] is None


def test_upload_trigger_failure_still_saves_file(client, admin_env):
    token, tmp_path = admin_env
    with patch("app.routes.admin.AirflowClient") as MockClient:
        MockClient.from_env.return_value.trigger_dag.side_effect = AirflowClientError("boom")
        resp = client.post(
            "/admin/upload-csv",
            files=_files(VALID_CSV),
            headers={"X-Admin-Token": token},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["dag_triggered"] is False
    assert "scheduled" in data["message"].lower()
    assert len(list(tmp_path.glob("uploaded_*.csv"))) == 1


# ── Upload validation failures ────────────────────────────────────────────────

def test_upload_non_csv_filename_returns_400(client, admin_env):
    token, _ = admin_env
    resp = client.post(
        "/admin/upload-csv",
        files=_files(VALID_CSV, name="data.txt"),
        headers={"X-Admin-Token": token},
    )
    assert resp.status_code == 400


def test_upload_missing_columns_returns_400(client, admin_env):
    token, _ = admin_env
    bad = "name,country\nRonaldo,Portugal\n"
    resp = client.post(
        "/admin/upload-csv",
        files=_files(bad),
        headers={"X-Admin-Token": token},
    )
    assert resp.status_code == 400
    assert "missing required columns" in resp.json()["detail"].lower()


def test_upload_oversized_returns_413(client, admin_env, monkeypatch):
    token, _ = admin_env
    monkeypatch.setenv("UPLOAD_MAX_BYTES", "10")
    resp = client.post(
        "/admin/upload-csv",
        files=_files(VALID_CSV),
        headers={"X-Admin-Token": token},
    )
    assert resp.status_code == 413


# ── Fetch-from-URL (SSRF guard) ───────────────────────────────────────────────

@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/data.csv",          # loopback
        "http://169.254.169.254/meta.csv",    # link-local (cloud metadata)
        "ftp://example.com/data.csv",         # disallowed scheme
    ],
)
def test_fetch_unsafe_url_returns_400(client, admin_env, url):
    token, _ = admin_env
    resp = client.post(
        "/admin/fetch-csv",
        json={"url": url, "trigger_dag": False},
        headers={"X-Admin-Token": token},
    )
    assert resp.status_code == 400


def test_fetch_valid_url_saves_and_triggers(client, admin_env):
    token, tmp_path = admin_env
    with patch("app.routes.admin.fetch_csv_from_url", return_value=VALID_CSV.encode()), \
         patch("app.routes.admin.AirflowClient") as MockClient:
        MockClient.from_env.return_value.trigger_dag.return_value = "run_999"
        resp = client.post(
            "/admin/fetch-csv",
            json={"url": "https://example.com/goalscorers.csv", "trigger_dag": True},
            headers={"X-Admin-Token": token},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["rows"] == 2
    assert data["dag_triggered"] is True
    assert len(list(tmp_path.glob("uploaded_*.csv"))) == 1


# ── Ingestion status ──────────────────────────────────────────────────────────

def test_ingestion_status_returns_rows(client, mock_db, admin_env):
    token, _ = admin_env
    row = {
        "file_path": "uploaded_abc_data.csv",
        "total_rows": 100,
        "missing_value_rows": 0,
        "invalid_range_rows": 0,
        "invalid_category_rows": 0,
        "format_error_rows": 0,
        "schema_error": False,
        "criticality": "none",
        "total_expectations": 8,
        "failed_expectations": 0,
        "success_percent": 100.0,
        "ingested_at": datetime(2026, 6, 20, 12, 0, 0),
    }
    mock_db.execute.return_value.mappings.return_value.all.return_value = [row]
    resp = client.get(
        "/admin/ingestion-status",
        headers={"X-Admin-Token": token},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["file_path"] == "uploaded_abc_data.csv"
    assert data[0]["criticality"] == "none"


def test_ingestion_status_empty_when_table_missing(client, mock_db, admin_env):
    from sqlalchemy.exc import ProgrammingError

    token, _ = admin_env
    mock_db.execute.side_effect = ProgrammingError("stmt", {}, Exception("no table"))
    resp = client.get(
        "/admin/ingestion-status",
        headers={"X-Admin-Token": token},
    )
    assert resp.status_code == 200
    assert resp.json() == []
