"""
CSV upload validation + safe remote fetch for the admin data-ingestion feature.

Responsibilities:
  * validate_csv_bytes  – size cap, parse-ability, required goalscorers schema
  * safe_filename       – strip path traversal, keep a stable raw_data name
  * fetch_csv_from_url  – SSRF-guarded download (http(s) only, no private IPs)

The validated bytes are written into the shared raw_data volume by the route;
the Airflow ingestion DAG (Great Expectations) performs the deep row-level
quality checks downstream, so this layer only enforces the structural contract.
"""
import io
import ipaddress
import os
import re
import socket
import uuid
from urllib.parse import urlparse

import pandas as pd
import requests

# Canonical goalscorers.csv schema — the ingestion DAG's GX suite references
# date / scorer / home_team / minute / own_goal / penalty, and training needs
# away_team / team. Requiring the full set gives clear up-front feedback.
REQUIRED_COLS = {
    "date",
    "home_team",
    "away_team",
    "team",
    "scorer",
    "minute",
    "own_goal",
    "penalty",
}

DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB


def max_upload_bytes() -> int:
    try:
        return int(os.getenv("UPLOAD_MAX_BYTES", str(DEFAULT_MAX_BYTES)))
    except ValueError:
        return DEFAULT_MAX_BYTES


class CsvValidationError(ValueError):
    """Raised when uploaded/fetched bytes are not an acceptable goalscorers CSV."""


class CsvTooLargeError(CsvValidationError):
    """Raised when the payload exceeds the configured size cap."""


class UrlFetchError(ValueError):
    """Raised when a remote CSV URL is unsafe or cannot be retrieved."""


def validate_csv_bytes(raw: bytes) -> dict:
    """Validate size, parse-ability and schema. Returns {'rows', 'columns'}.

    Raises CsvTooLargeError / CsvValidationError on any problem.
    """
    cap = max_upload_bytes()
    if len(raw) == 0:
        raise CsvValidationError("Uploaded file is empty.")
    if len(raw) > cap:
        raise CsvTooLargeError(
            f"File is {len(raw):,} bytes, exceeds the {cap:,}-byte limit."
        )

    try:
        df = pd.read_csv(io.BytesIO(raw))
    except pd.errors.EmptyDataError:
        raise CsvValidationError("CSV has no parseable data.")
    except UnicodeDecodeError:
        raise CsvValidationError("File is not valid UTF-8 text.")
    except Exception as exc:  # malformed CSV
        raise CsvValidationError(f"Could not parse CSV: {exc}")

    if df.empty:
        raise CsvValidationError("CSV contains a header but no data rows.")

    present = {str(c).strip().lower() for c in df.columns}
    missing = sorted(c for c in REQUIRED_COLS if c not in present)
    if missing:
        raise CsvValidationError(
            f"CSV is missing required columns: {', '.join(missing)}. "
            f"Expected goalscorers schema: {', '.join(sorted(REQUIRED_COLS))}."
        )

    return {"rows": int(len(df)), "columns": [str(c) for c in df.columns]}


def safe_filename(name: str) -> str:
    """Produce a collision-free, traversal-safe raw_data filename.

    Keeps a readable suffix from the original name, prefixed with a short uuid.
    """
    base = os.path.basename(name or "upload.csv")
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._") or "upload.csv"
    if not base.lower().endswith(".csv"):
        base += ".csv"
    base = base[:80]  # keep the on-disk name bounded
    return f"uploaded_{uuid.uuid4().hex[:8]}_{base}"


def _assert_public_host(hostname: str) -> None:
    """Resolve hostname and reject loopback / private / reserved addresses (SSRF)."""
    if not hostname:
        raise UrlFetchError("URL has no host.")
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        raise UrlFetchError(f"Could not resolve host: {hostname}")

    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise UrlFetchError(
                f"Refusing to fetch from non-public address ({ip}) for host {hostname}."
            )


def fetch_csv_from_url(url: str, *, timeout: int = 20) -> bytes:
    """Download a CSV from a remote URL with SSRF protection and a size cap.

    Raises UrlFetchError on unsafe URLs / network failures,
    CsvTooLargeError if the stream exceeds the size cap.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise UrlFetchError("Only http:// and https:// URLs are allowed.")
    _assert_public_host(parsed.hostname)

    cap = max_upload_bytes()
    try:
        # allow_redirects=False so a redirect can't bounce us to a private IP
        resp = requests.get(
            url, stream=True, timeout=timeout, allow_redirects=False
        )
    except requests.RequestException as exc:
        raise UrlFetchError(f"Request failed: {exc}")

    if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
        resp.close()
        raise UrlFetchError("Redirects are not allowed when fetching a CSV URL.")
    if resp.status_code != 200:
        resp.close()
        raise UrlFetchError(
            f"Remote returned HTTP {resp.status_code} when fetching the CSV."
        )

    chunks = bytearray()
    try:
        for chunk in resp.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            chunks.extend(chunk)
            if len(chunks) > cap:
                raise CsvTooLargeError(
                    f"Remote CSV exceeds the {cap:,}-byte limit."
                )
    finally:
        resp.close()

    return bytes(chunks)
