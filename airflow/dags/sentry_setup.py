"""
sentry_setup.py — Sentry error tracking for Airflow DAGs.

Usage in a DAG file:
    from sentry_setup import sentry_on_failure

    with DAG(..., default_args={"on_failure_callback": sentry_on_failure}):
        ...

Init runs at DAG-file parse time. If SENTRY_DSN is unset, Sentry is a no-op.
"""
import os

if os.environ.get("SENTRY_DSN"):
    import sentry_sdk

    sentry_sdk.init(
        dsn=os.environ["SENTRY_DSN"],
        environment=os.environ.get("APP_ENV", "staging"),
        release=os.environ.get("APP_VERSION", "unknown"),
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0")),
        send_default_pii=False,
    )


def sentry_on_failure(context) -> None:
    """Airflow task on_failure_callback — forwards the exception to Sentry."""
    if not os.environ.get("SENTRY_DSN"):
        return

    import sentry_sdk

    ti = context.get("task_instance")
    exc = context.get("exception")

    with sentry_sdk.push_scope() as scope:
        if ti is not None:
            scope.set_tag("airflow.dag_id",  getattr(ti, "dag_id", "unknown"))
            scope.set_tag("airflow.task_id", getattr(ti, "task_id", "unknown"))
            scope.set_tag("airflow.run_id",  getattr(ti, "run_id",  "unknown"))
        if exc is not None:
            sentry_sdk.capture_exception(exc)
        else:
            sentry_sdk.capture_message(
                f"Airflow task failed: {getattr(ti, 'task_id', '?')}",
                level="error",
            )
