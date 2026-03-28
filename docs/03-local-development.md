# Phase 1 — Local Development (Build from Source)

Use this when you are developing and want to test code changes by building images locally. No Docker Hub account required.

---

## First-Time Setup

```bash
# 1. Clone the repository
git clone https://github.com/<your-org>/dsp-project.git
cd dsp-project

# 2. Create your .env file (see Setup guide)
cp .env.example .env     # or create it manually
# Edit .env with your values

# 3. Build and start all services
docker compose -f docker-compose-dev.yml up --build
```

---

## What Happens on First Start

The `data-init` one-shot container runs automatically and:

1. Creates the `/app/data/raw_data/` directory
2. Runs `split_data.py` — splits `goalscorers.csv` into multiple smaller CSV files
3. Runs `generate_data_errors.py` — intentionally corrupts ~50% of those files (simulates real-world data quality issues)
4. Moves all split files into `/app/data/raw_data/` for Airflow to consume

The `airflow-setup` one-shot container then:

1. Waits until `ingestion_dag` is registered by the DAG processor
2. Unpauses `ingestion_dag` and `prediction_dag` automatically
3. Exits

---

## Common Commands

### Start in detached mode (background)

```bash
docker compose -f docker-compose-dev.yml up --build -d
```

### Rebuild a specific service only

```bash
# Rebuild only the api service
docker compose -f docker-compose-dev.yml up --build api

# Rebuild only streamlit
docker compose -f docker-compose-dev.yml up --build streamlit

# Rebuild only airflow
docker compose -f docker-compose-dev.yml up --build airflow-webserver
```

### Stop the stack

```bash
# Stop without removing volumes (preserves database data)
docker compose -f docker-compose-dev.yml down

# Stop AND remove volumes (fresh start — wipes the database)
docker compose -f docker-compose-dev.yml down -v
```

---

## Development Workflow — Code Changes

> **Important:** When modifying Python code in `api/app/`, `streamlit/`, or `airflow/dags/`, you **must rebuild the image** — code is baked into the Docker image at build time, not hot-reloaded.

```bash
# After editing API code
docker compose -f docker-compose-dev.yml up --build api -d

# After editing Streamlit code
docker compose -f docker-compose-dev.yml up --build streamlit -d

# After editing a DAG
docker compose -f docker-compose-dev.yml up --build airflow-scheduler airflow-dag-processor -d
```

**Exception:** Files mounted as volumes (`api/data/`, `api/raw_data/`) are live-updated without a rebuild.

---

## Retrieve Airflow Admin Password

```bash
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

Log in at: http://localhost:8080 (username: `admin`)

---

## Manually Repopulate Raw Data

If raw data runs out and Airflow DAGs start short-circuiting:

```bash
# Re-run data generation (runs inside the already-built api container)
docker exec predictions_api sh -c "
  python /app/data/split_data.py --input /app/data/goalscorers.csv --output-dir /app/raw_data &&
  python /app/data/generate_data_errors.py --input-dir /app/raw_data &&
  mv /app/raw_data/* /app/data/raw_data/
"
```

---

*← Back to [README](../README.md)*
