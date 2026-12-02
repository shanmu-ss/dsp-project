# Droplet Cleanup — Pre-Demo Checklist

Every command below is a single-line copy-paste. Run from a bash session SSH'd into the droplet, in the repo root (`cd ~/dsp-project` or wherever your repo lives).

> ⚠ Keep the **`@champion`** model in MLflow and the **`promoted=true`** row in `training_stats` — those are your drift baseline. The commands below never touch them.

---

## 0. Set shortcuts for the session

```bash
cd ~/dsp-project
```

```bash
COMPOSE='docker compose -f docker-compose-prod.yml'
```

```bash
PSQL='docker exec predictions_db psql -U postgres -d predictions_db'
```

---

## 1. Filesystem — rubric mandatory

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/data/raw_data/*.csv'
```

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/data/good_data/*.csv'
```

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/data/bad_data/*.csv'
```

### Optional — also clear archived training data (loses history)

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/data/archived_data/*.csv'
```

### Verify the three are empty

```bash
docker exec airflow_scheduler bash -c 'for d in raw_data good_data bad_data archived_data; do echo "$d: $(ls /opt/airflow/data/$d/ 2>/dev/null | wc -l) files"; done'
```

---

## 2. Postgres — wipe test rows, keep production

### Drop predictions from every smoke/bulk test source

```bash
$PSQL -c "DELETE FROM predictions WHERE source IN ('smoke-test','bulk-test','bulk-drift-test','drift-test','demo-trigger','laptop-smoke','local-smoke-test','test');"
```

### Drop synthetic ingestion-stats rows (from manual SQL inserts)

```bash
$PSQL -c "DELETE FROM ingestion_statistics WHERE file_path IN ('demo_synthetic.csv','smoke_test_high_critical.csv','zz_schema_broken.csv');"
```

### See what's left

```bash
$PSQL -c "SELECT 'predictions' AS tbl, source, COUNT(*) FROM predictions GROUP BY source UNION ALL SELECT 'ingestion_statistics', criticality, COUNT(*) FROM ingestion_statistics GROUP BY criticality ORDER BY 1, 3 DESC;"
```

### Nuclear option (only if you want zero history)

```bash
$PSQL -c "TRUNCATE predictions, ingestion_statistics;"
```

```bash
$PSQL -c "DELETE FROM training_stats WHERE id NOT IN (SELECT id FROM training_stats WHERE promoted=true ORDER BY trained_at DESC LIMIT 1);"
```

---

## 3. Airflow Variables — reset file trackers

### Always reset prediction tracker (so demo files are seen as new)

```bash
docker exec airflow_scheduler airflow variables set prediction_processed_files '[]'
```

### Only reset training tracker if you intend to demo a fresh training run

```bash
docker exec airflow_scheduler airflow variables set training_used_files '[]'
```

### List all current variables

```bash
docker exec airflow_scheduler airflow variables list
```

---

## 4. Great Expectations — clear runtime artifacts

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/gx/gx/checkpoints/*.json'
```

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/gx/gx/validation_definitions/*.json'
```

```bash
docker exec airflow_scheduler bash -c 'rm -rf /opt/airflow/gx/gx/uncommitted/data_docs/local_site/*'
```

```bash
docker exec airflow_scheduler bash -c 'rm -rf /opt/airflow/gx/gx/uncommitted/validations/*'
```

### Optional — restore great_expectations.yml from git (removes accumulated asset entries)

```bash
git checkout origin/main -- airflow/gx/gx/great_expectations.yml
```

---

## 5. Grafana — silence and clean state

### Silence all alerts for 2 hours (run via Grafana CLI from the host)

```bash
curl -s -u admin:$GRAFANA_ADMIN_PASSWORD "http://localhost:3000/api/alertmanager/grafana/api/v2/silences" -H 'Content-Type: application/json' -d "{\"matchers\":[{\"name\":\"alertname\",\"value\":\".*\",\"isRegex\":true}],\"startsAt\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"endsAt\":\"$(date -u -d '+2 hours' +%Y-%m-%dT%H:%M:%SZ)\",\"comment\":\"defense-prep\",\"createdBy\":\"defense\"}"
```

### List active silences (to expire them before the actual demo)

```bash
curl -s -u admin:$GRAFANA_ADMIN_PASSWORD "http://localhost:3000/api/alertmanager/grafana/api/v2/silences"
```

### Force-restart Grafana (re-reads provisioning files)

```bash
$COMPOSE up -d --force-recreate grafana
```

---

## 6. MLflow — optional UI declutter

### Delete every MLflow run except the one currently aliased @champion

```bash
docker exec airflow_scheduler python -c "from mlflow.tracking import MlflowClient; c=MlflowClient(tracking_uri='http://mlflow:5001'); exp=c.get_experiment_by_name('goal-scorer-training'); champ=c.get_model_version_by_alias('GoalScorerModel','champion').run_id; [c.delete_run(r.info.run_id) for r in c.search_runs([exp.experiment_id]) if r.info.run_id != champ]; print('kept champion run:', champ[:12])"
```

### Verify the registered model still has @champion

```bash
docker exec airflow_scheduler python -c "from mlflow.tracking import MlflowClient; c=MlflowClient(tracking_uri='http://mlflow:5001'); mv=c.get_model_version_by_alias('GoalScorerModel','champion'); print(f'v{mv.version}  run={mv.run_id[:12]}')"
```

---

## 7. Final sanity check

```bash
$PSQL -c "SELECT 'predictions' tbl, COUNT(*) FROM predictions UNION ALL SELECT 'ingestion_statistics', COUNT(*) FROM ingestion_statistics UNION ALL SELECT 'training_stats (promoted)', COUNT(*) FROM training_stats WHERE promoted=true;"
```

```bash
docker exec airflow_scheduler bash -c 'for d in raw_data good_data bad_data; do echo "$d: $(ls /opt/airflow/data/$d/ 2>/dev/null | wc -l) files"; done'
```

```bash
curl -s http://localhost:8000/health | python3 -m json.tool
```

```bash
curl -s http://localhost:8000/model/info | python3 -m json.tool
```

```bash
$COMPOSE ps
```

### Pass criteria

- `raw_data`, `good_data`, `bad_data` all at **0 files**
- `training_stats (promoted)` = **1 row** (your drift baseline)
- `/model/info` returns a valid `model_version`
- Every container `Up (healthy)`

---

## 8. Warm-up (~30 min before defense)

Drop a couple of clean demo files into `raw_data/` so Grafana panels show real time series before the live demo.

```bash
cp ~/demo-files/clean_1.csv ~/dsp-project/api/data/raw_data/
```

```bash
sleep 90
```

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/data/raw_data/*.csv'
```

---

## TL;DR — minimal sequence

If you only have 60 seconds:

```bash
docker exec airflow_scheduler bash -c 'rm -f /opt/airflow/data/raw_data/*.csv /opt/airflow/data/good_data/*.csv /opt/airflow/data/bad_data/*.csv'
```

```bash
docker exec predictions_db psql -U postgres -d predictions_db -c "DELETE FROM predictions WHERE source IN ('smoke-test','bulk-test','bulk-drift-test','drift-test','demo-trigger','laptop-smoke','local-smoke-test','test');"
```

```bash
docker exec predictions_db psql -U postgres -d predictions_db -c "DELETE FROM ingestion_statistics WHERE file_path IN ('demo_synthetic.csv','smoke_test_high_critical.csv','zz_schema_broken.csv');"
```

```bash
docker exec airflow_scheduler airflow variables set prediction_processed_files '[]'
```

```bash
docker exec airflow_scheduler bash -c 'for d in raw_data good_data bad_data; do echo "$d: $(ls /opt/airflow/data/$d/ | wc -l)"; done'
```
