# DSP Practice - Multi-Container Prediction Application

A complete web application for data predictions using Streamlit, FastAPI, and PostgreSQL, all orchestrated with Docker Compose.

## 🏗️ Architecture

This application consists of three Docker containers:

1. **Streamlit Web App** (Container 1) - Port 8501
   - Upload CSV files or fetch from URL
   - Make predictions via API
   - View historical prediction data

2. **FastAPI Backend** (Container 2) - Port 8000
   - `/predict` - Predict new data and store results
   - `/list_old` - Retrieve historical predictions
   - `/health` - API health check

3. **PostgreSQL Database** (Container 3) - Port 5432
   - Stores prediction data
   - Persistent data storage via Docker volumes

## 🚀 Quick Start

### Prerequisites
- Docker
- Docker Compose

### Running the Application

1. Clone the repository:
```bash
git clone https://github.com/Shan3600/dsp_practice.git
cd dsp_practice
```

2. Start all services:
```bash
docker-compose up --build
```

3. Access the applications:
   - **Streamlit UI**: http://localhost:8501
   - **FastAPI Docs**: http://localhost:8000/docs
   - **PostgreSQL**: localhost:5432

### Stopping the Application

```bash
docker-compose down
```

To remove volumes (delete all data):
```bash
docker-compose down -v
```

## 📊 Features

### Streamlit Web App
- **Multiple Data Input Methods**:
  - Upload CSV files
  - Fetch data from URLs
  - Manual JSON input
- **Prediction Interface**: Click "Predict!" button to get predictions
- **History Viewer**: Browse all previous predictions
- **System Health**: Check API and database status

### FastAPI Backend
- RESTful API endpoints
- Automatic data validation with Pydantic
- CORS enabled for cross-origin requests
- Health check endpoint
- Interactive API documentation (Swagger UI)

### PostgreSQL Database
- Persistent data storage
- Automatic schema initialization
- Indexed for fast queries

## 🛠️ Development

### Project Structure
```
dsp_practice/
├── streamlit/
│   ├── app.py              # Streamlit application
│   ├── Dockerfile
│   └── requirements.txt
├── api/
│   ├── main.py             # FastAPI application
│   ├── Dockerfile
│   └── requirements.txt
├── database/
│   └── init.sql            # Database schema
├── docker-compose.yml      # Docker orchestration
└── README.md
```

### Customizing the Prediction Logic

The prediction logic is in `api/main.py` in the `make_prediction()` function. Replace this with your actual ML model:

```python
def make_prediction(data: dict) -> float:
    # Replace with your ML model
    # Example: return model.predict(data)
    pass
```

## 📝 API Documentation

Once the application is running, visit:
- Interactive API docs: http://localhost:8000/docs
- Alternative docs: http://localhost:8000/redoc

### Example API Usage

**Make a prediction:**
```bash
curl -X POST "http://localhost:8000/predict" \
  -H "Content-Type: application/json" \
  -d '{
    "data": {"feature1": 10, "feature2": 20},
    "model_name": "my_model"
  }'
```

**List predictions:**
```bash
curl "http://localhost:8000/list_old?limit=10"
```

## 🔧 Configuration

Environment variables can be configured in `docker-compose.yml`:

- `DB_HOST`: Database hostname (default: database)
- `DB_NAME`: Database name (default: predictions_db)
- `DB_USER`: Database user (default: postgres)
- `DB_PASSWORD`: Database password (default: postgres)
- `DB_PORT`: Database port (default: 5432)

## 🐛 Troubleshooting

**Database connection issues:**
```bash
docker-compose logs database
```

**API not responding:**
```bash
docker-compose logs api
```

**Streamlit not loading:**
```bash
docker-compose logs streamlit
```

**Reset everything:**
```bash
docker-compose down -v
docker-compose up --build
```

## 📄 License

This project is open source and available under the MIT License.
