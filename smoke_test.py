#!/usr/bin/env python3
"""
End-to-end pipeline smoke test — Issue #96
==========================================
Verifies the full pipeline:
  raw_data → ingestion_dag → ingestion_statistics → good_data
  → batch_predict → predictions (DB)

Prerequisites:
  - docker compose -f docker-compose-dev.yml up --build
  - pip install requests psycopg2-binary

Run:
  python smoke_test.py

Exit codes:
  0 — all checks passed
  1 — one or more checks failed
"""

import csv
import io
import os
import shutil
import sys
import time

import psycopg2
import requests

# ── Configuration (matches .env defaults) ────────────────────────────────────
API_URL      = os.getenv("API_URL",      "http://localhost:8000")
DB_HOST      = os.getenv("DB_HOST",      "localhost")
DB_PORT      = int(os.getenv("DB_PORT",  "5432"))
DB_NAME      = os.getenv("DB_NAME",      "predictions_db")
DB_USER      = os.getenv("DB_USER",      "postgres")
DB_PASSWORD  = os.getenv("DB_PASSWORD",  "postgres")

# Folder shared between host and the Airflow container (mapped via docker-compose volume)
RAW_DATA_DIR = os.getenv("RAW_DATA_DIR", "api/data/raw_data")

# How long to wait for ingestion_dag to process the file (seconds)
INGESTION_TIMEOUT = int(os.getenv("INGESTION_TIMEOUT", "120"))
POLL_INTERVAL     = 5

# A small but valid CSV the ingestion DAG can process
SMOKE_CSV_NAME = "smoke_test_data.csv"
SMOKE_CSV_ROWS = [
    ["date", "home_team", "away_team", "team", "scorer", "minute", "own_goal", "penalty"],
    ["2020-01-01", "Portugal", "Spain",     "Portugal", "Cristiano Ronaldo", "45", "False", "False"],
    ["2020-01-01", "Brazil",   "Argentina", "Brazil",   "Pelé",              "30", "False", "False"],
    ["2020-01-01", "France",   "Germany",   "France",   "Thierry Henry",     "60", "False", "False"],
]

# ── Helpers ───────────────────────────────────────────────────────────────────

PASS = "\033[92m✓\033[0m"
FAIL = "\033[91m✗\033[0m"
INFO = "\033[94m→\033[0m"

_failures = []


def ok(msg):
    print(f"  {PASS}  {msg}")


def fail(msg):
    print(f"  {FAIL}  {msg}")
    _failures.append(msg)


def info(msg):
    print(f"  {INFO}  {msg}")


def section(title):
    print(f"\n{'─' * 55}")
    print(f"  {title}")
    print(f"{'─' * 55}")


def db_connect():
    return psycopg2.connect(
        host=DB_HOST, port=DB_PORT,
        dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD,
    )


# ── Steps ─────────────────────────────────────────────────────────────────────

def step1_api_health():
    section("Step 1 — API health check")
    try:
        r = requests.get(f"{API_URL}/health", timeout=5)
        if r.status_code == 200:
            ok(f"API is up ({API_URL})")
        else:
            fail(f"API /health returned {r.status_code}")
    except requests.RequestException as e:
        fail(f"Cannot reach API: {e}")


def step2_db_health():
    section("Step 2 — Database connectivity")
    try:
        conn = db_connect()
        conn.close()
        ok(f"Connected to {DB_NAME} on {DB_HOST}:{DB_PORT}")
    except Exception as e:
        fail(f"Cannot connect to database: {e}")


def step3_place_csv():
    section("Step 3 — Place smoke CSV in raw_data/")
    os.makedirs(RAW_DATA_DIR, exist_ok=True)
    dest = os.path.join(RAW_DATA_DIR, SMOKE_CSV_NAME)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerows(SMOKE_CSV_ROWS)

    with open(dest, "w", newline="") as f:
        f.write(buf.getvalue())

    if os.path.exists(dest):
        ok(f"Placed {SMOKE_CSV_NAME} in {RAW_DATA_DIR}/")
    else:
        fail(f"Failed to write {dest}")


def step4_wait_for_ingestion():
    section("Step 4 — Wait for ingestion_dag to process the file")
    info(f"Polling ingestion_statistics every {POLL_INTERVAL}s (timeout: {INGESTION_TIMEOUT}s) ...")

    deadline = time.time() + INGESTION_TIMEOUT
    found = False

    while time.time() < deadline:
        # File disappearing from raw_data means the DAG picked it up
        csv_gone = not os.path.exists(os.path.join(RAW_DATA_DIR, SMOKE_CSV_NAME))

        # Check the DB for a statistics record
        try:
            conn = db_connect()
            cur = conn.cursor()
            cur.execute(
                "SELECT id, criticality, total_rows FROM ingestion_statistics "
                "WHERE file_path = %s ORDER BY ingested_at DESC LIMIT 1",
                (SMOKE_CSV_NAME,),
            )
            row = cur.fetchone()
            conn.close()
        except Exception:
            row = None

        if row:
            rec_id, criticality, total_rows = row
            ok(f"ingestion_statistics record found (id={rec_id}, criticality={criticality}, rows={total_rows})")
            found = True
            break

        if csv_gone:
            info("File consumed by DAG — waiting for DB record ...")

        time.sleep(POLL_INTERVAL)

    if not found:
        fail(f"No ingestion_statistics record appeared within {INGESTION_TIMEOUT}s")

    return found


def step5_batch_predict():
    section("Step 5 — Call POST /batch_predict")

    # Build a minimal CSV with scorer + team + opponent
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["scorer", "team", "opponent"])
    for row in SMOKE_CSV_ROWS[1:]:   # skip header
        scorer = row[4]
        team   = row[3]
        writer.writerow([scorer, team, ""])

    csv_bytes = buf.getvalue().encode("utf-8")

    try:
        r = requests.post(
            f"{API_URL}/batch_predict",
            params={"source": "smoke_test"},
            files={"file": ("smoke_batch.csv", io.BytesIO(csv_bytes), "text/csv")},
            timeout=30,
        )
    except requests.RequestException as e:
        fail(f"batch_predict request failed: {e}")
        return False

    if r.status_code != 200:
        fail(f"/batch_predict returned {r.status_code}: {r.text[:200]}")
        return False

    data = r.json()
    total      = data.get("total", 0)
    successful = data.get("successful", 0)
    failed     = data.get("failed", 0)

    if successful == 0:
        fail(f"batch_predict: 0 successful out of {total} rows")
        return False

    ok(f"batch_predict: {successful}/{total} rows predicted ({failed} failed)")
    return True


def step6_check_predictions_in_db():
    section("Step 6 — Verify prediction records in database")
    try:
        conn = db_connect()
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM predictions WHERE source = 'smoke_test'"
        )
        count = cur.fetchone()[0]
        conn.close()
    except Exception as e:
        fail(f"DB query failed: {e}")
        return

    if count > 0:
        ok(f"Found {count} prediction record(s) with source='smoke_test'")
    else:
        fail("No prediction records found in DB for source='smoke_test'")


def step7_cleanup():
    section("Step 7 — Cleanup smoke test records")
    # Remove CSV if it somehow still exists
    leftover = os.path.join(RAW_DATA_DIR, SMOKE_CSV_NAME)
    if os.path.exists(leftover):
        os.remove(leftover)
        info(f"Removed leftover {SMOKE_CSV_NAME}")

    # Remove smoke_test prediction rows from DB
    try:
        conn = db_connect()
        cur = conn.cursor()
        cur.execute("DELETE FROM predictions WHERE source = 'smoke_test'")
        deleted = cur.rowcount
        conn.commit()
        conn.close()
        ok(f"Removed {deleted} smoke_test prediction record(s) from DB")
    except Exception as e:
        info(f"Could not clean up DB records: {e}")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("\n" + "=" * 55)
    print("  DSP Pipeline Smoke Test")
    print("=" * 55)

    start = time.time()

    step1_api_health()
    step2_db_health()

    # Abort early if infrastructure is not up
    if _failures:
        print(f"\n{'=' * 55}")
        print("  ❌  Infrastructure not ready — aborting smoke test.")
        print(f"{'=' * 55}\n")
        sys.exit(1)

    step3_place_csv()
    ingested = step4_wait_for_ingestion()

    if ingested:
        step5_batch_predict()
        step6_check_predictions_in_db()
    else:
        fail("Skipped steps 5 & 6 — ingestion did not complete in time")

    step7_cleanup()

    elapsed = time.time() - start
    print(f"\n{'=' * 55}")
    if _failures:
        print(f"  ❌  {len(_failures)} check(s) FAILED  ({elapsed:.1f}s)")
        for f in _failures:
            print(f"      • {f}")
        print(f"{'=' * 55}\n")
        sys.exit(1)
    else:
        print(f"  ✅  All checks passed  ({elapsed:.1f}s)")
        print(f"{'=' * 55}\n")
        sys.exit(0)


if __name__ == "__main__":
    main()