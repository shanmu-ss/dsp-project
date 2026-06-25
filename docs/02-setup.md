# Prerequisites, Environment Configuration & Services

## Prerequisites

| Tool | Minimum Version | Purpose |
|---|---|---|
| **Git** | 2.x | Source control |
| **Docker Desktop** | 4.x | Container runtime |
| **Docker Compose** | v2 (bundled) | Multi-service orchestration |
| **Docker Hub account** | — | Image registry (production) |
| **GitHub account** | — | Source + CI/CD |
| **Microsoft Teams** | — | Notifications (webhooks) |

> **Windows users:** Docker Desktop with WSL2 backend is required. Ensure WSL2 is enabled and Docker Desktop is running before any `docker compose` commands.

---

## Environment Configuration

### Create the `.env` file

Create a `.env` file in the **project root** (same level as `docker-compose-dev.yml`):

```env
## Docker Hub — your Docker Hub username (used by docker-compose-hub.yml)
DOCKER_USERNAME=your_dockerhub_username

# ── Database ──────────────────────────────────────────────────────────
DB_HOST=database
DB_NAME=predictions_db
DB_USER=postgres
DB_PASSWORD=<postgres_user_password>
DB_PORT=5432

# ── API ───────────────────────────────────────────────────────────────
API_PORT=8000

# ── Streamlit ─────────────────────────────────────────────────────────
STREAMLIT_PORT=8501

# ── Teams Webhook (used by Airflow alert DAG) ─────────────────────────
TEAMS_WEBHOOK_URL=https://your-org.webhook.office.com/webhookb2/...

# ── Airflow Security Keys ─────────────────────────────────────────────
AIRFLOW__CORE__SECRET_KEY=change_this_to_a_random_32char_string
AIRFLOW__CORE__FERNET_KEY=change_this_to_a_valid_fernet_key_base64=
AIRFLOW__API__SECRET_KEY=change_this_to_a_random_32char_string

# ── Airflow Connections ───────────────────────────────────────────────
AIRFLOW_CONN_POSTGRES_DEFAULT=postgresql://postgres:<DB_PASSWORD>@database:5432/predictions_db
```

> **Security:** Never commit `.env` to git. It is already listed in `.gitignore`.

### Dataset

Place `goalscorers.csv` in `api/data/` before your first `docker compose up` (the file is gitignored and is not stored on GitHub).

### Variable Reference

| Variable | Description | Default |
|---|---|---|
| `DOCKER_USERNAME` | Docker Hub username for pulling Hub images | — |
| `DB_HOST` | PostgreSQL hostname (container name on internal network) | `database` |
| `DB_NAME` | Database name | `predictions_db` |
| `DB_USER` | Database user | `postgres` |
| `DB_PASSWORD` | Database password | — |
| `DB_PORT` | Host port mapped to Postgres | `5432` |
| `API_PORT` | Host port mapped to FastAPI | `8000` |
| `STREAMLIT_PORT` | Host port mapped to Streamlit | `8501` |
| `TEAMS_WEBHOOK_URL` | Teams webhook for Airflow data quality alerts | — |
| `AIRFLOW__CORE__SECRET_KEY` | Airflow app secret key (min 32 chars) | — |
| `AIRFLOW__CORE__FERNET_KEY` | Fernet key for encrypted connection strings | — |
| `AIRFLOW__API__SECRET_KEY` | JWT signing key for Airflow 3.x inter-component auth | — |
| `AIRFLOW_CONN_POSTGRES_DEFAULT` | Auto-registered Airflow connection for `postgres_default` | — |

---

## Services & Ports Reference

| Container Name | Image | Host Port | Internal Port | Description |
|---|---|---|---|---|
| `predictions_db` | `postgres:15-alpine` | `5432` | `5432` | PostgreSQL database |
| `predictions_data_init` | `dsp-api` / Hub | — | — | One-time data setup, exits after |
| `predictions_api` | `dsp-api` / Hub | `8000` | `8000` | FastAPI prediction service |
| `predictions_streamlit` | `dsp-streamlit` / Hub | `8501` | `8501` | Streamlit frontend UI |
| `airflow_init` | `dsp-airflow` / Hub | — | — | One-time DB migration, exits after |
| `airflow_webserver` | `dsp-airflow` / Hub | `8080` | `8080` | Airflow UI + REST API |
| `airflow_scheduler` | `dsp-airflow` / Hub | — | — | DAG task scheduler |
| `airflow_dag_processor` | `dsp-airflow` / Hub | — | — | DAG file processor |
| `airflow_setup` | `dsp-airflow` / Hub | — | — | One-time DAG unpause, exits after |

### Service Access URLs

| Service | URL |
|---|---|
| FastAPI docs (Swagger) | http://localhost:8000/docs |
| FastAPI health check | http://localhost:8000/health |
| Streamlit UI | http://localhost:8501 |
| Airflow UI | http://localhost:8080 |

---

*← Back to [README](../README.md)*
