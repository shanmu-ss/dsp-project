from airflow.sdk import dag, task
from airflow.models import Variable
from datetime import datetime, timedelta
import json
import os
import io
import requests
import pandas as pd

from sentry_setup import sentry_on_failure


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
API_URL = os.getenv("API_URL", "http://api:8000")
VARIABLE_KEY = "prediction_processed_files"


def _load_processed_files():
    """Load the set of already-processed file names from Airflow Variable."""
    try:
        return set(json.loads(Variable.get(VARIABLE_KEY, default_var="[]")))
    except (json.JSONDecodeError, ValueError):
        return set()


def _save_processed_files(processed: set):
    """Persist the set of processed file names to Airflow Variable."""
    Variable.set(VARIABLE_KEY, json.dumps(sorted(processed)))


def _prepare_csv_for_batch(fpath):
    """
    Read a good_data CSV and produce a CSV string with the columns
    required by /batch_predict: scorer, team, opponent.

    The source CSVs may have either:
      - 'team' column (original format)
      - 'home_team' / 'away_team' columns (after ingestion)
    """
    df = pd.read_csv(fpath)

    # If 'team' column already exists, use it directly
    if "team" not in df.columns:
        # Fall back: use home_team as the scorer's team
        if "home_team" in df.columns:
            df["team"] = df["home_team"]
        else:
            raise ValueError(f"Cannot determine 'team' — columns are: {list(df.columns)}")

    # Create 'opponent' column if missing
    if "opponent" not in df.columns:
        if "away_team" in df.columns:
            df["opponent"] = df["away_team"]
        else:
            df["opponent"] = ""

    # Keep only the columns /batch_predict expects
    batch_df = df[["scorer", "team", "opponent"]].copy()

    # Drop rows with missing scorer or team
    batch_df = batch_df.dropna(subset=["scorer", "team"])
    batch_df = batch_df[
        (batch_df["scorer"].str.strip() != "")
        & (batch_df["team"].str.strip() != "")
        & (batch_df["scorer"].str.strip().str.lower() != "nan")
        & (batch_df["team"].str.strip().str.lower() != "nan")
        & (batch_df["team"].str.strip() != "INVALID_TEAM")
        & (batch_df["scorer"].str.match(r"^[A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ\s\.\-\'\,]+$"))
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

    @task.short_circuit
    def check_for_new_data():
        """
        Scan good_data/ for CSV files that have not yet been processed.
        Returns the list of new file paths, or False to skip the DAG run.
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
            already_names = sorted(processed)
            print("All files already processed — skipping DAG run.")
            print(f"Previously processed files: {already_names}")
            return False

        for fpath in new_files:
            print(f"  → NEW: {os.path.basename(fpath)}")

        return new_files

    @task
    def make_predictions(file_paths):
        """
        For each new CSV, preprocess it to match the /batch_predict schema
        then upload it with source=scheduled.
        """
        processed = _load_processed_files()

        grand_total_predictions = 0
        grand_total_errors = 0
        files_completed = 0

        for fpath in file_paths:
            fname = os.path.basename(fpath)
            print(f"\n{'='*50}")
            print(f"Processing: {fname}")

            if not os.path.exists(fpath):
                print(f"  ✗ File not found: {fpath}")
                grand_total_errors += 1
                continue

            # Preprocess CSV to match /batch_predict schema
            try:
                batch_df, original_rows = _prepare_csv_for_batch(fpath)
            except Exception as e:
                print(f"  ✗ Failed to preprocess: {e}")
                grand_total_errors += 1
                continue

            valid_rows = len(batch_df)
            skipped_rows = original_rows - valid_rows
            print(f"  Original rows: {original_rows} | Valid: {valid_rows} | Skipped (invalid): {skipped_rows}")

            if batch_df.empty:
                print(f"  ⚠ No valid rows to predict — skipping file")
                processed.add(fname)
                _save_processed_files(processed)
                files_completed += 1
                continue

            # Convert preprocessed DataFrame to CSV bytes for upload
            csv_buffer = batch_df.to_csv(index=False)

            try:
                resp = requests.post(
                    f"{API_URL}/batch_predict",
                    params={"source": "scheduled"},
                    files={"file": (fname, io.BytesIO(csv_buffer.encode("utf-8")), "text/csv")},
                    timeout=120,
                )
            except requests.RequestException as e:
                print(f"  ✗ Request error: {e}")
                grand_total_errors += 1
                continue

            if resp.status_code == 200:
                result = resp.json()
                file_success = result.get("successful", 0)
                file_failed = result.get("failed", 0)
                file_total = result.get("total", 0)

                grand_total_predictions += file_success
                grand_total_errors += file_failed

                print(f"  ✓ {fname}: {file_total} rows sent | "
                      f"{file_success} predicted | "
                      f"{file_failed} failed")

                # Log individual row errors (first 5)
                for err in result.get("errors", [])[:5]:
                    print(f"    ✗ Row {err['row']}: {err['detail']}")
            else:
                print(f"  ✗ API error ({resp.status_code}): {resp.text[:300]}")
                grand_total_errors += 1
                continue

            # Mark this file as processed immediately
            processed.add(fname)
            _save_processed_files(processed)
            files_completed += 1

        print(f"\n{'='*50}")
        print(f"SUMMARY: {files_completed}/{len(file_paths)} files completed")
        print(f"  Total predictions: {grand_total_predictions}")
        print(f"  Total errors: {grand_total_errors}")

    new_files = check_for_new_data()
    make_predictions(new_files)


prediction_dag()
