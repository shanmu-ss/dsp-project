# Streamlit UI Reference

**URL:** http://localhost:8501

The Streamlit UI is the primary user-facing interface for interacting with the prediction platform. It communicates exclusively with the FastAPI backend at `http://api:8000` (internal Docker network name).

---

## Pages

### 📊 Make Prediction

**Single Prediction**
- Select a scorer from the dropdown (populated live from `/players` endpoint)
- Select team and opponent
- Click **Predict** — result is displayed immediately and stored in PostgreSQL

**Batch Prediction**
- Upload a CSV file with columns: `scorer`, `team`, `opponent`
- Preview the uploaded data before submitting
- Click **Run Batch Predict** — results shown as a table
- Download results as CSV

---

### 📜 Past Predictions

- Queries `/predict/history` endpoint for all stored predictions
- **Filters:**
  - Date range (start date / end date)
  - Player name (partial match)
- **Visualisations:**
  - Bar charts showing prediction distribution
  - Data table with all matching predictions
- **Download** filtered results as CSV

---

## API Health Indicator

The sidebar displays a live connection status:

| Status | Indicator | Meaning |
|---|---|---|
| Healthy | 🟢 Connected | API `/health` returned 200 |
| Unreachable | 🔴 Disconnected | API did not respond within timeout |

The health check runs on every page load. If the API is disconnected, prediction forms are disabled and an error message is shown.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `API_URL` | `http://api:8000` | Internal URL of the FastAPI service |

This is set automatically by Docker Compose. If you run Streamlit outside of Docker, override with:
```bash
API_URL=http://localhost:8000 streamlit run app.py
```

---

## Timeout Configuration

The Streamlit app uses these request timeouts when calling the API:

| Operation | Timeout |
|---|---|
| Health check | 3 seconds |
| Single prediction | 5 seconds |
| Player list | 5 seconds |
| History query | 5 seconds |
| Batch prediction | 60 seconds |

> **Note:** Batch prediction timeout is higher because it depends on file size. For very large files (1000+ rows), the API processes all rows in a single thread-pool call with one database commit.

---

*← Back to [README](../README.md)*
