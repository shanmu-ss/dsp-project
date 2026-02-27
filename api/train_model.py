"""
train_model.py  –  Goal Scorer Minute-Bucket Classifier
========================================================
Reads  data/goalscorers.csv
Trains a RandomForestClassifier to predict minute-bucket:
    0 = Early   (1–30 min)
    1 = Mid     (31–60 min)
    2 = Late    (61–90 min)
    3 = Extra   (90+ min)
Exports 6 artifacts to  app/ml/:
    model.pkl, le_scorer.pkl, le_team.pkl,
    player_lookup.json, team_lookup.json, meta.json

Usage:
    cd api/
    python train_model.py
"""

import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder

# ─── Paths ──────────────────────────────────────────────────
BASE_DIR   = Path(__file__).resolve().parent
DATA_PATH  = BASE_DIR / "data" / "goalscorers.csv"
OUTPUT_DIR = BASE_DIR / "app" / "ml"

LABEL_MAP = {
    "0": "Early (1-30 min)",
    "1": "Mid (31-60 min)",
    "2": "Late (61-90 min)",
    "3": "Extra Time (90+ min)",
}

FEATURE_COLS = [
    "scorer_enc",
    "team_enc",
    "total_goals",
    "penalty_rate",
    "avg_minute",
    "team_total_goals",
]


# ─── 1. Load & clean ────────────────────────────────────────
def load_data(path: Path) -> pd.DataFrame:
    print(f"[1/6] Loading data from {path} ...")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    df = df.dropna(subset=["scorer"])
    # ensure boolean columns are numeric
    df["own_goal"] = df["own_goal"].map({True: 1, False: 0, "TRUE": 1, "FALSE": 0}).fillna(0).astype(int)
    df["penalty"]  = df["penalty"].map({True: 1, False: 0, "TRUE": 1, "FALSE": 0}).fillna(0).astype(int)
    print(f"       {len(df):,} rows after dropping nulls.")
    return df


# ─── 2. Feature engineering ─────────────────────────────────
def engineer_features(df: pd.DataFrame):
    print("[2/6] Engineering features ...")

    # Player-level aggregates
    player_agg = (
        df.groupby("scorer")
        .agg(
            total_goals   = ("scorer", "count"),
            penalty_goals = ("penalty", "sum"),
            own_goals     = ("own_goal", "sum"),
            avg_minute    = ("minute", "mean"),
        )
        .reset_index()
    )
    player_agg["penalty_rate"] = player_agg["penalty_goals"] / player_agg["total_goals"]

    # Team-level aggregates
    team_agg = (
        df.groupby("team")
        .agg(team_total_goals=("scorer", "count"))
        .reset_index()
    )

    # Merge back
    df = df.merge(
        player_agg[["scorer", "total_goals", "penalty_rate", "avg_minute"]],
        on="scorer", how="left",
    )
    df = df.merge(team_agg, on="team", how="left")

    # Target: minute bucket
    df["minute_bucket"] = pd.cut(
        df["minute"],
        bins=[0, 30, 60, 90, 200],
        labels=[0, 1, 2, 3],
    )
    df = df.dropna(subset=["minute_bucket", "avg_minute"])
    df["minute_bucket"] = df["minute_bucket"].astype(int)

    # Build lookup dicts for API runtime
    player_lookup = {}
    for _, row in player_agg.iterrows():
        player_lookup[row["scorer"]] = {
            "total_goals":  int(row["total_goals"]),
            "penalty_rate": round(float(row["penalty_rate"]), 6),
            "avg_minute":   round(float(row["avg_minute"]), 2) if not pd.isna(row["avg_minute"]) else 60.0,
        }

    team_lookup = {}
    for _, row in team_agg.iterrows():
        team_lookup[row["team"]] = {
            "team_total_goals": int(row["team_total_goals"]),
        }

    print(f"       {len(df):,} rows | {len(player_lookup):,} players | {len(team_lookup):,} teams")
    return df, player_lookup, team_lookup


# ─── 3. Label-encode & build features ───────────────────────
def encode_and_build(df: pd.DataFrame):
    print("[3/6] Label-encoding scorer & team ...")

    le_scorer = LabelEncoder()
    le_team   = LabelEncoder()

    df["scorer_enc"] = le_scorer.fit_transform(df["scorer"])
    df["team_enc"]   = le_team.fit_transform(df["team"])

    X = df[FEATURE_COLS].copy()
    y = df["minute_bucket"].values

    print(f"       Features shape: {X.shape}")
    print(f"       Class distribution:\n{pd.Series(y).value_counts().sort_index().to_string()}")
    return X, y, le_scorer, le_team


# ─── 4. Train / evaluate ────────────────────────────────────
def train_and_evaluate(X, y):
    print("[4/6] Splitting (80/20) & training RandomForest ...")

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42, stratify=y,
    )

    model = RandomForestClassifier(
        n_estimators=200,
        max_depth=20,
        min_samples_split=5,
        random_state=42,
        n_jobs=-1,
    )
    model.fit(X_train, y_train)

    y_pred = model.predict(X_test)
    acc = accuracy_score(y_test, y_pred)

    print(f"\n       Accuracy: {acc:.4f}")
    print("\n       Classification Report:")
    target_names = [LABEL_MAP[str(i)] for i in sorted(set(y))]
    print(classification_report(y_test, y_pred, target_names=target_names))

    return model


# ─── 5. Export artifacts ─────────────────────────────────────
def export_artifacts(model, le_scorer, le_team, player_lookup, team_lookup):
    print("[5/6] Exporting artifacts ...")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_DIR / "model.pkl", "wb") as f:
        pickle.dump(model, f)

    with open(OUTPUT_DIR / "le_scorer.pkl", "wb") as f:
        pickle.dump(le_scorer, f)

    with open(OUTPUT_DIR / "le_team.pkl", "wb") as f:
        pickle.dump(le_team, f)

    with open(OUTPUT_DIR / "player_lookup.json", "w", encoding="utf-8") as f:
        json.dump(player_lookup, f, ensure_ascii=False, indent=2)

    with open(OUTPUT_DIR / "team_lookup.json", "w", encoding="utf-8") as f:
        json.dump(team_lookup, f, ensure_ascii=False, indent=2)

    meta = {
        "feature_cols": FEATURE_COLS,
        "label_map":    LABEL_MAP,
    }
    with open(OUTPUT_DIR / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    # Remove old split_meta.json if present
    old_meta = OUTPUT_DIR / "split_meta.json"
    if old_meta.exists():
        old_meta.unlink()
        print("       Removed stale split_meta.json")

    print(f"       All artifacts saved to {OUTPUT_DIR}/")
    for p in sorted(OUTPUT_DIR.glob("*")):
        print(f"         • {p.name}  ({p.stat().st_size:,} bytes)")


# ─── 6. Main ────────────────────────────────────────────────
def main():
    print("=" * 60)
    print("  Goal Scorer Minute-Bucket Model Training")
    print("=" * 60)

    df = load_data(DATA_PATH)
    df, player_lookup, team_lookup = engineer_features(df)
    X, y, le_scorer, le_team = encode_and_build(df)
    model = train_and_evaluate(X, y)
    export_artifacts(model, le_scorer, le_team, player_lookup, team_lookup)

    print("\n[6/6] Done! You can now rebuild Docker to use the new model.")
    print("       docker compose -f docker-compose-dev.yml --env-file .env.dev up --build")


if __name__ == "__main__":
    main()
