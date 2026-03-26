from airflow.sdk import dag, task
from datetime import datetime
import json
import os
import requests
import pandas as pd


GOOD_DATA_FOLDER = "/opt/airflow/data/good_data"
PROCESSED_LOG_FILE = os.path.join(GOOD_DATA_FOLDER, ".processed_files.json")
API_URL = "http://api:8000"


def _load_processed_files():
    """Load the set of already-processed file names from disk."""
    if os.path.exists(PROCESSED_LOG_FILE):
        try:
            with open(PROCESSED_LOG_FILE, "r") as f:
                return set(json.load(f))
        except (json.JSONDecodeError, ValueError):
            return set()
    return set()


def _save_processed_files(processed: set):
    """Persist the set of processed file names to disk."""
    with open(PROCESSED_LOG_FILE, "w") as f:
        json.dump(sorted(processed), f, indent=2)


@dag(
    schedule="*/2 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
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
            print("All files already processed — skipping DAG run.")
            return False

        for fpath in new_files:
            print(f"  → NEW: {os.path.basename(fpath)}")

        return new_files

    @task
    def make_predictions(file_paths):
        """
        For each new CSV, call POST /predict for every valid row,
        then immediately mark the file as processed.
        """
        processed = _load_processed_files()

        grand_total_predictions = 0
        grand_total_errors = 0
        grand_total_skipped = 0
        files_completed = 0

        for fpath in file_paths:
            fname = os.path.basename(fpath)
            print(f"\n{'='*50}")
            print(f"Processing: {fname}")

            try:
                df = pd.read_csv(fpath)
            except Exception as e:
                print(f"  ✗ Failed to read file: {e}")
                grand_total_errors += 1
                continue

            file_predictions = 0
            file_errors = 0
            file_skipped = 0
            total_rows = len(df)

            for idx, row in df.iterrows():
                scorer = str(row.get("scorer", "")).strip()
                team = str(row.get("team", "")).strip()

                if (
                    not scorer
                    or not team
                    or scorer == "nan"
                    or team == "nan"
                    or team == "INVALID_TEAM"
                    or scorer == "INVALID_TEAM"
                ):
                    file_skipped += 1
                    continue

                payload = {
                    "scorer": scorer,
                    "team": team,
                    "source": "scheduled",
                }

                try:
                    resp = requests.post(
                        f"{API_URL}/predict",
                        json=payload,
                        timeout=10,
                    )
                    if resp.status_code == 200:
                        file_predictions += 1
                    else:
                        file_errors += 1
                        if file_errors <= 3:
                            print(
                                f"  ✗ Row {idx} failed ({resp.status_code}): {resp.text[:200]}"
                            )
                except requests.RequestException as e:
                    file_errors += 1
                    if file_errors <= 3:
                        print(f"  ✗ Row {idx} request error: {e}")

            # Mark this file as processed immediately
            processed.add(fname)
            _save_processed_files(processed)
            files_completed += 1

            grand_total_predictions += file_predictions
            grand_total_errors += file_errors
            grand_total_skipped += file_skipped

            print(
                f"  ✓ {fname}: {total_rows} rows | "
                f"{file_predictions} predicted | "
                f"{file_skipped} skipped | "
                f"{file_errors} errors"
            )

        print(f"\n{'='*50}")
        print(f"SUMMARY: {files_completed}/{len(file_paths)} files completed")
        print(f"  Total predictions: {grand_total_predictions}")
        print(f"  Total skipped rows: {grand_total_skipped}")
        print(f"  Total errors: {grand_total_errors}")

    new_files = check_for_new_data()
    make_predictions(new_files)


prediction_dag()
