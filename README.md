# DSP Project — Goal Scorer Prediction Platform.

A containerised, production-grade Data Science Platform built with **FastAPI**, **Streamlit**, and **Apache Airflow**, orchestrated with **Docker Compose** and automated through a full **GitHub Actions CI/CD pipeline** with **Microsoft Teams** notifications.

---

## Quick Start

### Local development (build from source)

```bash
git clone https://github.com/<your-org>/dsp-project.git
cd dsp-project
cp .env.example .env          # fill in your values
docker compose -f docker-compose-dev.yml up --build
```

### Production (pull from Docker Hub)

```bash
docker login
docker compose -f docker-compose-hub.yml pull
docker compose -f docker-compose-hub.yml up -d
```

---

## Service URLs

| Service | URL |
|---|---|
| Streamlit UI | http://localhost:8501 |
| FastAPI Swagger | http://localhost:8000/docs |
| Airflow UI | http://localhost:8080 |

```bash
# Retrieve Airflow admin password
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

---

## Architecture

```
Developer Workstation
  git push → GitHub Actions CI/CD
      │
      ├── CI (PR)  → build images → Teams notify
      └── CD (merge) → build + push to Docker Hub → Teams notify

Docker Hub Registry
  shanmuss/dsp-api:latest
  shanmuss/dsp-streamlit:latest
  shanmuss/dsp-airflow:latest
      │
      ▼
Local / Production Stack (docker-compose-hub.yml)

  PostgreSQL :5432
  FastAPI    :8000  ←── Streamlit :8501
      ▲
  Apache Airflow :8080
    ingestion_dag  (every 1 min) — GX validation → good/bad data
    prediction_dag (every 2 min) — batch predict  → PostgreSQL
```

> Full architecture diagram and project structure: [docs/01-architecture.md](docs/01-architecture.md)

---

## Documentation

| # | Guide | Contents |
|---|---|---|
| 1 | [Architecture & Project Structure](docs/01-architecture.md) | System diagram, folder layout, service startup order |
| 2 | [Prerequisites & Setup](docs/02-setup.md) | Tools required, `.env` configuration, all services & ports |
| 3 | [Phase 1 — Local Development](docs/03-local-development.md) | Build from source, code change workflow, raw data refresh |
| 4 | [Phase 2 — Production Deployment](docs/04-production-deployment.md) | Docker Hub pull workflow, image tags, Docker image reference |
| 5 | [Phase 3 — CI/CD Pipeline](docs/05-cicd-pipeline.md) | GitHub Actions workflows, secrets setup, branch protection, developer workflow |
| 6 | [Phase 4 & 5 — Teams & Branch Protection](docs/06-teams-notifications.md) | Notification channels, PR events, merge button states |
| 7 | [Airflow DAGs Reference](docs/07-airflow-dags.md) | ingestion_dag, prediction_dag, GX expectations, data flow |
| 8 | [API Endpoints Reference](docs/08-api-reference.md) | All endpoints, request/response formats, curl examples |
| 9 | [Streamlit UI Reference](docs/09-streamlit-ui.md) | Pages, health indicator, timeout configuration |
| 10 | [Git Workflow & Cheatsheet](docs/10-git-workflow.md) | Branching strategy, commit conventions, common commands |
| 11 | [Logs, Debugging & Troubleshooting](docs/11-debugging.md) | Log commands, known issues, fix procedures |

---

## Key Configuration Files

| File | Purpose |
|---|---|
| `.env` | Local secrets and port configuration — **never commit** |
| `docker-compose-dev.yml` | Local development stack (builds images from source) |
| `docker-compose-hub.yml` | Production stack (pulls images from Docker Hub) |
| `.github/workflows/ci.yml` | CI pipeline — runs on every PR |
| `.github/workflows/cd.yml` | CD pipeline — runs on every push to `develop`/`main` |
| `.github/workflows/pr-notify.yml` | PR lifecycle Teams notifications |
| `.github/workflows/teams-notify.yml` | Reusable Teams notification engine |
| `airflow/dags/ingestion_dag.py` | Data ingestion + GX validation DAG |
| `airflow/dags/prediction_dag.py` | Batch prediction scheduling DAG |
| `api/app/routes/predict.py` | FastAPI prediction endpoints |

---

## GitHub Secrets Required

| Secret | Used by |
|---|---|
| `DOCKER_USERNAME` | `ci.yml`, `cd.yml` |
| `DOCKER_TOKEN` | `cd.yml` |
| `TEAMS_CICD_WEBHOOK_URL` | `ci.yml`, `cd.yml` |
| `TEAMS_GITHUB_WEBHOOK_URL` | `pr-notify.yml` |
| `DB_HOST`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_PORT` | `ci.yml` |
| `API_PORT`, `STREAMLIT_PORT` | `ci.yml` |

> Full setup instructions: [docs/05-cicd-pipeline.md](docs/05-cicd-pipeline.md)

---

## Smoke Test

A script that verifies the full pipeline end-to-end:

```
raw_data → ingestion_dag → ingestion_statistics → good_data → batch_predict → predictions (DB)
```

### Prerequisites

Stack must be running:

```bash
docker compose -f docker-compose-dev.yml up --build
```

Install test dependencies (host machine):

```bash
pip install requests psycopg2-binary
```

### Run

```bash
python smoke_test.py
```

Expected output (all steps green, under 5 minutes):

```
═══════════════════════════════════════════════════════
  DSP Pipeline Smoke Test
═══════════════════════════════════════════════════════

───────────────────────────────────────────────────────
  Step 1 — API health check
───────────────────────────────────────────────────────
  ✓  API is up (http://localhost:8000)

  ...

  ✅  All checks passed  (74.3s)
```

### Configuration

All values default to the `.env` defaults. Override with environment variables if needed:

| Variable           | Default                  | Description                              |
|--------------------|--------------------------|------------------------------------------|
| `API_URL`          | `http://localhost:8000`  | FastAPI base URL                         |
| `DB_HOST`          | `localhost`              | Postgres host                            |
| `DB_PORT`          | `5432`                   | Postgres port                            |
| `DB_NAME`          | `predictions_db`         | Database name                            |
| `DB_USER`          | `postgres`               | Database user                            |
| `DB_PASSWORD`      | `postgres`               | Database password                        |
| `RAW_DATA_DIR`     | `api/data/raw_data`      | Path to raw_data folder (host-side)      |
| `INGESTION_TIMEOUT`| `120`                    | Max seconds to wait for ingestion_dag    |



## Common Commands Reference

```bash
# ── Dev stack ────────────────────────────────────────────────────────
docker compose -f docker-compose-dev.yml up --build          # build & start
docker compose -f docker-compose-dev.yml up --build api -d   # rebuild api only
docker compose -f docker-compose-dev.yml down                 # stop (keep data)
docker compose -f docker-compose-dev.yml down -v              # stop + wipe DB

# ── Hub stack ────────────────────────────────────────────────────────
docker compose -f docker-compose-hub.yml pull                 # pull latest images
docker compose -f docker-compose-hub.yml up -d                # start
docker compose -f docker-compose-hub.yml down                 # stop

# ── Airflow ──────────────────────────────────────────────────────────
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
docker exec airflow_scheduler airflow dags list
docker exec airflow_scheduler airflow dags unpause ingestion_dag
docker exec airflow_scheduler airflow dags trigger prediction_dag

# ── Logs ─────────────────────────────────────────────────────────────
docker compose -f docker-compose-dev.yml logs -f api
docker compose -f docker-compose-dev.yml logs -f airflow-scheduler

# ── Database ─────────────────────────────────────────────────────────
docker exec -it predictions_db psql -U postgres -d predictions_db
```

> Full troubleshooting guide: [docs/11-debugging.md](docs/11-debugging.md)
