from airflow.sdk import dag, task
from airflow.providers.postgres.hooks.postgres import PostgresHook
from datetime import datetime, timedelta
import requests
import os
import random
import great_expectations as gx
import pandas as pd
from io import StringIO

from sentry_setup import sentry_on_failure

<<<<<<< Updated upstream
# GX project lives at airflow/gx/gx/great_expectations.yml on the host, which
# the airflow + nginx containers see as /opt/airflow/gx/gx/. GX Core 1.x's
# get_context(project_root_dir=X) APPENDS "gx/" to X, so we pass the parent
# (/opt/airflow/gx) and GX resolves to /opt/airflow/gx/gx/. Passing the inner
# path here makes GX silently create a NEW project at /opt/airflow/gx/gx/gx/
# and write Data Docs there, where nginx never looks.
GX_PROJECT_ROOT = "/opt/airflow/gx"
DATA_DOCS_INDEX = f"{GX_PROJECT_ROOT}/gx/uncommitted/data_docs/local_site/index.html"
=======
# GX project lives under airflow/gx/gx/ (great_expectations.yml), mounted at
# /opt/airflow/gx/gx inside Airflow and nginx containers.
GX_PROJECT_ROOT = "/opt/airflow/gx/gx"
DATA_DOCS_INDEX = f"{GX_PROJECT_ROOT}/uncommitted/data_docs/local_site/index.html"
>>>>>>> Stashed changes


# ---------------------------------------------------------------------------
# Default task-level args
#   - retries with exponential backoff (1 → 2 → 4 → 10 min cap)
#   - on_failure_callback ships exceptions to Sentry
# ---------------------------------------------------------------------------
_DEFAULT_ARGS = {
    "retries": 3,
    "retry_delay": timedelta(minutes=1),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=10),
    "on_failure_callback": sentry_on_failure,
}


@dag(
    schedule="*/1 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=_DEFAULT_ARGS,
)
def ingestion_dag():

    @task.short_circuit
    def read_data():
        raw_data_folder = "/opt/airflow/data/raw_data"
        files = [f for f in os.listdir(raw_data_folder) if f.endswith(".csv")]

        if not files:
            print("No files found in raw_data — skipping DAG run.")
            return False

        chosen_file = random.choice(files)
        file_path = os.path.join(raw_data_folder, chosen_file)

        with open(file_path, "r") as f:
            content = f.read()

        os.remove(file_path)

        return {"file_path": chosen_file, "content": content}

    @task
    def validate_data(data):
        df = pd.read_csv(StringIO(data["content"]))

        # File context is required to generate Data Docs
        context = gx.get_context(mode="file", project_root_dir=GX_PROJECT_ROOT)

        # Unique identifiers per file to avoid conflicts across DAG runs
        file_id = data["file_path"].replace(".csv", "").replace(" ", "_")

        # ── Data source (reuse if already registered) ──────────────
        try:
            data_source = context.data_sources.add_pandas("ingestion_source")
        except Exception:
            data_source = context.data_sources.get("ingestion_source")

        asset_name = f"asset_{file_id}"
        try:
            data_asset = data_source.add_dataframe_asset(asset_name)
        except Exception:
            data_source.delete_asset(asset_name)
            data_asset = data_source.add_dataframe_asset(asset_name)
        batch_definition = data_asset.add_batch_definition_whole_dataframe("batch")

        # ── Expectation suite (create fresh or overwrite) ───────────
        suite = gx.ExpectationSuite(name="ingestion_suite")
        suite.add_expectation(gx.expectations.ExpectColumnToExist(column="date"))
        suite.add_expectation(gx.expectations.ExpectColumnToExist(column="scorer"))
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
        suite.add_expectation(
            gx.expectations.ExpectColumnValuesToMatchRegex(
                column="scorer", regex=r"^[A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ\s\.\-\'\,]+$"
            )
        )
        try:
            suite = context.suites.add(suite)
        except Exception:
            context.suites.delete("ingestion_suite")
            suite = context.suites.add(suite)

        # ── Validation definition (unique per file) ─────────────────
        val_def_name = f"validation_{file_id}"
        validation_definition = gx.ValidationDefinition(
            name=val_def_name,
            data=batch_definition,
            suite=suite,
        )
        try:
            validation_definition = context.validation_definitions.add(
                validation_definition
            )
        except Exception:
            context.validation_definitions.delete(val_def_name)
            validation_definition = context.validation_definitions.add(
                validation_definition
            )

        # ── Checkpoint (unique per file)
        checkpoint_name = f"checkpoint_{file_id}"
        checkpoint = gx.Checkpoint(
            name=checkpoint_name,
            validation_definitions=[validation_definition],
        )
        try:
            checkpoint = context.checkpoints.add(checkpoint)
        except Exception:
            context.checkpoints.delete(checkpoint_name)
            checkpoint = context.checkpoints.add(checkpoint)

        results = checkpoint.run(batch_parameters={"dataframe": df})

        # ── Build GX Data Docs ──────────────────────────────────────
        context.build_data_docs()
        data_docs_path = DATA_DOCS_INDEX
        print(f"[GX] Data Docs generated at: {data_docs_path}")

        result_detail = list(results.run_results.values())[0]
        stats = result_detail.statistics
        total = stats["evaluated_expectations"]
        failed = stats["unsuccessful_expectations"]
        success_percent = stats["success_percent"]

        # ── Per-error-type counts from individual expectation results ──
        total_rows = len(df)
        missing_value_rows = 0
        invalid_range_rows = 0
        invalid_category_rows = 0
        format_error_rows = 0
        schema_error = False

        for exp_result in result_detail.results:
            exp_type = exp_result.expectation_config.type
            unexpected_count = exp_result.result.get("unexpected_count", 0) or 0

            if exp_type == "expect_column_to_exist":
                if not exp_result.success:
                    schema_error = True
            elif exp_type == "expect_column_values_to_not_be_null":
                missing_value_rows = max(missing_value_rows, unexpected_count)
            elif exp_type == "expect_column_values_to_be_between":
                invalid_range_rows = max(invalid_range_rows, unexpected_count)
            elif exp_type == "expect_column_values_to_be_in_set":
                invalid_category_rows = max(invalid_category_rows, unexpected_count)
            elif exp_type == "expect_column_values_to_match_regex":
                format_error_rows = max(format_error_rows, unexpected_count)

        invalid_percent = 100 - success_percent

        if failed == 0:
            criticality = "none"
        elif schema_error or invalid_percent > 50:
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
            "total_rows": total_rows,
            "missing_value_rows": missing_value_rows,
            "invalid_range_rows": invalid_range_rows,
            "invalid_category_rows": invalid_category_rows,
            "format_error_rows": format_error_rows,
            "schema_error": schema_error,
            "data_docs_path": data_docs_path,
        }

    @task
    def save_statistics(validation_result):
        hook = PostgresHook(postgres_conn_id="postgres_default")

        hook.run(
            """
            CREATE TABLE IF NOT EXISTS ingestion_statistics (
                id                    SERIAL PRIMARY KEY,
                file_path             TEXT,
                total_rows            INTEGER,
                missing_value_rows    INTEGER,
                invalid_range_rows    INTEGER,
                invalid_category_rows INTEGER,
                format_error_rows     INTEGER,
                schema_error          BOOLEAN,
                criticality           TEXT,
                total_expectations    INTEGER,
                failed_expectations   INTEGER,
                success_percent       FLOAT,
                ingested_at           TIMESTAMP DEFAULT NOW()
            );
        """
        )

        hook.run(
            """
            INSERT INTO ingestion_statistics (
                file_path, total_rows, missing_value_rows, invalid_range_rows,
                invalid_category_rows, format_error_rows, schema_error, criticality,
                total_expectations, failed_expectations, success_percent
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            parameters=(
                validation_result["file_path"],
                validation_result["total_rows"],
                validation_result["missing_value_rows"],
                validation_result["invalid_range_rows"],
                validation_result["invalid_category_rows"],
                validation_result["format_error_rows"],
                validation_result["schema_error"],
                validation_result["criticality"],
                validation_result["total_expectations"],
                validation_result["failed_expectations"],
                validation_result["success_percent"],
            ),
        )

        print(f"Statistics saved for file: {validation_result['file_path']}")

    @task
    def send_alerts(validation_result):
        criticality = validation_result["criticality"]

        if criticality not in ("medium", "high"):
            print(f"Criticality is '{criticality}' — no alert sent.")
            return

        webhook_url = os.getenv("TEAMS_GE_DATA_QUALITY_ALERT")

        # A missing webhook is a configuration gap, not a data error. Consistent
        # with the dead-webhook handling below ("alerting is observability, not
        # correctness"), skip gracefully instead of failing the DAG run — the
        # good/bad split and statistics have already been persisted.
        if not webhook_url:

            raise ValueError("TEAMS_GE_DATA_QUALITY_ALERT environment variable is not set!")

        data_docs_path = validation_result.get("data_docs_path", "N/A")
        # Public URL for the Data Docs HTML — set DATA_DOCS_URL on the droplet
        # (e.g. https://datadocs.shanmu.me/index.html). Local dev falls back to nginx on 8088.
        data_docs_url = os.getenv("DATA_DOCS_URL", "http://localhost:8088/index.html")

        # Power Automate Workflows expect a valid Adaptive Card as the request
        # body; the legacy {"text": ...} shape is rejected with InvalidBotAdaptiveCard
        # (400, "Property 'type' must be 'AdaptiveCard'").
        message = {
            "type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.5",
            "body": [
                {
                    "type": "TextBlock",
                    "text": "⚠️ Data Quality Alert",
                    "weight": "Bolder",
                    "size": "Medium",
                    "color": "Warning",
                    "wrap": True,
                },
                {
                    "type": "FactSet",
                    "spacing": "Small",
                    "facts": [
                        {"title": "File:",         "value": validation_result["file_path"]},
                        {"title": "Criticality:",  "value": criticality.upper()},
                        {"title": "Rules checked:", "value": str(validation_result["total_expectations"])},
                        {"title": "Rules failed:",  "value": str(validation_result["failed_expectations"])},
                        {"title": "Success rate:",  "value": f"{validation_result['success_percent']}%"},
                    ],
                },
            ],
            "actions": [
                {
                    "type": "Action.OpenUrl",
                    "title": "Open Data Docs report",
                    "url": data_docs_url,
                }
            ],
        }

        # Alerting is observability, not correctness — a dead webhook should
        # not fail the DAG and lose the ingestion stats / good-bad split that
        # already succeeded. Log loudly, but keep going.
        try:
            response = requests.post(webhook_url, json=message, timeout=10)
            # Power Automate (Workflows) returns 202 Accepted; legacy O365
            # Connectors returned 200. Treat any 2xx as a successful handoff.
            if 200 <= response.status_code < 300:

<<<<<<< Updated upstream
                print(
                    f"Teams alert sent (HTTP {response.status_code}) for file: "
                    f"{validation_result['file_path']}"
                )
            else:
                print(
                    f"WARNING: Teams alert returned HTTP {response.status_code} "
                    f"(non-fatal). Body: {response.text[:300]}"
                )
        except requests.RequestException as exc:
            print(f"WARNING: Teams alert request failed (non-fatal): {exc}")
=======
        if response.status_code in (200, 202):
            print(
                f"Teams alert sent successfully for file: {validation_result['file_path']}"
            )
        else:
            raise Exception(
                f"Failed to send Teams alert. Status: {response.status_code}, Response: {response.text}"
            )
>>>>>>> Stashed changes

    @task
    def split_and_save_data(validation_result):
        content = validation_result["content"]
        criticality = validation_result["criticality"]

        good_data_folder = "/opt/airflow/data/good_data"
        bad_data_folder = "/opt/airflow/data/bad_data"

        for folder in [good_data_folder, bad_data_folder]:
            if os.path.exists(folder) and not os.path.isdir(folder):
                os.remove(folder)
            os.makedirs(folder, exist_ok=True)

        df = pd.read_csv(StringIO(content))
        file_name = validation_result["file_path"]

        if criticality == "none":
            df.to_csv(os.path.join(good_data_folder, file_name), index=False)

        elif validation_result["schema_error"]:
            # File-level structural error (missing column) — whole file is bad
            df.to_csv(os.path.join(bad_data_folder, file_name), index=False)

        else:
            # Start with nulls in any column
            bad_mask = df.isnull().any(axis=1)

            # Flag duplicate rows (keep first occurrence as good)
            bad_mask = bad_mask | df.duplicated(keep="first")

            # Catch non-numeric or out-of-range minute values (0-120)
            if "minute" in df.columns:
                minute_numeric = pd.to_numeric(df["minute"], errors="coerce")
                bad_minute = (
                    minute_numeric.isna()
                    | (minute_numeric < 0)
                    | (minute_numeric > 120)
                )
                bad_mask = bad_mask | bad_minute

            # Catch invalid own_goal values (must be True/False)
            if "own_goal" in df.columns:
                bad_own_goal = ~df["own_goal"].isin(
                    [True, False, "True", "False", 1, 0, 1.0, 0.0]
                )
                bad_mask = bad_mask | bad_own_goal

            # Catch invalid penalty values (must be True/False)
            if "penalty" in df.columns:
                bad_penalty = ~df["penalty"].isin(
                    [True, False, "True", "False", 1, 0, 1.0, 0.0]
                )
                bad_mask = bad_mask | bad_penalty

            # Catch invalid scorer format (must be alphabetic name characters)
            if "scorer" in df.columns:
                valid_scorer = df["scorer"].astype(str).str.match(
                    r"^[A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ\s\.\-\'\,]+$"
                )
                bad_mask = bad_mask | ~valid_scorer

            good_df = df[~bad_mask]
            bad_df = df[bad_mask]

            if not good_df.empty:
                good_df.to_csv(
                    os.path.join(good_data_folder, f"good_{file_name}"), index=False
                )
            if not bad_df.empty:
                bad_df.to_csv(
                    os.path.join(bad_data_folder, f"bad_{file_name}"), index=False
                )

    data = read_data()
    validation_result = validate_data(data)
    save_statistics(validation_result)
    send_alerts(validation_result)
    split_and_save_data(validation_result)


ingestion_dag()
