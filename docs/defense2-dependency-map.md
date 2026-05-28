# Defense 2 — Dependency Map & Completion Flow

> **Generated**: 2026-05-24
> **Project**: DSP Goal Scorer Prediction Platform
> **Repo**: shanmu-ss/dsp-project

---

## Dependency Overview

```
SPRINT 1 UNBLOCKED (can start immediately)
──────────────────────────────────────────
shanmu:      1.1 (CD pipeline)    ← no deps
shanmu:      1.2 (Docker Compose) ← no deps  ★ GATE: EVERYONE BLOCKED until this is done
ilivegod:    1.7 (DB schema)      ← no deps, but schema must be agreed with Sangeetha
ilivegod:    1.8 (reload-model skeleton) ← no deps

SPRINT 1 BLOCKED (need shanmu 1.2 first)
─────────────────────────────────────────
Yomi:        1.3, 1.4 (training DAG) ← need MLflow container from 1.2
Sangeetha:   1.5 (nginx service)     ← Docker Compose definition from 1.2
Sangeetha:   1.6 (Grafana setup)     ← Grafana service from 1.2
```

---

## Per-Person Completion Flow

---

### shanmu (`shanmu-ss`)

**Flow:** `1.1 → 1.2 → 2.2 → 2.1 → 3.2 → 3.3 → 3.1`

```
[S1] 1.1 CD Release workflow
      │
      └──► 1.2 Docker Compose (MLflow + Grafana + nginx)
                │
                │  ◄── WAIT: MLflow container must be running and healthy
                │
           [S2] 2.2 MLflow DB init (CREATE DATABASE mlflow_db, depends_on ordering)
                │
                │  ◄── WAIT: Yomi's 1.4 must be done (MLflow has GoalScorerModel registered)
                │
           [S2] 2.1 Unit tests: training DAG logic + /reload-model tests
                │   depends on: Yomi 1.3+1.4 (train/evaluate logic exists to test)
                │               ilivegod 1.8 (endpoint exists to test)
                │
           [S3] 3.2 Defense 1 regression (spin up full stack, walk checklist)
                │   depends on: ALL Sprint 2 work complete (full stack working)
                │
           [S3] 3.3 Pre-defense data generation (200+ files, populate dashboards)
                │   depends on: ingestion + prediction DAGs running, Grafana up
                │
           [S3] 3.1 Tag v1.0.0 (retro) → v2.0.0 on final merge
```

**Flags — shanmu's dependencies on others:**

| Dependency | Blocked story | On whom |
|---|---|---|
| `GoalScorerModel` must exist in MLflow before Story 2.2 can be verified | 2.2 | Yomi (1.4) |
| Unit tests (2.1) require training DAG logic to exist | 2.1 | Yomi (1.3, 1.4) |
| Unit tests (2.1) require `/reload-model` skeleton | 2.1 | ilivegod (1.8) |
| Regression test (3.2) requires all services running and all DAGs wired | 3.2 | Everyone |
| Data generation (3.3) requires training DAG to promote a champion | 3.3 | Yomi (2.4) |

---

### Yomi (`oke-yomi`)

**Flow:** `1.3 → 1.4 → 2.3 → 2.4 → 3.5 → [BONUS] 3.4`

```
[S1] 1.3 Training DAG scaffold + load_data task
      │  ◄── WAIT for shanmu 1.2 (MLflow container must exist to test against)
      │
      └──► 1.4 train_model task (MLflow logging, register GoalScorerModel)
                │
                │  ◄── WAIT for ilivegod 2.7 (champion alias must be settable in MLflow
                │       before notify_api_reload will work in 2.4)
                │  ◄── WAIT for Sangeetha 2.5 to be integrated into the DAG at this point
                │
           [S2] 2.3 evaluate_candidate task
                │   depends on: 1.4 complete (train run_id available via XCom)
                │               shanmu 2.2 (MLflow DB init, otherwise champion load fails)
                │
           [S2] 2.4 promote_to_champion + notify_api_reload + archive_data
                │   depends on: 2.3 (eval result XCom)
                │               ilivegod 2.7 MUST be deployed — notify_api_reload POSTs
                │               to /reload-model; stub 503 acceptable in testing but
                │               200 required for a fully green DAG run
                │
           [S3] 3.5 Failure alerts — on_failure_callback on all tasks
                │   depends on: 2.3, 2.4 complete (tasks exist to attach callbacks to)
                │
           [S3] 3.4 BONUS: drift trigger in load_data
                    depends on: Sangeetha 2.5 (training_stats rows with promoted=True
                                must exist — no rows = no drift calculation possible)
                                ilivegod 1.7 (schema must be finalised)
```

**Flags — Yomi's dependencies on others:**

| Dependency | Blocked story | On whom |
|---|---|---|
| MLflow service not running until shanmu 1.2 merges | 1.3, 1.4 | shanmu (1.2) |
| `mlflow_db` database must be created before MLflow registers models | 1.4 | shanmu (2.2) |
| `save_training_stats` task must be integrated into the DAG by Sangeetha | 2.4 (DAG structure) | Sangeetha (2.5) |
| `/reload-model` must exist (even as skeleton 503) for `notify_api_reload` to call | 2.4 | ilivegod (1.8 → 2.7) |
| `training_stats` rows with `promoted=True` must exist for drift trigger | 3.4 (BONUS) | Sangeetha (2.5), ilivegod (1.7) |

---

### Sangeetha Radjavel (`degonzagaSangeetha`)

**Flow:** `[1.7 schema agreement] → 1.5 → 1.6 → 2.5 → 2.6 → 3.6 → 3.7 → 3.8 → 3.9`

```
[PRE-S1] Schema agreement with ilivegod ← MUST happen before Sprint 2 day 1
          (training_stats column names agreed; ilivegod writes schema, Sangeetha writes data)

[S1] 1.5 nginx service (nginx.conf + Docker Compose entry + update ingestion_dag.py alert URL)
      │  ◄── WAIT for shanmu 1.2 (nginx service block must land in docker-compose.yml first)
      │
      └──► 1.6 Grafana datasource + dashboard provisioning skeleton
                │  ◄── WAIT for shanmu 1.2 (Grafana container must be running)
                │
           [S2] 2.5 save_training_stats task (writes to training_stats table)
                │   depends on: ilivegod 1.7 (table must exist, columns agreed)
                │               Yomi 2.3 (eval_result XCom available to read should_promote)
                │               Must be integrated into Yomi's training_dag.py
                │
           [S2] 2.6 Dashboard 1: Data Quality — Ingestion Monitoring (5 panels)
                │   depends on: 1.6 complete (datasource provisioned, no manual Grafana config)
                │               ingestion_statistics table must have rows (Defense 1 DAG running)
                │               shanmu 3.3 data generation helps populate time series
                │
           [S3] 3.6 Grafana Alert 1: pct_invalid > 50 → Teams Data Quality webhook
                │
           [S3] 3.7 Grafana Alert 2: schema_error = true → Teams Data Quality webhook
                │   depends on: 2.6 Dashboard 1 panels exist (alerts reference these panels)
                │               TEAMS_DATA_QUALITY_WEBHOOK_URL secret configured
                │
           [S3] 3.8 Grafana Alert 3: single-label > 80% → Teams ML Alerts webhook
                │
           [S3] 3.9 Grafana Alert 4: avg_minute drift > 15 → Teams ML Alerts webhook
                    depends on: ilivegod 2.8 Dashboard 2 (panels for drift metric exist)
                                training_stats rows populated (ilivegod 1.7 + 2.5 writes)
                                TEAMS_ML_ALERTS_WEBHOOK_URL secret configured
```

**Flags — Sangeetha's dependencies on others:**

| Dependency | Blocked story | On whom |
|---|---|---|
| Docker Compose must include nginx + Grafana services | 1.5, 1.6 | shanmu (1.2) |
| `training_stats` table schema must be finalised and created | 2.5 | ilivegod (1.7) |
| `eval_result` XCom (`should_promote`) must flow from evaluate_candidate | 2.5 | Yomi (2.3) |
| Dashboard 1 panels must exist for Alert 1 and 2 to reference | 3.6, 3.7 | self (2.6) |
| Dashboard 2 drift panel must exist for Alert 4 to reference | 3.9 | ilivegod (2.8) |
| `training_stats` rows with `promoted=True` must exist for drift reference line | 3.9 | self (2.5) + Yomi (2.4) |

---

### ilivegod

**Flow:** `1.7 [schema agreement] → 1.8 → 2.7 → 2.8 → 3.10 → 3.11 → 3.12`

```
[PRE-S1] Schema agreement with Sangeetha ← MUST happen before Sprint 2 day 1

[S1] 1.7 training_stats table (SQLAlchemy model + DB migration)
      │  ← no external dependency; can start immediately
      │  ← IMPORTANT: column names finalised here are consumed by Sangeetha 2.5
      │
      └──► 1.8 /reload-model endpoint skeleton (returns 503 stub + unit test)
                │  ← no external dependency beyond FastAPI app existing
                │
           [S2] 2.7 Full load_from_mlflow() implementation
                │   depends on: Yomi 1.4 + 2.4 (GoalScorerModel must have @champion alias set
                │               in MLflow before this can be tested end-to-end)
                │               shanmu 2.2 (mlflow_db initialised, MLflow healthy in compose)
                │               MLFLOW_TRACKING_URI env var set in API container
                │
           [S2] 2.8 Dashboard 2: Drift & Prediction Monitoring (5 panels)
                │   depends on: Sangeetha 1.6 (Grafana datasource provisioned)
                │               training_stats rows must exist (ilivegod 1.7 schema +
                │               Sangeetha 2.5 writes first promoted row)
                │               predictions table must have rows (prediction DAG running)
                │
           [S3] 3.10 Full /reload-model test suite (3 tests)
                │   depends on: 2.7 complete (full implementation to test against)
                │
           [S3] 3.11 nginx E2E verification (clickable Teams link → GX Data Docs)
                │   depends on: Sangeetha 1.5 (nginx service running)
                │               ingestion_dag.py must have been updated with :8088 URL
                │               (Sangeetha 1.5 task includes that edit)
                │
           [S3] 3.12 model_version audit in predictions table
                    depends on: 2.7 (model reload populates model_version column)
                                Yomi 2.4 (promote sets @champion so reload fires correctly)
```

**Flags — ilivegod's dependencies on others:**

| Dependency | Blocked story | On whom |
|---|---|---|
| `GoalScorerModel@champion` alias must be set before full load_from_mlflow can be tested | 2.7 | Yomi (1.4 registers, 2.4 sets alias) |
| `mlflow_db` PostgreSQL database must exist | 2.7 | shanmu (2.2) |
| Grafana datasource must be provisioned for Dashboard 2 | 2.8 | Sangeetha (1.6) |
| `training_stats` must have at least one `promoted=True` row for drift reference lines | 2.8 | Sangeetha (2.5) |
| nginx service must be deployed and ingestion_dag URL updated | 3.11 | Sangeetha (1.5) |
| Champion alias must be set so reload returns 200 (not 503) | 3.10 (success test) | Yomi (2.4) |

---

## Cross-Team Dependency Matrix

```
         shanmu       Yomi         Sangeetha    ilivegod
         ──────────   ──────────   ──────────   ──────────
shanmu   —            needs 1.4    —            needs 1.8
         (for 2.1)                              (for 2.1)

Yomi     BLOCKED by   —            needs 2.5    BLOCKED by
         1.2 (Docker)              (DAG integ)  1.8, 2.7
                                                (/reload-model)

Sange-   BLOCKED by   needs 2.3    —            BLOCKED by
tha      1.2 (Docker) (XCom)                   1.7 (schema)
                                                needs 2.8
                                                (Alert 4 panel)

ilivegod —            BLOCKED by   needs 1.7    —
                      1.4+2.4      schema agmt
                      (@champion   needs 1.5
                      alias)       (nginx E2E)
```

---

## Hard Sequencing Rules (cannot parallelise)

```
1.  shanmu 1.2 (Docker Compose) must merge BEFORE:
    └── Yomi starts testing 1.3/1.4 against live MLflow
    └── Sangeetha starts 1.5/1.6 (services don't exist yet)

2.  ilivegod 1.7 schema columns must be AGREED with Sangeetha BEFORE Sprint 2 day 1:
    └── Sangeetha 2.5 INSERTs into this table
    └── ilivegod 2.8 queries this table for dashboard reference lines

3.  Yomi 1.4 (register model) must complete BEFORE:
    └── ilivegod 2.7 can test full champion loading (needs a model to load)

4.  Yomi 2.4 (set @champion alias) must complete BEFORE:
    └── ilivegod 2.7 returns 200 on /reload-model (not just 503)
    └── ilivegod 3.10 success test passes

5.  Sangeetha 2.5 (first training_stats row written) must complete BEFORE:
    └── ilivegod 2.8 drift panels show reference lines (not empty)
    └── Yomi 3.4 BONUS drift trigger has baseline to compare against
    └── Sangeetha 3.9 Alert 4 has data to threshold against

6.  Both dashboards (Sangeetha 2.6 + ilivegod 2.8) must exist BEFORE:
    └── Sangeetha 3.6–3.9 alerts (alerts reference specific panels)
```

---

## Recommended Start Order by Sprint

### Sprint 1 — Day 1 Parallel Starts

| Who | Can start immediately | Must wait for |
|---|---|---|
| shanmu | 1.1 (CD pipeline) + 1.2 (Docker Compose) | — |
| ilivegod | 1.7 (DB schema) + 1.8 (reload-model skeleton) | — |
| Yomi | — | shanmu 1.2 merged |
| Sangeetha | — | shanmu 1.2 merged |

### Sprint 2 — Sync Meeting Required on Day 1

- `training_stats` column names locked between **ilivegod** and **Sangeetha**
- **Yomi** integrates Sangeetha's `2.5` task body into `training_dag.py`
- **ilivegod** starts `2.7` only after Yomi confirms first model is registered in MLflow

### Sprint 3 — Integration Week

| Story | Earliest start condition |
|---|---|
| Sangeetha 3.6–3.9 (alerts) | Both dashboards exist AND data in DB |
| ilivegod 3.11 (nginx E2E) | Sangeetha 1.5 nginx deployed |
| shanmu 3.3 (data generation) | Run the full final week — dashboards need time series data |
| shanmu 3.1 (v2.0.0 tag) | All features merged to develop, final PR to main ready |

---

## Sprint Points Summary

| Sprint | shanmu | Yomi | Sangeetha | ilivegod | Total |
|---|---|---|---|---|---|
| Sprint 1 | 10 pts | 13 pts | 6 pts | 8 pts | **37 pts** |
| Sprint 2 | 10 pts | 16 pts | 13 pts | 16 pts | **55 pts** |
| Sprint 3 | 11 pts | 11 pts | 12 pts | 11 pts | **45 pts** |
| **Total** | **31 pts** | **40 pts** | **31 pts** | **35 pts** | **137 pts** |
