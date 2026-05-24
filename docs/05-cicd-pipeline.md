# Phase 3 — CI/CD Pipeline (GitHub Actions)

The project uses **4 GitHub Actions workflow files** covering CI, CD, and Teams notifications.

---

## Pipeline Overview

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

---

## CI Workflow — `ci.yml`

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

**Step details:**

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

---

## CD Workflow — `cd.yml`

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

---

## Reusable Notification Engine — `teams-notify.yml`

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

---

## Complete CI/CD Setup Procedure

### Step 1 — Configure GitHub Secrets

Go to: `GitHub Repo → Settings → Secrets and variables → Actions → New repository secret`

Add every secret from the table below:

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

#### How to create a Docker Hub access token

1. Log in to [hub.docker.com](https://hub.docker.com)
2. Click your avatar → **Account Settings** → **Security**
3. Click **New Access Token**
4. Name it (e.g. `github-actions`) and set permissions: **Read, Write, Delete**
5. Copy the token → add as `DOCKER_TOKEN` GitHub secret

### Step 2 — Configure Branch Protection Rules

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

### Step 3 — Create Teams Webhooks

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

### Step 4 — Developer workflow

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
#    → Images built and pushed to Docker Hub
#    → Teams receives "Images Pushed" notification

# 6. Pull the latest images on your local machine
docker compose -f docker-compose-hub.yml pull
docker compose -f docker-compose-hub.yml up -d
```

---

*← Back to [README](../README.md)*
