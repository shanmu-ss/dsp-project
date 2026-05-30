"""
train.py — MLflow-tracked training + model registration
========================================================

Wraps the existing data_split pipeline with MLflow experiment tracking,
model registration, and @champion alias promotion.

Logged to MLflow
────────────────
  Params  : n_estimators, random_state, train_rows, test_rows, total_rows
  Metrics : accuracy, precision_macro, recall_macro, f1_macro,
            inference_time_ms, + per-class precision/recall/f1
  Artifacts: confusion_matrix.csv, le_scorer.pkl, le_team.pkl,
             player_lookup.json, team_lookup.json, meta.json

Model registry
──────────────
  Registered as : GoalScorerModel
  Alias set     : @champion  (on successful run)

CLI usage (from api/ directory)
────────────────────────────────
  python -m app.ml.train
  python -m app.ml.train --data data/goalscorers.csv
  python -m app.ml.train --tracking-uri http://localhost:5001
  python -m app.ml.train --no-promote   # log run but skip @champion
"""

import argparse
import json
import os
import pickle
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder

import mlflow
import mlflow.sklearn
from mlflow import MlflowClient

# Re-use existing feature engineering — no duplication
from app.data_split import engineer_features, find_csv

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # api/
DATA_DIR = BASE_DIR / "data"
ML_DIR   = BASE_DIR / "app" / "ml"

MODEL_NAME   = "GoalScorerModel"
EXPERIMENT   = "GoalScorerTraining"
FEATURE_COLS = [
    "scorer_enc", "team_enc",
    "total_goals", "penalty_rate",
    "avg_minute",  "team_total_goals",
]
LABEL_MAP = {
    0: "Early (0-30 min)",
    1: "Mid (31-60 min)",
    2: "Late (61-90 min)",
    3: "Extra Time (90+ min)",
}
CLASS_NAMES = ["Early(0-30)", "Mid(31-60)", "Late(61-90)", "Extra(90+)"]


def train_and_register(
    csv_path: str = None,
    tracking_uri: str = None,
    n_estimators: int = 100,
    random_state: int = 42,
    promote: bool = True,
) -> str:
    """
    Run one training cycle with MLflow tracking.

    Returns the MLflow run_id.
    """
    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5001")
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(EXPERIMENT)

    # ── 1. Load and engineer features ────────────────────────────────────────
    csv = Path(csv_path) if csv_path else find_csv(DATA_DIR)
    print(f"[train] CSV : {csv}")
    raw_df = pd.read_csv(csv)
    df, player_agg, team_agg = engineer_features(raw_df)

    # ── 2. Encode + split ─────────────────────────────────────────────────────
    le_scorer = LabelEncoder()
    le_team   = LabelEncoder()

    df = df.copy()
    df["scorer_enc"] = le_scorer.fit_transform(df["scorer"])
    df["team_enc"]   = le_team.fit_transform(df["team"])

    X = df[FEATURE_COLS]
    y = df["minute_bucket"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=random_state, stratify=y
    )
    print(f"[train] rows  total={len(df):,}  train={len(X_train):,}  test={len(X_test):,}")

    # ── 3. Train ──────────────────────────────────────────────────────────────
    clf = RandomForestClassifier(
        n_estimators=n_estimators,
        random_state=random_state,
        n_jobs=-1,
    )
    clf.fit(X_train, y_train)

    # ── 4. Evaluate ───────────────────────────────────────────────────────────
    y_pred = clf.predict(X_test)

    acc        = accuracy_score(y_test, y_pred)
    prec_macro = precision_score(y_test, y_pred, average="macro", zero_division=0)
    rec_macro  = recall_score(y_test, y_pred, average="macro", zero_division=0)
    f1_macro   = f1_score(y_test, y_pred, average="macro", zero_division=0)

    prec_per  = precision_score(y_test, y_pred, average=None, zero_division=0)
    rec_per   = recall_score(y_test, y_pred, average=None, zero_division=0)
    f1_per    = f1_score(y_test, y_pred, average=None, zero_division=0)

    # Inference time: mean of 100 predictions (ms)
    sample = X_test.iloc[:1]
    t0 = time.perf_counter()
    for _ in range(100):
        clf.predict(sample)
    inference_ms = round((time.perf_counter() - t0) / 100 * 1000, 3)

    cm = confusion_matrix(y_test, y_pred)
    print(classification_report(y_test, y_pred, target_names=CLASS_NAMES, zero_division=0))
    print(f"[train] inference_time_ms={inference_ms}")

    # ── 5. MLflow run ─────────────────────────────────────────────────────────
    with mlflow.start_run() as run:
        run_id = run.info.run_id

        # ── Params ────────────────────────────────────────────────────────────
        mlflow.log_params({
            "n_estimators": n_estimators,
            "random_state": random_state,
            "total_rows":   len(df),
            "train_rows":   len(X_train),
            "test_rows":    len(X_test),
        })

        # ── Metrics ───────────────────────────────────────────────────────────
        mlflow.log_metrics({
            "accuracy":          round(acc, 4),
            "precision_macro":   round(prec_macro, 4),
            "recall_macro":      round(rec_macro, 4),
            "f1_macro":          round(f1_macro, 4),
            "inference_time_ms": inference_ms,
        })

        # Per-class metrics
        for i, name in enumerate(CLASS_NAMES):
            label = name.split("(")[0].strip().lower()
            mlflow.log_metrics({
                f"precision_{label}": round(float(prec_per[i]), 4),
                f"recall_{label}":    round(float(rec_per[i]), 4),
                f"f1_{label}":        round(float(f1_per[i]), 4),
            })

        # ── Artifacts ─────────────────────────────────────────────────────────
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)

            # Confusion matrix CSV
            cm_df = pd.DataFrame(cm, index=CLASS_NAMES, columns=CLASS_NAMES)
            cm_path = tmp / "confusion_matrix.csv"
            cm_df.to_csv(cm_path)
            mlflow.log_artifact(str(cm_path))

            # Encoders
            for name, obj in [("le_scorer.pkl", le_scorer), ("le_team.pkl", le_team)]:
                p = tmp / name
                with open(p, "wb") as f:
                    pickle.dump(obj, f)
                mlflow.log_artifact(str(p))

            # Lookup JSONs
            player_lookup = player_agg.set_index("scorer").to_dict(orient="index")
            team_lookup   = team_agg.set_index("team").to_dict(orient="index")
            for fname, obj in [
                ("player_lookup.json", player_lookup),
                ("team_lookup.json",   team_lookup),
            ]:
                p = tmp / fname
                with open(p, "w") as f:
                    json.dump(obj, f)
                mlflow.log_artifact(str(p))

            # meta.json
            meta = {
                "feature_cols":   FEATURE_COLS,
                "label_map":      {str(k): v for k, v in LABEL_MAP.items()},
                "scorer_classes": list(le_scorer.classes_),
                "team_classes":   list(le_team.classes_),
                "total_rows":     len(df),
                "train_rows":     len(X_train),
                "test_rows":      len(X_test),
                "test_accuracy":  round(acc, 4),
            }
            p = tmp / "meta.json"
            with open(p, "w") as f:
                json.dump(meta, f, indent=2)
            mlflow.log_artifact(str(p))

        # ── Register model ────────────────────────────────────────────────────
        model_info = mlflow.sklearn.log_model(
            sk_model=clf,
            artifact_path="model",
            registered_model_name=MODEL_NAME,
        )
        model_version = model_info.registered_model_version
        print(f"[train] Registered {MODEL_NAME} version={model_version}  run_id={run_id}")

    # ── 6. Promote to @champion ───────────────────────────────────────────────
    if promote and model_version:
        client = MlflowClient(tracking_uri=uri)
        client.set_registered_model_alias(MODEL_NAME, "champion", model_version)
        print(f"[train] @champion alias set → version {model_version}")

    return run_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Train GoalScorer model and register in MLflow",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--data",         default=None,
                        help="Path to goalscorers CSV (auto-detected if omitted)")
    parser.add_argument("--tracking-uri", default=None,
                        help="MLflow tracking URI (falls back to MLFLOW_TRACKING_URI env var)")
    parser.add_argument("--n-estimators", type=int, default=100)
    parser.add_argument("--random-state", type=int, default=42)
    parser.add_argument("--no-promote",   action="store_true",
                        help="Log the run but do not set @champion alias")
    args = parser.parse_args()

    run_id = train_and_register(
        csv_path     = args.data,
        tracking_uri = args.tracking_uri,
        n_estimators = args.n_estimators,
        random_state = args.random_state,
        promote      = not args.no_promote,
    )
    print(f"[train] Done. run_id={run_id}")
