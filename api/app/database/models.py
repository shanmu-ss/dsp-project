"""
SQLAlchemy ORM models.

Tables:
  - predictions          : Every prediction request & result stored here
  - ingestion_statistics : Per-file data-quality stats from the ingestion DAG
  - player_stats         : Aggregated player statistics derived from goalscorers.csv
  - team_stats           : Aggregated team statistics derived from goalscorers.csv
  - training_stats       : Training-run baselines for drift monitoring (Defense 2)
"""
from datetime import datetime
from sqlalchemy import (
    Column, Integer, Float, String, Boolean,
    DateTime, Text, ForeignKey, JSON, func
)
from sqlalchemy.orm import relationship, declarative_base


Base = declarative_base()


class Prediction(Base):
    """Stores every /predict call with its input features and output."""
    __tablename__ = "predictions"

    id               = Column(Integer, primary_key=True, index=True)
    # Input fields
    scorer_name      = Column(String(200), nullable=False, index=True)
    team_name        = Column(String(200), nullable=False, index=True)
    opponent_team    = Column(String(200), nullable=True)
    is_penalty       = Column(Boolean, default=False)
    # Engineered features sent to model
    features_json    = Column(JSON, nullable=False)  # feature name -> value (for drift dashboards)
    # Prediction outputs
    predicted_label  = Column(String(50), nullable=False)   # e.g. "Late (61-90 min)"
    predicted_class  = Column(Integer, nullable=False)       # 0-3
    confidence       = Column(Float, nullable=False)         # max probability
    probabilities    = Column(JSON, nullable=False)          # {label: prob, ...}
    model_version    = Column(String(50), nullable=True)
    # Metadata
    source           = Column(String(20), nullable=False, default="webapp")
    created_at       = Column(DateTime, default=datetime.utcnow, nullable=False)
    status           = Column(String(20), default="success", nullable=False)
    error_detail     = Column(Text, nullable=True)


class IngestionStatistic(Base):
    """Per-file data-quality stats from the ingestion DAG; powers the Grafana data-quality dashboard.

    The ingestion DAG inserts rows via raw SQL without supplying ``ingested_at``,
    so the timestamp default must live on the DB side (``server_default``) — a
    Python-side ``default`` would not apply to those raw inserts.
    """
    __tablename__ = "ingestion_statistics"

    id                    = Column(Integer, primary_key=True, index=True)
    file_path             = Column(Text)
    total_rows            = Column(Integer)
    missing_value_rows    = Column(Integer)
    invalid_range_rows    = Column(Integer)
    invalid_category_rows = Column(Integer)
    format_error_rows     = Column(Integer)
    schema_error          = Column(Boolean)
    criticality           = Column(Text)
    total_expectations    = Column(Integer)
    failed_expectations   = Column(Integer)
    success_percent       = Column(Float)
    ingested_at           = Column(DateTime, server_default=func.now())


class PlayerStat(Base):
    """Pre-computed player statistics loaded from goalscorers.csv."""
    __tablename__ = "player_stats"

    id              = Column(Integer, primary_key=True, index=True)
    scorer          = Column(String(200), unique=True, nullable=False, index=True)
    total_goals     = Column(Integer, default=0)
    penalty_goals   = Column(Integer, default=0)
    own_goals       = Column(Integer, default=0)
    avg_minute      = Column(Float, nullable=True)
    penalty_rate    = Column(Float, default=0.0)
    last_updated    = Column(DateTime, default=datetime.utcnow)


class TeamStat(Base):
    """Pre-computed team statistics loaded from goalscorers.csv."""
    __tablename__ = "team_stats"

    id               = Column(Integer, primary_key=True, index=True)
    team             = Column(String(200), unique=True, nullable=False, index=True)
    team_total_goals = Column(Integer, default=0)
    last_updated     = Column(DateTime, default=datetime.utcnow)


class TrainingStat(Base):
    """Training-run feature and label baselines for Grafana drift dashboards."""
    __tablename__ = "training_stats"

    id                = Column(Integer, primary_key=True, index=True)
    model_version     = Column(String(50), nullable=False, index=True)
    run_id            = Column(String(100), nullable=False)
    trained_at        = Column(DateTime, default=datetime.utcnow, nullable=False)
    train_rows        = Column(Integer)
    # Numerical feature baselines
    avg_minute_mean   = Column(Float)
    avg_minute_std    = Column(Float)
    total_goals_mean  = Column(Float)
    total_goals_std   = Column(Float)
    penalty_rate_mean = Column(Float)
    # Prediction distribution baseline
    label_early_pct   = Column(Float)
    label_mid_pct     = Column(Float)
    label_late_pct    = Column(Float)
    label_extra_pct   = Column(Float)
    # Evaluation metrics
    accuracy          = Column(Float)
    f1_macro          = Column(Float)
    inference_time_ms = Column(Float)
    promoted          = Column(Boolean, default=False)


class DataSplit(Base):
    """Records data split metadata (train/val/test) for reproducibility."""
    __tablename__ = "data_splits"

    id              = Column(Integer, primary_key=True, index=True)
    split_date      = Column(DateTime, default=datetime.utcnow)
    total_records   = Column(Integer)
    train_records   = Column(Integer)
    val_records     = Column(Integer)
    test_records    = Column(Integer)
    train_ratio     = Column(Float)
    val_ratio       = Column(Float)
    test_ratio      = Column(Float)
    random_state    = Column(Integer)
    notes           = Column(Text, nullable=True)
