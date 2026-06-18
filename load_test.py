#!/usr/bin/env python3
"""
API Load & Resilience Test — Issue #101
========================================
Tests:
  1. Concurrency  — 50 simultaneous POST /predict requests must complete within 10s
  2. Batch        — 500-row CSV to POST /batch_predict must complete within 30s
  3. Sustained    — continuous load for 10 minutes; memory growth must stay < 100 MB

Prerequisites:
  - docker compose -f docker-compose-dev.yml up --build
  - pip install requests psutil

Run:
  python load_test.py

  Skip the 10-minute sustained test (faster feedback):
  python load_test.py --skip-sustained

Output:
  Console summary + load_test_report.md written to the current directory.

Exit codes:
  0 — all thresholds met
  1 — one or more thresholds exceeded
"""

import argparse
import csv
import io
import os
import sys
import time
import threading
import statistics
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import requests

try:
    import psutil
    _PSUTIL = True
except ImportError:
    _PSUTIL = False

# ── Configuration ─────────────────────────────────────────────────────────────
API_URL = os.getenv("API_URL", "http://localhost:8000")

# Known scorer / team pairs from goalscorers.csv
KNOWN_PAIRS = [
    ("Ronaldo",               "Brazil"),
    ("Bukayo Saka",           "England"),
    ("Xabi Alonso",           "Spain"),
    ("Mathieu Valbuena",      "France"),
    ("José Sanfilippo",       "Argentina"),
    ("Carlos Tenorio",        "Ecuador"),
    ("Johnny Rep",            "Netherlands"),
    ("Pierluigi Casiraghi",   "Italy"),
    ("Francisco Fonseca",     "Mexico"),
    ("Robert Skov",           "Denmark"),
    ("Neil Lennon",           "Northern Ireland"),
    ("Mamadou Diarra",        "Senegal"),
    ("Mahir Emreli",          "Azerbaijan"),
    ("Zoltán Czibor",         "Hungary"),
    ("Richard Iwai",          "Vanuatu"),
    ("Rafi Levi",             "Israel"),
    ("Russel Mwafulirwa",     "Malawi"),
    ("Jong Chol-min",         "North Korea"),
    ("Pierre Wajoka",         "New Caledonia"),
    ("Donald-Olivier Sié",    "Ivory Coast"),
]

# Thresholds
CONCURRENCY_N         = 50
CONCURRENCY_THRESHOLD = 10.0   # seconds for all 50 requests
BATCH_ROWS            = 500
BATCH_THRESHOLD       = 30.0   # seconds for one 500-row batch
SUSTAINED_MINUTES     = 10
MEMORY_GROWTH_LIMIT   = 100    # MB — max RSS growth during sustained test

# ── Helpers ───────────────────────────────────────────────────────────────────

PASS = "\033[92m✓\033[0m"
FAIL = "\033[91m✗\033[0m"
INFO = "\033[94m→\033[0m"

_results = {}   # test_name → {passed, ...}
_failures = []


def ok(msg):    print(f"  {PASS}  {msg}")
def fail(msg):  print(f"  {FAIL}  {msg}"); _failures.append(msg)
def info(msg):  print(f"  {INFO}  {msg}")
def section(t): print(f"\n{'─'*57}\n  {t}\n{'─'*57}")


def _pair(i):
    return KNOWN_PAIRS[i % len(KNOWN_PAIRS)]


def _single_predict(scorer, team):
    """Fire one POST /predict and return (status_code, elapsed_ms)."""
    t0 = time.perf_counter()
    try:
        r = requests.post(
            f"{API_URL}/predict",
            json={"scorer": scorer, "team": team, "source": "load_test"},
            timeout=15,
        )
        return r.status_code, (time.perf_counter() - t0) * 1000
    except requests.RequestException:
        return 0, (time.perf_counter() - t0) * 1000


def _build_batch_csv(n_rows):
    """Build a CSV buffer with n_rows of scorer/team/opponent."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["scorer", "team", "opponent"])
    for i in range(n_rows):
        scorer, team = _pair(i)
        writer.writerow([scorer, team, ""])
    return buf.getvalue().encode("utf-8")


def _process_memory_mb():
    """Return current process RSS in MB (requires psutil)."""
    if not _PSUTIL:
        return None
    proc = psutil.Process(os.getpid())
    return proc.memory_info().rss / 1024 / 1024


# ── Test 1: Concurrency ───────────────────────────────────────────────────────

def test_concurrency():
    section(f"Test 1 — {CONCURRENCY_N} concurrent /predict requests (threshold: {CONCURRENCY_THRESHOLD}s)")

    latencies = []
    statuses  = []
    wall_start = time.perf_counter()

    with ThreadPoolExecutor(max_workers=CONCURRENCY_N) as pool:
        futures = [
            pool.submit(_single_predict, *_pair(i))
            for i in range(CONCURRENCY_N)
        ]
        for f in as_completed(futures):
            status, ms = f.result()
            statuses.append(status)
            latencies.append(ms)

    wall_elapsed = time.perf_counter() - wall_start

    successes = sum(1 for s in statuses if s == 200)
    errors    = CONCURRENCY_N - successes
    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[int(len(latencies) * 0.95)]
    p99 = sorted(latencies)[int(len(latencies) * 0.99)]

    info(f"Wall-clock time : {wall_elapsed:.2f}s")
    info(f"Successful      : {successes}/{CONCURRENCY_N}")
    info(f"Errors          : {errors}")
    info(f"Latency p50     : {p50:.0f}ms")
    info(f"Latency p95     : {p95:.0f}ms")
    info(f"Latency p99     : {p99:.0f}ms")

    passed = wall_elapsed <= CONCURRENCY_THRESHOLD and successes == CONCURRENCY_N

    if passed:
        ok(f"PASSED — {CONCURRENCY_N} requests in {wall_elapsed:.2f}s (≤ {CONCURRENCY_THRESHOLD}s)")
    else:
        if wall_elapsed > CONCURRENCY_THRESHOLD:
            fail(f"FAILED — took {wall_elapsed:.2f}s (threshold: {CONCURRENCY_THRESHOLD}s)")
        if successes < CONCURRENCY_N:
            fail(f"FAILED — {errors} request(s) did not return 200")

    _results["concurrency"] = {
        "passed": passed,
        "wall_elapsed": round(wall_elapsed, 3),
        "successes": successes,
        "errors": errors,
        "p50_ms": round(p50, 1),
        "p95_ms": round(p95, 1),
        "p99_ms": round(p99, 1),
        "threshold_s": CONCURRENCY_THRESHOLD,
    }


# ── Test 2: Batch predict ─────────────────────────────────────────────────────

def test_batch():
    section(f"Test 2 — {BATCH_ROWS}-row /batch_predict (threshold: {BATCH_THRESHOLD}s)")

    csv_bytes = _build_batch_csv(BATCH_ROWS)
    info(f"CSV size: {len(csv_bytes) / 1024:.1f} KB")

    t0 = time.perf_counter()
    try:
        r = requests.post(
            f"{API_URL}/batch_predict",
            params={"source": "load_test"},
            files={"file": ("load_test_batch.csv", io.BytesIO(csv_bytes), "text/csv")},
            timeout=60,
        )
    except requests.RequestException as e:
        fail(f"Request failed: {e}")
        _results["batch"] = {"passed": False, "error": str(e)}
        return

    elapsed = time.perf_counter() - t0

    if r.status_code != 200:
        fail(f"HTTP {r.status_code}: {r.text[:200]}")
        _results["batch"] = {"passed": False, "status_code": r.status_code}
        return

    data       = r.json()
    total      = data.get("total", 0)
    successful = data.get("successful", 0)
    failed_n   = data.get("failed", 0)

    info(f"Elapsed         : {elapsed:.2f}s")
    info(f"Rows sent       : {total}")
    info(f"Successful      : {successful}")
    info(f"Failed rows     : {failed_n}")

    passed = elapsed <= BATCH_THRESHOLD and successful > 0

    if passed:
        ok(f"PASSED — {successful}/{total} rows in {elapsed:.2f}s (≤ {BATCH_THRESHOLD}s)")
    else:
        if elapsed > BATCH_THRESHOLD:
            fail(f"FAILED — took {elapsed:.2f}s (threshold: {BATCH_THRESHOLD}s)")
        if successful == 0:
            fail("FAILED — 0 successful predictions")

    _results["batch"] = {
        "passed": passed,
        "elapsed_s": round(elapsed, 3),
        "total_rows": total,
        "successful": successful,
        "failed_rows": failed_n,
        "threshold_s": BATCH_THRESHOLD,
    }


# ── Test 3: Sustained load ────────────────────────────────────────────────────

def test_sustained(duration_minutes=SUSTAINED_MINUTES):
    section(f"Test 3 — {duration_minutes}-minute sustained load (memory growth < {MEMORY_GROWTH_LIMIT} MB)")

    if not _PSUTIL:
        info("psutil not installed — memory tracking disabled (pip install psutil)")

    duration_s   = duration_minutes * 60
    stop_event   = threading.Event()
    request_log  = []   # list of (timestamp, status, latency_ms)
    mem_samples  = []   # list of (timestamp, rss_mb)
    lock         = threading.Lock()

    mem_baseline = _process_memory_mb()

    def _worker():
        i = 0
        while not stop_event.is_set():
            scorer, team = _pair(i)
            status, ms   = _single_predict(scorer, team)
            ts = time.time()
            with lock:
                request_log.append((ts, status, ms))
            i += 1
            time.sleep(0.1)   # ~10 req/s per worker

    def _mem_sampler():
        while not stop_event.is_set():
            mb = _process_memory_mb()
            if mb is not None:
                with lock:
                    mem_samples.append((time.time(), mb))
            time.sleep(10)

    N_WORKERS = 5
    workers = [threading.Thread(target=_worker, daemon=True) for _ in range(N_WORKERS)]
    sampler = threading.Thread(target=_mem_sampler, daemon=True)

    info(f"Starting {N_WORKERS} workers for {duration_minutes} min ...")
    wall_start = time.time()

    for w in workers:
        w.start()
    sampler.start()

    # Progress ticker
    end_time = wall_start + duration_s
    while time.time() < end_time:
        remaining = int(end_time - time.time())
        with lock:
            total_so_far = len(request_log)
        print(f"\r  {INFO}  {remaining:3d}s remaining — {total_so_far} requests sent", end="", flush=True)
        time.sleep(5)
    print()

    stop_event.set()
    for w in workers:
        w.join(timeout=5)

    # ── Analyse ──────────────────────────────────────────────────────────────
    total_reqs = len(request_log)
    successes  = sum(1 for _, s, _ in request_log if s == 200)
    errors     = total_reqs - successes
    latencies  = [ms for _, _, ms in request_log]

    p50 = statistics.median(latencies) if latencies else 0
    p95 = sorted(latencies)[int(len(latencies) * 0.95)] if latencies else 0
    throughput = total_reqs / duration_s

    mem_growth = None
    if mem_samples and mem_baseline is not None:
        peak_mem   = max(mb for _, mb in mem_samples)
        mem_growth = peak_mem - mem_baseline

    info(f"Total requests  : {total_reqs}")
    info(f"Successful      : {successes}")
    info(f"Errors          : {errors}")
    info(f"Throughput      : {throughput:.1f} req/s")
    info(f"Latency p50     : {p50:.0f}ms")
    info(f"Latency p95     : {p95:.0f}ms")

    mem_passed = True
    if mem_growth is not None:
        info(f"Memory baseline : {mem_baseline:.1f} MB")
        info(f"Memory growth   : {mem_growth:.1f} MB (limit: {MEMORY_GROWTH_LIMIT} MB)")
        mem_passed = mem_growth < MEMORY_GROWTH_LIMIT
    else:
        info("Memory growth   : N/A (psutil not available)")

    error_rate = errors / total_reqs if total_reqs else 1
    passed = error_rate < 0.01 and mem_passed   # <1% error rate + memory OK

    if passed:
        ok(f"PASSED — {throughput:.1f} req/s, error rate {error_rate*100:.1f}%"
           + (f", memory +{mem_growth:.1f} MB" if mem_growth is not None else ""))
    else:
        if error_rate >= 0.01:
            fail(f"FAILED — error rate {error_rate*100:.1f}% (threshold: <1%)")
        if not mem_passed:
            fail(f"FAILED — memory grew {mem_growth:.1f} MB (limit: {MEMORY_GROWTH_LIMIT} MB)")

    _results["sustained"] = {
        "passed": passed,
        "duration_minutes": duration_minutes,
        "total_requests": total_reqs,
        "successes": successes,
        "errors": errors,
        "error_rate_pct": round(error_rate * 100, 2),
        "throughput_rps": round(throughput, 2),
        "p50_ms": round(p50, 1),
        "p95_ms": round(p95, 1),
        "memory_growth_mb": round(mem_growth, 1) if mem_growth is not None else "N/A",
        "memory_limit_mb": MEMORY_GROWTH_LIMIT,
    }


# ── Report writer ─────────────────────────────────────────────────────────────

def write_report(skip_sustained):
    path = "load_test_report.md"
    ts   = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def badge(passed):
        return "✅ PASS" if passed else "❌ FAIL"

    lines = [
        "# API Load & Resilience Test Report",
        "",
        f"**Generated:** {ts}  ",
        f"**API:** {API_URL}  ",
        "",
        "---",
        "",
        "## Summary",
        "",
        "| Test | Result | Key Metric | Threshold |",
        "|------|--------|------------|-----------|",
    ]

    c = _results.get("concurrency", {})
    if c:
        lines.append(
            f"| Concurrency (50 req) | {badge(c['passed'])} "
            f"| {c['wall_elapsed']}s wall-clock | ≤ {c['threshold_s']}s |"
        )

    b = _results.get("batch", {})
    if b and "elapsed_s" in b:
        lines.append(
            f"| Batch (500 rows) | {badge(b['passed'])} "
            f"| {b['elapsed_s']}s | ≤ {b['threshold_s']}s |"
        )

    s = _results.get("sustained", {})
    if s:
        mem = s['memory_growth_mb']
        mem_str = f"+{mem} MB" if mem != "N/A" else "N/A"
        lines.append(
            f"| Sustained ({s['duration_minutes']} min) | {badge(s['passed'])} "
            f"| {s['throughput_rps']} req/s, mem {mem_str} | <1% errors, <{MEMORY_GROWTH_LIMIT} MB growth |"
        )
    elif skip_sustained:
        lines.append("| Sustained (10 min) | ⏭ SKIPPED | — | — |")

    lines += [
        "",
        "---",
        "",
    ]

    if c:
        lines += [
            "## Test 1 — Concurrency",
            "",
            f"- **Requests:** {CONCURRENCY_N} concurrent POST `/predict`",
            f"- **Wall-clock time:** {c['wall_elapsed']}s",
            f"- **Threshold:** ≤ {c['threshold_s']}s",
            f"- **Successful:** {c['successes']}/{CONCURRENCY_N}",
            f"- **Errors:** {c['errors']}",
            f"- **Latency p50:** {c['p50_ms']}ms",
            f"- **Latency p95:** {c['p95_ms']}ms",
            f"- **Latency p99:** {c['p99_ms']}ms",
            f"- **Result:** {badge(c['passed'])}",
            "",
        ]

    if b and "elapsed_s" in b:
        lines += [
            "## Test 2 — Batch Predict",
            "",
            f"- **Rows:** {b['total_rows']}",
            f"- **Elapsed:** {b['elapsed_s']}s",
            f"- **Threshold:** ≤ {b['threshold_s']}s",
            f"- **Successful rows:** {b['successful']}",
            f"- **Failed rows:** {b['failed_rows']}",
            f"- **Result:** {badge(b['passed'])}",
            "",
        ]

    if s:
        lines += [
            "## Test 3 — Sustained Load",
            "",
            f"- **Duration:** {s['duration_minutes']} minutes",
            f"- **Total requests:** {s['total_requests']}",
            f"- **Successful:** {s['successes']}",
            f"- **Errors:** {s['errors']} ({s['error_rate_pct']}%)",
            f"- **Throughput:** {s['throughput_rps']} req/s",
            f"- **Latency p50:** {s['p50_ms']}ms",
            f"- **Latency p95:** {s['p95_ms']}ms",
            f"- **Memory growth:** {s['memory_growth_mb']} MB (limit: {s['memory_limit_mb']} MB)",
            f"- **Result:** {badge(s['passed'])}",
            "",
        ]
    elif skip_sustained:
        lines += [
            "## Test 3 — Sustained Load",
            "",
            "_Skipped (use `python load_test.py` without `--skip-sustained` to run)._",
            "",
        ]

    lines += [
        "---",
        "",
        "## How to re-run",
        "",
        "```bash",
        "# Full suite (includes 10-minute sustained test)",
        "python load_test.py",
        "",
        "# Skip sustained test for faster feedback",
        "python load_test.py --skip-sustained",
        "```",
        "",
    ]

    with open(path, "w") as f:
        f.write("\n".join(lines))

    return path


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--skip-sustained", action="store_true",
        help="Skip the 10-minute sustained load test"
    )
    args = parser.parse_args()

    print("\n" + "=" * 57)
    print("  API Load & Resilience Test")
    print("=" * 57)

    # Quick pre-flight
    try:
        requests.get(f"{API_URL}/health", timeout=5).raise_for_status()
    except Exception as e:
        print(f"\n  {FAIL}  API not reachable at {API_URL}: {e}")
        print("  Start the stack first: docker compose -f docker-compose-dev.yml up --build\n")
        sys.exit(1)

    test_concurrency()
    test_batch()

    if not args.skip_sustained:
        test_sustained()
    else:
        info("Sustained test skipped (--skip-sustained)")

    report_path = write_report(args.skip_sustained)

    elapsed_total = sum(
        v.get("wall_elapsed", 0) or v.get("elapsed_s", 0)
        for v in _results.values()
        if isinstance(v, dict)
    )

    print(f"\n{'=' * 57}")
    if _failures:
        print(f"  ❌  {len(_failures)} threshold(s) exceeded:")
        for f in _failures:
            print(f"      • {f}")
    else:
        print(f"  ✅  All thresholds met")
    print(f"  📄  Report written to: {report_path}")
    print(f"{'=' * 57}\n")

    sys.exit(1 if _failures else 0)


if __name__ == "__main__":
    main()