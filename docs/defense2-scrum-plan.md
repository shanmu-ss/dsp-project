# Defense 2 — SCRUM Plan & Implementation Guide

> **Project**: DSP Goal Scorer Prediction Platform  
> **Repo**: [shanmu-ss/dsp-project](https://github.com/shanmu-ss/dsp-project)  
> **GitHub Project**: Defense 2  
> **Sprint Duration**: 1 week per sprint (3 sprints total)

---

## Team & Contribution Summary

| Member | GitHub Handle | Commits | Core Strength |
|---|---|---|---|
| **shanmu** | `shanmu-ss` | 28 | CI/CD, GitHub Actions, Docker pipeline, flake8, README |
| **Yomi** | Yomi | 34 | Airflow DAGs, Streamlit, Docker Compose, data scripts |
| **Sangeetha Radjavel** | Sangeetha Radjavel | 10 | Airflow tasks (save_statistics, send_alerts), GX Data Docs, Airflow Docker |
| **ilivegod** | `ilivegod` | 11 | FastAPI fixes, Great Expectations validate_data, async/sync correctness, DB patterns |

---

## Defense 2 — Component Checklist

```
[ ] 1.  MLflow server container (Docker)
[ ] 2.  Docker Compose updates — MLflow + Grafana + nginx
[ ] 3.  Training DAG — 7 tasks:
         load_data → train_model → save_training_stats → evaluate_candidate
         → promote_to_champion → notify_api_reload + archive_data (parallel)
[ ] 4.  API /reload-model endpoint
[ ] 5.  model_loader.py — load via models:/GoalScorerModel@champion
[ ] 6.  DB training_stats table (drift baseline schema)
[ ] 7.  nginx — serve GX Data Docs HTML at http://localhost:8088
[ ] 8.  Grafana Dashboard 1 — Data quality (4+ panels, temporal, thresholds)
[ ] 9.  Grafana Dashboard 2 — Drift & predictions (4+ panels)
[ ] 10. Grafana Alerts — 2+ per dashboard → correct Teams channel
[ ] 11. CD pipeline — GitHub Release on merge to main (semver)
[ ] 12. Defense 1 regression — all existing features still green
```

---

## Critical Path

```
[shanmu]  Docker Compose (1.2)
               │
               ├── [Yomi]      train_model (1.4) ──► evaluate (2.3) ──► promote (2.4)
               │                                                              │
               │                                     [Sangeetha] save_stats (2.5)
               │                                                              │
               └── [ilivegod]  DB table (1.7) ◄────────────────────────────-┘
                        │
               [ilivegod] load_from_mlflow (2.7) ◄── @champion alias set by Yomi
                        │
               [ilivegod] Dashboard 2 drift panels ◄── training_stats rows exist
               [Sangeetha] Dashboard 1 ◄── ingestion_statistics (already populated)
               [Sangeetha] Alerts ◄── both dashboards exist + have data
```

**Key integration agreement before Sprint 2**: `training_stats` column names must be agreed between Sangeetha (writes) and ilivegod (reads for dashboard) before Sprint 2 day 1.

---

## Sprint 1 — Infrastructure Foundation

> **Goal**: All new Docker services running locally. DB schema extended. CD pipeline skeleton ready.  
> **Definition of Done**: `docker compose up` brings up MLflow (:5001), Grafana (:3000), nginx (:8088), and all Defense 1 services without errors.

---

### shanmu — CD Pipeline + Docker Compose Orchestration

#### Story 1.1 — CD Pipeline: Automated GitHub Release
- **Branch**: `feature/cd-release`  
- **Points**: 5  
- **Assignee**: shanmu  

**Tasks**:
- Create `.github/workflows/cd-release.yml`
- Trigger: push to `main`
- Auto-bump semver tag (patch default; `feat:` → minor; `BREAKING CHANGE:` → major)
- Create GitHub Release via `gh release create $TAG --generate-notes`
- Defense 1 baseline = `v1.0.0`, Defense 2 milestone = `v2.0.0`

**Acceptance Criteria**:
- [ ] Merging a PR to `main` automatically creates a GitHub Release with version tag
- [ ] Release notes include commit messages since last tag
- [ ] Semantic version increments correctly based on commit prefix

---

#### Story 1.2 — Docker Compose: Add MLflow + Grafana + nginx
- **Branch**: `feature/docker-defense2`  
- **Points**: 5  
- **Assignee**: shanmu  

**Tasks**:
- Add `mlflow` service:
  - Image: `ghcr.io/mlflow/mlflow`
  - Port: `5001:5001`
  - Backend store: `postgresql://postgres:postgres@database:5432/mlflow_db`
  - Artifact root: `/mlflow/artifacts` (volume: `mlflow_artifacts`)
  - Health check: `curl -f http://localhost:5001/health`
- Add `grafana` service:
  - Image: `grafana/grafana:latest`
  - Port: `3000:3000`
  - Volumes: `./grafana/provisioning:/etc/grafana/provisioning`, `grafana_data:/var/lib/grafana`
  - Env: `GF_SECURITY_ADMIN_PASSWORD=admin`
- Add `nginx` service (see Sangeetha Story 1.5)
- Add named volumes: `mlflow_artifacts`, `grafana_data`
- Update `.env.example` with `MLFLOW_TRACKING_URI=http://mlflow:5001`

**Acceptance Criteria**:
- [ ] MLflow UI accessible at `http://localhost:5001`
- [ ] Grafana UI accessible at `http://localhost:3000`
- [ ] All Defense 1 services still healthy
- [ ] `docker compose up` succeeds on a fresh clone

---

### Yomi — Training DAG Scaffold + train_model

#### Story 1.3 — Training DAG: scaffold + `load_data` task
- **Branch**: `feature/training-dag`  
- **Points**: 5  
- **Assignee**: Yomi  

**Tasks**:
- Create `airflow/dags/training_dag.py`
- Schedule: `*/30 * * * *` (every 30 minutes, configurable via Airflow Variable)
- `@task.short_circuit` `load_data()`:
  - Load `training_last_run_files` Variable (set of filenames used in last training)
  - Scan `good_data/` for CSVs not in `training_last_run_files`
  - If count < 10 files (100 rows threshold): return `False` → skip DAG
  - Return list of new file paths via XCom

**Acceptance Criteria**:
- [ ] DAG appears in Airflow UI
- [ ] With < 10 new files: DAG run is skipped
- [ ] With ≥ 10 new files: `load_data` returns file list and DAG continues

---

#### Story 1.4 — Training DAG: `train_model` task (MLflow logging)
- **Branch**: `feature/training-dag`  
- **Points**: 8  
- **Assignee**: Yomi  

**Tasks**:
- Read all CSVs from `load_data` XCom, concatenate into DataFrame
- Replicate feature engineering from `api/app/data_split.py`
- Train `RandomForestClassifier(n_estimators=100, random_state=42)`
- Open MLflow run and log:
  - Params: `n_estimators`, `random_state`, `train_rows`, `test_rows`
  - Metrics: `accuracy`, `f1_macro`, `inference_time_ms`
  - Model: `mlflow.sklearn.log_model(clf, "model", registered_model_name="GoalScorerModel")`
  - Artifacts: `le_scorer.pkl`, `le_team.pkl`, `player_lookup.json`, `team_lookup.json`, `meta.json`
- XCom output: `run_id`, `model_version`, `accuracy`, `f1_macro`, `inference_time_ms`

**Acceptance Criteria**:
- [ ] MLflow UI shows new run with all logged params and metrics
- [ ] Model registered as `GoalScorerModel` in MLflow registry
- [ ] All encoder and lookup artifacts uploaded alongside the model

---

### Sangeetha Radjavel — nginx + Grafana Datasource

#### Story 1.5 — nginx: Serve GX Data Docs
- **Branch**: `feature/nginx-datadocs`  
- **Points**: 3  
- **Assignee**: Sangeetha Radjavel  

**Tasks**:
- Create `nginx/nginx.conf`:
  ```nginx
  server {
      listen 8088;
      root /usr/share/nginx/html/data_docs;
      location / { autoindex on; }
  }
  ```
- Docker Compose service: `nginx:alpine`, port `8088:8088`
- Bind-mount: `./airflow/gx/uncommitted/data_docs/local_site:/usr/share/nginx/html/data_docs:ro`
- Update `ingestion_dag.py` `send_alerts` task: Teams notification now includes `http://localhost:8088/index.html` as clickable link

**Acceptance Criteria**:
- [ ] `http://localhost:8088/index.html` renders GX Data Docs HTML report in browser
- [ ] Teams alert for medium/high criticality contains a clickable `http://localhost:8088` URL

---

#### Story 1.6 — Grafana: Datasource + Dashboard Provisioning Setup
- **Branch**: `feature/grafana-setup`  
- **Points**: 3  
- **Assignee**: Sangeetha Radjavel  

**Tasks**:
- Create `grafana/provisioning/datasources/postgres.yml`:
  ```yaml
  apiVersion: 1
  datasources:
    - name: PostgreSQL
      type: postgres
      url: database:5432
      database: predictions_db
      user: postgres
      secureJsonData:
        password: postgres
      jsonData:
        sslmode: disable
        postgresVersion: 1500
  ```
- Create `grafana/provisioning/dashboards/dashboards.yml` pointing to dashboard JSON files
- Create `grafana/provisioning/alerting/` directory for alert rules

**Acceptance Criteria**:
- [ ] Open Grafana → Data Sources → PostgreSQL → "Database Connection OK" (no manual config)
- [ ] Dashboard provisioning folder loaded without errors

---

### ilivegod — DB Schema + /reload-model Skeleton

#### Story 1.7 — DB: `training_stats` table
- **Branch**: `feature/training-stats-db`  
- **Points**: 3  
- **Assignee**: ilivegod  

**Schema** (add to `api/app/database/models.py`):
```python
class TrainingStat(Base):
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
```

**Acceptance Criteria**:
- [ ] Table `training_stats` created in DB on API startup
- [ ] Schema agreed with Sangeetha (reads/writes to same table)

---

#### Story 1.8 — API: `/reload-model` endpoint skeleton + test
- **Branch**: `feature/reload-model`  
- **Points**: 5  
- **Assignee**: ilivegod  

**Tasks**:
- Add `POST /reload-model` to `api/app/routes/predict.py`
- Add `load_from_mlflow()` stub in `model_loader.py`
- Add unit test: `POST /reload-model` returns 503 with message when MLflow unavailable

**Endpoint response**:
```json
{ "status": "reloaded", "model_version": "3", "model_name": "GoalScorerModel" }
```

**Acceptance Criteria**:
- [ ] `POST /reload-model` returns 503 with helpful message (not raw 500)
- [ ] Unit test passes in CI
- [ ] Endpoint visible in FastAPI `/docs` Swagger UI

---

## Sprint 2 — Training Pipeline & Model Lifecycle

> **Goal**: Full end-to-end training cycle works. Trigger DAG → model logged to MLflow → evaluated → promoted to `@champion` → API reloads new model.  
> **Definition of Done**: `GET /model/info` returns updated `model_version` after a successful DAG run.

---

### shanmu — Tests + Integration Stabilization

#### Story 2.1 — Unit Tests: Training DAG Logic
- **Branch**: `feature/training-dag-tests`  
- **Points**: 5  
- **Assignee**: shanmu  

**Test cases to write** (`api/tests/test_training_logic.py`):
- `test_promotion_succeeds_when_candidate_accuracy_gte_champion()`
- `test_promotion_fails_when_inference_time_exceeds_threshold()`
- `test_first_run_always_promotes_when_no_champion_exists()`
- `test_reload_model_returns_503_when_mlflow_unavailable()` (in `test_reload_model.py`)
- `test_reload_model_returns_200_with_new_version()` (mock MLflow)

---

#### Story 2.2 — Docker: MLflow DB Init + Integration Fixes
- **Branch**: `feature/docker-defense2`  
- **Points**: 5  
- **Assignee**: shanmu  

**Tasks**:
- Add `mlflow_db` to `data-init` service: `psql -c "CREATE DATABASE mlflow_db;"`
- Verify `mlflow` container starts after `database` is healthy
- Resolve any `depends_on` ordering issues
- Verify MLflow model registry UI shows `GoalScorerModel` after first training DAG run

---

### Yomi — Training DAG: evaluate + promote + archive

#### Story 2.3 — Training DAG: `evaluate_candidate` task
- **Branch**: `feature/training-dag`  
- **Points**: 8  
- **Assignee**: Yomi  

**Tasks**:
- Load candidate model: `mlflow.sklearn.load_model(f"runs:/{run_id}/model")`
- Load champion model: `mlflow.sklearn.load_model("models:/GoalScorerModel@champion")` (handle no-champion case)
- Evaluate both on held-out test set (last 20% of training data, deterministic split)
- Measure inference time: time 100 predictions, take mean (ms)
- Promotion criteria:
  - `candidate_accuracy >= champion_accuracy` (or no champion → always promote)
  - `candidate_inference_time_ms < 500`
- XCom output: `should_promote: bool`, `comparison: dict`

---

#### Story 2.4 — Training DAG: `promote_to_champion` + `notify_api_reload` + `archive_data`
- **Branch**: `feature/training-dag`  
- **Points**: 8  
- **Assignee**: Yomi  

**Tasks**:
- `promote_to_champion` (conditional — runs only if `should_promote=True`):
  - `client.set_registered_model_alias("GoalScorerModel", "champion", version)`
  - Log comparison dict to MLflow as run tags
  - If `should_promote=False`: `requests.post(TEAMS_ML_ALERTS_WEBHOOK, json={"text": reason_message})`
- `notify_api_reload` (parallel after promote):
  - `requests.post(f"{API_URL}/reload-model", timeout=30)`
  - Raise on non-200 response
- `archive_data` (parallel with `notify_api_reload`):
  - Move all `good_data/` CSVs to `archived_data/`
  - Update Airflow Variable `training_last_run_files`
  - Create `archived_data/` dir if missing

**DAG structure**:
```python
data = load_data()
run_info = train_model(data)
stats = save_training_stats(run_info)   # Sangeetha
eval_result = evaluate_candidate(run_info)
promotion = promote_to_champion(eval_result)
[notify_api_reload(promotion), archive_data(promotion)]  # parallel
```

**Acceptance Criteria**:
- [ ] Full DAG run: all tasks green in Airflow UI
- [ ] MLflow UI shows `GoalScorerModel` with `@champion` alias
- [ ] `GET /model/info` returns new version after reload
- [ ] `good_data/` files moved to `archived_data/`

---

### Sangeetha Radjavel — `save_training_stats` + Dashboard 1

#### Story 2.5 — Training DAG: `save_training_stats` task
- **Branch**: `feature/training-dag`  
- **Points**: 5  
- **Assignee**: Sangeetha Radjavel  

**Tasks**:
- Only saves when `should_promote=True` (uses `eval_result` XCom)
- Compute on the training DataFrame:
  - `avg_minute`: mean and std across all training rows
  - `total_goals`: mean and std
  - `penalty_rate`: mean
  - Run model on training set, capture prediction label distribution (%)
- Insert into `training_stats` table via `PostgresHook(postgres_conn_id="postgres_default")`
- Column `promoted=True` only for promoted models (drift baseline)

**Acceptance Criteria**:
- [ ] After a successful training + promotion DAG run, a new row in `training_stats` with `promoted=True`
- [ ] Columns match schema from Story 1.7

---

#### Story 2.6 — Grafana Dashboard 1: Data Quality Monitoring (5 panels)
- **Branch**: `feature/grafana-dq-dashboard`  
- **Points**: 8  
- **Assignee**: Sangeetha Radjavel  

**Dashboard name**: `Data Quality — Ingestion Monitoring`  
**Refresh**: 30s | **Time range**: Last 1 hour

| Panel | Type | Metric | Threshold |
|---|---|---|---|
| Missing Values over Time | Time series | `missing_value_rows` per run | Green=0, Orange>1, Red>5 |
| Invalid Range Rows over Time | Time series | `invalid_range_rows` per run | Green=0, Orange>1, Red>3 |
| Criticality Level Timeline | State timeline | `criticality` mapped to 0-3 | Green=none, Yellow=low, Orange=medium, Red=high |
| Error Distribution (last 10 runs) | Bar chart (stacked) | All 5 error columns grouped | None |
| % Invalid Rows Trend | Time series + gauge | `100 - success_percent` | Green<10%, Orange 10-50%, Red>50% |

**Export**: `grafana/provisioning/dashboards/data_quality.json`

---

### ilivegod — Full MLflow Loading + Dashboard 2

#### Story 2.7 — `model_loader.py`: Full `load_from_mlflow()` Implementation
- **Branch**: `feature/reload-model`  
- **Points**: 8  
- **Assignee**: ilivegod  

**Tasks**:
- Add `mlflow-skinny` to `api/requirements.txt`
- Implement `load_from_mlflow()`:
  - `mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])`
  - Load model: `mlflow.sklearn.load_model("models:/GoalScorerModel@champion")`
  - Download artifacts from the run: `le_scorer.pkl`, `le_team.pkl`, `player_lookup.json`, `team_lookup.json`, `meta.json`
  - Set `self.model`, `self.le_scorer`, `self.le_team`, `self.player_lookup`, `self.team_lookup`, `self.meta`, `self.model_version`
- Update `main.py` lifespan:
  - Try MLflow first if `MLFLOW_TRACKING_URI` is set
  - Fall back to `load_from_file()` if no champion or MLflow unavailable

**Acceptance Criteria**:
- [ ] `POST /reload-model` returns 200 with new version after champion is set in MLflow
- [ ] Model makes accurate predictions using the newly loaded version
- [ ] `GET /model/info` shows updated `model_version`

---

#### Story 2.8 — Grafana Dashboard 2: Drift & Prediction Monitoring (5 panels)
- **Branch**: `feature/grafana-drift-dashboard`  
- **Points**: 8  
- **Assignee**: ilivegod  

**Dashboard name**: `ML Monitoring — Drift & Predictions`  
**Refresh**: 30s | **Time range**: Last 1 hour

| Panel | Type | Query concept | Purpose |
|---|---|---|---|
| avg_minute drift over time | Time series | `AVG(features_json->>'avg_minute')` per minute vs `training_stats.avg_minute_mean` reference line | Numerical feature drift |
| total_goals drift over time | Time series | `AVG(features_json->>'total_goals')` vs `training_stats.total_goals_mean` | Numerical feature drift |
| Prediction distribution over time | Stacked bar | `COUNT(*) GROUP BY predicted_label, time_bucket` | Categorical drift |
| Confidence score trend | Time series | `AVG(confidence)` per minute | Model certainty over time |
| Predictions by model version | Pie chart | `COUNT(*) GROUP BY model_version` (last hour) | Version switch tracking |

**SQL note**: Join `predictions` with latest promoted `training_stats` row for reference lines.

**Export**: `grafana/provisioning/dashboards/ml_drift.json`

---

## Sprint 3 — Monitoring Alerts & Defense Prep

> **Goal**: Grafana alerts firing to correct Teams channels. Full system demo works end-to-end. Defense 1 regression verified. Dashboards populated.

---

### shanmu — CD Finalization + Defense Prep

#### Story 3.1 — Finalize CD Release + Tag v2.0.0
- **Branch**: `feature/cd-release`  
- **Points**: 3  
- **Assignee**: shanmu  
- Retroactively tag Defense 1 state as `v1.0.0` on `main`
- Defense 2 merge creates `v2.0.0` automatically
- Verify release notes are human-readable

#### Story 3.2 — Defense 1 Regression Test
- **Branch**: `feature/defense1-regression`  
- **Points**: 5  
- **Assignee**: shanmu  
- Spin up full stack on clean machine
- Walk through every Defense 1 checklist item (see below)
- Document any regressions as GitHub Issues immediately

#### Story 3.3 — Pre-Defense Data Generation
- **Points**: 3  
- **Assignee**: shanmu  
- Generate 200+ `raw_data` files (2000+ rows)
- Let ingestion + prediction DAGs run for several hours
- Verify Grafana dashboards show meaningful time series (not flat lines)

---

### Yomi — BONUS: Drift-Triggered Retraining + Failure Alerts

#### Story 3.4 — BONUS: Drift-triggered retraining condition
- **Branch**: `feature/drift-trigger`  
- **Points**: 8  
- **Assignee**: Yomi  
- In `load_data` task, add second early-trigger condition:
  - Query latest `training_stats` (`promoted=True`) for `avg_minute_mean`, `avg_minute_std`
  - Compute serving mean from last 500 `predictions`
  - If `|serving_mean - training_mean| > 2 * training_std` AND ≥ 10 new files → trigger
  - If neither condition met → short-circuit skip
- Document chosen threshold in code comments

#### Story 3.5 — Training DAG: Failure Alerts
- **Branch**: `feature/training-dag`  
- **Points**: 3  
- **Assignee**: Yomi  
- `on_failure_callback` on all DAG tasks → Teams `ML Alerts` webhook
- Promotion failure message format: `"❌ Model not promoted: candidate_acc={x} vs champion_acc={y}, inference={z}ms"`

---

### Sangeetha Radjavel — Grafana Alerts (all 4)

#### Story 3.6 — Grafana Alert 1: High error rate → Data Quality Alerts
- **Branch**: `feature/grafana-alerts`  
- **Points**: 3  
- **Assignee**: Sangeetha Radjavel  
- Condition: `pct_invalid > 50` in any ingestion run (last 5 min)
- Evaluation: every 1 minute
- Contact point: Webhook → `TEAMS_DATA_QUALITY_WEBHOOK_URL`
- Message: `"⚠️ HIGH criticality: {{pct_invalid}}% rows invalid in last ingestion"`

#### Story 3.7 — Grafana Alert 2: Schema error detected → Data Quality Alerts
- **Branch**: `feature/grafana-alerts`  
- **Points**: 3  
- **Assignee**: Sangeetha Radjavel  
- Condition: `schema_error = true` in last ingestion run
- Same contact point as Alert 1

#### Story 3.8 — Grafana Alert 3: Prediction distribution anomaly → ML Alerts
- **Branch**: `feature/grafana-alerts`  
- **Points**: 3  
- **Assignee**: Sangeetha Radjavel  
- Condition: any label accounts for > 80% of predictions in last 30 minutes
- Contact point: Webhook → `TEAMS_ML_ALERTS_WEBHOOK_URL`
- Message: `"⚠️ Model predicting single class for > 80% of recent predictions"`

#### Story 3.9 — Grafana Alert 4: Feature drift detected → ML Alerts
- **Branch**: `feature/grafana-alerts`  
- **Points**: 3  
- **Assignee**: Sangeetha Radjavel  
- Condition: `|serving_avg_minute - training_baseline| > 15`
- Contact point: `TEAMS_ML_ALERTS_WEBHOOK_URL`
- Message: `"⚠️ avg_minute drifted significantly from training baseline"`

**Export all alerts**: `grafana/provisioning/alerting/alerts.yml`

---

### ilivegod — API Tests + nginx Verification + model_version Audit

#### Story 3.10 — Full `/reload-model` Test Suite
- **Branch**: `feature/reload-model`  
- **Points**: 5  
- **Assignee**: ilivegod  

Tests:
- `test_reload_model_success_returns_200_with_new_version()`
- `test_reload_model_mlflow_unavailable_returns_503()`
- `test_model_version_updates_in_model_info_after_reload()`

#### Story 3.11 — nginx End-to-End: Data Docs Clickable
- **Branch**: `feature/nginx-datadocs`  
- **Points**: 3  
- **Assignee**: ilivegod  
- Trigger a high-criticality ingestion manually
- Click the link in the Teams notification → GX Data Docs renders in browser
- Fix any path mismatches between Airflow-generated docs and nginx served path

#### Story 3.12 — model_version Audit in Predictions Table
- **Branch**: `feature/reload-model`  
- **Points**: 3  
- **Assignee**: ilivegod  
- Verify `predictions.model_version` column populated after model reload
- Dashboard Panel "Predictions by model version" shows the before/after switch point
- Fix any NULL `model_version` rows from historical data

---

## Sprint Summary

| Sprint | Focus | shanmu | Yomi | Sangeetha | ilivegod | Total |
|---|---|---|---|---|---|---|
| **Sprint 1** | Infrastructure | 10 pts | 13 pts | 6 pts | 8 pts | **37 pts** |
| **Sprint 2** | Training Pipeline | 10 pts | 16 pts | 13 pts | 16 pts | **55 pts** |
| **Sprint 3** | Monitoring & Prep | 11 pts | 11 pts | 12 pts | 11 pts | **45 pts** |
| **Total** | | **31 pts** | **40 pts** | **31 pts** | **35 pts** | **137 pts** |

---

## Defense 1 Regression Checklist

Run before every PR to `develop` and before final merge to `main`:

- [ ] `docker compose up` — all containers healthy
- [ ] Streamlit single prediction → result displayed
- [ ] Streamlit batch prediction (CSV upload) → results displayed  
- [ ] Streamlit past predictions with date/source/player filters
- [ ] `GET /health` → `{"status": "healthy"}`
- [ ] `GET /model/info` → model version shown
- [ ] Ingestion DAG runs every minute, produces good/bad data files
- [ ] Teams alert sent for medium/high criticality files
- [ ] Prediction DAG picks up good_data, calls `/batch_predict`
- [ ] Predictions visible in Streamlit past predictions page
- [ ] All CI checks green (lint + test-api + test-streamlit)

---

## Pre-Defense Final Checklist

| Item | Owner | Done |
|---|---|---|
| Code merged to `main` via PR from `develop` | shanmu | [ ] |
| GitHub Release `v2.0.0` created automatically by CD | shanmu | [ ] |
| 2-slide PDF submitted (not-working + task distribution) | All (shanmu compiles) | [ ] |
| GitHub repo link submitted | shanmu | [ ] |
| Environment ready on 2 computers | All | [ ] |
| Grafana dashboards populated with weeks of data | Sangeetha starts early | [ ] |
| `good_data/` and `bad_data/` emptied before demo | Yomi | [ ] |
| 5 demo files prepared (1 all-bad, 3 clean, 1 mixed) | Yomi | [ ] |
| Data Docs renders in browser via nginx | ilivegod verifies | [ ] |
| README updated with all new services | shanmu | [ ] |
| Camera ready (online defense) | All | [ ] |
| Join 15 min before time slot | All | [ ] |

---

## Branch Naming Convention

```
feature/cd-release              → shanmu
feature/docker-defense2         → shanmu
feature/training-dag            → Yomi
feature/drift-trigger           → Yomi
feature/nginx-datadocs          → Sangeetha + ilivegod
feature/grafana-setup           → Sangeetha
feature/grafana-dq-dashboard    → Sangeetha
feature/grafana-alerts          → Sangeetha
feature/training-stats-db       → ilivegod
feature/reload-model            → ilivegod
feature/grafana-drift-dashboard → ilivegod
feature/training-dag-tests      → shanmu
feature/defense1-regression     → shanmu
```

> **Rule**: No direct commits to `main` or `develop`. All work via PRs. Squash commits on merge.

---

*Generated: 2026-05-12 | Defense 2 SCRUM Plan v1.0*
