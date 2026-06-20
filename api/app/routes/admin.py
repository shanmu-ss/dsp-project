"""
Admin data-ingestion endpoints.

POST /admin/upload-csv       – upload a goalscorers CSV (multipart)
POST /admin/fetch-csv        – fetch a goalscorers CSV from a public URL
GET  /admin/ingestion-status – recent rows from ingestion_statistics

A validated CSV is written into the shared raw_data volume (also mounted by
Airflow at /opt/airflow/data/raw_data) and, optionally, the ingestion DAG is
triggered immediately. All endpoints require the X-Admin-Token header matching
the ADMIN_TOKEN env var; if ADMIN_TOKEN is unset the surface is disabled (503).
"""
import os
import secrets
from pathlib import Path
from typing import List, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.schemas import (
    FetchCsvRequest,
    IngestionStatItem,
    UploadCsvResponse,
    ErrorResponse,
)
from app.services.airflow_client import AirflowClient, AirflowClientError
from app.services.upload_validator import (
    CsvTooLargeError,
    CsvValidationError,
    UrlFetchError,
    fetch_csv_from_url,
    safe_filename,
    validate_csv_bytes,
)

router = APIRouter(prefix="/admin")

INGESTION_DAG_ID = "ingestion_dag"


def _raw_data_dir() -> Path:
    return Path(os.getenv("RAW_DATA_DIR", "/app/data/raw_data"))


def require_admin_token(x_admin_token: Optional[str] = Header(None)):
    """Reject requests without a valid X-Admin-Token. Fails closed if unset."""
    expected = os.getenv("ADMIN_TOKEN")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin endpoints are disabled (ADMIN_TOKEN not configured).",
        )
    if not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin token.",
        )


def _persist_and_maybe_trigger(
    raw: bytes, original_name: str, trigger_dag: bool
) -> UploadCsvResponse:
    """Validate, write to raw_data, optionally trigger the ingestion DAG."""
    info = validate_csv_bytes(raw)  # raises CsvValidationError / CsvTooLargeError

    fname = safe_filename(original_name)
    raw_dir = _raw_data_dir()
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / fname).write_bytes(raw)

    dag_triggered = False
    dag_run_id: Optional[str] = None
    message = f"Saved {info['rows']:,} rows to raw_data as {fname}."

    if trigger_dag:
        try:
            client = AirflowClient.from_env()
            dag_run_id = client.trigger_dag(
                INGESTION_DAG_ID,
                conf={"source": "api_upload", "filename": fname},
            )
            dag_triggered = True
            message += f" Ingestion DAG triggered (run {dag_run_id})."
        except AirflowClientError as exc:
            message += (
                f" DAG not triggered ({exc}); the scheduled run will pick it up."
            )
    else:
        message += " DAG not triggered; the scheduled run will pick it up."

    return UploadCsvResponse(
        filename=fname,
        rows=info["rows"],
        columns=info["columns"],
        dag_triggered=dag_triggered,
        dag_run_id=dag_run_id,
        message=message,
    )


@router.post(
    "/upload-csv",
    response_model=UploadCsvResponse,
    dependencies=[Depends(require_admin_token)],
    responses={
        400: {"model": ErrorResponse, "description": "Invalid CSV"},
        401: {"model": ErrorResponse, "description": "Missing/invalid admin token"},
        413: {"model": ErrorResponse, "description": "File too large"},
    },
    summary="Upload a goalscorers CSV and queue it for ingestion",
)
def upload_csv(
    file: UploadFile = File(...),
    trigger_dag: bool = Query(True, description="Trigger ingestion DAG immediately"),
):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Only .csv files are accepted."
        )
    raw = file.file.read()
    try:
        return _persist_and_maybe_trigger(raw, file.filename, trigger_dag)
    except CsvTooLargeError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc))
    except CsvValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/fetch-csv",
    response_model=UploadCsvResponse,
    dependencies=[Depends(require_admin_token)],
    responses={
        400: {"model": ErrorResponse, "description": "Unsafe URL or invalid CSV"},
        401: {"model": ErrorResponse, "description": "Missing/invalid admin token"},
        413: {"model": ErrorResponse, "description": "Remote file too large"},
    },
    summary="Fetch a goalscorers CSV from a public URL and queue it for ingestion",
)
def fetch_csv(payload: FetchCsvRequest):
    try:
        raw = fetch_csv_from_url(payload.url)
    except CsvTooLargeError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc))
    except UrlFetchError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))

    derived = payload.url.rstrip("/").split("/")[-1] or "remote.csv"
    try:
        return _persist_and_maybe_trigger(raw, derived, payload.trigger_dag)
    except CsvTooLargeError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc))
    except CsvValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get(
    "/ingestion-status",
    response_model=List[IngestionStatItem],
    dependencies=[Depends(require_admin_token)],
    summary="Recent ingestion runs (from ingestion_statistics)",
)
def ingestion_status(
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    sql = text(
        """
        SELECT file_path, total_rows, missing_value_rows, invalid_range_rows,
               invalid_category_rows, format_error_rows, schema_error, criticality,
               total_expectations, failed_expectations, success_percent, ingested_at
        FROM ingestion_statistics
        ORDER BY ingested_at DESC
        LIMIT :n
        """
    )
    try:
        rows = db.execute(sql, {"n": limit}).mappings().all()
    except SQLAlchemyError:
        # Table not created yet (DAG never ran) — return empty rather than 500
        db.rollback()
        return []

    return [IngestionStatItem(**dict(r)) for r in rows]
