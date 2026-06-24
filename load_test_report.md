# API Load & Resilience Test Report.

**Generated:** 2026-05-19 08:15 UTC  
**API:** http://localhost:8000  

---

## Summary

| Test | Result | Key Metric | Threshold |
|------|--------|------------|-----------|
| Concurrency (50 req) | ✅ PASS | 0.318s wall-clock | ≤ 10.0s |
| Batch (500 rows) | ✅ PASS | 7.328s | ≤ 30.0s |
| Sustained (10 min) | ✅ PASS | 34.21 req/s, mem +0.2 MB | <1% errors, <100 MB growth |

---

## Test 1 — Concurrency

- **Requests:** 50 concurrent POST `/predict`
- **Wall-clock time:** 0.318s
- **Threshold:** ≤ 10.0s
- **Successful:** 50/50
- **Errors:** 0
- **Latency p50:** 268.2ms
- **Latency p95:** 297.5ms
- **Latency p99:** 301.2ms
- **Result:** ✅ PASS

## Test 2 — Batch Predict

- **Rows:** 500
- **Elapsed:** 7.328s
- **Threshold:** ≤ 30.0s
- **Successful rows:** 500
- **Failed rows:** 0
- **Result:** ✅ PASS

## Test 3 — Sustained Load

- **Duration:** 10 minutes
- **Total requests:** 20525
- **Successful:** 20525
- **Errors:** 0 (0.0%)
- **Throughput:** 34.21 req/s
- **Latency p50:** 43.5ms
- **Latency p95:** 62.8ms
- **Memory growth:** 0.2 MB (limit: 100 MB)
- **Result:** ✅ PASS

---

## How to re-run

```bash
# Full suite (includes 10-minute sustained test)
python load_test.py

# Skip sustained test for faster feedback
python load_test.py --skip-sustained
```
