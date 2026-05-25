"""
training_dag.py  -  Goal Scorer Model Training Pipeline
========================================================
Retrains the RandomForest minute-bucket classifier whenever enough
new data has accumulated in good_data/ since the last training run.

Full pipeline (all tasks wired; stubs filled in per sprint story):

    load_data
        |
        +---> train_model
                  |
                  +---> save_training_stats   (parallel)
                  |
                  +---> evaluate_candidate
                              |
                          promote_to_champion
                              |
                      +-------+-------+
               notify_api_reload   archive_data   (parallel)

Task ownership (Defense 2 sprint plan)
---------------------------------------
  Story 1.3  (this file): DAG scaffold + load_data        <- Yomi
  Story 1.4             : train_model                     <- Yomi
  Story 2.3             : evaluate_candidate              <- Yomi
  Story 2.4             : promote_to_champion +
                          notify_api_reload +
                          archive_data                    <- Yomi
  Story 2.5             : save_training_stats body        <- Sangeetha
                          (to be integrated into this DAG)
"""

from airflow.sdk import dag, task
from airflow.models import Variable
from datetime import datetime
import json
import os
import pandas as pd


# ── Constants ──────────────────────────────────────────────────────────────────

GOOD_DATA_DIR       = "/opt/airflow/data/good_data"
ARCHIVE_DATA_DIR    = "/opt/airflow/data/archived_data"
API_URL             = os.getenv("API_URL", "http://api:8000")
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
MODEL_NAME          = "goal-scorer-rf"

# Minimum number of new rows required before training is triggered.
# Each file produced by split_data.py contains exactly 10 rows,
# so 50 rows = 5 new files since the last training run.
MIN_NEW_ROWS = 50

# Airflow Variable key that persists which good_data files have already
# been consumed by a training run (avoids training on the same data twice).
TRAINING_USED_FILES_KEY = "training_used_files"


# ── DAG ────────────────────────────────────────────────────────────────────────

@dag(
    dag_id="training_dag",
    # Run every 10 minutes so the demo can show retraining within a session.
    # With ingestion every 1 minute, MIN_NEW_ROWS (50) accumulates in ~5 min.
    schedule="*/10 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["training", "mlflow", "scheduled"],
    doc_md=__doc__,
)
def training_dag():

    # ── Task 1: load_data ──────────────────────────────────────────────────────

    @task.short_circuit
    def load_data():
        """
        Scan good_data/ for CSV files not yet used in a training run.

        Returns False (short-circuits the DAG) when fewer than MIN_NEW_ROWS
        new rows are available, marking the run as skipped.
        Otherwise returns a dict with the concatenated dataset and the list
        of file names consumed, passed downstream via XCom.
        """
        # Load the set of files already used in previous training runs
        try:
            used_files = set(
                json.loads(Variable.get(TRAINING_USED_FILES_KEY, default_var="[]"))
            )
        except (json.JSONDecodeError, ValueError):
            used_files = set()

        # Scan good_data/ for CSVs not yet consumed by training
        if not os.path.isdir(GOOD_DATA_DIR):
            print(f"good_data directory not found: {GOOD_DATA_DIR} — skipping.")
            return False

        all_csvs = sorted(
            f for f in os.listdir(GOOD_DATA_DIR) if f.endswith(".csv")
        )
        new_files = [f for f in all_csvs if f not in used_files]

        # Each file has exactly 10 rows (enforced by split_data.py)
        estimated_rows = len(new_files) * 10

        print(f"Total CSVs in good_data/  : {len(all_csvs)}")
        print(f"Already used in training  : {len(used_files)}")
        print(f"New files available       : {len(new_files)}")
        print(f"Estimated new rows        : {estimated_rows} (need >= {MIN_NEW_ROWS})")

        if estimated_rows < MIN_NEW_ROWS:
            print(
                f"Not enough new data ({estimated_rows} rows < {MIN_NEW_ROWS}). "
                "Skipping training run."
            )
            return False

        # Read and concatenate all new files
        dfs = []
        files_loaded = []

        for fname in new_files:
            fpath = os.path.join(GOOD_DATA_DIR, fname)
            try:
                df = pd.read_csv(fpath)
                dfs.append(df)
                files_loaded.append(fname)
                print(f"  Loaded {fname}  ({len(df)} rows)")
            except Exception as exc:
                print(f"  Could not read {fname}: {exc} — skipping file")

        if not dfs:
            print("No files could be read — skipping training run.")
            return False

        combined = pd.concat(dfs, ignore_index=True)
        total_rows = len(combined)
        print(f"\nCombined dataset: {total_rows} rows from {len(files_loaded)} files")

        return {
            "data": combined.to_json(orient="records"),
            "files_used": files_loaded,
            "total_rows": total_rows,
        }

    # ── Task 2: train_model ────────────────────────────────────────────────────

    @task
    def train_model(loaded_data: dict) -> dict:
        """
        TODO (Story 1.4 - Yomi):
          - Run feature engineering on loaded_data["data"]
            (same logic as api/train_model.py: engineer_features, encode_and_build)
          - Train RandomForestClassifier
          - Log params, metrics, and model artifact to MLflow
          - Register the model as MODEL_NAME in the MLflow registry
          - Hold out a 20% test set and pass it forward via XCom so that
            evaluate_candidate uses the same split for a fair comparison
          - Return: run_id, X_test (JSON), y_test (list)
        """
        raise NotImplementedError("train_model will be implemented in Story 1.4")

    # ── Task 3: save_training_stats ────────────────────────────────────────────

    @task
    def save_training_stats(train_result: dict, loaded_data: dict) -> None:
        """
        TODO (Story 2.5 - Sangeetha):
          - Compute feature statistics from the training data:
              avg_minute  -> mean, std, min, max   (numerical drift baseline)
              team        -> top-10 value counts    (categorical drift baseline)
          - Compute class distribution from training labels
          - INSERT one row into training_stats with is_champion=False
            (the flag is flipped to True inside promote_to_champion after
            the model is confirmed as the new champion)
          - Body to be provided by Sangeetha and integrated here
        """
        raise NotImplementedError(
            "save_training_stats will be implemented in Story 2.5 (Sangeetha)"
        )

    # ── Task 4: evaluate_candidate ─────────────────────────────────────────────

    @task
    def evaluate_candidate(train_result: dict) -> dict:
        """
        TODO (Story 2.3 - Yomi):
          - Load the candidate model from MLflow using train_result["run_id"]
          - Load the current champion from models:/goal-scorer-rf@champion
            (handle the case where no champion exists yet: first training run)
          - Evaluate both models on the held-out test set from train_result
          - Measure candidate inference time on 100 rows (threshold: 500 ms)
          - Log all comparison metrics back to the same MLflow run
          - Return train_result enriched with:
              should_promote (bool), candidate_acc, champion_acc, inference_ms
        """
        raise NotImplementedError(
            "evaluate_candidate will be implemented in Story 2.3"
        )

    # ── Task 5: promote_to_champion ────────────────────────────────────────────

    @task
    def promote_to_champion(eval_result: dict) -> dict:
        """
        TODO (Story 2.4 - Yomi):
          - If eval_result["should_promote"] is False:
              POST failure alert to ML Alerts Teams channel with the reason
              raise AirflowSkipException so downstream tasks are also skipped
          - Use MlflowClient to find the model version registered in this run
          - Call client.set_registered_model_alias(MODEL_NAME, "champion", version)
          - UPDATE training_stats SET is_champion=True WHERE run_id=...
          - Return eval_result enriched with champion_version
        """
        raise NotImplementedError(
            "promote_to_champion will be implemented in Story 2.4"
        )

    # ── Task 6: notify_api_reload ──────────────────────────────────────────────

    @task
    def notify_api_reload(promo_result: dict) -> None:
        """
        TODO (Story 2.4 - Yomi):
          - POST to {API_URL}/reload-model
          - Raise an exception if the response status is not 200
            so the DAG run is marked as failed (not silently swallowed)
        """
        raise NotImplementedError(
            "notify_api_reload will be implemented in Story 2.4"
        )

    # ── Task 7: archive_data ───────────────────────────────────────────────────

    @task
    def archive_data(promo_result: dict, loaded_data: dict) -> None:
        """
        TODO (Story 2.4 - Yomi):
          - Create archived_data/ if it does not exist
          - Move every file in loaded_data["files_used"] from
            good_data/ to archived_data/
          - Append the file names to the TRAINING_USED_FILES_KEY
            Airflow Variable so future load_data calls skip them
          NOTE: promo_result is passed here only to establish the
          dependency on promote_to_champion — archive only happens
          after a successful promotion.
        """
        raise NotImplementedError(
            "archive_data will be implemented in Story 2.4"
        )

    # ── DAG wiring ─────────────────────────────────────────────────────────────
    #
    # load_data short-circuits the entire DAG when there is not enough data.
    # save_training_stats and evaluate_candidate run in parallel after train_model.
    # notify_api_reload and archive_data run in parallel after promote_to_champion.
    # archive_data receives promo_result to enforce the dependency ordering
    # (files must only be archived after a confirmed promotion).

    loaded    = load_data()
    trained   = train_model(loaded)

    save_training_stats(trained, loaded)    # parallel branch 1

    evaluated = evaluate_candidate(trained) # parallel branch 2
    promoted  = promote_to_champion(evaluated)
    notify_api_reload(promoted)             # parallel branch 1
    archive_data(promoted, loaded)          # parallel branch 2


training_dag()
