# Phase 2 — Production Deployment (Pull from Docker Hub)

Use this after the CD pipeline has successfully built and pushed images to Docker Hub. No local source code builds — images are pulled directly.

---

## Prerequisites

- Docker Desktop is running
- You have a valid `.env` file with `DOCKER_USERNAME` set (see [Setup guide](./02-setup.md))
- The CD pipeline has completed at least once (images exist on Docker Hub)

---

## First-Time Deployment

```bash
# Step 1 — Clone the repository (only needed for compose file and data volumes)
git clone https://github.com/<your-org>/dsp-project.git
cd dsp-project

# Step 2 — Create your .env file with DOCKER_USERNAME set
# (See docs/02-setup.md for all required values)

# Step 3 — Log in to Docker Hub
docker login

# Step 4 — Pull all images from Docker Hub
docker compose -f docker-compose-hub.yml pull

# Step 5 — Start the full stack (no --build flag)
docker compose -f docker-compose-hub.yml up -d
```

---

## Update to Latest Images

After a new CD run pushes updated images:

```bash
# Pull the latest images
docker compose -f docker-compose-hub.yml pull

# Restart all services with the updated images
docker compose -f docker-compose-hub.yml up -d
```

---

## Docker Hub Image URLs

After the CD pipeline runs, images are available at:

```
docker pull <DOCKER_USERNAME>/dsp-api:latest
docker pull <DOCKER_USERNAME>/dsp-api:<branch>-<short-sha>

docker pull <DOCKER_USERNAME>/dsp-streamlit:latest
docker pull <DOCKER_USERNAME>/dsp-streamlit:<branch>-<short-sha>

docker pull <DOCKER_USERNAME>/dsp-airflow:latest
docker pull <DOCKER_USERNAME>/dsp-airflow:<branch>-<short-sha>
```

### Tag naming convention

| Tag | Example | Description |
|---|---|---|
| `:latest` | `dsp-api:latest` | Always updated on every push to `main` or `develop` |
| `:<branch>-<sha>` | `dsp-api:develop-a1b2c3d` | Fully traceable, tied to exact commit |

---

## Docker Images Reference

### Image: `dsp-api`

| Property | Value |
|---|---|
| Base | `python:3.11-slim` |
| Workdir | `/app` |
| Exposed port | `8000` |
| Entrypoint | `uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Key dependencies | FastAPI, Uvicorn, SQLAlchemy, scikit-learn, Pandas, psycopg2 |

### Image: `dsp-streamlit`

| Property | Value |
|---|---|
| Base | `python:3.11-slim` |
| Workdir | `/app` |
| Exposed port | `8501` |
| Entrypoint | `streamlit run app.py --server.port=8501 --server.address=0.0.0.0` |
| Key dependencies | Streamlit, Requests, Pandas |

### Image: `dsp-airflow`

| Property | Value |
|---|---|
| Base | `python:3.11-slim` |
| Workdir | `/opt/airflow` |
| Exposed port | `8080` (webserver only) |
| Key dependencies | apache-airflow, great-expectations, psycopg2, pandas |

### `.dockerignore` exclusion strategy

All three images exclude:

```
**/__pycache__/          # Python bytecode cache
**/*.pyc                 # Compiled Python files
**/.venv/                # Virtual environments
**/tests/                # Test files (not in production images)
**/.env*                 # All secret/env files
**/.git/                 # Git history
**/*.md                  # Documentation
**/.DS_Store             # macOS metadata
**/Thumbs.db             # Windows metadata
**/.vscode/              # IDE config
**/.idea/                # IDE config
```

**Additional `api/.dockerignore` exclusions:**
```
data/splits/             # Generated data (mounted as volume)
data/raw_data/           # Raw input data (mounted as volume)
data/generate_data_errors.py
data/split_data.py
app/train_model.py
```

> These scripts and data directories are **not baked into the image** — they are mounted as Docker volumes at runtime, keeping image size minimal.

---

## Stop the Hub Stack

```bash
# Stop without removing data
docker compose -f docker-compose-hub.yml down

# Stop and wipe the database volume (full reset)
docker compose -f docker-compose-hub.yml down -v
```

---

*← Back to [README](../README.md)*
