"""
ModelManager: loads the trained RandomForest model + encoders + lookup tables
and exposes a predict() method that accepts structured GoalScorerInput.
"""
import os
import json
import pickle
import numpy as np
import pandas as pd
from pathlib import Path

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
        """
        Load the production model from MLflow model registry (@champion alias).
        Full implementation ships in F4; skeleton raises until champion loading exists.
        """
        if not os.getenv("MLFLOW_TRACKING_URI"):
            raise RuntimeError(
                "MLflow champion not available: MLFLOW_TRACKING_URI is not set."
            )
        raise RuntimeError(
            "MLflow champion not available: champion model loading is not implemented yet."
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
