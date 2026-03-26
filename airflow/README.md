# Airflow — Ingestion DAG

## Overview

This module contains the Apache Airflow setup for automating data ingestion, validation, and alerting.

**Stack:**

- Apache Airflow 3.x (LocalExecutor)
- Great Expectations 1.3.0 (data validation)
- PostgreSQL (metadata + statistics storage)
- Microsoft Teams (alerts via webhook)

---

## DAG: `ingestion_dag`

Runs every minute and processes one CSV file from the `raw_data` folder.

### Tasks

| Task                  | Description                                                                     |
| --------------------- | ------------------------------------------------------------------------------- |
| `read_data`           | Picks a random CSV from `/opt/airflow/data/raw_data/`, reads it, and deletes it |
| `validate_data`       | Validates the data using Great Expectations (7 rules)                           |
| `save_statistics`     | Saves validation results to the `ingestion_statistics` table in PostgreSQL      |
| `send_alerts`         | Sends a Teams alert if criticality is `medium` or `high`                        |
| `split_and_save_data` | Splits data into `good_data` and `bad_data` folders                             |

### Criticality Levels

| Level    | Condition                                      |
| -------- | ---------------------------------------------- |
| `none`   | All expectations pass                          |
| `low`    | < 10% of expectations fail                     |
| `medium` | 10–50% of expectations fail → Teams alert sent |
| `high`   | > 50% of expectations fail → Teams alert sent  |

### Validation Rules

1. Column `date` exists
2. Column `scorer` exists
3. Column `date` has no null values
4. Column `home_team` has no null values
5. Column `own_goal` values are `True` or `False`
6. Column `penalty` values are `True` or `False`
7. Column `minute` values are between 0 and 120

---

## Setup

### Prerequisites

- Docker and Docker Compose installed
- `.env` file configured (see root README)

### Required `.env` variables

```env
AIRFLOW__CORE__SECRET_KEY=mysecretkey123456789012345678901
AIRFLOW__API__SECRET_KEY=mysecretkey123456789012345678901
AIRFLOW__CORE__FERNET_KEY=ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg=
AIRFLOW__API_AUTH__JWT_SECRET=mysecretkey123456789012345678901
AIRFLOW_CONN_POSTGRES_DEFAULT=postgresql://postgres:postgres@database:5432/predictions_db
TEAMS_WEBHOOK_URL=<your_teams_webhook_url>
```

### Start all services

```bash
docker compose -f docker-compose-dev.yml up -d
```

### Generate raw data (run once after startup)

```bash
docker exec predictions_api python /app/data/generate_data_errors.py
docker exec predictions_api python /app/data/split_data.py
docker exec predictions_api sh -c "mv /app/raw_data/* /app/data/raw_data/"

# if no raw_data folder
docker exec predictions_api sh -c "mkdir -p /app/data/raw_data && mv /app/raw_data/* /app/data/raw_data/"
```

### Access Airflow UI

URL: [http://localhost:8080](http://localhost:8080)

To get the auto-generated password:

```bash
docker exec airflow_webserver sh -c "cat /opt/airflow/simple_auth_manager_passwords.json.generated"
```

### Verify .processed_files.json

```bash
docker exec airflow_scheduler cat /opt/airflow/data/good_data/.processed_files.json
```

### How to handle a full data refresh

```bash
# 1. Clear the Airflow Variable before running the new data through
docker exec airflow_webserver airflow variables delete prediction_processed_files

# 2. Just drop the docker
docker-compose -f docker-compose-dev.yml down -v

# since -v wipes the Postgres volume (which holds the Airflow metadata DB), the Variable is automatically gone

# 3. Restart Airflow
docker compose -f docker-compose-dev.yml up -d
```

---

## GX Data Docs (Validation Report)

After the ingestion DAG runs at least once, Great Expectations automatically generates a full HTML validation report.

The report is saved to `airflow/gx/gx/uncommitted/data_docs/local_site/index.html` on your local machine (via the volume mount).

Open it in your browser at:

```
file:///[PATH_TO_PROJECT]/airflow/gx/gx/uncommitted/data_docs/local_site/index.html
```

Example on Windows:
```
file:///C:/Users/[your_username]/Documents/dsp-project/airflow/gx/gx/uncommitted/data_docs/local_site/index.html
```

> The `airflow/gx/` folder is generated at runtime and is not committed to git.
> Each team member needs to run the project locally and let the ingestion DAG run once to generate their own report.

---

## Database

Validation statistics are stored in the `ingestion_statistics` table:

```sql
SELECT * FROM ingestion_statistics ORDER BY ingested_at DESC LIMIT 10;
```

| Column                  | Description                              |
| ----------------------- | ---------------------------------------- |
| `file_path`             | Name of the processed file               |
| `total_rows`            | Total number of rows in the file         |
| `missing_value_rows`    | Rows with null values                    |
| `invalid_range_rows`    | Rows with minute value out of 0-120      |
| `invalid_category_rows` | Rows with invalid own_goal/penalty value |
| `schema_error`          | True if a required column was missing    |
| `criticality`           | none / low / medium / high               |
| `total_expectations`    | Number of rules checked                  |
| `failed_expectations`   | Number of rules that failed              |
| `success_percent`       | Percentage of rules that passed          |
| `ingested_at`           | Timestamp of ingestion                   |
