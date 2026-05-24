# Airflow DAGs Reference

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

---

## ingestion_dag — Data Ingestion & Validation

| Property | Value |
|---|---|
| DAG ID | `ingestion_dag` |
| Schedule | Every 1 minute (`*/1 * * * *`) |
| Start date | 2026-01-01 |
| Catchup | Disabled |
| Purpose | Reads raw CSVs, validates with Great Expectations, routes to good/bad data |

### Task flow

```
read_data (ShortCircuit)
    │  Returns False if raw_data/ is empty → entire DAG skipped
    ▼
validate_data
    │  Runs GX ingestion_suite expectations
    │  Builds Data Docs HTML report
    │  Computes criticality level
    ▼
save_statistics ────── send_alerts (if criticality ≥ medium → Teams webhook)
    │
    ▼
split_and_save_data
    │  Routes valid rows → good_data/
    └  Routes invalid rows → bad_data/
```

### Validation rules (Great Expectations `ingestion_suite`)

| # | Expectation | Column | What it checks |
|---|---|---|---|
| 1 | `ExpectColumnToExist` | `date` | Column must be present |
| 2 | `ExpectColumnToExist` | `scorer` | Column must be present |
| 3 | `ExpectColumnValuesToNotBeNull` | `date` | No null values allowed |
| 4 | `ExpectColumnValuesToNotBeNull` | `home_team` | No null values allowed |
| 5 | `ExpectColumnValuesToBeInSet` | `own_goal` | Values must be `True` or `False` |
| 6 | `ExpectColumnValuesToBeInSet` | `penalty` | Values must be `True` or `False` |
| 7 | `ExpectColumnValuesToBeBetween` | `minute` | Must be between 0 and 120 |
| 8 | `ExpectColumnValuesToMatchRegex` | `scorer` | Must match name character regex |

### Criticality levels

| Level | Trigger | Teams Alert |
|---|---|---|
| `none` | All expectations pass | No |
| `low` | < 10% of expectations fail | No |
| `medium` | 10–50% of expectations fail | Yes |
| `high` | > 50% of expectations fail | Yes |

### Data routing logic

- `criticality == "none"` → entire file goes to `good_data/`
- `schema_error == True` (column dropped) → entire file goes to `bad_data/`
- Mixed file → row-level triage:
  - Rows with nulls, duplicates, out-of-range `minute`, invalid `own_goal`/`penalty`, bad `scorer` format → `bad_data/`
  - Remaining valid rows → `good_data/`

### GX Data Docs report

Generated after every validation run:
```
airflow/gx/gx/uncommitted/data_docs/local_site/index.html
```

Open this file in a browser to see the full validation history with per-expectation pass/fail details.

### Known GX issue — scorer regex

The scorer regex `^[A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ\s\.\-\'\,]+$` covers Latin Extended-A (U+0100–U+017E) but **misses Latin Extended-B (U+0180–U+024F)**. Player names with Romanian `ș`/`ț` (U+0219, U+021B) or Vietnamese `ơ` (U+01A1) will incorrectly fail the regex expectation even though they are legitimate names.

---

## prediction_dag — Batch Prediction Scheduling

| Property | Value |
|---|---|
| DAG ID | `prediction_dag` |
| Schedule | Every 2 minutes (`*/2 * * * *`) |
| Max active runs | 1 |
| Purpose | Picks up validated data files and sends to `/batch_predict` API endpoint |

### Task flow

```
check_for_new_data (ShortCircuit)
    │  Returns False if good_data/ folder is empty → DAG skipped
    ▼
make_predictions
    │  POSTs good_data CSV file to http://api:8000/batch_predict
    └  Results stored in predictions table in PostgreSQL
```

---

## DAG Management Commands

```bash
# List all registered DAGs
docker exec airflow_scheduler airflow dags list

# Unpause a DAG (required if auto-unpause did not run)
docker exec airflow_scheduler airflow dags unpause ingestion_dag
docker exec airflow_scheduler airflow dags unpause prediction_dag

# Trigger a DAG run manually
docker exec airflow_scheduler airflow dags trigger ingestion_dag
docker exec airflow_scheduler airflow dags trigger prediction_dag

# List recent runs for a DAG
docker exec airflow_scheduler airflow dags list-runs -d ingestion_dag

# Check task logs for the last run
docker exec airflow_scheduler airflow tasks logs ingestion_dag validate_data latest
```

---

## Data Flow Summary

```
goalscorers.csv
      │
      ▼ split_data.py
data_0.csv  data_1.csv  ...  data_N.csv   (clean splits)
      │
      ▼ generate_data_errors.py (corrupts ~50%)
raw_data/
  ├── data_0.csv  (clean)
  ├── data_1.csv  (corrupted — missing values, bad ranges, etc.)
  └── ...
      │
      ▼ ingestion_dag (every 1 min — picks one file)
  ┌───────────────────┐
  │   GX Validation   │──► Data Docs HTML report
  └───────────────────┘
      │
      ├── good_data/good_data_N.csv   (valid rows)
      └── bad_data/bad_data_N.csv    (invalid rows)
                │
                ▼ prediction_dag (every 2 min)
          POST /batch_predict
                │
                ▼
         predictions table (PostgreSQL)
                │
                ▼
         Past Predictions (Streamlit UI)
```

---

*← Back to [README](../README.md)*
