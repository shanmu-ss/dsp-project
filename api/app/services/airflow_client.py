"""
Minimal Airflow 3.x REST client — just enough to trigger the ingestion DAG.

Airflow 3.x auth flow:
  1. POST {base}/auth/token  {username, password}      -> {"access_token": "<jwt>"}
  2. POST {base}/api/v2/dags/{dag_id}/dagRuns          (Bearer <jwt>)

The route layer treats a failed trigger as non-fatal: the CSV is already on the
shared raw_data volume, so the scheduled (*/1) ingestion run will pick it up even
if the immediate trigger fails.
"""
import os
import uuid
from datetime import datetime, timezone

import requests


class AirflowClientError(RuntimeError):
    """Raised when authentication or DAG triggering against Airflow fails."""


class AirflowClient:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        timeout: int = 15,
    ):
        if not base_url:
            raise AirflowClientError("AIRFLOW_API_URL is not configured.")
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "AirflowClient":
        return cls(
            base_url=os.getenv("AIRFLOW_API_URL", ""),
            username=os.getenv("AIRFLOW_API_USER", "admin"),
            password=os.getenv("AIRFLOW_API_PASSWORD", ""),
        )

    def _get_token(self) -> str:
        try:
            resp = requests.post(
                f"{self.base_url}/auth/token",
                json={"username": self.username, "password": self.password},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise AirflowClientError(f"Could not reach Airflow auth endpoint: {exc}")

        if resp.status_code != 200:
            raise AirflowClientError(
                f"Airflow auth failed (HTTP {resp.status_code}): {resp.text[:200]}"
            )
        try:
            data = resp.json()
        except ValueError:
            raise AirflowClientError("Airflow auth returned a non-JSON response.")

        token = data.get("access_token") or data.get("jwt") or data.get("token")
        if not token:
            raise AirflowClientError("Airflow auth response did not contain a token.")
        return token

    def trigger_dag(self, dag_id: str, conf: dict | None = None) -> str:
        """Trigger a DAG run. Returns the dag_run_id. Raises AirflowClientError."""
        token = self._get_token()
        run_id = f"api_upload__{datetime.now(timezone.utc):%Y%m%dT%H%M%S}__{uuid.uuid4().hex[:6]}"
        body = {
            "dag_run_id": run_id,
            "logical_date": datetime.now(timezone.utc).isoformat(),
            "conf": conf or {},
        }
        try:
            resp = requests.post(
                f"{self.base_url}/api/v2/dags/{dag_id}/dagRuns",
                json=body,
                headers={"Authorization": f"Bearer {token}"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise AirflowClientError(f"Could not reach Airflow dagRuns endpoint: {exc}")

        if resp.status_code not in (200, 201):
            raise AirflowClientError(
                f"DAG trigger failed (HTTP {resp.status_code}): {resp.text[:200]}"
            )

        try:
            return resp.json().get("dag_run_id", run_id)
        except ValueError:
            return run_id
