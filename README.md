# DSP Project — Goal Scorer Prediction Platform

An end-to-end **MLOps** application that predicts **which time window a player is most likely to score in** —
Early (0-30), Mid (31-60), Late (61-90), or Extra Time (90+) — from a player + team.

It is built from the seven components required by the course and wired together with Docker Compose:

| Component | Technology | Role |
|---|---|---|
| Web UI | **Streamlit** | Single + batch predictions, past-prediction browser |
| Model API | **FastAPI** | Serves the model, persists predictions, exposes history |
| Database | **PostgreSQL + SQLAlchemy** | Predictions, ingestion stats, training stats |
| Ingestion job | **Airflow + Great Expectations** | Validate data quality, split good/bad, alert |
| Prediction job | **Airflow** | Scheduled batch predictions on ingested data |
| Training job | **Airflow + MLflow** | Retrain, evaluate, promote `@champion` |
| Monitoring | **Grafana** | Data-quality + drift/prediction dashboards & alerts |
| Data Docs | **nginx** | Serves Great Expectations HTML validation reports |

> **Webapp never imports the model or touches the database directly** — everything goes through the API.

---

## Quick Start (full stack, build from source)

Prerequisites: **Docker** + **Docker Compose v2** (`docker compose`, with a space). Nothing else is required on the host.

```bash
git clone https://github.com/shanmu-ss/dsp-project.git
cd dsp-project
cp .env.staging.example .env     # then fill in the required values (see table below)
docker compose -f docker-compose-dev.yml up --build
```

The dev stack builds the API/Streamlit/Airflow images locally and starts **all** services (Postgres, MLflow,
FastAPI, Streamlit, the three Airflow DAGs, Grafana, nginx). First boot takes a few minutes while images build
and Airflow migrates its metadata DB. Services declare health checks and `depends_on: condition: service_healthy`,
so dependents wait until their dependencies are actually ready.

### Minimal `.env`

The dev compose has sensible defaults for ports; the values you must set are:

| Variable | Purpose |
|---|---|
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_PORT` | PostgreSQL credentials (used by API, Airflow, Grafana) |
| `API_PORT`, `STREAMLIT_PORT`, `AIRFLOW_PORT`, `GRAFANA_PORT`, `NGINX_PORT`, `MLFLOW_PORT` | Host port mappings |
| `AIRFLOW_ADMIN_PASSWORD` | Airflow web UI login (`admin` / this value) |
| `AIRFLOW__API__SECRET_KEY` | Airflow API/JWT secret |
| `GRAFANA_ADMIN_PASSWORD` | Grafana admin login (prod compose) |
| `TEAMS_AIRFLOW_DATA_QUALITY_ALERT` | **Data Quality Alerts** Teams channel (ingestion + DAG failures) |
| `TEAMS_MLFLOW_WEBHOOK_URL` | **ML Alerts** Teams channel (drift + promotion). Falls back to `TEAMS_AIRFLOW_DATA_QUALITY_ALERT` if blank |
| `ADMIN_TOKEN` | Enables the Streamlit admin CSV-upload page (set it = `AIRFLOW_ADMIN_PASSWORD`) |

`.env` is git-ignored — never commit it. Use `.env.staging.example` as the template.

---

## Service URLs (local dev)

| Service | URL | Credentials |
|---|---|---|
| Streamlit UI | http://localhost:8501 | — |
| FastAPI (Swagger) | http://localhost:8000/docs | — |
| Airflow UI | http://localhost:8080 | `admin` / `AIRFLOW_ADMIN_PASSWORD` |
| MLflow | http://localhost:5001 | (basic-auth in prod) |
| Grafana | http://localhost:3000 | `admin` / `GRAFANA_ADMIN_PASSWORD` |
| GX Data Docs (nginx) | http://localhost:8088 | — |

```bash
# If you didn't set AIRFLOW_ADMIN_PASSWORD, read the generated one:
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

---

## How the pipeline works

```
                 ┌────────────────────────── Airflow ──────────────────────────┐
 raw_data/  ──▶  ingestion_dag (*/1 min)                                         │
                  read_data → validate_data (Great Expectations)                 │
                              ├─ save_statistics  ─▶ ingestion_statistics (DB)   │
                              ├─ send_alerts      ─▶ Teams (med/high) + Data Docs│
                              └─ split_and_save_data ─▶ good_data/ | bad_data/   │
                                                                                 │
 good_data/ ──▶  prediction_dag (*/2 min)                                        │
                  check_for_new_data (short-circuit/skip if none)               │
                  make_predictions ─▶ POST /batch_predict (single call) ─▶ DB   │
                                                                                 │
 good_data/ ──▶  training_dag (scheduled)                                        │
                  load_data → train_model → save_training_stats →               │
                  evaluate_candidate → promote_to_champion (@champion) →        │
                  ├─ notify_api_reload ─▶ POST /reload-model                     │
                  └─ archive_data ─▶ archived_data/                             │
                 └─────────────────────────────────────────────────────────────┘
        │                          │                              │
        ▼                          ▼                              ▼
  PostgreSQL  ◀── FastAPI ◀── Streamlit          MLflow registry        Grafana
  (predictions,   (/predict, /batch_predict,     models:/GoalScorerModel  (2 dashboards
   stats)          /predict/history,             @champion                 + Teams alerts)
                   /reload-model, /model/info)
```

- **Model loading**: the API loads `models:/GoalScorerModel@champion` from MLflow on startup, and reloads it at
  runtime via `POST /reload-model` (no container restart). It falls back to the bundled file model if MLflow has no champion.
- **Drift baseline**: only the *promoted* model's training stats become the drift baseline the Grafana dashboard compares against.

---

## Key API endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Liveness + model/DB readiness (used by Docker health check) |
| POST | `/predict` | Single prediction (Pydantic-validated) |
| POST | `/batch_predict` | Batch prediction from an uploaded CSV (`scorer,team,opponent`) |
| GET | `/predict/history` | Past predictions, filterable by date range, source, scorer |
| POST | `/reload-model` | Load the current `@champion` from the MLflow registry |
| GET | `/model/info` | Active model name/version + known players/teams |

Full reference with curl examples: [docs/08-api-reference.md](docs/08-api-reference.md).

---

## Monitoring (Grafana)

Two provisioned dashboards (auto-loaded from `grafana/provisioning/`), each with 4+ temporal panels:

1. **Data Quality** — missing values, invalid-range rows, criticality timeline, error distribution, % invalid trend.
2. **Drift & Predictions** — `avg_minute` & `total_goals` drift vs. training baseline (numerical + categorical),
   prediction-class distribution over time, confidence trend, predictions per model version.

Alerts route to two Teams channels via separate contact points:

| Channel | Env var | Alerts |
|---|---|---|
| Data Quality Alerts | `TEAMS_AIRFLOW_DATA_QUALITY_ALERT` | High error rate (>50% invalid), schema error |
| ML Alerts | `TEAMS_MLFLOW_WEBHOOK_URL` | `avg_minute` drift, `total_goals` drift |

---

## CI / CD

| Workflow | Trigger | Does |
|---|---|---|
| `ci.yml` | PR to `main`/`develop` | **flake8** (separate step) + **pytest** (separate jobs) |
| `cd-deploy.yml` | push `develop` / dispatch | build + push GHCR, SSH deploy to server |
| `cd-release.yml` | push `main` | semver bump from conventional commits + GitHub Release |

`pytest` (59 tests) and `flake8` run locally with:

```bash
flake8 api/
cd api && python -m pytest -q
```

---

## Documentation

| # | Guide |
|---|---|
| 0 | [Project Validation & Defense Readiness](docs/PROJECT_VALIDATION.md) — requirement-by-requirement status |
| 1 | [Architecture & Project Structure](docs/01-architecture.md) |
| 2 | [Prerequisites & Setup](docs/02-setup.md) |
| 3 | [Local Development](docs/03-local-development.md) |
| 4 | [Production Deployment](docs/04-production-deployment.md) |
| 5 | [CI/CD Pipeline](docs/05-cicd-pipeline.md) |
| 6 | [Teams Notifications](docs/06-teams-notifications.md) |
| 7 | [Airflow DAGs Reference](docs/07-airflow-dags.md) |
| 8 | [API Endpoints Reference](docs/08-api-reference.md) |
| 9 | [Streamlit UI Reference](docs/09-streamlit-ui.md) |
| 10 | [Git Workflow](docs/10-git-workflow.md) |
| 11 | [Debugging & Troubleshooting](docs/11-debugging.md) |
| 12 | [MLflow Model Lifecycle](docs/12-mlflow-lifecycle.md) |

---

## Common commands

```bash
# Dev stack (build from source — full Defense 2 stack)
docker compose -f docker-compose-dev.yml up --build
docker compose -f docker-compose-dev.yml down          # stop, keep volumes
docker compose -f docker-compose-dev.yml down -v       # stop + WIPE data (careful)

# Airflow
docker exec airflow_scheduler airflow dags list
docker exec airflow_scheduler airflow dags trigger training_dag

# MLflow champion alias (promote / rollback a version)
python airflow/scripts/promote_model.py --list
python airflow/scripts/promote_model.py --promote 3
python airflow/scripts/promote_model.py --rollback

# Database
docker exec -it predictions_db psql -U "$DB_USER" -d "$DB_NAME"
```

> End-to-end smoke test: `python smoke_test.py` (stack must be running). Full troubleshooting: [docs/11-debugging.md](docs/11-debugging.md).
