"""
data_split.py  —  Chunked Split  ➜  Train on full dataset
==========================================================

Requirement
───────────
  • Split the dataset into 10 incremental chunk files, each 10,000 rows:
        chunk_01.csv   →  first 10,000 rows
        chunk_02.csv   →  first 20,000 rows
        chunk_03.csv   →  first 30,000 rows
        ...
        chunk_10.csv   →  first 100,000 rows  (capped to dataset size)

  • Train the final model on the COMPLETE dataset (all available rows).
  • Chunks represent incremental data snapshots — useful for progressive
    evaluation and monitoring model performance as data grows.

Auto-bootstrap
──────────────
  Called from main.py lifespan on startup:
    - Runs only if CSV is present in data/ AND model.pkl is missing
    - Pass force_retrain=True to re-run even when model exists

CLI usage (from api/ directory)
────────────────────────────────
  python -m app.data_split
  python -m app.data_split --data data/goalscorers.csv
  python -m app.data_split --chunk-size 10000 --num-chunks 10
  python -m app.data_split --force-retrain
"""

import argparse
import json
import pickle
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder

# ── Paths (resolved relative to this file: api/app/) ─────────
BASE_DIR   = Path(__file__).resolve().parent       # api/app/
ML_DIR     = BASE_DIR / "ml"                       # api/app/ml/
DATA_DIR   = BASE_DIR.parent / "data"              # api/data/
SPLITS_DIR = DATA_DIR / "splits"                   # api/data/splits/

# ── Optional DB ───────────────────────────────────────────────
try:
    from app.database.session import SessionLocal, engine
    from app.database.models  import Base, DataSplit, PlayerStat, TeamStat
    DB_AVAILABLE = True
except Exception:
    DB_AVAILABLE = False


# ════════════════════════════════════════════════════════════
# STEP 1  —  Auto-detect CSV
# ════════════════════════════════════════════════════════════

def find_csv(data_dir: Path = DATA_DIR) -> Path:
    """
    Return the first .csv found directly in data_dir (ignoring splits/).
    Prefers files whose name contains 'goalscorer'.
    Raises FileNotFoundError if none found.
    """
    candidates = [p for p in data_dir.glob("*.csv") if p.parent == data_dir]
    if not candidates:
        raise FileNotFoundError(
            f"No CSV found in {data_dir}. "
            "Place goalscorers.csv in the data/ folder and restart."
        )
    preferred = [p for p in candidates if "goalscorer" in p.name.lower()]
    return preferred[0] if preferred else candidates[0]


# ════════════════════════════════════════════════════════════
# STEP 2  —  Feature engineering
# ════════════════════════════════════════════════════════════

def engineer_features(
    raw_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Build model-ready features from raw goalscorers CSV.

    New columns added
    ─────────────────
    total_goals       career goal count for scorer (in full dataset)
    penalty_goals     penalty goals for scorer
    own_goals         own goals for scorer
    avg_minute        average minute of scoring for scorer
    penalty_rate      penalty_goals / total_goals
    team_total_goals  total goals scored by team in dataset
    minute_bucket     TARGET  0=Early(0-30)  1=Mid(31-60)
                              2=Late(61-90)  3=Extra(90+)

    Aggregates are computed on the FULL raw_df so features are
    stable regardless of which chunk is being used.

    Returns
    ───────
    (feature_df, player_agg_df, team_agg_df)
    player_agg / team_agg are saved as lookup JSONs for inference.
    """
    df = raw_df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.dropna(subset=["scorer"])

    # Player-level aggregates (full dataset)
    player_agg = (
        df.groupby("scorer")
        .agg(
            total_goals   = ("scorer",   "count"),
            penalty_goals = ("penalty",  "sum"),
            own_goals     = ("own_goal", "sum"),
            avg_minute    = ("minute",   "mean"),
        )
        .reset_index()
    )
    player_agg["penalty_rate"] = (
        player_agg["penalty_goals"] / player_agg["total_goals"]
    )

    # Team-level aggregates (full dataset)
    team_agg = (
        df.groupby("team")
        .agg(team_total_goals=("scorer", "count"))
        .reset_index()
    )

    # Merge aggregates onto every row
    df = df.merge(
        player_agg[[
            "scorer", "total_goals", "penalty_goals",
            "own_goals", "avg_minute", "penalty_rate",
        ]],
        on="scorer", how="left",
    )
    df = df.merge(team_agg, on="team", how="left")

    # Target variable: 30-min goal buckets
    df["minute_bucket"] = pd.cut(
        df["minute"],
        bins   = [0, 30, 60, 90, 200],
        labels = [0, 1, 2, 3],
    )
    df = df.dropna(subset=["minute_bucket", "avg_minute"])
    df["minute_bucket"] = df["minute_bucket"].astype(int)

    return df, player_agg, team_agg


# ════════════════════════════════════════════════════════════
# STEP 3  —  Incremental chunk files  (10 x 10,000 rows)
# ════════════════════════════════════════════════════════════

def create_chunk_files(
    df:         pd.DataFrame,
    splits_dir: Path = SPLITS_DIR,
    chunk_size: int  = 10_000,
    num_chunks: int  = 10,
) -> list[dict]:
    """
    Write num_chunks non-overlapping CSV files into splits_dir.

    Each file contains ONLY its own slice of rows:
        chunk_01.csv  →  rows      0 –  9,999   (10,000 rows)
        chunk_02.csv  →  rows 10,000 – 19,999   (10,000 rows)
        chunk_03.csv  →  rows 20,000 – 29,999   (10,000 rows)
        chunk_04.csv  →  rows 30,000 – 39,999   (10,000 rows)
        chunk_05.csv  →  rows 40,000 – 49,999   (10,000 rows or remainder)
        ...
        chunk_N.csv   →  rows (N-1)*10000 – N*10000-1

    If the dataset is exhausted before chunk_N is reached,
    the last file contains the remaining rows and subsequent
    chunk files are skipped entirely (not written).

    Returns a list of dicts describing each chunk written.
    """
    splits_dir.mkdir(parents=True, exist_ok=True)
    MODEL_COLS = [
        "scorer", "team",
        "total_goals", "penalty_rate", "avg_minute",
        "team_total_goals", "minute_bucket",
    ]
    total      = len(df)
    chunk_info = []

    print(f"\n[Chunks] Writing chunk files "
          f"(chunk_size={chunk_size:,}, total rows={total:,}) ...")

    for i in range(1, num_chunks + 1):
        start_row = (i - 1) * chunk_size          # e.g. chunk_02 starts at 10,000
        end_row   = i * chunk_size                 # e.g. chunk_02 ends   at 19,999

        # Nothing left to write — stop
        if start_row >= total:
            print(f"  [Chunks] Dataset exhausted at row {total:,} — "
                  f"stopping after chunk_{i-1:02d}.csv")
            break

        # Last chunk may have fewer than chunk_size rows
        actual_end = min(end_row, total)
        chunk_df   = df.iloc[start_row:actual_end][MODEL_COLS].copy()
        filename   = f"chunk_{i:02d}.csv"
        chunk_df.to_csv(splits_dir / filename, index=False)

        is_last = actual_end < end_row            # True when remainder < chunk_size
        info = {
            "file":       filename,
            "chunk_num":  i,
            "start_row":  start_row + 1,          # 1-indexed for readability
            "end_row":    actual_end,
            "rows":       len(chunk_df),
            "is_partial": is_last,
        }
        chunk_info.append(info)

        label = f"rows {start_row+1:>7,} – {actual_end:>7,}"
        note  = "  ← partial (last chunk)" if is_last else ""
        print(f"  {filename}  {len(chunk_df):>7,} rows  ({label}){note}")

        if is_last:
            break   # no point continuing past the data

    print(f"[Chunks] {len(chunk_info)} files written to {splits_dir}/")
    return chunk_info


# ════════════════════════════════════════════════════════════
# STEP 4  —  Train on COMPLETE dataset, save artifacts
# ════════════════════════════════════════════════════════════

def train_model(
    df:           pd.DataFrame,
    player_agg:   pd.DataFrame,
    team_agg:     pd.DataFrame,
    random_state: int  = 42,
    ml_dir:       Path = ML_DIR,
) -> dict:
    """
    Train RandomForestClassifier on the FULL feature-engineered dataset.

    • Encodes scorer + team with LabelEncoder fitted on all data
    • Holds out 20% for evaluation (test set)
    • Prints classification report
    • Saves all artifacts to ml_dir/

    Artifacts
    ─────────
    model.pkl           fitted RandomForestClassifier
    le_scorer.pkl       LabelEncoder for player names
    le_team.pkl         LabelEncoder for team names
    player_lookup.json  {player: {total_goals, avg_minute, ...}}
    team_lookup.json    {team:   {team_total_goals}}
    meta.json           feature cols, label map, class lists

    Returns the meta dict.
    """
    ml_dir.mkdir(parents=True, exist_ok=True)

    FEATURE_COLS = [
        "scorer_enc", "team_enc",
        "total_goals", "penalty_rate",
        "avg_minute",  "team_total_goals",
    ]
    LABEL_MAP = {
        "0": "Early (0-30 min)",
        "1": "Mid (31-60 min)",
        "2": "Late (61-90 min)",
        "3": "Extra Time (90+ min)",
    }

    # ── Encode ─────────────────────────────────────────────
    le_scorer = LabelEncoder()
    le_team   = LabelEncoder()

    df = df.copy()
    df["scorer_enc"] = le_scorer.fit_transform(df["scorer"])
    df["team_enc"]   = le_team.fit_transform(df["team"])

    X = df[FEATURE_COLS]
    y = df["minute_bucket"]

    # ── Train / test split (stratified) ────────────────────
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=random_state, stratify=y
    )

    print(f"\n[Training] Dataset  : {len(df):,} rows  "
          f"(train={len(X_train):,}  test={len(X_test):,})")
    print("[Training] Fitting RandomForestClassifier ...")

    clf = RandomForestClassifier(
        n_estimators = 100,
        random_state = random_state,
        n_jobs       = -1,
    )
    clf.fit(X_train, y_train)

    # ── Evaluate ───────────────────────────────────────────
    y_pred   = clf.predict(X_test)
    accuracy = float((y_pred == y_test.values).mean())
    print(f"[Training] Test accuracy : {accuracy:.4f}")
    print(classification_report(
        y_test, y_pred,
        target_names  = ["Early(0-30)", "Mid(31-60)", "Late(61-90)", "Extra(90+)"],
        zero_division = 0,
    ))

    # ── Save pkl artifacts ──────────────────────────────────
    with open(ml_dir / "model.pkl",     "wb") as f: pickle.dump(clf,       f)
    with open(ml_dir / "le_scorer.pkl", "wb") as f: pickle.dump(le_scorer, f)
    with open(ml_dir / "le_team.pkl",   "wb") as f: pickle.dump(le_team,   f)

    # ── Save lookup JSONs (used at inference time) ──────────
    with open(ml_dir / "player_lookup.json", "w") as f:
        json.dump(player_agg.set_index("scorer").to_dict(orient="index"), f)
    with open(ml_dir / "team_lookup.json", "w") as f:
        json.dump(team_agg.set_index("team").to_dict(orient="index"), f)

    # ── Save meta.json ──────────────────────────────────────
    meta = {
        "feature_cols":   FEATURE_COLS,
        "label_map":      LABEL_MAP,
        "scorer_classes": list(le_scorer.classes_),
        "team_classes":   list(le_team.classes_),
        "total_rows":     len(df),
        "train_rows":     len(X_train),
        "test_rows":      len(X_test),
        "test_accuracy":  round(accuracy, 4),
        "trained_at":     datetime.utcnow().isoformat(),
    }
    with open(ml_dir / "meta.json", "w") as f:
        json.dump(meta, f, indent=2)

    print(f"[Training] Artifacts saved to {ml_dir}/")
    return meta


# ════════════════════════════════════════════════════════════
# Main pipeline orchestrator
# ════════════════════════════════════════════════════════════

def run_pipeline(
    csv_path:      str  = None,
    chunk_size:    int  = 10_000,
    num_chunks:    int  = 10,
    random_state:  int  = 42,
    splits_dir:    str  = None,
    ml_dir:        str  = None,
    save_to_db:    bool = True,
    force_retrain: bool = False,
) -> dict:
    """
    Full pipeline:
      detect CSV  →  engineer features  →  write chunk files
      →  train on full data  →  save artifacts  →  seed DB

    Skips training if model.pkl exists unless force_retrain=True.
    """
    _splits_dir = Path(splits_dir) if splits_dir else SPLITS_DIR
    _ml_dir     = Path(ml_dir)     if ml_dir     else ML_DIR
    _splits_dir.mkdir(parents=True, exist_ok=True)

    # Guard: skip if already trained
    if (_ml_dir / "model.pkl").exists() and not force_retrain:
        print(
            "[Pipeline] model.pkl already exists — skipping. "
            "Use --force-retrain to override."
        )
        return {}

    # ── 1. Find CSV ───────────────────────────────────────
    csv = Path(csv_path) if csv_path else find_csv(DATA_DIR)
    print(f"[Pipeline] Source CSV : {csv.name}")

    # ── 2. Engineer features (full dataset) ──────────────
    print("[Pipeline] Engineering features on full dataset ...")
    raw_df = pd.read_csv(csv)
    df, player_agg, team_agg = engineer_features(raw_df)
    total = len(df)
    print(f"[Pipeline] Usable rows: {total:,}")

    # ── 3. Write 10 incremental chunk files ───────────────
    chunk_info = create_chunk_files(
        df          = df,
        splits_dir  = _splits_dir,
        chunk_size  = chunk_size,
        num_chunks  = num_chunks,
    )

    # ── 4. Train on COMPLETE dataset ──────────────────────
    print(f"\n[Pipeline] Training on complete dataset ({total:,} rows) ...")
    model_meta = train_model(
        df           = df,
        player_agg   = player_agg,
        team_agg     = team_agg,
        random_state = random_state,
        ml_dir       = _ml_dir,
    )

    # ── 5. Save pipeline manifest ─────────────────────────
    manifest = {
        "source_csv":    csv.name,
        "total_rows":    total,
        "chunk_size":    chunk_size,
        "num_chunks":    num_chunks,
        "chunks":        chunk_info,
        "model_meta":    model_meta,
        "random_state":  random_state,
        "created_at":    datetime.utcnow().isoformat(),
    }
    with open(_splits_dir / "pipeline_manifest.json", "w") as f:
        json.dump(manifest, f, indent=2)

    # ── 6. Seed DB ────────────────────────────────────────
    if save_to_db and DB_AVAILABLE:
        _seed_db(manifest, player_agg, team_agg)

    print(f"\n[Pipeline] ✓ Done.  "
          f"Chunks: {_splits_dir}/  |  Model: {_ml_dir}/")
    return manifest


# ════════════════════════════════════════════════════════════
# DB seeder
# ════════════════════════════════════════════════════════════

def _seed_db(
    manifest:   dict,
    player_agg: pd.DataFrame,
    team_agg:   pd.DataFrame,
):
    """Write pipeline manifest + player/team stats to PostgreSQL."""
    try:
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()

        db.add(DataSplit(
            split_date    = datetime.utcnow(),
            total_records = manifest["total_rows"],
            train_records = manifest["model_meta"]["train_rows"],
            val_records   = 0,
            test_records  = manifest["model_meta"]["test_rows"],
            train_ratio   = round(
                manifest["model_meta"]["train_rows"] / manifest["total_rows"], 4
            ),
            val_ratio     = 0.0,
            test_ratio    = round(
                manifest["model_meta"]["test_rows"] / manifest["total_rows"], 4
            ),
            random_state  = manifest["random_state"],
            notes         = (
                f"Source: {manifest['source_csv']} | "
                f"Chunks: {manifest['num_chunks']} x {manifest['chunk_size']:,} | "
                f"Trained on full {manifest['total_rows']:,} rows"
            ),
        ))

        # Player stats (full dataset aggregates)
        db.query(PlayerStat).delete()
        for _, row in player_agg.iterrows():
            db.add(PlayerStat(
                scorer        = row["scorer"],
                total_goals   = int(row["total_goals"]),
                penalty_goals = int(row["penalty_goals"]),
                own_goals     = int(row["own_goals"]),
                avg_minute    = None if pd.isna(row["avg_minute"])
                                else float(row["avg_minute"]),
                penalty_rate  = float(row["penalty_rate"]),
            ))

        # Team stats (full dataset aggregates)
        db.query(TeamStat).delete()
        for _, row in team_agg.iterrows():
            db.add(TeamStat(
                team             = row["team"],
                team_total_goals = int(row["team_total_goals"]),
            ))

        db.commit()
        print("[Pipeline] DB seeded: player_stats, team_stats, data_splits.")
    except Exception as e:
        print(f"[Pipeline] DB seed skipped — {e}")
    finally:
        db.close()


# ════════════════════════════════════════════════════════════
# Bootstrap — called from main.py lifespan on startup
# ════════════════════════════════════════════════════════════

def bootstrap_if_needed(force_retrain: bool = False):
    """
    Run the pipeline on FastAPI startup only when:
      - A CSV exists in data/, AND
      - model.pkl is missing  (or force_retrain=True)
    Silently skips if neither condition is met.
    """
    model_exists = (ML_DIR / "model.pkl").exists()

    if model_exists and not force_retrain:
        print("[Bootstrap] model.pkl found — skipping pipeline.")
        return

    try:
        csv = find_csv(DATA_DIR)
    except FileNotFoundError as exc:
        print(f"[Bootstrap] {exc} — API will start without a model.")
        return

    print(f"[Bootstrap] {csv.name} detected — starting pipeline ...")
    run_pipeline(
        csv_path      = str(csv),
        force_retrain = force_retrain,
        save_to_db    = True,
    )


# ════════════════════════════════════════════════════════════
# CLI entry point
# ════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description  = "Goal Scorer chunked split + full-dataset train pipeline",
        formatter_class = argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--data", default=None,
        help="Path to CSV. Omit to auto-detect from data/ folder.",
    )
    parser.add_argument(
        "--chunk-size", type=int, default=10_000,
        help="Rows per chunk increment (each chunk file adds this many rows).",
    )
    parser.add_argument(
        "--num-chunks", type=int, default=10,
        help="Number of chunk files to generate (10 chunks = up to 100K rows).",
    )
    parser.add_argument("--random-state",  type=int,  default=42)
    parser.add_argument("--splits-dir",    default=str(SPLITS_DIR))
    parser.add_argument("--ml-dir",        default=str(ML_DIR))
    parser.add_argument(
        "--no-db", action="store_true",
        help="Skip PostgreSQL seeding.",
    )
    parser.add_argument(
        "--force-retrain", action="store_true",
        help="Re-run even if model.pkl already exists.",
    )
    args = parser.parse_args()

    run_pipeline(
        csv_path      = args.data,
        chunk_size    = args.chunk_size,
        num_chunks    = args.num_chunks,
        random_state  = args.random_state,
        splits_dir    = args.splits_dir,
        ml_dir        = args.ml_dir,
        save_to_db    = not args.no_db,
        force_retrain = args.force_retrain,
    )
