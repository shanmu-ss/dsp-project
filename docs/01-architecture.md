# Architecture & Project Structure

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Developer Workstation                        │
│                                                                     │
│  git push ──► develop / main ──► GitHub Actions (CI/CD)            │
│                                         │                           │
│                              ┌──────────┴──────────┐               │
│                         CI (PR build)         CD (push/merge)      │
│                         Build images          Build + Push to Hub  │
│                              │                      │               │
│                         Teams notify           Teams notify         │
└─────────────────────────────────────────────────────────────────────┘
                                                      │
                                              Docker Hub Registry
                                         shanmuss/dsp-api:latest
                                         shanmuss/dsp-streamlit:latest
                                         shanmuss/dsp-airflow:latest
                                                      │
                              ┌───────────────────────┘
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    Local / Production Stack                         │
│                   (docker-compose-hub.yml)                         │
│                                                                     │
│  ┌─────────────┐   ┌─────────────┐   ┌──────────────────────────┐  │
│  │  PostgreSQL  │   │   FastAPI   │   │       Streamlit UI        │  │
│  │  :5432      │◄──│   :8000     │◄──│       :8501               │  │
│  │  predictions│   │  Prediction │   │  Smart Prediction         │  │
│  │  _db        │   │  API        │   │  Platform                 │  │
│  └─────────────┘   └─────────────┘   └──────────────────────────┘  │
│         ▲                                                           │
│         │          ┌──────────────────────────────────────────┐     │
│         └──────────│           Apache Airflow                  │     │
│                    │  Webserver  :8080                         │     │
│                    │  Scheduler  (background)                  │     │
│                    │  DAG Processor (background)               │     │
│                    │                                           │     │
│                    │  ingestion_dag  — every 1 min            │     │
│                    │  prediction_dag — every 2 min            │     │
│                    └──────────────────────────────────────────┘     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Project Structure

```
dsp-project/
│
├── .env                              # Local environment variables (never commit)
├── docker-compose-dev.yml            # LOCAL: builds images from source
├── docker-compose-hub.yml            # PRODUCTION: pulls images from Docker Hub
│
├── .github/
│   └── workflows/
│       ├── ci.yml                    # PR build pipeline (validate on PR)
│       ├── cd.yml                    # Deploy pipeline (build + push on merge)
│       ├── pr-notify.yml             # PR lifecycle Teams notifications
│       └── teams-notify.yml          # Reusable Teams notification engine
│
├── api/                              # FastAPI backend
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── requirements.txt
│   └── app/
│       ├── main.py                   # App entry point, startup sequence
│       ├── schemas.py                # Pydantic request/response models
│       ├── model_loader.py           # ML model bootstrap
│       ├── data_split.py
│       ├── dependencies.py
│       ├── database/
│       │   ├── models.py             # SQLAlchemy ORM models
│       │   └── session.py            # DB session factory
│       ├── routes/
│       │   ├── health.py             # GET /health
│       │   └── predict.py            # POST /predict, /batch_predict, GET /history
│       └── ml/
│           ├── model.pkl             # Trained scikit-learn model
│           ├── le_scorer.pkl         # Label encoder — scorer
│           ├── le_team.pkl           # Label encoder — team
│           ├── meta.json             # Model metadata
│           ├── player_lookup.json
│           └── team_lookup.json
│
├── api/data/                         # Data files (mounted as volume)
│   ├── splits/                       # Train/test splits
│   ├── data_*.csv
│   ├── goalscorers.csv
│   ├── generate_data_errors.py       # Data generation script (run by data-init)
│   └── split_data.py                 # Data splitting script (run by data-init)
│
├── api/raw_data/                     # Raw input CSVs (used by Airflow ingestion_dag)
│
├── streamlit/                        # Streamlit frontend
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── requirements.txt
│   └── app.py                        # Full Streamlit app — predictions + history
│
└── airflow/                          # Apache Airflow orchestration
    ├── Dockerfile
    ├── .dockerignore
    ├── requirements.txt
    └── dags/
        ├── ingestion_dag.py          # Data ingestion + GX validation (every 1 min)
        └── prediction_dag.py         # Batch prediction scheduling (every 2 min)
```

---

## Service Dependency Chain

Docker Compose enforces this startup order automatically:

```
database (healthy)
    │
    ├── data-init (runs once, exits)
    │       └── api (starts after data-init completes)
    │               └── streamlit (starts after api is healthy)
    │
    └── airflow-init (runs once, exits)
            ├── airflow-webserver (healthy)
            │       └── airflow-setup (unpauses DAGs, then exits)
            ├── airflow-scheduler
            └── airflow-dag-processor
```

---

*← Back to [README](../README.md)*
