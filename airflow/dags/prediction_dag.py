from airflow.sdk import dag, task
from airflow.models import Variable
from datetime import datetime, timedelta
import json
import os
import io
import shutil
import requests
import pandas as pd

from sentry_setup import sentry_on_failure

from datetime import datetime, timedelta        # ← timedelta must be here
from sentry_setup import sentry_on_failure       # ← needed for callback

# ---------------------------------------------------------------------------
# Default task-level args
#   - retries with exponential backoff (1 → 2 → 4 → 10 min cap)
#   - on_failure_callback ships exceptions to Sentry
# ---------------------------------------------------------------------------
_DEFAULT_ARGS = {
    "retries": 3,
    "retry_delay": timedelta(minutes=1),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=10),
    "on_failure_callback": sentry_on_failure,
}


GOOD_DATA_FOLDER = "/opt/airflow/data/good_data"
ARCHIVE_FOLDER = "/opt/airflow/data/archive"
API_URL = os.getenv("API_URL", "http://api:8000")
VARIABLE_KEY = "prediction_processed_files"
SCHEDULE_VARIABLE_KEY = "prediction_dag_schedule"
DEFAULT_SCHEDULE = "*/5 * * * *"


def _get_schedule() -> str:
    """
    Read the DAG schedule from an Airflow Variable so operators can
    change the cadence without redeploying code.
    Falls back to DEFAULT_SCHEDULE if the Variable is not set.
    """
    try:
        return Variable.get(SCHEDULE_VARIABLE_KEY, default_var=DEFAULT_SCHEDULE)
    except Exception:
        return DEFAULT_SCHEDULE


def _load_processed_files() -> set:
    """Load the set of already-processed file names from Airflow Variable."""
    try:
        return set(json.loads(Variable.get(VARIABLE_KEY, default_var="[]")))
    except (json.JSONDecodeError, ValueError):
        return set()


def _save_processed_files(processed: set) -> None:
    """Persist the set of processed file names to Airflow Variable."""
    Variable.set(VARIABLE_KEY, json.dumps(sorted(processed)))


def _archive_file(fpath: str) -> str:
    """
    Move a successfully processed file to ARCHIVE_FOLDER.
    If a file with the same name already exists in the archive it is
    suffixed with a UTC timestamp to avoid silent overwrites.
    Returns the destination path.
    """
    os.makedirs(ARCHIVE_FOLDER, exist_ok=True)
    fname = os.path.basename(fpath)
    dest = os.path.join(ARCHIVE_FOLDER, fname)

    if os.path.exists(dest):
        ts = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        name, ext = os.path.splitext(fname)
        dest = os.path.join(ARCHIVE_FOLDER, f"{name}_{ts}{ext}")

    shutil.move(fpath, dest)
    print(f"  📦 Archived: {fname} → {dest}")
    return dest


def _prepare_csv_for_batch(fpath: str):
    """
    Read a good_data CSV and produce a DataFrame with the columns
    required by /batch_predict: scorer, team, opponent.

    The source CSVs may have either:
      - 'team' column (original format)
      - 'home_team' / 'away_team' columns (after ingestion split)
    """
    df = pd.read_csv(fpath)

    if "team" not in df.columns:
        if "home_team" in df.columns:
            df["team"] = df["home_team"]
        else:
            raise ValueError(
                f"Cannot determine 'team' — columns are: {list(df.columns)}"
            )

    if "opponent" not in df.columns:
        if "away_team" in df.columns:
            df["opponent"] = df["away_team"]
        else:
            df["opponent"] = ""

    batch_df = df[["scorer", "team", "opponent"]].copy()

    batch_df = batch_df.dropna(subset=["scorer", "team"])
    batch_df = batch_df[
        (batch_df["scorer"].str.strip() != "")
        & (batch_df["team"].str.strip() != "")
        & (batch_df["scorer"].str.strip().str.lower() != "nan")
        & (batch_df["team"].str.strip().str.lower() != "nan")
        & (batch_df["team"].str.strip() != "INVALID_TEAM")
        & (
            batch_df["scorer"].str.match(
                r"^[A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ\s\.\-\'\,]+$"
            )
        )
    ]

    return batch_df, len(df)


@dag(
    schedule="*/2 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["prediction", "scheduled"],
    default_args=_DEFAULT_ARGS,
)
def prediction_dag():
# ---------------------------------------------------------------------------
# Default task-level retry settings (satisfy: "errors trigger retry with backoff")
# ---------------------------------------------------------------------------
_DEFAULT_ARGS = {
    "retries": 3,
    "retry_delay": timedelta(minutes=1),
    "retry_exponential_backoff": True,   # doubles delay each attempt: 1 → 2 → 4 min
    "max_retry_delay": timedelta(minutes=10),
}

@task.short_circuit
def check_for_new_data():
    """
    Scan good_data/ for CSV files that have not yet been processed.
    Returns the list of new file paths, or False to short-circuit
    the remaining tasks when there is nothing to do.
    """
    processed = _load_processed_files()

    all_csvs = []
    new_files = []

    if os.path.isdir(GOOD_DATA_FOLDER):
        for fname in sorted(os.listdir(GOOD_DATA_FOLDER)):
            if not fname.endswith(".csv"):
                continue
            all_csvs.append(fname)
            if fname not in processed:
                new_files.append(os.path.join(GOOD_DATA_FOLDER, fname))

    print(f"Total CSV files in good_data/: {len(all_csvs)}")
    print(f"Already processed: {len(processed)}")
    print(f"New files to process: {len(new_files)}")

    if not new_files:
        print("All files already processed — skipping DAG run.")
        print(f"Previously processed files: {sorted(processed)}")
        return False

    for fpath in new_files:
        print(f"  → NEW: {os.path.basename(fpath)}")

    return new_files


@task(
    retries=_DEFAULT_ARGS["retries"],
    retry_delay=_DEFAULT_ARGS["retry_delay"],
    retry_exponential_backoff=_DEFAULT_ARGS["retry_exponential_backoff"],
    max_retry_delay=_DEFAULT_ARGS["max_retry_delay"],
)
def make_predictions(file_paths):
    """
    For each new CSV:
      1. Preprocess to match the /batch_predict schema.
      2. POST to /batch_predict?source=scheduled.
      3. On success, move the file to ARCHIVE_FOLDER and mark it processed.

    Individual file failures are logged and counted but do not abort
    the rest of the batch.  If *every* file fails the task raises so
    Airflow can retry it with exponential backoff.
    """
    processed = _load_processed_files()

    grand_total_predictions = 0
    grand_total_errors = 0
    files_completed = 0
    files_failed = 0

    for fpath in file_paths:
        fname = os.path.basename(fpath)
        print(f"\n{'='*50}")
        print(f"Processing: {fname}")

        if not os.path.exists(fpath):
            print(f"  ✗ File not found (may have been archived already): {fpath}")
            # Treat as already-done so we don't retry forever
            processed.add(fname)
            _save_processed_files(processed)
            files_completed += 1
            continue

        # ── 1. Preprocess ──────────────────────────────────────────────
        try:
            batch_df, original_rows = _prepare_csv_for_batch(fpath)
        except Exception as e:
            print(f"  ✗ Failed to preprocess: {e}")
            files_failed += 1
            continue

        valid_rows = len(batch_df)
        skipped_rows = original_rows - valid_rows
        print(
            f"  Original rows: {original_rows} | "
            f"Valid: {valid_rows} | "
            f"Skipped (invalid): {skipped_rows}"
        )

        if batch_df.empty:
            print("  ⚠ No valid rows to predict — archiving and skipping file")
            _archive_file(fpath)
            processed.add(fname)
            _save_processed_files(processed)
            files_completed += 1
            continue

        # ── 2. POST to /batch_predict ──────────────────────────────────
        csv_buffer = batch_df.to_csv(index=False)

        try:
            resp = requests.post(
                f"{API_URL}/batch_predict",
                params={"source": "scheduled"},
                files={
                    "file": (
                        fname,
                        io.BytesIO(csv_buffer.encode("utf-8")),
                        "text/csv",
                    )
                },
                timeout=120,
            )
        except requests.RequestException as e:
            print(f"  ✗ Request error: {e}")
            files_failed += 1
            continue

        if resp.status_code == 200:
            result = resp.json()
            file_success = result.get("successful", 0)
            file_failed_rows = result.get("failed", 0)
            file_total = result.get("total", 0)

            grand_total_predictions += file_success
            grand_total_errors += file_failed_rows

            print(
                f"  ✓ {fname}: {file_total} rows sent | "
                f"{file_success} predicted | "
                f"{file_failed_rows} failed"
            )

            for err in result.get("errors", [])[:5]:
                print(f"    ✗ Row {err['row']}: {err['detail']}")

            # ── 3. Archive and mark processed ──────────────────────────
            _archive_file(fpath)
            processed.add(fname)
            _save_processed_files(processed)
            files_completed += 1

        else:
            print(f"  ✗ API error ({resp.status_code}): {resp.text[:300]}")
            files_failed += 1
            continue

    print(f"\n{'='*50}")
    print(f"SUMMARY: {files_completed}/{len(file_paths)} files completed")
    print(f"  Total predictions: {grand_total_predictions}")
    print(f"  Total row-level errors: {grand_total_errors}")
    print(f"  Files failed (will retry): {files_failed}")

    if files_failed == len(file_paths):
        raise RuntimeError(
            f"All {files_failed} file(s) failed — triggering Airflow retry with backoff."
        )


@dag(
    # Schedule is read from an Airflow Variable at parse time so that
    # operators can change it from the UI without a code deployment.
    schedule=_get_schedule(),
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args=_DEFAULT_ARGS,
    tags=["prediction", "scheduled"],
)
def prediction_dag():
    new_files = check_for_new_data()
    make_predictions(new_files)


prediction_dag()