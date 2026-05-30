# Logs, Debugging & Troubleshooting

## Viewing Logs

### All services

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
docker compose -f docker-compose-dev.yml logs airflow-dag-processor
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

# Check database directly (psql)
docker exec -it predictions_db psql -U postgres -d predictions_db

# Airflow scheduler shell
docker exec -it airflow_scheduler bash

# Airflow webserver shell
docker exec -it airflow_webserver bash
```

---

## Data Management

```bash
# View prediction history in DB
docker exec -it predictions_db psql -U postgres -d predictions_db -c \
  "SELECT * FROM predictions ORDER BY created_at DESC LIMIT 10;"

# View ingestion statistics
docker exec -it predictions_db psql -U postgres -d predictions_db -c \
  "SELECT * FROM ingestion_statistics ORDER BY ingested_at DESC LIMIT 10;"

# Count predictions by source
docker exec -it predictions_db psql -U postgres -d predictions_db -c \
  "SELECT source, COUNT(*) FROM predictions GROUP BY source;"
```

### Retrieve Airflow admin password

```bash
docker exec airflow_webserver cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

### Manually trigger DAGs

```bash
docker exec airflow_scheduler airflow dags trigger ingestion_dag
docker exec airflow_scheduler airflow dags trigger prediction_dag
```

---

## Troubleshooting

### Container fails to start — port already in use

```bash
# Find what is using port 8000
netstat -ano | findstr :8000        # Windows
lsof -i :8000                       # macOS/Linux

# Kill the process, or change the port in .env:
API_PORT=8001
```

---

### `data-init` container exits with error

The `data-init` container runs once and must complete before `api` starts.

| Symptom | Fix |
|---|---|
| `database` not yet healthy | Wait — healthcheck retries up to 10 times (5 s each) |
| Missing `api/raw_data/` folder | `mkdir api/raw_data` in project root |
| Missing `api/data/` folder | `mkdir api/data` in project root |
| Script argument error | Ensure `generate_data_errors.py` is called with `--input-dir` |

```bash
# Check data-init logs
docker compose -f docker-compose-dev.yml logs data-init
```

---

### `airflow-init` never completes

```bash
# Check its exit logs
docker compose -f docker-compose-dev.yml logs airflow-init

# Common fix: wipe volumes and restart fresh
docker compose -f docker-compose-dev.yml down -v
docker compose -f docker-compose-dev.yml up --build
```

---

### Airflow warning: "secret_key mismatch"

```
Please make sure that all your Airflow components have the same 'secret_key'
configured in '[api]' section
```

**Cause:** `AIRFLOW__API__SECRET_KEY` is not set identically across all 5 Airflow containers.
**Fix:** Ensure `.env` contains `AIRFLOW__API__SECRET_KEY=<32+ char string>` and all Airflow services in the compose file have it in their `environment:` block.

---

### `AirflowNotFoundException: postgres_default conn_id not defined`

**Cause:** `ingestion_dag` uses `PostgresHook(postgres_conn_id="postgres_default")` but no connection is registered.
**Fix:** Ensure this env var is set on all Airflow services:
```
AIRFLOW_CONN_POSTGRES_DEFAULT=postgresql://postgres:<password>@database:5432/predictions_db
```

---

### API returns 503 or cannot connect

```bash
# Verify API is responding
curl http://localhost:8000/health

# Check API logs
docker compose -f docker-compose-dev.yml logs api

# Restart only the API
docker compose -f docker-compose-dev.yml restart api
```

---

### Streamlit shows "API not reachable" / "Request timed out"

Likely causes (in order):

1. **API container not running** — `docker ps` to confirm `predictions_api` is up
2. **API is processing a large batch synchronously** — normal; wait for it to finish
3. **API event loop blocked** — occurs if `batch_predict` was changed to `async def`; must remain `def` (sync, thread pool)
4. **Container network issue** — verify both `predictions_api` and `predictions_streamlit` are on `app_network`

```bash
# Check network membership
docker inspect predictions_api | grep -A 10 Networks
docker inspect predictions_streamlit | grep -A 10 Networks
```

---

### Past Predictions shows "No predictions found" after DAG runs

**Cause:** The `prediction_dag` completed but `/batch_predict` returned a 500 error.

**Diagnosis steps:**
```bash
# 1. Check Airflow task logs
docker exec airflow_scheduler airflow tasks logs prediction_dag make_predictions latest

# 2. Check API logs for 500 errors
docker compose -f docker-compose-dev.yml logs api | grep "500\|Error"

# 3. Check DB directly
docker exec -it predictions_db psql -U postgres -d predictions_db -c \
  "SELECT COUNT(*) FROM predictions;"
```

**Common root cause:** `UploadFile.read()` is async but was called without `await` in a sync handler (or vice versa). The handler must be `def` (sync) and use `file.file.read()`.

---

### CD pipeline fails — Docker Hub push rejected

| Cause | Fix |
|---|---|
| `DOCKER_TOKEN` expired | Create a new token on Docker Hub, update the secret |
| `DOCKER_USERNAME` typo | Verify the secret value matches your Docker Hub username exactly |
| Rate limit | Docker Hub free tier has push limits — wait or upgrade plan |

---

### Teams notifications not arriving

| Cause | Fix |
|---|---|
| Wrong secret name | Check the secret name matches exactly (case-sensitive) |
| Webhook URL expired | Regenerate the webhook in Teams, update GitHub secret |
| Teams connector removed | Re-add Incoming Webhook connector to the channel |
| Org policy blocking webhooks | Contact your Teams admin to allow incoming webhooks |

---

### Branch protection — merge still allowed during checks

- Ensure the **exact job names** are added as required status checks (copy from the Actions tab)
- Verify "Require status checks to pass" is enabled, not just "Require a pull request"
- Refresh the PR page after enabling branch protection
- Check that "Do not allow bypassing" is enabled — admins can bypass if this is off

---

### GX Data Docs shows all validations as "Failed"

**Cause 1 — Intentional corruption:** `generate_data_errors.py` corrupts ~50% of files. This is expected.

**Cause 2 — Scorer regex too narrow:** Player names with Latin Extended-B characters (Romanian ș/ț, Vietnamese ơ) fail the regex expectation even though they are valid names. This is a known issue in `ingestion_dag.py` — the regex range `Ā-ž` (U+0100–U+017E) misses U+017F–U+024F.

**Cause 3 (if all files fail):** Check the `own_goal` and `penalty` column types. If `pd.read_csv()` reads them as strings `"True"`/`"False"` instead of Python booleans, the `ExpectColumnValuesToBeInSet(value_set=[True, False])` expectation will fail for every row.

---

*← Back to [README](../README.md)*
