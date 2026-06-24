"""
ModelManager: loads the trained RandomForest model + encoders + lookup tables
and exposes a predict() method that accepts structured GoalScorerInput.
"""
import os
import json
import pickle
import tempfile
import numpy as np
import pandas as pd
from pathlib import Path

import mlflow
import mlflow.sklearn
from mlflow import MlflowClient

BASE_DIR = Path(__file__).resolve().parent
ML_DIR   = BASE_DIR / "ml"
MLFLOW_REGISTERED_MODEL_NAME = "GoalScorerModel"
FILE_MODEL_VERSION = "file-local"


class ModelManager:
    def __init__(self):
        self.model         = None
        self.le_scorer     = None
        self.le_team       = None
        self.player_lookup: dict = {}
        self.team_lookup:   dict = {}
        self.meta:          dict = {}
        self.model_version: str  = "unknown"
        self.model_name:    str  = "goal-scorer-rf-v1"

    # ------------------------------------------------------------------
    def load_from_file(self, model_path: str = None):
        """Load model artifacts from the ml/ directory."""
        ml_dir = Path(model_path) if model_path else ML_DIR

        with open(ml_dir / "model.pkl",     "rb") as f:
            self.model = pickle.load(f)
        with open(ml_dir / "le_scorer.pkl", "rb") as f:
            self.le_scorer = pickle.load(f)
        with open(ml_dir / "le_team.pkl",   "rb") as f:
            self.le_team = pickle.load(f)
        with open(ml_dir / "player_lookup.json") as f:
            self.player_lookup = json.load(f)
        with open(ml_dir / "team_lookup.json") as f:
            self.team_lookup = json.load(f)
        with open(ml_dir / "meta.json") as f:
            self.meta = json.load(f)

        self.model_version = str(self.meta.get("model_version", FILE_MODEL_VERSION))
        print(f"[ModelManager] Model '{self.model_name}' v{self.model_version} loaded.")

    # ------------------------------------------------------------------
    def load_from_mlflow(self) -> None:
        """Load models:/GoalScorerModel@champion and run-level encoder/lookup artifacts."""
        uri = os.getenv("MLFLOW_TRACKING_URI")
        if not uri:
            raise RuntimeError(
                "MLflow champion not available: MLFLOW_TRACKING_URI is not set."
            )

        mlflow.set_tracking_uri(uri)
        client = MlflowClient(tracking_uri=uri)

        try:
            model_version = client.get_model_version_by_alias(
                MLFLOW_REGISTERED_MODEL_NAME, "champion"
            )
        except Exception as exc:
            raise RuntimeError(
                f"MLflow champion not available: no @champion alias on "
                f"{MLFLOW_REGISTERED_MODEL_NAME}."
            ) from exc

        run_id = model_version.run_id
        new_version = str(model_version.version)
        model_uri = f"models:/{MLFLOW_REGISTERED_MODEL_NAME}@champion"
        new_model = mlflow.sklearn.load_model(model_uri)

        with tempfile.TemporaryDirectory() as tmp:
            artifacts_dir = Path(tmp)
            client.download_artifacts(run_id, dst_path=str(artifacts_dir))

            with open(artifacts_dir / "le_scorer.pkl", "rb") as f:
                new_le_scorer = pickle.load(f)
            with open(artifacts_dir / "le_team.pkl", "rb") as f:
                new_le_team = pickle.load(f)
            with open(artifacts_dir / "player_lookup.json") as f:
                new_player_lookup = json.load(f)
            with open(artifacts_dir / "team_lookup.json") as f:
                new_team_lookup = json.load(f)
            with open(artifacts_dir / "meta.json") as f:
                new_meta = json.load(f)

        # Swap atomically so a failed artifact download never leaves a new model
        # paired with stale encoders / lookups from the previous champion.
        self.model = new_model
        self.le_scorer = new_le_scorer
        self.le_team = new_le_team
        self.player_lookup = new_player_lookup
        self.team_lookup = new_team_lookup
        self.meta = new_meta
        self.model_version = new_version
        self.model_name = MLFLOW_REGISTERED_MODEL_NAME

        print(
            f"[ModelManager] Loaded {MLFLOW_REGISTERED_MODEL_NAME}@champion "
            f"v{self.model_version} from MLflow."
        )

    # ------------------------------------------------------------------
    def _features_dict(self, feature_vector: list) -> dict:
        """Map engineered feature values to column names for DB / Grafana drift panels."""
        cols = self.meta.get("feature_cols", [])
        return {col: feature_vector[i] for i, col in enumerate(cols)}

    # ------------------------------------------------------------------
    def _encode_label(self, encoder, value: str) -> int:
        """Safe label encoding: returns -1 for unseen labels."""
        classes = list(encoder.classes_)
        return classes.index(value) if value in classes else -1

    # ------------------------------------------------------------------
    def predict(self, scorer: str, team: str) -> dict:
        """
        Build feature vector from scorer + team names and return
        {predicted_class, predicted_label, confidence, probabilities}.
        """
        if self.model is None:
            raise RuntimeError("Model not loaded. Call load_from_file() first.")

        label_map = self.meta["label_map"]

        # --- player features ---
        p = self.player_lookup.get(scorer, {})
        total_goals   = float(p.get("total_goals",   0))
        penalty_rate  = float(p.get("penalty_rate",  0.0))
        avg_minute    = float(p.get("avg_minute",    60.0))  # default mid-game

        # --- team features ---
        t = self.team_lookup.get(team, {})
        team_total_goals = float(t.get("team_total_goals", 0))

        # --- encoded labels ---
        scorer_enc = self._encode_label(self.le_scorer, scorer)
        team_enc   = self._encode_label(self.le_team,   team)

        feature_vector = [
            scorer_enc,
            team_enc,
            total_goals,
            penalty_rate,
            avg_minute,
            team_total_goals,
        ]

        X = pd.DataFrame([feature_vector], columns=self.meta["feature_cols"])
        proba       = self.model.predict_proba(X)[0]
        pred_class  = int(np.argmax(proba))
        confidence  = round(float(np.max(proba)), 4)

        probabilities = {
            label_map[str(i)]: round(float(p), 4)
            for i, p in enumerate(proba)
        }

        return {
            "predicted_class":  pred_class,
            "predicted_label":  label_map[str(pred_class)],
            "confidence":       confidence,
            "probabilities":    probabilities,
            "feature_vector":   feature_vector,
            "features_json":    self._features_dict(feature_vector),
        }

    # ------------------------------------------------------------------
    def predict_batch(self, scorers: list, teams: list) -> list:
        """
        Vectorized batch prediction: build the full feature matrix once and
        call predict_proba a SINGLE time for all rows. This lets the scheduled
        prediction job score large files (tens of thousands of rows) in one API
        request instead of timing out on per-row inference.
        """
        if self.model is None:
            raise RuntimeError("Model not loaded. Call load_from_file() first.")

        label_map    = self.meta["label_map"]
        feature_cols = self.meta["feature_cols"]

        # O(1) label lookups instead of list.index() per row
        scorer_idx = {c: i for i, c in enumerate(self.le_scorer.classes_)}
        team_idx   = {c: i for i, c in enumerate(self.le_team.classes_)}

        feature_rows = []
        for scorer, team in zip(scorers, teams):
            p = self.player_lookup.get(scorer, {})
            t = self.team_lookup.get(team, {})
            feature_rows.append([
                scorer_idx.get(scorer, -1),
                team_idx.get(team, -1),
                float(p.get("total_goals",  0)),
                float(p.get("penalty_rate", 0.0)),
                float(p.get("avg_minute",   60.0)),
                float(t.get("team_total_goals", 0)),
            ])

        if not feature_rows:
            return []

        X     = pd.DataFrame(feature_rows, columns=feature_cols)
        proba = self.model.predict_proba(X)          # one call for the whole batch
        pred_classes = np.argmax(proba, axis=1)
        n_classes    = proba.shape[1]

        results = []
        for row_i, fv in enumerate(feature_rows):
            pc        = int(pred_classes[row_i])
            row_proba = proba[row_i]
            results.append({
                "predicted_class": pc,
                "predicted_label": label_map[str(pc)],
                "confidence":      round(float(row_proba[pc]), 4),
                "probabilities": {
                    label_map[str(j)]: round(float(row_proba[j]), 4)
                    for j in range(n_classes)
                },
                "feature_vector": fv,
                "features_json":  self._features_dict(fv),
            })
        return results

    # ------------------------------------------------------------------
    def player_exists(self, scorer: str) -> bool:
        return scorer in self.player_lookup

    def team_exists(self, team: str) -> bool:
        return team in self.team_lookup

    def known_scorers(self) -> list:
        return list(self.player_lookup.keys())

    def known_teams(self) -> list:
        return list(self.team_lookup.keys())


# Singleton
model_manager = ModelManager()
