from airflow.decorators import dag, task
from airflow.hooks.postgres_hook import PostgresHook
from datetime import datetime
import requests
import os

@dag(
    schedule="*/1 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
)
def ingestion_dag():

    @task
    def read_data():
        pass

    @task
    def validate_data(data):
        pass

    @task
    def save_statistics(validation_result):
        """
        Saves a summary of the validation results into the PostgreSQL database.
        Uses Airflow's PostgresHook to connect to the database securely
        (no hardcoded passwords).
        """

        # Connect to the database using the Airflow connection named "postgres_default"
        # This connection is set up in Airflow UI > Admin > Connections
        hook = PostgresHook(postgres_conn_id="postgres_default")

        # Create the table if it doesn't already exist
        hook.run("""
            CREATE TABLE IF NOT EXISTS ingestion_statistics (
                id                  SERIAL PRIMARY KEY,
                file_path           TEXT,
                criticality         TEXT,
                total_expectations  INTEGER,
                failed_expectations INTEGER,
                success_percent     FLOAT,
                ingested_at         TIMESTAMP DEFAULT NOW()
            );
        """)

        # Insert one row with the statistics from this DAG run
        hook.run(
            """
            INSERT INTO ingestion_statistics
                (file_path, criticality, total_expectations, failed_expectations, success_percent)
            VALUES
                (%s, %s, %s, %s, %s)
            """,
            parameters=(
                validation_result["file_path"],
                validation_result["criticality"],
                validation_result["total_expectations"],
                validation_result["failed_expectations"],
                validation_result["success_percent"],
            )
        )

        print(f"Statistics saved for file: {validation_result['file_path']}")

    @task
    def send_alerts(validation_result):
        """
        Sends a Teams notification only if criticality is medium or high.
        Low and none are ignored to avoid alert fatigue.
        """

        criticality = validation_result["criticality"]

        # Only alert for medium or high — skip low and none
        if criticality not in ("medium", "high"):
            print(f"Criticality is '{criticality}' — no alert sent.")
            return

        # Read the Teams webhook URL from an environment variable (never hardcode it!)
        # Set this in your Docker .env file as: TEAMS_WEBHOOK_URL=https://...
        webhook_url = os.getenv("TEAMS_WEBHOOK_URL")

        if not webhook_url:
            raise ValueError("TEAMS_WEBHOOK_URL environment variable is not set!")

        # Build the message to send to Teams
        message = {
            "text": (
                f"⚠️ **Data Quality Alert**\n\n"
                f"**File:** {validation_result['file_path']}\n"
                f"**Criticality:** {criticality.upper()}\n"
                f"**Rules checked:** {validation_result['total_expectations']}\n"
                f"**Rules failed:** {validation_result['failed_expectations']}\n"
                f"**Success rate:** {validation_result['success_percent']}%"
            )
        }

        # Send the message to the Teams channel
        response = requests.post(webhook_url, json=message)

        if response.status_code == 200:
            print(f"Teams alert sent successfully for file: {validation_result['file_path']}")
        else:
            raise Exception(f"Failed to send Teams alert. Status: {response.status_code}, Response: {response.text}")

    @task
    def split_and_save_data(validation_result):
        pass

    data = read_data()
    validation_result = validate_data(data)
    save_statistics(validation_result)
    send_alerts(validation_result)
    split_and_save_data(validation_result)


ingestion_dag()
