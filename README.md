# DSP Project — Goal Scorer Prediction Platform

A containerised, production-grade Data Science Platform built with **FastAPI**, **Streamlit**, and **Apache Airflow**, orchestrated with **Docker Compose** and automated through a full **GitHub Actions CI/CD pipeline** with **Microsoft Teams** notifications.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Project Structure](#2-project-structure)
3. [Prerequisites](#3-prerequisites)
4. [Environment Configuration](#4-environment-configuration)
5. [Services & Ports Reference](#5-services--ports-reference)
6. [Phase 1 — Local Development (Build from Source)](#6-phase-1--local-development-build-from-source)
7. [Phase 2 — Production Deployment (Pull from Docker Hub)](#7-phase-2--production-deployment-pull-from-docker-hub)
8. [Phase 3 — CI/CD Pipeline (GitHub Actions)](#8-phase-3--cicd-pipeline-github-actions)
9. [Phase 4 — Teams Notification System](#9-phase-4--teams-notification-system)
10. [Phase 5 — Branch Protection & Merge Rules](#10-phase-5--branch-protection--merge-rules)
11. [Airflow DAGs Reference](#11-airflow-dags-reference)
12. [API Endpoints Reference](#12-api-endpoints-reference)
13. [Streamlit UI Reference](#13-streamlit-ui-reference)
14. [GitHub Secrets Reference](#14-github-secrets-reference)
15. [Docker Images Reference](#15-docker-images-reference)
16. [Git Workflow & Cheatsheet](#16-git-workflow--cheatsheet)
17. [Logs, Debugging & Maintenance](#17-logs-debugging--maintenance)
18. [Troubleshooting](#18-troubleshooting)

---

## 1. Architecture Overview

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

## 2. Project Structure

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

## 3. Prerequisites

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

## 4. Environment Configuration

### 4.1 Create the `.env` file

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
AIRFLOW__API_AUTH__JWT_SECRET=change_this_to_a_random_32char_string
```

> **Security:** Never commit `.env` to git. It is already listed in `.gitignore`.

### 4.2 Variable Reference

| Variable | Description | Default |
|---|---|---|
| `DOCKER_USERNAME` | Docker Hub username for pulling Hub images | — |
| `DB_HOST` | PostgreSQL hostname (container name on internal network) | `database` |
| `DB_NAME` | Database name | `predictions_db` |
| `DB_USER` | Database user | `postgres` |
| `DB_PASSWORD` | Database password | `postgres_user_password` |
| `DB_PORT` | Host port mapped to Postgres | `5432` |
| `API_PORT` | Host port mapped to FastAPI | `8000` |
| `STREAMLIT_PORT` | Host port mapped to Streamlit | `8501` |
| `TEAMS_WEBHOOK_URL` | Teams webhook for Airflow data alerts | — |
| `AIRFLOW__CORE__SECRET_KEY` | Airflow app secret key (min 32 chars) | — |
| `AIRFLOW__CORE__FERNET_KEY` | Fernet key for encrypted connections | — |
| `AIRFLOW__API_AUTH__JWT_SECRET` | JWT secret for Airflow REST API auth | — |

---

## 5. Services & Ports Reference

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

### Service Access URLs

| Service | URL |
|---|---|
| FastAPI docs (Swagger) | http://localhost:8000/docs |
| FastAPI health check | http://localhost:8000/health |
| Streamlit UI | http://localhost:8501 |
| Airflow UI | http://localhost:8080 |

---

## 6. Phase 1 — Local Development (Build from Source)

Use this when you are developing and want to test your code changes directly by building images locally.

### 6.1 First-time setup

```bash
# 1. Clone the repository
git clone https://github.com/<your-org>/dsp-project.git
cd dsp-project

# 2. Create your .env file (see Section 4)
cp .env.example .env     # or create it manually
# Edit .env with your values

# 3. Build and start all services
docker compose -f docker-compose-dev.yml up --build
```

### 6.2 Service startup order

Docker Compose enforces this dependency chain automatically:

```
database (healthy)
    │
    ├── data-init (completes successfully)
    │       └── api (starts after data-init)
    │               └── streamlit (starts after api)
    │
    └── airflow-init (completes successfully)
            ├── airflow-webserver
            ├── airflow-scheduler
            └── airflow-dag-processor
```

### 6.3 Start in detached mode (background)

```bash
docker compose -f docker-compose-dev.yml up --build -d
```

### 6.4 Rebuild a specific service only

```bash
# Rebuild only the api service
docker compose -f docker-compose-dev.yml up --build api

# Rebuild only streamlit
docker compose -f docker-compose-dev.yml up --build streamlit
```

### 6.5 Stop the stack

```bash
# Stop without removing volumes (preserves database data)
docker compose -f docker-compose-dev.yml down

# Stop AND remove volumes (fresh start — wipes the database)
docker compose -f docker-compose-dev.yml down -v
```

---

## 7. Phase 2 — Production Deployment (Pull from Docker Hub)

Use this after the CD pipeline has successfully built and pushed images to Docker Hub. No local source code builds — images are pulled directly.

### 7.1 Prerequisites

- Docker Desktop is running
- You have a valid `.env` file with `DOCKER_USERNAME` set
- The CD pipeline has completed at least once (images exist on Docker Hub)

### 7.2 First-time deployment

```bash
# Step 1 — Clone the repository (only needed for the compose file and data volumes)
git clone https://github.com/<your-org>/dsp-project.git
cd dsp-project

# Step 2 — Create your .env file with DOCKER_USERNAME set
# (see Section 4 — all values are required)

# Step 3 — Log in to Docker Hub
docker login

# Step 4 — Pull all images from Docker Hub
docker compose -f docker-compose-hub.yml pull

# Step 5 — Start the full stack (no --build flag)
docker compose -f docker-compose-hub.yml up -d
```

### 7.3 Update to the latest images (after a new CD run)

```bash
# Pull the latest images pushed by the CD pipeline
docker compose -f docker-compose-hub.yml pull

# Restart all services with the updated images
docker compose -f docker-compose-hub.yml up -d
```

### 7.4 Docker Hub image URLs

After the CD pipeline runs, your images are available at:

```
docker pull <DOCKER_USERNAME>/dsp-api:latest
docker pull <DOCKER_USERNAME>/dsp-api:<branch>-<short-sha>

docker pull <DOCKER_USERNAME>/dsp-streamlit:latest
docker pull <DOCKER_USERNAME>/dsp-streamlit:<branch>-<short-sha>

docker pull <DOCKER_USERNAME>/dsp-airflow:latest
docker pull <DOCKER_USERNAME>/dsp-airflow:<branch>-<short-sha>
```

**Tag naming convention:**

| Tag | Example | Description |
|---|---|---|
| `:latest` | `dsp-api:latest` | Always updated on every push to `main` or `develop` |
| `:<branch>-<sha>` | `dsp-api:develop-a1b2c3d` | Fully traceable, tied to exact commit |

### 7.5 Stop the Hub stack

```bash
# Stop without removing data
docker compose -f docker-compose-hub.yml down

# Stop and wipe the database volume (full reset)
docker compose -f docker-compose-hub.yml down -v
```

---

## 8. Phase 3 — CI/CD Pipeline (GitHub Actions)

The project uses **4 GitHub Actions workflow files** covering CI, CD, and Teams notifications.

### 8.1 Pipeline Overview

```
┌──────────────────────────────────────────────────────────────┐
│  TRIGGER: Pull Request → develop or main                     │
│                                                              │
│  ci.yml                                                      │
│  ┌────────────────────────────────────────────────────────┐  │
│  │ notify-build-start ──► build-docker ──► notify-result  │  │
│  │ (Teams: "Build Started")  (build 3    (Teams: "Passed  │  │
│  │                           images)      or Failed")      │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│  TRIGGER: Push / Merge → develop or main                     │
│                                                              │
│  cd.yml                                                      │
│  ┌────────────────────────────────────────────────────────┐  │
│  │ notify-deploy-start ──► push-images ──► notify-result  │  │
│  │ (Teams: "Deploy       (build+push 3   (Teams: "Images  │  │
│  │  Starting")           images to Hub)   Pushed/Failed") │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│  TRIGGER: Any PR state change (open/close/review/merge...)   │
│                                                              │
│  pr-notify.yml                                               │
│  ┌────────────────────────────────────────────────────────┐  │
│  │ determine-event-metadata ──► send PR card to Teams     │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘
```

### 8.2 CI Workflow — `ci.yml`

**File:** `.github/workflows/ci.yml`

**Trigger:** Every pull request targeting `develop` or `main`

**Purpose:** Validate that all Docker images build successfully before a PR can be merged.

**Job Flow:**

```
notify-build-start
    │
    ▼
build-docker
    ├── Create .env from GitHub Secrets
    ├── docker build ./api        → dsp-api
    ├── docker build ./streamlit  → dsp-streamlit
    └── docker build ./airflow    → dsp-airflow
    │
    ▼
notify-build-result  (always runs, even if build failed)
```

**What it does per step:**

| Step | Details |
|---|---|
| `notify-build-start` | Posts "🔨 Docker Build Started" card to Teams CI/CD channel |
| `Create .env` | Writes `.env` from GitHub Secrets for the build context |
| `Build API image` | `docker build -t dsp-api ./api` with `continue-on-error: true` |
| `Build Streamlit image` | `docker build -t dsp-streamlit ./streamlit` |
| `Build Airflow image` | `docker build -t dsp-airflow ./airflow` |
| `Propagate failures` | Fails the job if ANY image failed — ensures accurate status reporting |
| `notify-build-result` | Posts per-image build result (✅/❌) to Teams |

**Branch context reported in Teams:**
- Source branch (the PR branch)
- Target branch (develop or main)
- PR number and title
- Commit SHA
- Actor (who opened the PR)

### 8.3 CD Workflow — `cd.yml`

**File:** `.github/workflows/cd.yml`

**Trigger:** Every push/merge to `develop` or `main`

**Purpose:** Build all Docker images and push them to Docker Hub with dual tags (`:latest` and `:<branch>-<sha>`).

**Job Flow:**

```
notify-deploy-start
    │
    ▼
push-images
    ├── Compute short SHA + versioned tags
    ├── docker login to Docker Hub
    ├── Build & push dsp-api      (2 tags: :latest + :<branch>-<sha>)
    ├── Build & push dsp-streamlit (2 tags)
    └── Build & push dsp-airflow  (2 tags)
    │
    ▼
notify-deploy-result  (always runs — sends per-image push status)
```

**Image tags produced per run:**

```
<DOCKER_USERNAME>/dsp-api:latest
<DOCKER_USERNAME>/dsp-api:develop-a1b2c3d

<DOCKER_USERNAME>/dsp-streamlit:latest
<DOCKER_USERNAME>/dsp-streamlit:develop-a1b2c3d

<DOCKER_USERNAME>/dsp-airflow:latest
<DOCKER_USERNAME>/dsp-airflow:develop-a1b2c3d
```

**Teams notification includes:**
- Branch that triggered the push
- Commit SHA and message
- Per-image push status (dsp-api, dsp-streamlit, dsp-airflow)
- Docker Hub tag URLs for each image
- Direct link to the GitHub Actions run

### 8.4 Reusable Notification Engine — `teams-notify.yml`

**File:** `.github/workflows/teams-notify.yml`

**Type:** `workflow_call` (reusable — called by `ci.yml` and `cd.yml`)

**Inputs accepted:**

| Input | Required | Description |
|---|---|---|
| `card_title` | Yes | Headline of the Teams card |
| `status` | Yes | `started`, `success`, `failure`, `merged`, `closed`, `approved` |
| `card_color` | Yes | Hex color (no `#`) for visual context |
| `branch` | Yes | Source branch name |
| `target_branch` | No | Target branch (blank for push events) |
| `actor` | Yes | GitHub username who triggered the run |
| `repo` | Yes | `owner/repo` string |
| `short_sha` | Yes | Commit SHA (truncated to 7 chars in Python) |
| `commit_message` | Yes | First line of commit message or PR title |
| `run_url` | Yes | Direct link to the GitHub Actions run |
| `details_json` | No | Extra facts as JSON: `[{"key":"K","value":"V"}]` |
| `extra_button_title` | No | Label for optional second action button |
| `extra_button_url` | No | URL for optional second action button |

**Secret required:** `WEBHOOK_URL` (passed by the calling workflow)

### 8.5 Complete CI/CD Setup Procedure

#### Step 1 — Configure GitHub Secrets

Go to: `GitHub Repo → Settings → Secrets and variables → Actions → New repository secret`

Add every secret listed in [Section 14](#14-github-secrets-reference).

#### Step 2 — Configure Branch Protection Rules

Go to: `GitHub Repo → Settings → Branches → Add branch ruleset`

Set up for **both** `develop` and `main`:

| Setting | Value |
|---|---|
| Branch name pattern | `develop` (repeat for `main`) |
| Require a pull request before merging | ✅ Enabled |
| Require status checks to pass | ✅ Enabled |
| Require branches to be up to date | ✅ Enabled |
| Do not allow bypassing | ✅ Enabled |

**Required status checks to add** (search by exact name):
```
CI / Build Docker Images
CI / Notify — Build Result
CI / Notify — Build Starting / Post Teams Card
PR Lifecycle — Teams Notifications / Notify Teams — PR Event
```

> **Result:** The "Merge pull request" button is **greyed out and disabled** while any check is still running. It only activates when **all 4 checks are green**.

#### Step 3 — Create Teams Webhooks

For each Teams channel, add an **Incoming Webhook connector**:

1. Go to Teams channel → `···` → `Connectors`
2. Search for **Incoming Webhook** → Configure
3. Give it a name (e.g. `GitHub CI/CD`) → Copy the URL
4. Add the URL to GitHub Secrets

**Webhook mapping:**

| GitHub Secret | Teams Channel | Used by |
|---|---|---|
| `TEAMS_CICD_WEBHOOK_URL` | CI/CD Pipeline channel | `ci.yml`, `cd.yml` |
| `TEAMS_GITHUB_WEBHOOK_URL` | GitHub Events channel | `pr-notify.yml` |
| `TEAMS_WEBHOOK_URL` | App Alerts channel | Airflow DAGs |

#### Step 4 — Developer workflow

```bash
# 1. Create a feature branch from develop
git checkout develop
git pull origin develop
git checkout -b feature/my-feature

# 2. Make changes, then commit
git add .
git commit -m "feat: add my feature"

# 3. Push the branch
git push --set-upstream origin feature/my-feature

# 4. Open a Pull Request → develop on GitHub
#    CI pipeline triggers automatically
#    → Teams receives "Build Started" notification
#    → Images are built (no push)
#    → Teams receives "Build Passed/Failed" notification

# 5. All checks pass → PR is mergeable → Merge the PR
#    CD pipeline triggers automatically
#    → Teams receives "Deployment Started" notification
#    → Images built and pushed to Docker Hub with :latest and :<branch>-<sha>
#    → Teams receives "Images Pushed" notification

# 6. Pull the latest images on your local machine
docker compose -f docker-compose-hub.yml pull
docker compose -f docker-compose-hub.yml up -d
```

---

## 9. Phase 4 — Teams Notification System

### 9.1 Three notification channels

| Channel | Secret Key | Events |
|---|---|---|
| **CI/CD Pipeline** | `TEAMS_CICD_WEBHOOK_URL` | Docker build start/result, deployment start/result |
| **GitHub Events** | `TEAMS_GITHUB_WEBHOOK_URL` | PR opened, updated, reviewed, merged, closed |
| **App Alerts** | `TEAMS_WEBHOOK_URL` | Airflow data quality alerts (medium/high criticality) |

### 9.2 PR lifecycle events handled

| GitHub Event | Teams Card Title |
|---|---|
| PR opened (regular) | 🔔 Pull Request Opened |
| PR opened (draft) | 📝 Draft PR Opened |
| New commits pushed to PR | 🔄 PR Updated — New Commits Pushed |
| Review requested | 👀 Code Review Requested |
| PR marked ready for review | 👀 PR Ready for Review |
| Review approved | ✅ PR Approved |
| Changes requested | 🔁 Changes Requested |
| Review comment submitted | 💬 Review Comment Submitted |
| PR merged | 🎉 Pull Request Merged |
| PR closed (not merged) | 🚪 Pull Request Closed (Not Merged) |

### 9.3 Information included in every Teams card

Every card includes:
- Repository name
- Branch (source → target for PRs)
- Actor / PR author / reviewer
- Commit SHA (7-char short form)
- PR number and title
- Changed files count, additions/deletions (PR events)
- Merge commit SHA and merged-by user (merge events)
- Direct action buttons linking back to GitHub

---

## 10. Phase 5 — Branch Protection & Merge Rules

### 10.1 Why branch protection is required

Without branch protection:
- Developers can merge broken code directly into `develop` or `main`
- The "Merge pull request" button is always active, even during failing checks
- There is no gate preventing bad images from being pushed to Docker Hub

### 10.2 Full branch protection setup

Navigate to: `Repo → Settings → Branches → Add classic branch protection rule`

**For `develop` branch:**

```
Branch name pattern: develop

☑ Require a pull request before merging
  ☑ Require approvals: 1 (recommended)
  ☑ Dismiss stale pull request approvals when new commits are pushed

☑ Require status checks to pass before merging
  ☑ Require branches to be up to date before merging

  Status checks to require:
  → CI / Build Docker Images
  → CI / Notify — Build Result
  → CI / Notify — Build Starting / Post Teams Card
  → PR Lifecycle — Teams Notifications / Notify Teams — PR Event

☑ Do not allow bypassing the above settings
```

Repeat identically for the `main` branch.

### 10.3 Merge button states

| State | Button |
|---|---|
| Checks still running | ⬜ Greyed out — disabled |
| Any check failed | 🔴 Blocked |
| All checks passed, up to date | 🟢 "Merge pull request" active |

---

## 11. Airflow DAGs Reference

Access the Airflow UI at: **http://localhost:8080**

Default credentials:
```
Username: admin
Password: (retrieve with command below)
```

```bash
# Retrieve generated admin password
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

### 11.1 ingestion_dag — Data Ingestion & Validation

| Property | Value |
|---|---|
| DAG ID | `ingestion_dag` |
| Schedule | Every 1 minute (`* * * * *`) |
| Purpose | Reads raw CSVs, validates with Great Expectations, routes to good/bad data |

**Task flow:**

```
read_data (ShortCircuit)
    │
    ▼
validate_data
    │
    ▼
save_statistics
    │
    ├── send_alerts  (if criticality ≥ medium)
    │
    └── split_and_save_data
```

**Validation rules (Great Expectations):**

| # | Expectation | Column |
|---|---|---|
| 1 | Column exists | `date` |
| 2 | Column exists | `scorer` |
| 3 | Not null | `date` |
| 4 | Not null | `home_team` |
| 5 | Value in set `[True, False]` | `own_goal` |
| 6 | Value in set `[True, False]` | `penalty` |
| 7 | Between 0 and 120 | `minute` |

**Criticality levels:**

| Level | Trigger | Teams Alert |
|---|---|---|
| `none` | All expectations pass | No |
| `low` | < 10% rows fail | No |
| `medium` | 10–50% rows fail | Yes |
| `high` | > 50% rows fail | Yes |

**Data routing:**
- Valid rows → `api/data/splits/good_data/`
- Invalid rows → `api/data/splits/bad_data/`

**Great Expectations Data Docs:**
```
airflow/gx/gx/uncommitted/data_docs/local_site/index.html
```

### 11.2 prediction_dag — Batch Prediction Scheduling

| Property | Value |
|---|---|
| DAG ID | `prediction_dag` |
| Schedule | Every 2 minutes (`*/2 * * * *`) |
| Max active runs | 1 |
| Purpose | Picks up new data files and sends to `/batch_predict` API endpoint |

**Task flow:**

```
check_for_new_data (ShortCircuit)
    │
    ▼
make_predictions
```

### 11.3 DAG management commands

```bash
# Unpause ingestion_dag (required on first run)
docker exec airflow_scheduler airflow dags unpause ingestion_dag

# Unpause prediction_dag
docker exec airflow_scheduler airflow dags unpause prediction_dag

# List all DAGs
docker exec airflow_scheduler airflow dags list

# Trigger a DAG manually
docker exec airflow_scheduler airflow dags trigger ingestion_dag

# Check DAG run status
docker exec airflow_scheduler airflow dags list-runs -d ingestion_dag
```

---

## 12. API Endpoints Reference

Base URL: `http://localhost:8000`

Interactive docs: `http://localhost:8000/docs`

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service health check, DB connectivity, model load status |
| `GET` | `/players` | List all available player names |
| `POST` | `/predict` | Single prediction: scorer, team, opponent |
| `POST` | `/batch_predict` | Batch prediction: upload CSV file |
| `GET` | `/predict/history` | Query past predictions with optional date/player filters |

### Example single prediction request

```bash
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"scorer": "Messi", "team": "Argentina", "opponent": "France"}'
```

### Example batch prediction

```bash
curl -X POST http://localhost:8000/batch_predict \
  -F "file=@your_data.csv"
```

---

## 13. Streamlit UI Reference

URL: `http://localhost:8501`

### Pages

**📊 Make Prediction**
- Single prediction form: select scorer, team, opponent from dropdowns
- Batch prediction: upload a CSV file, preview the data, get results
- Results show predicted outcome with downloadable results table

**📜 Past Predictions**
- Query historical predictions stored in PostgreSQL
- Filter by date range and player name
- Visualisations: bar charts, tables
- Download filtered results as CSV

### API health indicator

The sidebar shows a live status indicator:
- 🟢 Connected — API is responding
- 🔴 Disconnected — API is unavailable

---

## 14. GitHub Secrets Reference

Navigate to: `GitHub Repo → Settings → Secrets and variables → Actions`

Add each of the following as **Repository secrets**:

| Secret Name | Value | Used in Workflow |
|---|---|---|
| `DOCKER_USERNAME` | Your Docker Hub username | `ci.yml`, `cd.yml` |
| `DOCKER_TOKEN` | Docker Hub access token (not password) | `cd.yml` |
| `TEAMS_CICD_WEBHOOK_URL` | Teams webhook — CI/CD channel | `ci.yml`, `cd.yml` |
| `TEAMS_GITHUB_WEBHOOK_URL` | Teams webhook — GitHub Events channel | `pr-notify.yml` |
| `DB_HOST` | `database` | `ci.yml` |
| `DB_NAME` | `predictions_db` | `ci.yml` |
| `DB_USER` | `postgres` | `ci.yml` |
| `DB_PASSWORD` | Your chosen DB password | `ci.yml` |
| `DB_PORT` | `5432` | `ci.yml` |
| `API_PORT` | `8000` | `ci.yml` |
| `STREAMLIT_PORT` | `8501` | `ci.yml` |

### How to create a Docker Hub access token

1. Log in to [hub.docker.com](https://hub.docker.com)
2. Click your avatar → **Account Settings** → **Security**
3. Click **New Access Token**
4. Give it a name (e.g. `github-actions`)
5. Set permissions: **Read, Write, Delete**
6. Copy the token → add as `DOCKER_TOKEN` GitHub secret

---

## 15. Docker Images Reference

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

## 16. Git Workflow & Cheatsheet

### Recommended branching strategy

```
main          ← production-ready, protected
  └── develop ← integration branch, protected
        └── feature/my-feature   ← your work branch
        └── fix/bug-name
        └── chore/update-deps
```

### Daily workflow

```bash
# Start new work
git checkout develop
git pull origin develop
git checkout -b feature/my-feature

# Work, then commit
git add api/app/routes/predict.py          # Stage specific files (never git add -A blindly)
git commit -m "feat: add confidence score to predictions"

# Push and open PR
git push --set-upstream origin feature/my-feature
# → Open PR on GitHub: feature/my-feature → develop
# → CI pipeline runs automatically
# → All 4 checks must pass before merge is allowed
```

### Common git commands

```bash
# Check status of working tree
git status

# View changes before staging
git diff

# View recent commits
git log --oneline -10

# Switch to an existing branch
git checkout develop

# Pull latest from remote
git pull origin develop

# View all branches (local + remote)
git branch -a

# Delete a local branch after merge
git branch -d feature/my-feature

# View what's in staging area
git diff --cached
```

---

## 17. Logs, Debugging & Maintenance

### View logs for all services

```bash
# Dev stack
docker compose -f docker-compose-dev.yml logs

# Hub stack
docker compose -f docker-compose-hub.yml logs

# Follow logs in real-time
docker compose -f docker-compose-dev.yml logs -f

# Logs for a specific service
docker compose -f docker-compose-dev.yml logs api
docker compose -f docker-compose-dev.yml logs streamlit
docker compose -f docker-compose-dev.yml logs airflow-webserver
docker compose -f docker-compose-dev.yml logs airflow-scheduler
```

### Check running containers

```bash
docker ps
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

### Exec into a running container

```bash
# API container shell
docker exec -it predictions_api bash

# Check database directly
docker exec -it predictions_db psql -U postgres -d predictions_db

# Airflow scheduler shell
docker exec -it airflow_scheduler bash
```

### Data management

```bash
# Refresh raw data for Airflow ingestion (repopulates api/raw_data/)
docker exec predictions_data_init python /app/data/generate_data_errors.py

# View prediction history in DB
docker exec -it predictions_db psql -U postgres -d predictions_db -c \
  "SELECT * FROM predictions ORDER BY created_at DESC LIMIT 10;"

# View ingestion statistics
docker exec -it predictions_db psql -U postgres -d predictions_db -c \
  "SELECT * FROM ingestion_statistics ORDER BY run_timestamp DESC LIMIT 10;"
```

### Airflow credential retrieval

```bash
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

---

## 18. Troubleshooting

### Container fails to start — port already in use

```bash
# Find what is using port 8000
netstat -ano | findstr :8000        # Windows
lsof -i :8000                       # macOS/Linux

# Kill the process or change the port in .env:
API_PORT=8001
```

### `data-init` container exits with error

The `data-init` container runs once and must complete before `api` starts. Common causes:

| Symptom | Fix |
|---|---|
| `database` not yet healthy | Wait — healthcheck retries up to 10 times |
| Missing `api/raw_data/` folder | `mkdir api/raw_data` in project root |
| Missing `api/data/` folder | `mkdir api/data` in project root |

### `airflow-init` never completes

```bash
# Check its exit logs
docker compose -f docker-compose-dev.yml logs airflow-init

# Common fix: wipe volumes and restart
docker compose -f docker-compose-dev.yml down -v
docker compose -f docker-compose-dev.yml up --build
```

### API returns 503 or cannot connect

```bash
# Verify API is running
curl http://localhost:8000/health

# Check API logs
docker compose logs api

# Restart only the API
docker compose -f docker-compose-dev.yml restart api
```

### Streamlit shows "Cannot connect to API"

- Check that `predictions_api` container is running: `docker ps`
- Verify `API_URL=http://api:8000` is set in the streamlit service environment
- Both containers must be on the same `app_network`

### CD pipeline fails — Docker Hub push rejected

| Cause | Fix |
|---|---|
| `DOCKER_TOKEN` expired | Create a new token on Docker Hub, update the secret |
| `DOCKER_USERNAME` typo | Verify the secret value matches your Docker Hub username exactly |
| Rate limit | Docker Hub free tier has push limits — wait or upgrade plan |

### Teams notifications not arriving

| Cause | Fix |
|---|---|
| Wrong secret name | Check the secret name matches exactly (case-sensitive) |
| Webhook URL expired | Regenerate the webhook in Teams, update GitHub secret |
| Teams connector removed | Re-add Incoming Webhook connector to the channel |

### Branch protection — merge still allowed during checks

- Ensure the **exact job names** are added as required status checks (copy from the Actions tab)
- Verify "Require status checks to pass" is enabled, not just "Require a pull request"
- Refresh the PR page after enabling branch protection

---
