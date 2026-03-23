from airflow.sdk import dag, task
from airflow.providers.postgres.hooks.postgres import PostgresHook
from datetime import datetime
import requests
import os
import random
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
        raw_data_folder = "/opt/airflow/data/raw_data"
        files = [f for f in os.listdir(raw_data_folder) if f.endswith(".csv")]

        if not files:
            raise Exception("No files found in raw_data folder")

        chosen_file = random.choice(files)
        file_path = os.path.join(raw_data_folder, chosen_file)

        with open(file_path, "r") as f:
            content = f.read()

        os.remove(file_path)

        return {"file_path": chosen_file, "content": content}

    @task
    def validate_data(data):
        df = pd.read_csv(StringIO(data["content"]))
        context = gx.get_context(mode="ephemeral")

        data_source = context.data_sources.add_pandas("my_data_source")
        data_asset = data_source.add_dataframe_asset("my_data_asset")
        batch_definition = data_asset.add_batch_definition_whole_dataframe("my_batch")
        batch = batch_definition.get_batch(batch_parameters={"dataframe": df})

        suite = gx.ExpectationSuite(name="ingestion_suite")
        suite = context.suites.add(suite)

        suite.add_expectation(gx.expectations.ExpectColumnToExist(column="date"))
        suite.add_expectation(gx.expectations.ExpectColumnToExist(column="scorer"))
        suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="date"))
        suite.add_expectation(gx.expectations.ExpectColumnValuesToNotBeNull(column="home_team"))
        suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(column="own_goal", value_set=[True, False]))
        suite.add_expectation(gx.expectations.ExpectColumnValuesToBeInSet(column="penalty", value_set=[True, False]))
        suite.add_expectation(gx.expectations.ExpectColumnValuesToBeBetween(column="minute", min_value=0, max_value=120))

        validation_definition = gx.ValidationDefinition(
            name="ingestion_validation",
            data=batch_definition,
            suite=suite,
        )
        validation_definition = context.validation_definitions.add(validation_definition)

        checkpoint = gx.Checkpoint(
            name="ingestion_checkpoint",
            validation_definitions=[validation_definition],
        )
        checkpoint = context.checkpoints.add(checkpoint)
        results = checkpoint.run(batch_parameters={"dataframe": df})

        result_detail = list(results.run_results.values())[0]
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
        hook = PostgresHook(postgres_conn_id="postgres_default")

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
        criticality = validation_result["criticality"]

        if criticality not in ("medium", "high"):
            print(f"Criticality is '{criticality}' — no alert sent.")
            return

        webhook_url = os.getenv("TEAMS_WEBHOOK_URL")

        if not webhook_url:
            raise ValueError("TEAMS_WEBHOOK_URL environment variable is not set!")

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

        response = requests.post(webhook_url, json=message)

        if response.status_code == 200:
            print(f"Teams alert sent successfully for file: {validation_result['file_path']}")
        else:
            raise Exception(f"Failed to send Teams alert. Status: {response.status_code}, Response: {response.text}")

    @task
    def split_and_save_data(validation_result):
        content = validation_result["content"]
        criticality = validation_result["criticality"]

        good_data_folder = "/opt/airflow/data/good_data"
        bad_data_folder = "/opt/airflow/data/bad_data"

        os.makedirs(good_data_folder, exist_ok=True)
        os.makedirs(bad_data_folder, exist_ok=True)

        df = pd.read_csv(StringIO(content))
        file_name = validation_result["file_path"]

        if criticality == "none":
            df.to_csv(os.path.join(good_data_folder, file_name), index=False)

        elif validation_result["success_percent"] == 0:
            df.to_csv(os.path.join(bad_data_folder, file_name), index=False)

        else:
            # Start with nulls in any column
            bad_mask = df.isnull().any(axis=1)

            # Catch non-numeric or out-of-range minute values (0-120)
            if "minute" in df.columns:
                minute_numeric = pd.to_numeric(df["minute"], errors="coerce")
                bad_minute = minute_numeric.isna() | (minute_numeric < 0) | (minute_numeric > 120)
                bad_mask = bad_mask | bad_minute

            # Catch invalid own_goal values (must be True/False)
            if "own_goal" in df.columns:
                bad_own_goal = ~df["own_goal"].isin([True, False, "True", "False", 1, 0, 1.0, 0.0])
                bad_mask = bad_mask | bad_own_goal

            # Catch invalid penalty values (must be True/False)
            if "penalty" in df.columns:
                bad_penalty = ~df["penalty"].isin([True, False, "True", "False", 1, 0, 1.0, 0.0])
                bad_mask = bad_mask | bad_penalty

            good_df = df[~bad_mask]
            bad_df = df[bad_mask]

            if not good_df.empty:
                good_df.to_csv(os.path.join(good_data_folder, f"good_{file_name}"), index=False)
            if not bad_df.empty:
                bad_df.to_csv(os.path.join(bad_data_folder, f"bad_{file_name}"), index=False)

    data = read_data()
    validation_result = validate_data(data)
    save_statistics(validation_result)
    send_alerts(validation_result)
    split_and_save_data(validation_result)


ingestion_dag()
