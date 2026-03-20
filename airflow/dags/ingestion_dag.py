from airflow.decorators import dag, task
from airflow.hooks.postgres_hook import PostgresHook
from datetime import datetime
import requests
import os
import great_expectations as gx
import pandas as pd
from io import StringIO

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
#         assuming data looks like this: {
#                                          "file_path": "some_file.csv",
#                                           "content": "the raw CSV content as a string"
#                                          }
        df = pd.read_csv(StringIO(data["content"]))
        context = gx.get_context()

        # telling gx about our data
        data_source = context.data_sources.add_pandas("my_data_source")
        data_asset = data_source.add_dataframe_asset("my_data_asset")
        batch_definition = data_asset.add_batch_definition_whole_dataframe("my_batch")
        batch = batch_definition.get_batch(batch_parameters={"dataframe": df})

        #creating expectation suite
        suite = gx.ExpectationSuite(name="ingestion_suite")
        suite = context.suites.add(suite)

        #adding expectations. part of the expectation suite. this is where we define our collection of rules.
        suite.add_expectation(
        gx.expectations.ExpectColumnToExist(column="date")
        )
        suite.add_expectation(
            gx.expectations.ExpectColumnToExist(column="scorer")
        )
        suite.add_expectation(
            gx.expectations.ExpectColumnValuesToNotBeNull(column="date")
        )
        suite.add_expectation(
            gx.expectations.ExpectColumnValuesToNotBeNull(column="home_team")
        )
        suite.add_expectation(
            gx.expectations.ExpectColumnValuesToBeInSet(
                column="own_goal", value_set=[True, False]
            )
        )
        suite.add_expectation(
            gx.expectations.ExpectColumnValuesToBeInSet(
                column="penalty", value_set=[True, False]
            )
        )
        suite.add_expectation(
            gx.expectations.ExpectColumnValuesToBeBetween(
                column="minute", min_value=0, max_value=120
            )
        )

        #defining our validation definition
        validation_definition = gx.ValidationDefinition(
        name="ingestion_validation",
        data=batch_definition,
        suite=suite,
        )
        validation_definition = context.validation_definitions.add(validation_definition)

        #here we run the validation with checkpoint
        checkpoint = gx.Checkpoint(
        name="ingestion_checkpoint",
        validation_definitions=[validation_definition],
        )
        checkpoint = context.checkpoints.add(checkpoint)
        #this results object now contains everything: which expectations passed, which failed,
        #how many rows were invalid, and all the details.
        results = checkpoint.run(batch_parameters={"dataframe": df})

        #we get the validation results for our specific validation definition
        result_detail = results.run_results[validation_definition]

        #counting how many expectations passed and failed
        stats = result_detail.statistics
        total = stats["evaluated_expectations"]
        failed = stats["unsuccessful_expectations"]
        success_percent = stats["success_percent"]

        invalid_percent = 100 - success_percent

        if failed == 0:
            criticality = "none"
        elif invalid_percent > 50:
            criticality = "high"
        elif invalid_percent >= 10:
            criticality = "medium"
        else:
            criticality = "low"

        return {
        "file_path": data["file_path"],
        "content": data["content"],
        "criticality": criticality,
        "total_expectations": total,
        "failed_expectations": failed,
        "success_percent": success_percent,
    }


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
