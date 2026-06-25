"""
main.py  –  Goal Scorer Prediction Service
==========================================
Startup sequence:
  1. Create all DB tables (if not exist)
  2. Load ML model + encoders + lookup tables
  3. Mount routers

Run locally:
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database.session import engine
from app.database.models  import Base, TrainingStat, IngestionStatistic  # noqa: F401 (register tables)
from app.model_loader     import model_manager
from app.routes           import predict, health, admin

# ── Sentry error tracking ─────────────────────────────────────────
if os.environ.get("SENTRY_DSN"):
    import sentry_sdk
    sentry_sdk.init(
        dsn=os.environ["SENTRY_DSN"],
        environment=os.environ.get("APP_ENV", "staging"),
        release=os.environ.get("APP_VERSION", "unknown"),
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
        send_default_pii=False,
    )

# ── Sentry error tracking ─────────────────────────────────────────
if os.environ.get("SENTRY_DSN"):
    import sentry_sdk
    sentry_sdk.init(
        dsn=os.environ["SENTRY_DSN"],
        environment=os.environ.get("APP_ENV", "staging"),
        release=os.environ.get("APP_VERSION", "unknown"),
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
        send_default_pii=False,
    )


# ── Startup / Shutdown ────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── On startup ─────────────────────────────────
    print("[Startup] Creating database tables ...")
    Base.metadata.create_all(bind=engine)

    # Run split + train pipeline if CSV present and model missing
    from app.data_split import bootstrap_if_needed
    bootstrap_if_needed()

    print("[Startup] Loading ML model ...")
    if os.getenv("MLFLOW_TRACKING_URI"):
        try:
            model_manager.load_from_mlflow()
        except Exception as exc:
            print(f"[Startup] MLflow load failed ({exc}), falling back to file ...")
            model_manager.load_from_file()
    else:
        model_manager.load_from_file()

    print("[Startup] Service ready.")
    yield
    # ── On shutdown ────────────────────────────────
    print("[Shutdown] Goodbye.")


# ── App ───────────────────────────────────────────────────────

app = FastAPI(
    title       = "⚽ Goal Scorer Prediction API",
    description = (
        "Predicts the **goal-minute bucket** (Early / Mid / Late / Extra Time) "
        "for a given international football player using historical data "
        "from goalscorers.csv (1916–2017). "
        "Built with FastAPI · SQLAlchemy · PostgreSQL · scikit-learn."
    ),
    version  = "1.0.0",
    lifespan = lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins  = ["*"],
    allow_methods  = ["*"],
    allow_headers  = ["*"],
)

app.include_router(predict.router, tags=["Predictions"])
app.include_router(health.router,  tags=["Health"])
app.include_router(admin.router,   tags=["Admin"])
