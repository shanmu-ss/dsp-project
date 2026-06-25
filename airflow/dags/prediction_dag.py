from airflow.sdk import dag, task
from airflow.models import Variable
from datetime import datetime, timedelta
import json
import os
import io
import requests
import pandas as pd


GOOD_DATA_FOLDER = "/opt/airflow/data/good_data"
API_URL = os.getenv("API_URL", "http://api:8000")
VARIABLE_KEY = "prediction_processed_files"
SCHEDULE_VARIABLE = "prediction_schedule"
DEFAULT_SCHEDULE = "*/2 * * * *"


def _prediction_schedule() -> str:
    """Cron schedule for this DAG (override via Airflow Variable prediction_schedule)."""
    try:
        return Variable.get(SCHEDULE_VARIABLE, default_var=DEFAULT_SCHEDULE)
    except Exception:
        return DEFAULT_SCHEDULE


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
    Read a good_data CSV and produce a DataFrame with columns for /batch_predict:
    scorer, team, opponent.
    """
    df = pd.read_csv(fpath)

    if "team" not in df.columns:
        if "home_team" in df.columns:
            df["team"] = df["home_team"]
        else:
            raise ValueError(f"Cannot determine 'team' — columns are: {list(df.columns)}")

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
        & (batch_df["scorer"].str.match(r"^[A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ\s\.\-\'\,]+$"))
    ]

    return batch_df, len(df)


def check_for_new_data_impl():
    """
    Scan good_data/ for CSV files not yet processed.
    Returns file paths, or False to skip the entire DAG run.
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


def make_predictions_impl(file_paths):
    """
    Merge all new good_data CSVs and call POST /batch_predict once per DAG run.
    Files stay in good_data/ (archiving is handled by the training DAG after promotion).
    """
    processed = _load_processed_files()
    frames = []
    files_with_rows = []
    empty_files = []

    for fpath in file_paths:
        fname = os.path.basename(fpath)
        print(f"\n{'='*50}")
        print(f"Preparing: {fname}")

        # The training DAG's archive_data moves consumed files out of good_data/
        # (and data-cleanup can wipe them). If a file we listed has since been
        # archived/removed, that's a benign race — not a data error. Skip it with
        # a warning and mark it processed so it isn't retried forever, instead of
        # failing the whole prediction run.
        if not os.path.exists(fpath):
            print(f"  ⚠ {fname} no longer in good_data/ (likely archived by training) — skipping.")
            processed.add(fname)
            continue

        try:
            batch_df, original_rows = _prepare_csv_for_batch(fpath)
        except FileNotFoundError:
            print(f"  ⚠ {fname} vanished while reading (archived/cleaned) — skipping.")
            processed.add(fname)
            continue
        valid_rows = len(batch_df)
        skipped_rows = original_rows - valid_rows
        print(
            f"  Original rows: {original_rows} | Valid: {valid_rows} | "
            f"Skipped (invalid): {skipped_rows}"
        )

        if batch_df.empty:
            print("  ⚠ No valid rows — will mark processed without API call")
            empty_files.append(fname)
            continue

        frames.append(batch_df)
        files_with_rows.append(fname)

    for fname in empty_files:
        processed.add(fname)

    if not frames:
        _save_processed_files(processed)
        print("\nNo rows to predict after preprocessing — DAG run complete.")
        return

    combined = pd.concat(frames, ignore_index=True)
    upload_name = f"batch_{len(files_with_rows)}_files.csv"
    csv_buffer = combined.to_csv(index=False)

    print(f"\n{'='*50}")
    print(
        f"Calling /batch_predict once for {len(files_with_rows)} file(s), "
        f"{len(combined)} row(s): {files_with_rows}"
    )

    try:
        resp = requests.post(
            f"{API_URL}/batch_predict",
            params={"source": "scheduled"},
            files={
                "file": (
                    upload_name,
                    io.BytesIO(csv_buffer.encode("utf-8")),
                    "text/csv",
                )
            },
            timeout=300,
        )
    except requests.RequestException as e:
        raise RuntimeError(f"batch_predict request failed: {e}") from e

    if resp.status_code != 200:
        raise RuntimeError(
            f"batch_predict returned {resp.status_code}: {resp.text[:500]}"
        )

    result = resp.json()
    print(
        f"  ✓ API success: {result.get('total', 0)} rows | "
        f"{result.get('successful', 0)} predicted | "
        f"{result.get('failed', 0)} failed"
    )
    for err in result.get("errors", [])[:5]:
        print(f"    ✗ Row {err['row']}: {err['detail']}")

    for fname in files_with_rows:
        processed.add(fname)
    _save_processed_files(processed)

    print(f"\nSUMMARY: marked {len(files_with_rows)} file(s) as processed")
    print(f"  Empty files (no API call): {len(empty_files)}")


@dag(
    schedule=_prediction_schedule(),
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["prediction", "scheduled"],
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=1),
    },
)
def prediction_dag():

    @task.short_circuit
    def check_for_new_data():
        return check_for_new_data_impl()

    @task
    def make_predictions(file_paths):
        make_predictions_impl(file_paths)

    new_files = check_for_new_data()
    make_predictions(new_files)


prediction_dag()
