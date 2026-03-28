# API Endpoints Reference

**Base URL:** `http://localhost:8000`
**Interactive docs (Swagger UI):** `http://localhost:8000/docs`
**ReDoc:** `http://localhost:8000/redoc`

---

## Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service health check — DB connectivity, model load status |
| `GET` | `/players` | List all available player names |
| `POST` | `/predict` | Single prediction: scorer, team, opponent |
| `POST` | `/batch_predict` | Batch prediction: upload CSV file |
| `GET` | `/predict/history` | Query past predictions with optional filters |

---

## `GET /health`

Returns service health status including database connectivity and model load state.

**Response:**
```json
{
  "status": "healthy",
  "database": "connected",
  "model": "loaded"
}
```

---

## `GET /players`

Returns the list of all player names known to the model (from `player_lookup.json`).

**Response:**
```json
{
  "players": ["Messi", "Ronaldo", "Mbappé", ...]
}
```

---

## `POST /predict`

Single prediction request.

**Request body:**
```json
{
  "scorer": "Messi",
  "team": "Argentina",
  "opponent": "France"
}
```

**Response:**
```json
{
  "scorer": "Messi",
  "team": "Argentina",
  "opponent": "France",
  "prediction": 1,
  "created_at": "2026-03-27T23:00:00"
}
```

**Example:**
```bash
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"scorer": "Messi", "team": "Argentina", "opponent": "France"}'
```

---

## `POST /batch_predict`

Upload a CSV file for batch prediction. Used by both the Streamlit UI and the `prediction_dag`.

**Request:** `multipart/form-data`
**Parameter:** `file` — CSV file with columns `scorer`, `team`, `opponent`
**Query param:** `source` — `webapp` (default) or `scheduled`

**CSV format:**
```csv
scorer,team,opponent
Messi,Argentina,France
Ronaldo,Portugal,Spain
```

**Response:**
```json
[
  {
    "id": 1,
    "scorer": "Messi",
    "team": "Argentina",
    "opponent": "France",
    "prediction": 1,
    "source": "webapp",
    "created_at": "2026-03-27T23:00:00"
  },
  ...
]
```

**Example:**
```bash
curl -X POST http://localhost:8000/batch_predict \
  -F "file=@your_data.csv" \
  -F "source=webapp"
```

> **Implementation note:** `batch_predict` is a synchronous (`def`) route running in a thread pool. It performs a single `db.commit()` after all rows are processed — not one commit per row — to prevent event loop blocking under large files.

---

## `GET /predict/history`

Query past predictions stored in PostgreSQL.

**Query parameters:**

| Parameter | Type | Description |
|---|---|---|
| `start_date` | `date` (optional) | Filter predictions on or after this date |
| `end_date` | `date` (optional) | Filter predictions on or before this date |
| `scorer` | `string` (optional) | Filter by player name (partial match) |
| `limit` | `int` (optional) | Max results to return (default: 100) |

**Example:**
```bash
curl "http://localhost:8000/predict/history?scorer=Messi&start_date=2026-01-01"
```

---

## Error Responses

| HTTP Status | Meaning |
|---|---|
| `422 Unprocessable Entity` | Invalid request body or missing required fields |
| `500 Internal Server Error` | Unexpected server error (check API logs) |
| `503 Service Unavailable` | Database not connected or model not loaded |

---

*← Back to [README](../README.md)*
