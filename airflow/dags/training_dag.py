from airflow.sdk import dag, task
from airflow.models import Variable
from datetime import datetime
import json
import os
import pandas as pd

# GitPython spams stderr (which Airflow captures and shows at ERROR level) when
# `git` isn't on PATH — and it isn't in the slim Airflow image. MLflow only uses
# git for optional source-tracking metadata, so silence it. This keeps a green
# run's logs honestly clean instead of littered with scary-looking non-errors.
os.environ.setdefault("GIT_PYTHON_REFRESH", "quiet")


GOOD_DATA_DIR              = "/opt/airflow/data/good_data"
ARCHIVE_DATA_DIR           = "/opt/airflow/data/archived_data"
API_URL                    = os.getenv("API_URL", "http://api:8000")
MLFLOW_TRACKING_URI        = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5001")
TEAMS_ML_ALERTS_WEBHOOK    = os.getenv("TEAMS_MLFLOW_WEBHOOK_URL", "")
REGISTERED_MODEL           = "GoalScorerModel"

# Minimum unconsumed rows before training fires. Needs enough rows so all four
# minute buckets (especially rare Extra Time >90) have samples for stratified split.
MIN_NEW_ROWS = 150

# airflow variable key for persisting the list of good_data files already consumed by training runs
TRAINING_USED_FILES_KEY = "training_used_files"

# Hard ceiling on rows used for a single training run. This bounds the XCom
# payload (load_data -> train_model goes through the Airflow metadata DB) AND
# training memory/artifact size, preventing the unbounded growth that was
# crashing Airflow/Docker. Override at runtime via the Airflow Variable
# `max_train_rows` (Admin → Variables, or `airflow variables set max_train_rows N`)
# — no code change or redeploy needed.
MAX_TRAIN_ROWS_KEY     = "max_train_rows"
DEFAULT_MAX_TRAIN_ROWS = 50000

FEATURE_COLS = [
    "scorer_enc", "team_enc", "total_goals", "penalty_rate", "avg_minute",
    "team_total_goals",
    # opponent signal: who the player is up against and how/when that team concedes
    "opponent_enc", "opp_total_conceded", "opp_avg_concede_minute",
]
LABEL_MAP    = {
    "0": "Early (1-30 min)",
    "1": "Mid (31-60 min)",
    "2": "Late (61-90 min)",
    "3": "Extra Time (90+ min)",
}


@dag(
    dag_id="training_dag",
    schedule="*/10 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["training", "mlflow", "scheduled"],
)
def training_dag():

    # ── load_data ──────────────────────────────────────────────────────────────
    # Story 1.3 (Yomi): scan good_data/ for files not yet used in training.
    # Short-circuits the DAG when fewer than MIN_NEW_ROWS new rows are available.
    # Otherwise concatenates all new files and passes them downstream via XCom.

    @task.short_circuit
    def load_data():
        try:
            used_files = set(
                json.loads(Variable.get(TRAINING_USED_FILES_KEY, default_var="[]"))
            )
        except (json.JSONDecodeError, ValueError):
            used_files = set()

        if not os.path.isdir(GOOD_DATA_DIR):
            print(f"good_data directory not found: {GOOD_DATA_DIR} — skipping.")
            return False

        all_csvs = sorted(f for f in os.listdir(GOOD_DATA_DIR) if f.endswith(".csv"))
        new_files = [f for f in all_csvs if f not in used_files]

        # Count actual rows by reading each file's line count (header excluded).
        # Previously this estimated `len(new_files) * 10` assuming every file came
        # from split_data.py (which emits exactly 10 rows). That breaks when files
        # arrive via the Streamlit admin upload — a single upload can be tens of
        # thousands of rows. Counting cheaply here avoids skipping when we
        # actually have plenty of data.
        def _count_rows(path):
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    return max(0, sum(1 for _ in fh) - 1)
            except Exception:
                return 0

        actual_rows = sum(
            _count_rows(os.path.join(GOOD_DATA_DIR, f)) for f in new_files
        )

        print(f"Total CSVs in good_data/  : {len(all_csvs)}")
        print(f"Already used in training  : {len(used_files)}")
        print(f"New files available       : {len(new_files)}")
        print(f"New rows available        : {actual_rows} (need >= {MIN_NEW_ROWS})")

        if actual_rows < MIN_NEW_ROWS:
            print(f"Not enough new data ({actual_rows} rows < {MIN_NEW_ROWS}). Skipping.")
            return False

        # ── Train on the FULL accumulated history, not just the new files ──────
        # The trigger above fires on NEW rows, but the model is fit on every
        # good_data + archived_data file we have. Training on only the small
        # incremental slice produced models that could never beat a champion
        # trained on more data; using the full history fixes that.
        # files_used stays = new_files so only those get archived / marked
        # consumed downstream.
        training_paths = {}
        for fname in os.listdir(GOOD_DATA_DIR):
            if fname.endswith(".csv"):
                training_paths[fname] = os.path.join(GOOD_DATA_DIR, fname)
        if os.path.isdir(ARCHIVE_DATA_DIR):
            for fname in os.listdir(ARCHIVE_DATA_DIR):
                if fname.endswith(".csv") and fname not in training_paths:
                    training_paths[fname] = os.path.join(ARCHIVE_DATA_DIR, fname)

        dfs = []
        for fname in sorted(training_paths):
            try:
                dfs.append(pd.read_csv(training_paths[fname]))
            except Exception as exc:
                print(f"  Could not read {fname}: {exc} — skipping file")

        if not dfs:
            print("No files could be read — skipping training run.")
            return False

        combined = pd.concat(dfs, ignore_index=True)
        print(
            f"\nTraining on {len(combined)} rows from {len(dfs)} files "
            f"(full good_data + archived_data history). "
            f"{len(new_files)} new file(s) will be archived after this run."
        )

        # ── Cap the training set so a few huge uploads can't blow up memory /
        # the XCom payload. Stratified down-sample by minute-bucket so the rare
        # Extra-Time class survives the cut; fall back to a plain random sample
        # if the minute column is unusable. Configurable via the `max_train_rows`
        # Airflow Variable. NOTE: files_used still lists ALL consumed files, so
        # everything still gets archived/marked — we just don't *train* on every
        # row in one run.
        try:
            max_train_rows = int(
                Variable.get(MAX_TRAIN_ROWS_KEY, default_var=str(DEFAULT_MAX_TRAIN_ROWS))
            )
        except (TypeError, ValueError):
            max_train_rows = DEFAULT_MAX_TRAIN_ROWS

        if max_train_rows > 0 and len(combined) > max_train_rows:
            original_n = len(combined)
            frac = max_train_rows / original_n
            try:
                minute_num = pd.to_numeric(combined["minute"], errors="coerce")
                bucket = pd.cut(minute_num, bins=[0, 30, 60, 90, 200], labels=[0, 1, 2, 3])
                combined = (
                    combined.groupby(bucket, group_keys=False, observed=True)
                    .apply(lambda g: g.sample(frac=frac, random_state=42))
                    .reset_index(drop=True)
                )
            except Exception as exc:
                print(f"  Stratified sample failed ({exc}) — using random sample.")
                combined = combined.sample(n=max_train_rows, random_state=42).reset_index(drop=True)
            print(
                f"Capped training rows: {original_n} -> {len(combined)} "
                f"(max_train_rows={max_train_rows})"
            )

        return {
            "data": combined.to_json(orient="records"),
            "files_used": new_files,
            "total_rows": len(combined),
        }

    # ── train_model ────────────────────────────────────────────────────────────
    # Story 1.4 (Yomi): run feature engineering, train RandomForestClassifier,
    # log params/metrics/artifacts to MLflow, register as GoalScorerModel.
    # Holds out 20% test set and returns it via XCom for evaluate_candidate.

    @task
    def train_model(loaded_data: dict) -> dict:
        import pickle
        import tempfile
        from io import StringIO

        import mlflow
        import mlflow.sklearn
        import numpy as np
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.metrics import accuracy_score, f1_score
        from sklearn.model_selection import train_test_split
        from sklearn.preprocessing import LabelEncoder

        df = pd.read_json(StringIO(loaded_data["data"]), orient="records")

        # normalise team column — ingestion files may use home_team instead of team
        if "team" not in df.columns and "home_team" in df.columns:
            df["team"] = df["home_team"]

        df = df.dropna(subset=["scorer", "team", "minute"])
        df["minute"] = pd.to_numeric(df["minute"], errors="coerce")
        df["own_goal"] = df["own_goal"].map(
            {True: 1, False: 0, "True": 1, "False": 0}
        ).fillna(0).astype(int)
        df["penalty"] = df["penalty"].map(
            {True: 1, False: 0, "True": 1, "False": 0}
        ).fillna(0).astype(int)
        df = df.dropna(subset=["minute"])

        # derive the opponent (the team that conceded) from the home/away columns:
        # if the scoring team is the home team, the opponent is the away team, else
        # it is the home team. Falls back to "UNKNOWN" if those columns are absent.
        if "home_team" in df.columns and "away_team" in df.columns:
            df["opponent"] = np.where(
                df["team"].astype(str) == df["home_team"].astype(str),
                df["away_team"],
                df["home_team"],
            )
        else:
            df["opponent"] = "UNKNOWN"
        df["opponent"] = df["opponent"].fillna("UNKNOWN").astype(str)

        # feature engineering
        player_agg = (
            df.groupby("scorer")
            .agg(total_goals=("scorer", "count"), penalty_goals=("penalty", "sum"), avg_minute=("minute", "mean"))
            .reset_index()
        )
        player_agg["penalty_rate"] = player_agg["penalty_goals"] / player_agg["total_goals"]

        team_agg = (
            df.groupby("team")
            .agg(team_total_goals=("scorer", "count"))
            .reset_index()
        )

        # opponent aggregates: how many goals this team concedes (volume) and the
        # average minute at which it concedes (the timing signal we care about).
        opponent_agg = (
            df.groupby("opponent")
            .agg(
                opp_total_conceded=("scorer", "count"),
                opp_avg_concede_minute=("minute", "mean"),
            )
            .reset_index()
        )

        df = df.merge(player_agg[["scorer", "total_goals", "penalty_rate", "avg_minute"]], on="scorer", how="left")
        df = df.merge(team_agg, on="team", how="left")
        df = df.merge(opponent_agg, on="opponent", how="left")

        df["minute_bucket"] = pd.cut(df["minute"], bins=[0, 30, 60, 90, 200], labels=[0, 1, 2, 3])
        df = df.dropna(subset=["minute_bucket", "avg_minute"])
        df["minute_bucket"] = df["minute_bucket"].astype(int)

        le_scorer   = LabelEncoder()
        le_team     = LabelEncoder()
        le_opponent = LabelEncoder()
        df["scorer_enc"]   = le_scorer.fit_transform(df["scorer"])
        df["team_enc"]     = le_team.fit_transform(df["team"])
        df["opponent_enc"] = le_opponent.fit_transform(df["opponent"])

        X = df[FEATURE_COLS]
        y = df["minute_bucket"].values

        class_counts = pd.Series(y).value_counts().sort_index()
        print(f"Label distribution: {class_counts.to_dict()}")
        # stratify requires ≥2 samples per class; Extra Time (>90 min) is often rare
        stratify = y if class_counts.min() >= 2 else None
        if stratify is None:
            print(
                "WARNING: rare class has <2 samples — train/test split without stratify"
            )

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=stratify
        )

        player_lookup = {
            row["scorer"]: {
                "total_goals":  int(row["total_goals"]),
                "penalty_rate": round(float(row["penalty_rate"]), 6),
                "avg_minute":   round(float(row["avg_minute"]), 2),
            }
            for _, row in player_agg.iterrows()
        }
        team_lookup = {
            row["team"]: {"team_total_goals": int(row["team_total_goals"])}
            for _, row in team_agg.iterrows()
        }
        opponent_lookup = {
            row["opponent"]: {
                "opp_total_conceded":     int(row["opp_total_conceded"]),
                "opp_avg_concede_minute": round(float(row["opp_avg_concede_minute"]), 2),
            }
            for _, row in opponent_agg.iterrows()
        }

        params = {"n_estimators": 200, "max_depth": 20, "min_samples_split": 5, "random_state": 42}

        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        mlflow.set_experiment("goal-scorer-training")

        with mlflow.start_run() as run:
            model = RandomForestClassifier(**params, n_jobs=-1)
            model.fit(X_train, y_train)

            y_pred_train = model.predict(X_train)
            y_pred_test  = model.predict(X_test)
            train_acc    = accuracy_score(y_train, y_pred_train)
            test_acc     = accuracy_score(y_test,  y_pred_test)
            f1           = f1_score(y_test, y_pred_test, average="macro")

            mlflow.log_params(params)
            mlflow.log_metric("train_accuracy", train_acc)
            mlflow.log_metric("test_accuracy",  test_acc)
            mlflow.log_metric("f1_macro",        f1)
            mlflow.log_metric("train_rows",      len(X_train))

            # log model and register in MLflow registry
            mlflow.sklearn.log_model(
                model, name="model",
                registered_model_name=REGISTERED_MODEL,
            )

            # log artifacts that load_from_mlflow downloads at reload time
            with tempfile.TemporaryDirectory() as tmp:
                with open(os.path.join(tmp, "le_scorer.pkl"), "wb") as f:
                    pickle.dump(le_scorer, f)
                with open(os.path.join(tmp, "le_team.pkl"), "wb") as f:
                    pickle.dump(le_team, f)
                with open(os.path.join(tmp, "le_opponent.pkl"), "wb") as f:
                    pickle.dump(le_opponent, f)
                with open(os.path.join(tmp, "player_lookup.json"), "w") as f:
                    json.dump(player_lookup, f, ensure_ascii=False)
                with open(os.path.join(tmp, "team_lookup.json"), "w") as f:
                    json.dump(team_lookup, f, ensure_ascii=False)
                with open(os.path.join(tmp, "opponent_lookup.json"), "w") as f:
                    json.dump(opponent_lookup, f, ensure_ascii=False)
                with open(os.path.join(tmp, "meta.json"), "w") as f:
                    json.dump({"feature_cols": FEATURE_COLS, "label_map": LABEL_MAP}, f)
                mlflow.log_artifacts(tmp)

            run_id = run.info.run_id

        y_train_s = pd.Series(y_train)
        total     = len(y_train_s)

        print(f"Training complete — run_id: {run_id}")
        print(f"  train_acc={train_acc:.4f}  test_acc={test_acc:.4f}  f1={f1:.4f}")

        return {
            "run_id":           run_id,
            "X_test":           X_test.to_json(orient="records"),
            "y_test":           y_test.tolist(),
            # passed to save_training_stats (Sangeetha / Story 2.5)
            "train_rows":       len(X_train),
            "test_accuracy":    test_acc,
            "f1_macro":         f1,
            "avg_minute_mean":  float(df["avg_minute"].mean()),
            "avg_minute_std":   float(df["avg_minute"].std()),
            "total_goals_mean": float(df["total_goals"].mean()),
            "total_goals_std":  float(df["total_goals"].std()),
            "penalty_rate_mean":float(df["penalty_rate"].mean()),
            "label_early_pct":  float((y_train_s == 0).sum() / total),
            "label_mid_pct":    float((y_train_s == 1).sum() / total),
            "label_late_pct":   float((y_train_s == 2).sum() / total),
            "label_extra_pct":  float((y_train_s == 3).sum() / total),
        }

    # ── save_training_stats ────────────────────────────────────────────────────
    @task
    def save_training_stats(train_result: dict, loaded_data: dict) -> None:
        import mlflow
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        run_id = train_result["run_id"]

        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        try:
            client = mlflow.tracking.MlflowClient()
            versions = client.search_model_versions(f"name='{REGISTERED_MODEL}'")
            model_version = next(
                (v.version for v in versions if v.run_id == run_id), "unknown"
            )
        except Exception:
            model_version = "unknown"

        hook = PostgresHook(postgres_conn_id="postgres_default")
        hook.run(
            """
            INSERT INTO training_stats (
                model_version, run_id, trained_at,
                train_rows,
                avg_minute_mean, avg_minute_std,
                total_goals_mean, total_goals_std,
                penalty_rate_mean,
                label_early_pct, label_mid_pct, label_late_pct, label_extra_pct,
                accuracy, f1_macro,
                promoted
            ) VALUES (
                %s, %s, NOW(),
                %s,
                %s, %s,
                %s, %s,
                %s,
                %s, %s, %s, %s,
                %s, %s,
                FALSE
            )
            """,
            parameters=(
                model_version,
                run_id,
                train_result["train_rows"],
                train_result["avg_minute_mean"],
                train_result["avg_minute_std"],
                train_result["total_goals_mean"],
                train_result["total_goals_std"],
                train_result["penalty_rate_mean"],
                train_result["label_early_pct"],
                train_result["label_mid_pct"],
                train_result["label_late_pct"],
                train_result["label_extra_pct"],
                train_result["test_accuracy"],
                train_result["f1_macro"],
            ),
        )

    # ── evaluate_candidate ─────────────────────────────────────────────────────
    # Story 2.3 (Yomi): load the just-trained candidate from its run_id and the
    # current @champion (if one exists). Compare both on the held-out test set
    # returned by train_model. Measure inference time on up to 100 rows.
    # Promotion gate: candidate_acc >= champion_acc AND inference_ms < 500.
    # First run (no champion) always promotes.
    @task
    def evaluate_candidate(train_result: dict) -> dict:
        import time
        from io import StringIO

        import mlflow
        import mlflow.sklearn
        import numpy as np
        from sklearn.metrics import accuracy_score

        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)

        run_id = train_result["run_id"]
        X_test = pd.read_json(StringIO(train_result["X_test"]), orient="records")
        y_test = np.array(train_result["y_test"])

        # Load candidate from this run
        candidate = mlflow.sklearn.load_model(f"runs:/{run_id}/model")
        candidate_acc = accuracy_score(y_test, candidate.predict(X_test))

        # Inference time: predict up to 100 rows, record wall-clock ms
        sample = X_test.iloc[: min(100, len(X_test))]
        t0 = time.time()
        candidate.predict(sample)
        inference_ms = (time.time() - t0) * 1000

        print(f"Candidate — acc={candidate_acc:.4f}  inference={inference_ms:.1f}ms")

        # Try to load the current champion (may not exist on first run)
        champion_acc = None
        try:
            champion = mlflow.sklearn.load_model(f"models:/{REGISTERED_MODEL}@champion")
            champion_acc = accuracy_score(y_test, champion.predict(X_test))
            print(f"Champion  — acc={champion_acc:.4f}")
        except Exception as exc:
            print(f"No champion found — first run will always promote. ({exc})")

        # Promotion decision
        if champion_acc is None:
            should_promote = True
            reason = "No existing champion — first run always promotes"
        elif inference_ms >= 500:
            should_promote = False
            reason = f"Inference too slow: {inference_ms:.1f}ms >= 500ms threshold"
        elif candidate_acc >= champion_acc:
            should_promote = True
            reason = f"candidate_acc={candidate_acc:.4f} >= champion_acc={champion_acc:.4f}"
        else:
            should_promote = False
            reason = f"candidate_acc={candidate_acc:.4f} < champion_acc={champion_acc:.4f}"

        print(f"should_promote={should_promote} | {reason}")

        return {
            **train_result,
            "should_promote": should_promote,
            "candidate_acc":  candidate_acc,
            "champion_acc":   champion_acc,
            "inference_ms":   inference_ms,
            "reason":         reason,
        }

    # ── promote_to_champion ────────────────────────────────────────────────────
    # Story 2.4 (Yomi): if should_promote is False, fire a Teams ML Alerts
    # notification and raise AirflowSkipException so downstream tasks are skipped.
    # Otherwise set @champion alias on the new version and log comparison tags.
    @task
    def promote_to_champion(eval_result: dict, stats_done=None) -> dict:
        # stats_done is accepted only to order this task after save_training_stats,
        # so the training_stats row for this run exists before we flag it as the
        # drift baseline below.
        import mlflow
        import requests
        from airflow.exceptions import AirflowSkipException
        from airflow.providers.postgres.hooks.postgres import PostgresHook
        from mlflow.tracking import MlflowClient

        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)

        if not eval_result["should_promote"]:
            champ = eval_result["champion_acc"]
            # Pre-format because f-string format specs (after ':') don't accept
            # conditional expressions — `{x:.4f if x is not None else 'N/A'}`
            # is a ValueError at runtime when this branch runs.
            champ_str = f"{champ:.4f}" if champ is not None else "N/A"
            msg = (
                f"❌ Model not promoted: "
                f"candidate_acc={eval_result['candidate_acc']:.4f} "
                f"vs champion_acc={champ_str}, "
                f"inference={eval_result['inference_ms']:.1f}ms\n"
                f"Reason: {eval_result['reason']}"
            )
            if TEAMS_ML_ALERTS_WEBHOOK:
                # Power Automate Workflows expect a valid Adaptive Card as the
                # request body; the legacy {"text": ...} shape is rejected with
                # InvalidBotAdaptiveCard (400, "Property 'type' must be 'AdaptiveCard'").
                card = {
                    "type": "AdaptiveCard",
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "version": "1.5",
                    "body": [
                        {
                            "type": "TextBlock",
                            "text": "❌ Model not promoted",
                            "weight": "Bolder",
                            "size": "Medium",
                            "color": "Attention",
                            "wrap": True,
                        },
                        {
                            "type": "TextBlock",
                            "text": (
                                f"candidate_acc = {eval_result['candidate_acc']:.4f}   "
                                f"vs   champion_acc = {champ_str}\n"
                                f"inference = {eval_result['inference_ms']:.1f} ms"
                            ),
                            "wrap": True,
                            "spacing": "Small",
                        },
                        {
                            "type": "TextBlock",
                            "text": f"Reason: {eval_result['reason']}",
                            "wrap": True,
                            "isSubtle": True,
                            "spacing": "Small",
                        },
                    ],
                }
                try:
                    requests.post(TEAMS_ML_ALERTS_WEBHOOK, json=card, timeout=10)
                    print("Teams ML Alerts notified.")
                except Exception as exc:
                    print(f"Teams alert failed (non-fatal): {exc}")
            print(msg)
            raise AirflowSkipException(eval_result["reason"])

        # Find the model version that belongs to this run
        client = MlflowClient()
        run_id = eval_result["run_id"]
        versions = client.search_model_versions(f"name='{REGISTERED_MODEL}'")
        version = next((v.version for v in versions if v.run_id == run_id), None)
        if version is None:
            raise ValueError(f"No model version found in registry for run_id={run_id}")

        # Promote
        client.set_registered_model_alias(REGISTERED_MODEL, "champion", version)
        print(f"Promoted {REGISTERED_MODEL} v{version} to @champion")

        # Tag the run with comparison metrics for traceability
        client.set_tag(run_id, "promoted_to_champion", "true")
        client.set_tag(run_id, "candidate_acc", str(round(eval_result["candidate_acc"], 6)))
        client.set_tag(run_id, "inference_ms",   str(round(eval_result["inference_ms"], 2)))
        if eval_result["champion_acc"] is not None:
            client.set_tag(run_id, "prev_champion_acc", str(round(eval_result["champion_acc"], 6)))

        # Flag this run's training_stats row as THE drift baseline. Only a promoted
        # model's stats may be the baseline (rubric); the Grafana drift panels and
        # the two ML alerts both read `... FROM training_stats WHERE promoted = true`.
        hook = PostgresHook(postgres_conn_id="postgres_default")
        hook.run(
            "UPDATE training_stats SET promoted = TRUE WHERE run_id = %s",
            parameters=(run_id,),
        )
        print(f"Flagged training_stats row for run {run_id} as drift baseline (promoted=TRUE)")

        return {**eval_result, "champion_version": version}

    # ── notify_api_reload ──────────────────────────────────────────────────────
    # Story 2.4 (Yomi): tell the FastAPI service to hot-swap the model in memory.
    # Raises an exception on any non-200 response so Airflow marks the task failed.
    @task
    def notify_api_reload(promo_result: dict) -> None:
        import requests

        url = f"{API_URL}/reload-model"
        response = requests.post(url, timeout=30)
        if response.status_code != 200:
            raise Exception(
                f"API reload failed ({response.status_code}): {response.text}"
            )
        print(f"API model reloaded successfully: {response.json()}")

    # ── archive_data ───────────────────────────────────────────────────────────
    # Story 2.4 (Yomi): move files that were used in this training run from
    # good_data/ to archived_data/ and persist their names in the Airflow Variable
    # so future load_data calls never re-train on the same rows.
    # promo_result is accepted only to enforce task ordering (runs after promotion).
    @task
    def archive_data(promo_result: dict, loaded_data: dict) -> None:
        import shutil
        from airflow.models import Variable as AirflowVariable

        os.makedirs(ARCHIVE_DATA_DIR, exist_ok=True)

        try:
            prediction_processed = set(
                json.loads(
                    AirflowVariable.get("prediction_processed_files", default_var="[]")
                )
            )
        except (json.JSONDecodeError, ValueError):
            prediction_processed = set()

        files_used = loaded_data["files_used"]
        for fname in files_used:
            if fname not in prediction_processed:
                print(
                    f"  Defer archive of {fname} — prediction_dag has not "
                    f"processed it yet (file stays in good_data/)"
                )
                continue
            src = os.path.join(GOOD_DATA_DIR, fname)
            dst = os.path.join(ARCHIVE_DATA_DIR, fname)
            if os.path.exists(src):
                shutil.move(src, dst)
                print(f"  Archived: {fname}")
            else:
                print(f"  {fname} already gone from good_data/ — skipping move")

        # Mark every training file as consumed even if archive was deferred.
        try:
            used = set(json.loads(Variable.get(TRAINING_USED_FILES_KEY, default_var="[]")))
        except (json.JSONDecodeError, ValueError):
            used = set()
        used.update(files_used)
        Variable.set(TRAINING_USED_FILES_KEY, json.dumps(sorted(used)))
        print(f"training_used_files updated — now tracking {len(used)} files total")

    # ── DAG wiring ─────────────────────────────────────────────────────────────
    loaded    = load_data()
    trained   = train_model(loaded)

    stats     = save_training_stats(trained, loaded)   # writes the baseline row (promoted=FALSE)

    evaluated = evaluate_candidate(trained)             # parallel branch
    # promote depends on `stats` so the row exists when it flips promoted=TRUE
    promoted  = promote_to_champion(evaluated, stats)
    reloaded  = notify_api_reload(promoted)
    archive_data(reloaded, loaded)


training_dag()
