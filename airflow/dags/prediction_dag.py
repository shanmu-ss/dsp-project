from airflow.sdk import dag, task
from datetime import datetime
import os
import requests
import pandas as pd
from io import StringIO


GOOD_DATA_FOLDER = "/opt/airflow/data/good_data"
LAST_PROCESSED_FILE = os.path.join(GOOD_DATA_FOLDER, ".last_processed")
API_URL = "http://api:8000"


@dag(
    schedule="*/2 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
)
def prediction_dag():

    @task.short_circuit
    def check_for_new_data():
        """
        Check good_data/ for files that arrived after the last
        processed timestamp. Returns the list of new file paths
        or False to skip the entire DAG run.
        """
        # Read the last processed timestamp (0 if first run)
        last_ts = 0.0
        if os.path.exists(LAST_PROCESSED_FILE):
            with open(LAST_PROCESSED_FILE, "r") as f:
                content = f.read().strip()
                if content:
                    last_ts = float(content)

        # Find CSV files modified after the last processed timestamp
        new_files = []
        if os.path.isdir(GOOD_DATA_FOLDER):
            for fname in os.listdir(GOOD_DATA_FOLDER):
                if not fname.endswith(".csv"):
                    continue
                fpath = os.path.join(GOOD_DATA_FOLDER, fname)
                if os.path.getmtime(fpath) > last_ts:
                    new_files.append(fpath)

        if not new_files:
            print("No new files in good_data/ — skipping DAG run.")
            return False

        print(f"Found {len(new_files)} new file(s): {new_files}")
        return new_files

    @task
    def make_predictions(file_paths):
        """
        Read each new CSV from good_data/, call the FastAPI
        /predict endpoint for every row, then update the
        last-processed timestamp.
        """
        total_predictions = 0
        total_errors = 0

        for fpath in file_paths:
            print(f"Processing: {fpath}")
            try:
                df = pd.read_csv(fpath)
            except Exception as e:
                print(f"  Failed to read {fpath}: {e}")
                total_errors += 1
                continue

            # The API expects: scorer, team, opponent (optional), source
            for idx, row in df.iterrows():
                scorer = str(row.get("scorer", "")).strip()
                team = str(row.get("team", "")).strip()

                if not scorer or not team or scorer == "nan" or team == "nan":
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
                        total_predictions += 1
                    else:
                        total_errors += 1
                        if idx < 3:  # only log first few errors
                            print(f"  Row {idx} failed ({resp.status_code}): {resp.text[:200]}")
                except requests.RequestException as e:
                    total_errors += 1
                    if idx < 3:
                        print(f"  Row {idx} request error: {e}")

        # Update the last-processed timestamp
        with open(LAST_PROCESSED_FILE, "w") as f:
            f.write(str(datetime.utcnow().timestamp()))

        print(
            f"Done. Predictions: {total_predictions}, "
            f"Errors: {total_errors}"
        )

    new_files = check_for_new_data()
    make_predictions(new_files)


prediction_dag()
