"""
Runs once during airflow-init to create application tables in PostgreSQL.
Executed after `airflow db migrate` so the database is already reachable.
"""
import os
from sqlalchemy import create_engine, text

conn_str = os.environ["AIRFLOW__DATABASE__SQL_ALCHEMY_CONN"]
engine = create_engine(conn_str)

with engine.connect() as conn:
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS ingestion_statistics (
            id                  SERIAL PRIMARY KEY,
            file_path           TEXT,
            criticality         TEXT,
            total_expectations  INTEGER,
            failed_expectations INTEGER,
            success_percent     FLOAT,
            ingested_at         TIMESTAMP DEFAULT NOW()
        )
    """))
    conn.commit()

print("ingestion_statistics table ready.")
